import argparse
import ast
import csv
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

import yaml

from avspec.files import read_jsonl


ROOT = Path(__file__).resolve().parents[1]


def write_json(path, value):
    path = Path(path)
    if path.is_symlink() or (path.exists() and path.stat().st_nlink > 1):
        raise ValueError("evaluation output cannot follow a symlink or hardlink")
    path.parent.mkdir(parents=True, exist_ok=True)
    content = (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        stream.write(content)
    try:
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def validate_output(output):
    output = Path(output)
    target = output.resolve()
    protected = [ROOT / name for name in ("spec_pkg", "spec_pkg_invalid", "data", "plant", ".git", "avspec", "avagent", "avtrace", "avreview", "avmbd", "aveval", "docs", "configs", "tests", "notebooks")]
    if ROOT.is_relative_to(target) or any(target.is_relative_to(path.resolve()) for path in protected) or any(path.is_symlink() for path in (output, *output.parents)):
        raise ValueError("evaluation output must not overwrite inputs or source")


def read(path):
    value = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"JSON object required: {path}")
    return value


def table(path):
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def challenge_score(predicted, answer):
    hits = false_positives = 0
    for key, truth_key in (("conflicts", "conflicts"), ("unrefined_requirements", "unrefined"), ("interface_mismatches", "interface_mismatches")):
        def identity(row):
            if key == "conflicts":
                return tuple(sorted((row["req_a"], row["req_b"])))
            if key == "interface_mismatches":
                return row["message_id"], row["field"]
            return row
        actual = [identity(row) for row in predicted[key]]
        expected = [identity(row) for row in answer[truth_key]]
        if len(set(actual)) != len(actual) or len(set(expected)) != len(expected):
            raise ValueError("duplicate challenge item")
        hits += len(set(actual) & set(expected))
        false_positives += len(set(actual) - set(expected))
    return hits, false_positives


