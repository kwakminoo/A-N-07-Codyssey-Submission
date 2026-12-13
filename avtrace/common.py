import csv
import hashlib
import json
from pathlib import Path

import yaml

from avspec.files import read_jsonl


def read_json(path):
    value = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"{Path(path).name}: JSON object required")
    return value


def requirements(spec):
    rows = read_jsonl(Path(spec) / "requirements.jsonl")
    keys = {"id", "level", "parent", "text", "type", "phase", "verify_method"}
    if not rows or any(not keys <= r.keys() or any(not isinstance(r[k], str) for k in keys) for r in rows):
        raise ValueError("structured requirements with string fields required")
    if len({r["id"] for r in rows}) != len(rows) or any(not r["id"] or r["level"] not in {"con", "sys", "srs"} for r in rows):
        raise ValueError("unique nonempty requirement IDs and valid levels required")
    return sorted(rows, key=lambda r: r["id"])


def architecture(folder):
    value = read_json(Path(folder) / "architecture.json")
    for kind in ("functions", "components", "links"):
        if not isinstance(value.get(kind), list) or any(not isinstance(r, dict) for r in value[kind]):
            raise ValueError(f"architecture {kind} must be a list of objects")
    elements(value, None)
    return value


def elements(arch, model):
    result = []
    for kind, rows in (("function", arch["functions"]), ("component", arch["components"]), ("transition", model.get("transitions", []) if model else [])):
        if not isinstance(rows, list):
            raise ValueError(f"{kind} list required")
        for row in rows:
            if not isinstance(row, dict) or not isinstance(row.get("id"), str) or not row["id"] or not isinstance(row.get("req_ids"), list) or any(not isinstance(v, str) for v in row["req_ids"]):
                raise ValueError(f"{kind} id and req_ids required")
            result.append((kind, row))
    ids = [row["id"] for _, row in result]
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate generated element IDs")
    return result


def source_documents(spec):
    report = read_json(Path(spec) / "parse_report.json")
    if not isinstance(report.get("source_dir"), str):
        raise ValueError("parse_report source_dir required")
    source = (Path(spec) / report["source_dir"]).resolve()
    values = []
    for name in ("interfaces.yaml", "hardware.yaml"):
        value = yaml.safe_load((source / name).read_text(encoding="utf-8"))
        if not isinstance(value, dict):
            raise ValueError(f"{name}: mapping required")
        values.append(value)
    return values


def policy(path, draft=False, numeric=False):
    value = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    if not isinstance(value, dict) or not isinstance(value.get("rules"), dict):
        raise ValueError("trace policy mapping and rules required")
    approved = value.get("status") == "approved" and isinstance(value.get("approved_by"), str) and bool(value["approved_by"].strip())
    if not draft and not approved:
        raise ValueError("human approval of trace policy is pending; use --draft for candidates")
    if not draft and numeric and value.get("numeric_direction") not in {"element_in_requirements", "requirements_in_element"}:
        raise ValueError("human approval of numeric comparison direction is pending")
    return value


def policy_metadata(value, draft):
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return {"decision_status": "candidate" if draft else "approved_rules", "policy_sha256": hashlib.sha256(encoded.encode()).hexdigest(), "approved_by": value.get("approved_by")}


def write_csv(path, rows, fields):
    with Path(path).open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
