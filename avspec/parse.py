import argparse
from collections import Counter
import csv
import math
import os
from pathlib import Path
import sys

import yaml

from avspec.files import write_json, write_jsonl


CSV_FILES = (
    ("conops.csv", "con", "con_id"),
    ("system_requirements.csv", "sys", "sys_id"),
    ("software_requirements.csv", "srs", "srs_id"),
)
TYPES = {"function", "interface", "performance", "safety", "state"}
VERIFY_METHODS = {"test", "analysis", "inspection"}


def nonempty_string(value) -> bool:
    return isinstance(value, str) and bool(value.strip())


def finite_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and (not isinstance(value, float) or math.isfinite(value))


def positive_number(value) -> bool:
    return finite_number(value) and value > 0


def load_yaml(path: Path) -> dict:
    value = yaml.safe_load(path.read_text(encoding="utf-8-sig"))
    if not isinstance(value, dict):
        raise ValueError(f"{path.name}: mapping required")
    return value


def parse_spec(source: Path) -> tuple[list[dict], dict]:
    requirements = []
    errors = []
    counts = {"con": 0, "sys": 0, "srs": 0, "messages": 0, "sensors": 0}
    read_count = 0
    for filename, level, id_column in CSV_FILES:
        try:
            with (source / filename).open(encoding="utf-8-sig", newline="") as stream:
                reader = csv.DictReader(stream, strict=True)
                required = {id_column, "text", "phase"}
                if level != "con":
                    required.add("parent")
                if level == "srs":
                    required.update({"type", "verify_method"})
                if not reader.fieldnames or not required.issubset(reader.fieldnames) or len(reader.fieldnames) != len(set(reader.fieldnames)):
                    raise ValueError("missing or duplicate CSV headers")
                for number, row in enumerate(reader, 2):
                    if None in row or any(value is None for value in row.values()):
                        raise ValueError(f"row {number}: column count differs from header")
                    if any(not row[key].strip() for key in required - {"type", "verify_method"}):
                        raise ValueError(f"row {number}: required value is empty")
                    requirements.append({
                        "id": row[id_column], "level": level,
                        "parent": row.get("parent", ""), "text": row["text"],
                        "type": row.get("type", ""), "phase": row["phase"],
                        "verify_method": row.get("verify_method", ""),
                    })
                    counts[level] += 1
            read_count += 1
        except (OSError, UnicodeError, csv.Error, ValueError) as exc:
            errors.append(f"{filename}: {exc}")

    documents = {}
    for filename in ("interfaces.yaml", "hardware.yaml"):
        try:
            documents[filename] = load_yaml(source / filename)
            read_count += 1
        except (OSError, UnicodeError, yaml.YAMLError, ValueError) as exc:
            errors.append(f"{filename}: {exc}")

    interfaces = documents.get("interfaces.yaml", {})
    hardware = documents.get("hardware.yaml", {})
    messages = interfaces.get("messages")
    sensors = hardware.get("sensors")
    if not isinstance(messages, list) or any(not isinstance(message, dict) for message in messages):
        errors.append("interfaces.yaml: messages must be a list of mappings")
        messages = []
    if not isinstance(sensors, list) or any(not isinstance(sensor, dict) for sensor in sensors):
        errors.append("hardware.yaml: sensors must be a list of mappings")
        sensors = []
    processor = hardware.get("processor")
    if not isinstance(processor, dict) or not nonempty_string(processor.get("processor_id")):
        errors.append("hardware.yaml: processor with processor_id required")
        processor = {}
    for label, items, key in (("messages", messages, "message_id"), ("sensors", sensors, "sensor_id")):
        ids = [item.get(key) for item in items]
        if any(not nonempty_string(value) for value in ids) or len(ids) != len(set(map(str, ids))):
            errors.append(f"{label}: missing or duplicate identifiers")
    counts.update(messages=len(messages), sensors=len(sensors))

    field_errors = []
    for message in messages:
        fields = message.get("fields")
        if not isinstance(fields, list) or not fields:
            field_errors.append(f"{message.get('message_id')}: fields must be a nonempty list")
            continue
        names = []
        for field in fields:
            if not isinstance(field, dict):
                field_errors.append(f"{message.get('message_id')}: field must be a mapping")
                continue
            names.append(str(field.get("name")))
            bounds = field.get("range")
            field_type = field.get("type")
            valid_range = isinstance(bounds, list) and bool(bounds) and all(isinstance(value, (str, int, float)) and not isinstance(value, bool) for value in bounds)
            if valid_range and isinstance(field_type, str) and field_type in {"float", "int"}:
                valid_range = len(bounds) == 2 and all(finite_number(value) for value in bounds) and bounds[0] <= bounds[1]
            if not nonempty_string(field.get("name")) or not isinstance(field_type, str) or field_type not in {"float", "int", "str"} or not nonempty_string(field.get("unit")) or not valid_range:
                field_errors.append(f"{message.get('message_id')}.{field.get('name')}: invalid name/type/unit/range")
        if len(names) != len(set(names)):
            field_errors.append(f"{message.get('message_id')}: duplicate field names")

    period_errors = []
    frame = processor.get("frame_ms")
    if not positive_number(frame) or frame != 20:
        period_errors.append("processor.frame_ms must be 20")
    for sensor in sensors:
        period = sensor.get("period_ms")
        if not positive_number(period) or not positive_number(frame) or period % frame != 0:
            period_errors.append(f"{sensor.get('sensor_id')}: invalid period_ms {period}")

    id_counts = Counter(row["id"] for row in requirements)
    duplicates = sorted(key for key, count in id_counts.items() if count > 1)
    missing_parents = [{"id": row["id"], "parent": row["parent"]} for row in requirements if row["parent"] and row["parent"] not in id_counts]
    bad_types = [row["id"] for row in requirements if row["level"] == "srs" and row["type"] not in TYPES]
    bad_verify = [row["id"] for row in requirements if row["level"] == "srs" and row["verify_method"] not in VERIFY_METHODS]
    checks = [
        {"name": "files_readable", "passed": not errors, "detail": f"파일 읽힘: {read_count}개 읽음", "errors": errors},
        {"name": "unique_ids", "passed": not duplicates, "detail": f"ID 고유성: 중복 {len(duplicates)}개", "errors": duplicates},
        {"name": "parents_exist", "passed": not missing_parents, "detail": f"부모 연결: 존재하지 않는 부모 {len(missing_parents)}개", "errors": missing_parents},
        {"name": "valid_types", "passed": not bad_types, "detail": f"type 값: 다섯 가지 이외의 값 {len(bad_types)}개", "errors": bad_types},
        {"name": "valid_verify_methods", "passed": not bad_verify, "detail": f"verify_method 값: 세 가지 이외의 값 {len(bad_verify)}개", "errors": bad_verify},
        {"name": "message_fields", "passed": "interfaces.yaml" in documents and not field_errors, "detail": f"메시지 필드: 단위나 범위 등 필드 오류 {len(field_errors)}개", "errors": field_errors},
        {"name": "sensor_periods", "passed": "hardware.yaml" in documents and not period_errors, "detail": f"센서 주기: 프레임 주기 오류 {len(period_errors)}개", "errors": period_errors},
        {"name": "positive_counts", "passed": all(count > 0 for count in counts.values()), "detail": "counts " + " ".join(f"{key}={value}" for key, value in counts.items()), "errors": []},
    ]
    return requirements, {"counts": counts, "checks": checks, "passed": all(check["passed"] for check in checks)}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Parse and validate A-N-07 specification files")
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    requirements, report = parse_spec(args.input)
    report["source_dir"] = Path(os.path.relpath(args.input.resolve(), args.output.resolve())).as_posix()
    try:
        args.output.mkdir(parents=True, exist_ok=True)
        write_jsonl(args.output / "requirements.jsonl", requirements)
        write_json(args.output / "parse_report.json", report)
    except OSError as exc:
        print(f"[Fail] output: {exc}", file=sys.stderr)
        return 1
    for check in report["checks"]:
        print(f"[{'Pass' if check['passed'] else 'Fail'}] {check['detail']}")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