def evaluate_artifacts(config, root):
    root = Path(config.get("root", root)).resolve()
    defaults = {"spec": "outputs/spec", "index": "outputs/index", "arch": "outputs/arch", "search": "outputs/search_dev", "queries": "data/queries_dev.jsonl",
                "trace": "outputs/trace", "model": "outputs/model", "codegen": "generated", "tests": "generated_tests", "test_results": "outputs/tests/junit.xml",
                "scenarios": "outputs/scenarios_dev", "closed_loop": "outputs/closed_loop", "plant_scenarios": "plant/plant_scenarios.json", "invariants": "avmbd/invariants.py"}
    paths = {key: root / config.get(key, value) for key, value in defaults.items()}
    scenario_set = config.get("scenario_set", "dev")
    if scenario_set not in {"dev", "eval"}:
        raise ValueError("scenario_set must be dev or eval")
    eval_mode = scenario_set == "eval"
    errors, gates = {}, []

    def gate(name, threshold, calculate):
        try:
            count, value, passed, details = calculate()
        except (OSError, ValueError, KeyError, TypeError, AttributeError, ImportError, StopIteration, SyntaxError, ET.ParseError) as error:
            errors[name] = f"{type(error).__name__}: {error}"
            count, value, passed, details = 0, 0.0, False, {}
        gates.append({"name": name, "count": count, "value": value, "threshold": threshold, "passed": bool(passed), **details})

    def retrieval():
        from avtrace.classify import retrieval_failures

        metrics = read(paths["search"] / "retrieval_metrics.json")
        retrieval_failures(paths["search"])
        queries = read_jsonl(paths["queries"])
        results = read_jsonl(paths["search"] / "retrieval_results.jsonl")
        by_id = {row["query_id"]: row for row in results}
        if len(queries) != 30 or len(by_id) != 30 or {q["query_id"] for q in queries} != set(by_id):
            raise ValueError("exactly thirty evaluated queries required")
        hits = sum(bool(set(query["gold_ids"]) & {r["ref_id"] for r in by_id[query["query_id"]]["results"]}) for query in queries)
        if metrics["hits"] != hits:
            raise ValueError("retrieval score disagrees with gold evaluated after ranking")
        error_path = paths["trace"] / "error_log.csv"
        if not error_path.exists():
            return hits, hits / 30, False, {"inference_errors": None, "blocked_reason": "official error_log.csv is missing"}
        inference = 0
        for row in table(error_path):
            if row["detected_by"] == "rule" and row.get("event_scope", "current") == "current" and row["error_type"] == "추론 오류":
                evidence = json.loads(row["evidence"])
                text = json.dumps(evidence)
                inference += any(reason in text for reason in ("unknown_requirement", "requirement_not_in_evidence", "unknown_evidence", "evidence_not_retrieved"))
        from avagent.arch import filter_architecture
        from avagent.schemas import Architecture

        arch = Architecture.model_validate(read(paths["arch"] / "architecture.json"))
        chunk_rows = read_jsonl(paths["index"] / "chunks.jsonl")
        chunks = {c["chunk_id"]: c["ref_id"] for c in chunk_rows}
        calls = {row["call_id"]: row for row in read_jsonl(paths["arch"] / "generation_log.jsonl")}
        call_ids = {item.call_id for item in [*arch.functions, *arch.components]}
        if len(call_ids) != 1:
            raise ValueError("one actual architecture generation call required")
        call_id = next(iter(call_ids))
        requirement_ids = {r["id"] for r in read_jsonl(paths["spec"] / "requirements.jsonl")}
        _, rejected = filter_architecture(arch, requirements=requirement_ids, chunks=chunks, retrieved_ids=calls[call_id]["retrieved_ids"],
                                        message_ids={c["ref_id"] for c in chunk_rows if c["kind"] == "msg"}, call_id=call_id)
        relevant = {"unknown_requirement", "requirement_not_in_evidence", "unknown_evidence", "evidence_not_retrieved"}
        inference += sum(bool(set(row["reasons"]) & relevant) for row in rejected)
        if (paths["model"] / "state_model.json").exists():
            model_calls = {row["call_id"]: row for row in read_jsonl(paths["model"] / "generation_log.jsonl")}
            for transition in read(paths["model"] / "state_model.json")["transitions"]:
                cited, evidence = set(transition["req_ids"]), set(transition["evidence_chunks"])
                actual_call = model_calls.get(transition["call_id"])
                inference += not (cited <= requirement_ids and cited <= {chunks.get(c) for c in evidence}
                                  and evidence <= chunks.keys() and actual_call is not None and evidence <= set(actual_call["retrieved_ids"]))
        return hits, hits / 30, hits >= (21 if eval_mode else 24) and inference == 0, {"inference_errors": inference}

    def coverage():
        from avtrace.build import build_matrix

        rows = table(paths["trace"] / "trace_matrix.csv")
        expected = build_matrix(paths["spec"], paths["arch"],
                                model=paths["model"] if (paths["model"] / "state_model.json").exists() else None,
                                codegen=paths["codegen"] if (paths["codegen"] / "codegen_manifest.json").exists() else None,
                                tests=paths["tests"] if (paths["tests"] / "test_manifest.json").exists() else None,
                                test_results=paths["test_results"] if paths["test_results"].exists() else None)
        if rows != expected or len(rows) != 48:
            raise ValueError("trace matrix must contain forty-eight actual recomputed SRS rows")
        linked = sum(row["status"] != "uncovered" for row in rows)
        return linked, linked / 48, linked >= 43, {}

    def model():
        from avagent.statemodel import check_model

        report = read(paths["model"] / "model_check.json")
        actual = check_model(read(paths["model"] / "state_model.json"), read_jsonl(paths["spec"] / "requirements.jsonl"))
        keys = ("passed", "unreachable_states", "dead_ends", "nondeterministic_pairs", "transitions_without_req", "state_requirements_covered", "state_requirements_total")
        if any(report[key] != actual[key] for key in keys) or type(report["passed"]) is not bool:
            raise ValueError("model report disagrees with actual model")
        invalid = ("invalid_state_set", "duplicate_state_ids", "invalid_state_flags", "duplicate_transition_ids",
                   "invalid_transition_states", "invalid_expressions", "safety_unmarked")
        failures = [key for key in invalid if actual.get(key)]
        if failures:
            raise ValueError("state model violates mandatory input constraints: " + ",".join(failures))
        count = report["state_requirements_covered"]
        return count, count / 10, report["passed"] and report["state_requirements_total"] == 10 and count >= 9, {}

    def scenario_rows(report):
        rows = report["results"]
        if len(rows) != 6 or len({r["scenario_id"] for r in rows}) != 6 or any(type(r["passed"]) is not bool for r in rows):
            raise ValueError("six unique actual scenario results required")
        passed = sum(row["passed"] for row in rows)
        nominal = next(row["passed"] for row in rows if row["scenario_id"] == "nominal")
        if report["passed_count"] != passed or report["total"] != 6:
            raise ValueError("scenario totals disagree with actual results")
        return passed, nominal

    def scenarios():
        opened = read(paths["scenarios"] / "scenario_report.json")
        closed = read(paths["closed_loop"] / "closed_loop_report.json")
        open_count, open_nominal = scenario_rows(opened)
        closed_count, closed_nominal = scenario_rows(closed)
        if opened["nominal_passed"] != open_nominal:
            raise ValueError("nominal result disagrees with actual result")
        expected_defects = set(read(paths["plant_scenarios"])["faulty_checks"])
        faulty = closed["faulty"]
        if len(faulty) != len(expected_defects) or {r["defect"] for r in faulty} != expected_defects:
            raise ValueError("all specified fault variants required")
        detected = all(row["detected"] is True and row["detected_by"] for row in faulty)
        if closed["faulty_detected"] is not detected:
            raise ValueError("fault detection summary disagrees with individual variants")
        by_invariant = closed["by_invariant"]
        names = {node.name for node in ast.parse(paths["invariants"].read_text(encoding="utf-8")).body if isinstance(node, ast.FunctionDef) and node.name.startswith("inv_")}
        if len(names) < 3 or {r["invariant_id"] for r in by_invariant} != names or len(names) != len(by_invariant):
            raise ValueError("per-invariant fault evidence required")
        if any(not set(row["detected_by"]) <= names for row in faulty):
            raise ValueError("fault detected_by contains an unknown invariant")
        for row in by_invariant:
            found = {f["defect"] for f in faulty if row["invariant_id"] in f["detected_by"]}
            if set(row["defects"]) != found:
                raise ValueError("invariant fault evidence disagrees")
        minimum = 4 if eval_mode else 5
        count = min(open_count, closed_count)
        return count, count / 6, open_count >= minimum and closed_count >= minimum and open_nominal and closed_nominal and detected, {"open_passed": open_count, "closed_passed": closed_count, "faulty_detected": detected}

    def traceability():
        spec = read_jsonl(paths["spec"] / "requirements.jsonl")
        required = {row["id"] for row in spec if row.get("level") == "srs" and row.get("verify_method") == "test"}
        model_value = read(paths["model"] / "state_model.json")
        transitions = {row["id"] for row in model_value["transitions"]}
        manifest = read(paths["tests"] / "test_manifest.json")
        tests = manifest["tests"]
        ids = [row["test_id"] for row in tests]
        actual_tests = {case.get("name") for case in ET.parse(paths["test_results"]).iter("testcase")}
        if len(set(ids)) != len(ids) or not set(ids) <= actual_tests:
            raise ValueError("test IDs must match actual JUnit testcase names")
        covered = {identity for row in tests for identity in row["verifies"]}
        linked = len(required & covered)
        transition_ids = {identity for row in tests for identity in row["covers_transitions"]}
        ratio = len(transition_ids & transitions) / len(transitions) if transitions else 0.0
        if transition_ids - transitions or manifest["transition_coverage"] != ratio:
            raise ValueError("transition coverage disagrees with actual links")
        generated = read(paths["codegen"] / "codegen_manifest.json")
        if not generated["files"] or "flight_fsm.py" not in generated["files"]:
            raise ValueError("actual generated FlightFsm source required")
        if generated["model_sha256"] != hashlib.sha256((paths["model"] / "state_model.json").read_bytes()).hexdigest():
            raise ValueError("generated code belongs to a different model")
        missing = functions = 0
        requirement_ids = {row["id"] for row in spec}
        for name in generated["files"]:
            path = (paths["codegen"] / name).resolve()
            if not path.is_relative_to(paths["codegen"].resolve()):
                raise ValueError("generated manifest path escapes output")
            if hashlib.sha256(path.read_bytes()).hexdigest() != generated["file_hashes"][name]:
                raise ValueError("generated source hash mismatch")
            if name.endswith(".py"):
                for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        functions += 1
                        doc = ast.get_docstring(node) or ""
                        first = doc.splitlines()[0] if doc.splitlines() else ""
                        tags = set(re.findall(r"\bSRS-\d+\b", first))
                        missing += not first.startswith("@trace SRS-") or not tags or not tags <= requirement_ids
        return linked, linked / 30, len(required) == 30 and linked == 30 and functions > 0 and missing == 0 and ratio == 1.0, {"trace_tags_missing": missing, "transition_coverage": ratio}

    gate("retrieval", (21 if eval_mode else 24) / 30, retrieval)
    gate("coverage", 43 / 48, coverage)
    gate("model", 9 / 10, model)
    gate("scenarios", (4 if eval_mode else 5) / 6, scenarios)
    gate("traceability", 1.0, traceability)
    if eval_mode:
        def detection():
            answer = read(root / config.get("answer_key", "eval_data/answer_key.json"))
            if sum(len(answer[key]) for key in ("conflicts", "unrefined", "interface_mismatches")) != 10:
                raise ValueError("ten challenge answers required")
            hits, false_positives = challenge_score(read(paths["trace"] / "trace_report.json"), answer)
            return hits, hits / 10, hits >= 8 and false_positives <= 3, {"false_positives": false_positives}
        gate("challenge_detection", .8, detection)
    return {"gates": gates, "passed": all(row["passed"] for row in gates), "missing_or_invalid": errors,
            "scenario_set": scenario_set, "evaluation_kind": config.get("evaluation_kind", "development" if not eval_mode else "evaluation")}


