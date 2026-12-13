import argparse
import json
from pathlib import Path
import sys

import yaml

from avspec.files import read_jsonl, write_json, write_jsonl
from avspec.parse import load_yaml, parse_spec


def build_chunks(spec: Path) -> list[dict]:
    report = json.loads((spec / "parse_report.json").read_text(encoding="utf-8"))
    if not isinstance(report, dict) or report.get("passed") is not True or not isinstance(report.get("source_dir"), str):
        raise ValueError("a successful parse_report.json with source_dir is required")
    source = (spec / report["source_dir"]).resolve()
    source_requirements, current_report = parse_spec(source)
    if not current_report["passed"]:
        raise ValueError("source specification no longer passes parsing")
    requirements = read_jsonl(spec / "requirements.jsonl")
    if requirements != source_requirements:
        raise ValueError("structured requirements differ from source; run avspec.parse again")
    chunks = []
    for row in requirements:
        if any(not isinstance(row.get(key), str) for key in ("id", "level", "parent", "text", "type", "phase", "verify_method")) or row["level"] not in {"con", "sys", "srs"} or not row["id"] or not row["text"]:
            raise ValueError("invalid structured requirement")
        chunks.append({"chunk_id": f"{row['level']}:{row['id']}", "kind": row["level"], "ref_id": row["id"], "text": f"{row['id']} {row['text']} phase {row['phase']} type {row['type']}"})
    interfaces = load_yaml(source / "interfaces.yaml")
    hardware = load_yaml(source / "hardware.yaml")
    for kind, key, items in (
        ("msg", "message_id", interfaces["messages"]),
        ("sensor", "sensor_id", hardware["sensors"]),
        ("cpu", "processor_id", [hardware["processor"]]),
    ):
        for item in items:
            chunks.append({"chunk_id": f"{kind}:{item[key]}", "kind": kind, "ref_id": item[key], "text": json.dumps(item, ensure_ascii=False, sort_keys=True)})
    if not chunks or len({row["chunk_id"] for row in chunks}) != len(chunks):
        raise ValueError("empty or duplicate chunks")
    return sorted(chunks, key=lambda chunk: chunk["chunk_id"])


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Build deterministic local retrieval chunks")
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        chunks = build_chunks(args.input)
        args.output.mkdir(parents=True, exist_ok=True)
        write_jsonl(args.output / "chunks.jsonl", chunks)
        write_json(args.output / "index_config.json", {"method": "tfidf_cosine", "default_analyzer": "char_wb", "char_ngram_range": [2, 5], "word_ngram_range": [1, 2], "tie_break": "chunk_id ascending"})
    except (OSError, UnicodeError, ValueError, KeyError, TypeError, yaml.YAMLError) as exc:
        print(f"[Fail] index: {exc}", file=sys.stderr)
        return 1
    print(f"[Pass] chunks={len(chunks)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
