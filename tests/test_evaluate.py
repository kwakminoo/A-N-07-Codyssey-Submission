import json
import csv
import hashlib
import os

import pytest

from aveval.evaluate import challenge_score, evaluate_artifacts, main, run_challenge


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


def test_challenge_matching_ignores_pair_order_and_descriptions():
    predicted = {"conflicts": [{"req_a": "B", "req_b": "A", "parameter": "arbitrary"}],
                 "unrefined_requirements": ["P"], "interface_mismatches": [{"message_id": "M", "field": "x", "detail": "arbitrary"}]}
    answer = {"conflicts": [{"req_a": "A", "req_b": "B"}], "unrefined": ["P"],
              "interface_mismatches": [{"message_id": "M", "field": "x"}]}
    assert challenge_score(predicted, answer) == (3, 0)
    predicted["unrefined_requirements"].append("extra")
    assert challenge_score(predicted, answer) == (3, 1)


def test_duplicate_predictions_cannot_inflate_challenge_hits():
    answer = {"conflicts": [], "unrefined": ["P"], "interface_mismatches": []}
    with pytest.raises(ValueError, match="duplicate"):
        challenge_score({"conflicts": [], "unrefined_requirements": ["P", "P"], "interface_mismatches": []}, answer)


def test_missing_artifacts_make_all_gate_results_honest(tmp_path):
    result = evaluate_artifacts({"scenario_set": "dev"}, tmp_path)
    assert {row["name"] for row in result["gates"]} == {"retrieval", "coverage", "model", "scenarios", "traceability"}
    assert result["passed"] is False
    assert all(row["passed"] is False for row in result["gates"])
    assert result["missing_or_invalid"]