def code_fingerprint(root):
    return {path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
            for directory in ("avspec", "avagent", "avtrace", "avreview", "avmbd", "aveval") for path in sorted((root / directory).glob("*.py"))}


def run_challenge(config, patch, output):
    root = Path(config.get("root", ".")).resolve()
    before = code_fingerprint(root)
    source = root / config.get("spec_source", "spec_pkg")
    patch = Path(patch).resolve()
    if {p.name for p in patch.iterdir()} != {"software_requirements.csv"}:
        raise ValueError("challenge patch must contain only software_requirements.csv")
    original, changed = table(source / "software_requirements.csv"), table(patch / "software_requirements.csv")
    allowed = {f"SRS-{i:03}" for i in range(5, 11)}
    if len(original) != len(changed) or [r["srs_id"] for r in original] != [r["srs_id"] for r in changed] or any(a != b and a["srs_id"] not in allowed for a, b in zip(original, changed)):
        raise ValueError("only SRS-005 through SRS-010 rows may change")
    inputs = output / "spec_inputs"
    if inputs.exists():
        raise ValueError("challenge output must be fresh")
    inputs.mkdir(parents=True)
    for name in ("conops.csv", "system_requirements.csv", "software_requirements.csv", "hardware.yaml", "interfaces.yaml"):
        shutil.copyfile(patch / name if name == "software_requirements.csv" else source / name, inputs / name)
    commands = [["avspec.parse", "--input", str(inputs), "--output", str(output / "spec")],
                ["avspec.index", "--input", str(output / "spec"), "--output", str(output / "index")],
                ["avtrace.check", "--spec", str(output / "spec"), "--arch", str(root / config.get("arch", "outputs/arch")), "--output", str(output)]]
    runs = []
    for args in commands:
        result = subprocess.run([sys.executable, "-m", *args], cwd=root, capture_output=True, text=True, encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        runs.append({"command": args, "exit_code": result.returncode, "stdout": result.stdout, "stderr": result.stderr})
        if result.returncode:
            write_json(output / "challenge_execution.json", {"commands": runs})
            raise ValueError("challenge stage failed")
    base = read(root / config.get("challenge_base_trace", "outputs/trace") / "trace_report.json")
    actual = read(output / "trace_report.json")
    report = {"code_changed": before != code_fingerprint(root), "base_check_summary": base["summary"], "challenge_check_summary": actual["summary"],
              "summary_deltas": {key: actual["summary"][key] - value for key, value in base["summary"].items() if type(value) is int}, "commands": runs}
    write_json(output / "peer_challenge_run.json", report)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description="Evaluate official gates or run a specification-only challenge")
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--challenge")
    args = parser.parse_args(argv)
    try:
        validate_output(args.output)
        commit = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
        args.output.mkdir(parents=True, exist_ok=True)
        write_json(args.output / "eval_run.json", {"code_commit": commit, "recorded_at": datetime.now(timezone.utc).isoformat()})
        config = yaml.safe_load(args.config.read_text(encoding="utf-8"))
        if not isinstance(config, dict):
            raise ValueError("evaluation config mapping required")
        if args.challenge:
            if not args.challenge.startswith("spec_patch:"):
                raise ValueError("expected --challenge spec_patch:<directory>")
            report = run_challenge(config, args.challenge.split(":", 1)[1], args.output.resolve())
            print(f"[Pass] challenge code_changed={str(report['code_changed']).lower()}")
            return int(report["code_changed"])
        metrics = evaluate_artifacts(config, Path.cwd())
        write_json(args.output / "eval_metrics.json", metrics)
        print(f"[{'Pass' if metrics['passed'] else 'Fail'}] gates={sum(row['passed'] for row in metrics['gates'])}/{len(metrics['gates'])} kind={metrics['evaluation_kind']}")
        return 0 if metrics["passed"] else 1
    except (OSError, ValueError, KeyError, TypeError, StopIteration, subprocess.CalledProcessError, yaml.YAMLError) as error:
        print(f"[Fail] evaluate: {type(error).__name__}: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
