import argparse
import json
from pathlib import Path
import sys

from avagent.llm import MODEL, GenerationError
from avagent.schemas import Architecture
from avspec.files import read_jsonl, write_json


def compare_runs(first, second):
    signatures = []
    settings = []
    run_call_ids = []
    schema_failures = 0
    for directory in (Path(first), Path(second)):
        architecture = Architecture.model_validate_json((directory / "architecture.json").read_text(encoding="utf-8"))
        logs = read_jsonl(directory / "generation_log.jsonl")
        successful = {row["call_id"]: row for row in logs if row.get("mode") == "live" and row.get("status") == "success"
                      and row.get("data_scope") == "course" and row.get("purpose") == "logical_architecture"
                      and row.get("model") == MODEL and row.get("origin") == "nvidia_live"}
        elements = [*architecture.functions, *architecture.components]
        if not architecture.functions or not architecture.components or any(element.call_id not in successful for element in elements):
            raise GenerationError("two real course architecture Live runs are required")
        if len({row["id"] for row in architecture.model_dump()["functions"]}) != len(architecture.functions) or len({row["id"] for row in architecture.model_dump()["components"]}) != len(architecture.components):
            raise GenerationError("duplicate architecture element IDs")
        settings.extend(successful[element.call_id]["params"] for element in elements)
        run_call_ids.append({element.call_id for element in elements})
        schema_failures += sum(row.get("mode") == "live" and row.get("status") == "schema_error" for row in logs)
        signatures.append({(kind, element.id, tuple(sorted(set(element.req_ids))))
                           for kind in ("functions", "components") for element in getattr(architecture, kind)})
    if Path(first).resolve() == Path(second).resolve():
        raise GenerationError("two separate Live output directories are required")
    if run_call_ids[0] & run_call_ids[1]:
        raise GenerationError("two independent Live calls are required; copied or replayed calls do not count")
    if any(setting != settings[0] for setting in settings):
        raise GenerationError("Live settings differ")
    union = signatures[0] | signatures[1]
    return {"runs": 2, "settings": {"model": MODEL, **settings[0]}, "schema_failures": schema_failures,
            "structure_match": len(signatures[0] & signatures[1]) / len(union),
            "comparison_rule": "Jaccard of (kind, element ID, sorted req_ids), excluding call_id and prose",
            "only_first": sorted(signatures[0] - signatures[1]), "only_second": sorted(signatures[1] - signatures[0])}


def main(argv=None):
    parser = argparse.ArgumentParser(description="Compare two real architecture Live runs")
    parser.add_argument("--first", required=True, type=Path)
    parser.add_argument("--second", required=True, type=Path)
    parser.add_argument("--output", default=Path("outputs/live_check.json"), type=Path)
    args = parser.parse_args(argv)
    try:
        result = compare_runs(args.first, args.second)
        if args.output.exists():
            raise GenerationError("comparison output exists; preserve previous evidence")
        args.output.parent.mkdir(parents=True, exist_ok=True)
        write_json(args.output, result)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        message = str(exc) if isinstance(exc, GenerationError) else type(exc).__name__
        print(f"[Fail] compare: {message}", file=sys.stderr)
        return 1
    print(f"[Pass] runs=2 structure_match={result['structure_match']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