def test_coverage_uses_exact_srs_rows_and_real_connections(tmp_path):
    from pathlib import Path
    from avtrace.build import FIELDS, build_matrix

    root = Path(__file__).resolve().parents[1]
    trace = tmp_path / "trace"
    trace.mkdir()
    with (trace / "trace_matrix.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(build_matrix(root / "outputs/spec", root / "outputs/arch"))
    config = {key: str(root / value) for key, value in {
        "spec": "outputs/spec", "index": "outputs/index", "arch": "outputs/arch",
        "search": "outputs/search_dev", "queries": "data/queries_dev.jsonl"}.items()}
    result = evaluate_artifacts({"scenario_set": "dev", **config, "trace": str(trace)}, tmp_path)
    coverage = next(row for row in result["gates"] if row["name"] == "coverage")
    assert coverage["count"] == 47 and coverage["passed"] is True
    retrieval = next(row for row in result["gates"] if row["name"] == "retrieval")
    assert retrieval["count"] == 26
    assert retrieval["passed"] is False
    assert retrieval["blocked_reason"] == "official error_log.csv is missing"
    assert result["passed"] is False


def test_eval_thresholds_are_exact_and_unrounded(tmp_path):
    rows = [{"id": f"SRS-{i:03}", "type": "state", "level": "srs"} for i in range(1, 11)]
    (tmp_path / "spec").mkdir()
    (tmp_path / "spec/requirements.jsonl").write_text("\n".join(json.dumps(row) for row in rows), encoding="utf-8")
    states = ["PAD", "BOOST", "COAST", "APOGEE", "DESCENT", "SAFE", "RECOVERY"]
    model = {"initial_state": "PAD", "states": [{"id": s, "terminal": s == "RECOVERY", "safety": s == "SAFE"} for s in states],
             "transitions": [{"id": f"TR-{i:03}", "from": states[i - 1], "to": state, "event": "M", "guard": "true", "action": "[]",
                              "call_id": "development_fixture", "req_ids": [r["id"] for r in rows[:9]], "evidence_chunks": ["fixture"], "safety_critical": state == "SAFE"}
                             for i, state in enumerate(states[1:], 1)]}
    report = {"passed": True, "state_requirements_covered": 9, "state_requirements_total": 10,
              "unreachable_states": [], "dead_ends": [], "nondeterministic_pairs": [], "transitions_without_req": []}
    write(tmp_path / "model/state_model.json", model)
    write(tmp_path / "model/model_check.json", report)
    result = evaluate_artifacts({"scenario_set": "eval", "model": "model", "spec": "spec"}, tmp_path)
    model = next(row for row in result["gates"] if row["name"] == "model")
    assert model["passed"] is True and model["count"] == 9, result["missing_or_invalid"].get("model")
    assert next(row for row in result["gates"] if row["name"] == "retrieval")["threshold"] == 21 / 30
    assert next(row for row in result["gates"] if row["name"] == "scenarios")["threshold"] == 4 / 6
    report["state_requirements_covered"] = 8
    write(tmp_path / "model/model_check.json", report)
    result = evaluate_artifacts({"scenario_set": "eval", "model": "model", "spec": "spec"}, tmp_path)
    assert next(row for row in result["gates"] if row["name"] == "model")["passed"] is False


def test_eval_records_git_before_any_input_read(tmp_path):
    config = tmp_path / "bad.yaml"
    config.write_text("not: [valid", encoding="utf-8")
    output = tmp_path / "evaluation"
    assert main(["--config", str(config), "--output", str(output)]) != 0
    recorded = json.loads((output / "eval_run.json").read_text(encoding="utf-8"))
    assert len(recorded["code_commit"]) == 40 and recorded["recorded_at"]
    assert not (output / "eval_metrics.json").exists()


@pytest.fixture
def complete_development_artifacts(tmp_path):
    from avagent.statemodel import check_model
    from avtrace.build import build_matrix, FIELDS

    rows = [{"id": f"SRS-{i:03}", "level": "srs", "parent": "", "text": "development fixture", "type": "state" if i <= 10 else "function",
             "phase": "ALL", "verify_method": "test" if i <= 30 else "analysis"} for i in range(1, 49)]
    def jsonl(path, values):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(json.dumps(row) for row in values), encoding="utf-8")
    jsonl(tmp_path / "outputs/spec/requirements.jsonl", rows)
    ids = [row["id"] for row in rows[:43]]
    evidence = ["srs:" + identity for identity in ids]
    write(tmp_path / "outputs/arch/architecture.json", {"functions": [{"id": "FN-001", "call_id": "fixture", "name": "fixture", "req_ids": ids, "inputs": [], "outputs": [], "evidence_chunks": evidence}],
           "components": [{"id": "LC-001", "call_id": "fixture", "name": "fixture", "req_ids": ids, "function_ids": ["FN-001"], "message_ids": [], "evidence_chunks": evidence}], "links": []})
    jsonl(tmp_path / "outputs/arch/generation_log.jsonl", [{"call_id": "fixture", "retrieved_ids": evidence, "mode": "live", "operator": "development_fixture"}])
    jsonl(tmp_path / "outputs/index/chunks.jsonl", [{"chunk_id": "srs:" + row["id"], "ref_id": row["id"], "kind": "srs"} for row in rows])
    queries = [{"query_id": f"Q{i}", "query": "fixture", "gold_ids": ["SRS-001"]} for i in range(30)]
    jsonl(tmp_path / "data/queries_dev.jsonl", queries)
    results = [{"query_id": q["query_id"], "hit": True, "results": [{"ref_id": "SRS-001"}], "retrieved_ids": ["SRS-001"]} for q in queries]
    jsonl(tmp_path / "outputs/search_dev/retrieval_results.jsonl", results)
    write(tmp_path / "outputs/search_dev/retrieval_metrics.json", {"k": 5, "queries": 30, "hits": 30, "recall_at_k": 1.0, "failures": []})
    (tmp_path / "outputs/trace").mkdir(parents=True)
    (tmp_path / "outputs/trace/error_log.csv").write_text("error_id,artifact_id,error_type,evidence,detected_by,event_scope\n", encoding="utf-8")
    states = ["PAD", "BOOST", "COAST", "APOGEE", "DESCENT", "SAFE", "RECOVERY"]
    model = {"initial_state": "PAD", "states": [{"id": state, "terminal": state == "RECOVERY", "safety": state == "SAFE"} for state in states],
             "transitions": [{"id": f"TR-{i:03}", "from": states[i - 1], "to": state, "event": "ANY", "guard": "true", "action": "[]", "req_ids": ids[:9],
                              "call_id": "fixture_model", "evidence_chunks": evidence[:9], "safety_critical": state == "SAFE"} for i, state in enumerate(states[1:], 1)]}
    write(tmp_path / "outputs/model/state_model.json", model)
    write(tmp_path / "outputs/model/model_check.json", check_model(model, rows))
    jsonl(tmp_path / "outputs/model/generation_log.jsonl", [{"call_id": "fixture_model", "retrieved_ids": evidence, "mode": "live", "operator": "development_fixture"}])
    transitions = [row["id"] for row in model["transitions"]]
    write(tmp_path / "generated_tests/test_manifest.json", {"tests": [{"test_id": "test_fixture", "verifies": ids[:30], "covers_transitions": transitions}], "transition_coverage": 1.0})
    source = 'def step():\n    """@trace SRS-001"""\n    return []\n'
    (tmp_path / "generated").mkdir()
    (tmp_path / "generated/flight_fsm.py").write_text(source, encoding="utf-8")
    write(tmp_path / "generated/codegen_manifest.json", {"model_sha256": hashlib.sha256((tmp_path / "outputs/model/state_model.json").read_bytes()).hexdigest(),
          "files": ["flight_fsm.py"], "file_hashes": {"flight_fsm.py": hashlib.sha256((tmp_path / "generated/flight_fsm.py").read_bytes()).hexdigest()}, "trace_tags": []})
    (tmp_path / "outputs/tests").mkdir()
    (tmp_path / "outputs/tests/junit.xml").write_text('<testsuite><testcase name="test_fixture"/></testsuite>')
    matrix = build_matrix(tmp_path / "outputs/spec", tmp_path / "outputs/arch", model=tmp_path / "outputs/model", tests=tmp_path / "generated_tests", test_results=tmp_path / "outputs/tests/junit.xml")
    with (tmp_path / "outputs/trace/trace_matrix.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(matrix)
    scenarios = [{"scenario_id": name, "passed": True} for name in ["nominal", "a", "b", "c", "d", "e"]]
    write(tmp_path / "outputs/scenarios_dev/scenario_report.json", {"results": scenarios, "total": 6, "passed_count": 6, "nominal_passed": True})
    faulty = [{"defect": name, "detected": True, "detected_by": ["inv_a"]} for name in ["x", "y", "z"]]
    write(tmp_path / "plant/plant_scenarios.json", {"faulty_checks": {row["defect"]: ["nominal"] for row in faulty}})
    write(tmp_path / "outputs/closed_loop/closed_loop_report.json", {"results": scenarios, "total": 6, "passed_count": 6, "faulty_detected": True, "faulty": faulty,
          "by_invariant": [{"invariant_id": name, "defects": ["x", "y", "z"] if name == "inv_a" else []} for name in ["inv_a", "inv_b", "inv_c"]]})
    (tmp_path / "avmbd").mkdir()
    (tmp_path / "avmbd/invariants.py").write_text("\n".join(f"def {name}(rows): return []" for name in ["inv_a", "inv_b", "inv_c"]))
    return tmp_path


def test_all_official_gates_can_pass_for_consistent_development_fixtures(complete_development_artifacts):
    result = evaluate_artifacts({"scenario_set": "dev"}, complete_development_artifacts)
    assert result["passed"] is True, result


@pytest.mark.parametrize("change,gate", [("nominal", "scenarios"), ("faulty", "scenarios"), ("tags", "traceability"), ("junit", "traceability"), ("bad_citation", "retrieval")])
def test_gate_failures_cannot_hide_behind_success_summaries(complete_development_artifacts, change, gate):
    root = complete_development_artifacts
    if change == "nominal":
        path = root / "outputs/scenarios_dev/scenario_report.json"
        value = json.loads(path.read_text())
        value["results"][0]["passed"] = False
        value.update(passed_count=5, nominal_passed=False)
        write(path, value)
    elif change == "faulty":
        path = root / "outputs/closed_loop/closed_loop_report.json"
        value = json.loads(path.read_text())
        value["faulty"][0]["detected_by"] = []
        write(path, value)
    elif change == "tags":
        path = root / "generated/flight_fsm.py"
        path.write_text("def step(): return []\n")
        manifest = json.loads((root / "generated/codegen_manifest.json").read_text())
        manifest["file_hashes"]["flight_fsm.py"] = hashlib.sha256(path.read_bytes()).hexdigest()
        write(root / "generated/codegen_manifest.json", manifest)
    elif change == "junit":
        (root / "outputs/tests/junit.xml").write_text('<testsuite><testcase name="different"/></testsuite>')
    else:
        path = root / "outputs/model/state_model.json"
        value = json.loads(path.read_text())
        value["transitions"][0]["req_ids"] = ["MISSING"]
        write(path, value)
    result = evaluate_artifacts({"scenario_set": "dev"}, root)
    assert next(row for row in result["gates"] if row["name"] == gate)["passed"] is False


def test_evaluation_hardlink_output_never_overwrites_input(tmp_path):
    original = tmp_path / "original.txt"
    original.write_bytes(b"ORIGINAL_SOURCE")
    output = tmp_path / "output"
    output.mkdir()
    os.link(original, output / "eval_run.json")
    config = tmp_path / "invalid.yaml"
    config.write_text("not: [valid")
    assert main(["--config", str(config), "--output", str(output)]) != 0
    assert original.read_bytes() == b"ORIGINAL_SOURCE"


def test_unknown_invariants_cannot_prove_fault_detection(complete_development_artifacts):
    root = complete_development_artifacts
    path = root / "outputs/closed_loop/closed_loop_report.json"
    report = json.loads(path.read_text())
    for row in report["faulty"]:
        row["detected_by"] = ["inv_does_not_exist"]
    for row in report["by_invariant"]:
        row["defects"] = []
    write(path, report)
    result = evaluate_artifacts({"scenario_set": "dev"}, root)
    assert next(row for row in result["gates"] if row["name"] == "scenarios")["passed"] is False


@pytest.mark.parametrize("tag", ["@trace SRS-", "@trace SRS-9999"])
def test_trace_tags_must_contain_actual_requirement_ids(complete_development_artifacts, tag):
    root = complete_development_artifacts
    path = root / "generated/flight_fsm.py"
    path.write_text(f'def step():\n    """{tag}"""\n    return []\n')
    report = json.loads((root / "generated/codegen_manifest.json").read_text())
    report["file_hashes"]["flight_fsm.py"] = hashlib.sha256(path.read_bytes()).hexdigest()
    write(root / "generated/codegen_manifest.json", report)
    result = evaluate_artifacts({"scenario_set": "dev"}, root)
    assert next(row for row in result["gates"] if row["name"] == "traceability")["passed"] is False


def test_challenge_accepts_official_srs_id_column_and_preserves_original(tmp_path):
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    source = root / "spec_pkg/software_requirements.csv"
    before = source.read_bytes()
    with source.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        fields, rows = reader.fieldnames, list(reader)
    for row in rows:
        if row["srs_id"] == "SRS-008":
            row["text"] = row["text"].replace("30", "25", 1)
    patch = tmp_path / "patch"
    patch.mkdir()
    with (patch / source.name).open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    report = run_challenge({"root": str(root)}, patch, tmp_path / "challenge")
    assert report["code_changed"] is False
    assert report["summary_deltas"]["conflicts"] == -1
    assert all(isinstance(row["stdout"], str) and isinstance(row["stderr"], str) for row in report["commands"])
    assert source.read_bytes() == before
    assert not (tmp_path / "challenge/eval_metrics.json").exists()


def test_model_gate_rejects_missing_states_despite_vacuous_official_pass(tmp_path):
    from avagent.statemodel import check_model

    rows = [{"id": f"SRS-{i:03}", "type": "state", "level": "srs"} for i in range(1, 11)]
    (tmp_path / "spec").mkdir()
    (tmp_path / "spec/requirements.jsonl").write_text("\n".join(json.dumps(row) for row in rows), encoding="utf-8")
    model = {"initial_state": "PAD", "states": [], "transitions": [{
        "id": "TR-001", "call_id": "development_fixture", "from": "PAD", "to": "RECOVERY", "event": "ANY",
        "guard": "true", "action": "[]", "req_ids": [r["id"] for r in rows],
        "evidence_chunks": ["fixture"], "safety_critical": False}]}
    report = check_model(model, rows)
    assert report["passed"] is True and report["state_requirements_covered"] == 10
    write(tmp_path / "model/state_model.json", model)
    write(tmp_path / "model/model_check.json", report)
    result = evaluate_artifacts({"scenario_set": "dev", "spec": "spec", "model": "model"}, tmp_path)
    assert next(row for row in result["gates"] if row["name"] == "model")["passed"] is False
    assert "state" in result["missing_or_invalid"]["model"]
