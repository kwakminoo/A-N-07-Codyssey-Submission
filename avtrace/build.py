import argparse
from pathlib import Path
import sys
import xml.etree.ElementTree as ET

from avtrace.common import architecture, elements, read_json, requirements, write_csv

FIELDS = ("req_id", "req_type", "verify_method", "function_ids", "component_ids", "transition_ids", "code_symbols", "test_ids", "status")


def build_matrix(spec, arch, model=None, codegen=None, tests=None, test_results=None):
    reqs = requirements(spec)
    generated = elements(architecture(arch), read_json(Path(model) / "state_model.json") if model else None)
    tags = read_json(Path(codegen) / "codegen_manifest.json").get("trace_tags", []) if codegen else []
    test_rows = read_json(Path(tests) / "test_manifest.json").get("tests", []) if tests else []
    if not isinstance(tags, list) or not isinstance(test_rows, list):
        raise ValueError("manifest lists required")
    outcomes = {}
    if test_results:
        for case in ET.parse(test_results).iter("testcase"):
            name = case.get("name")
            outcome = "failed" if case.find("failure") is not None or case.find("error") is not None else "untested" if case.find("skipped") is not None else "verified"
            outcomes.setdefault(name, []).append(outcome)
    rows = []
    for req in reqs:
        if req["level"] != "srs":
            continue
        linked = {kind: sorted(row["id"] for element_kind, row in generated if element_kind == kind and req["id"] in row["req_ids"]) for kind in ("function", "component", "transition")}
        symbols = sorted({tag["symbol"] for tag in tags if req["id"] in tag["req_ids"]})
        ids = sorted({test["test_id"] for test in test_rows if req["id"] in test["verifies"]
                      or set(test.get("covers_transitions", [])) & set(linked["transition"])})
        connected = any(linked.values())
        actual = [state for identity in ids for state in outcomes.get(identity, [])]
        if not connected:
            status = "uncovered"
        elif req["verify_method"] == "test" and (not ids or any(identity not in outcomes for identity in ids)):
            status = "untested"
        elif "failed" in actual:
            status = "failed"
        elif actual and all(state == "verified" for state in actual) and all(identity in outcomes for identity in ids):
            status = "verified"
        elif req["verify_method"] in {"analysis", "inspection"}:
            status = "linked"
        else:
            status = "untested"
        rows.append({"req_id": req["id"], "req_type": req["type"], "verify_method": req["verify_method"],
                     **{kind + "_ids": ";".join(linked[kind]) for kind in ("function", "component", "transition")},
                     "code_symbols": ";".join(symbols), "test_ids": ";".join(ids), "status": status})
    return rows


def main(argv=None):
    parser = argparse.ArgumentParser(description="Build the official requirement trace matrix from actual artifacts")
    for name in ("spec", "arch", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    for name in ("model", "codegen", "tests", "test-results"):
        parser.add_argument("--" + name, type=Path)
    args = parser.parse_args(argv)
    try:
        rows = build_matrix(args.spec, args.arch, args.model, args.codegen, args.tests, args.test_results)
        args.output.mkdir(parents=True, exist_ok=True)
        write_csv(args.output / "trace_matrix.csv", rows, FIELDS)
    except (OSError, ValueError, TypeError, KeyError, ET.ParseError) as exc:
        print(f"[Fail] trace build: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print(f"[Pass] requirements={len(rows)} linked={sum(r['status'] != 'uncovered' for r in rows)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
