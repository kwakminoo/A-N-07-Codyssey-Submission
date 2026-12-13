import copy
import json
from pathlib import Path

import pytest

from avagent.statemodel import check_model, main
from avagent.stage_schemas import StateModel
from avtrace.common import requirements


ROOT = Path(__file__).resolve().parents[1]
STATES = ["PAD", "BOOST", "COAST", "APOGEE", "DESCENT", "RECOVERY", "SAFE"]


@pytest.fixture
def model_inputs():
    pairs = list(zip(STATES[:5], STATES[1:6])) + [("PAD", "SAFE"), ("SAFE", "RECOVERY"), ("BOOST", "SAFE"), ("COAST", "SAFE"), ("APOGEE", "SAFE")]
    reqs = [{"id": f"SRS-{101+i}", "type": "state"} for i in range(len(pairs))]
    transitions = [{"id": f"TR-{i+1:03}", "call_id": "CALL-fixture", "from": a, "to": b, "event": "ANY", "guard": json.dumps({"op": ">=", "args": [{"var": "t_ms"}, i]}), "action": "[]", "req_ids": [reqs[i]["id"]], "evidence_chunks": ["srs:" + reqs[i]["id"]], "safety_critical": b == "SAFE"} for i, (a, b) in enumerate(pairs)]
    model = {"initial_state": "PAD", "states": [{"id": state, "terminal": state == "RECOVERY", "safety": state == "SAFE"} for state in STATES], "transitions": transitions}
    chunks = {"srs:" + req["id"]: req["id"] for req in reqs}
    return model, reqs, chunks


def test_model_check_official_fields_and_coverage(model_inputs):
    model, reqs, chunks = model_inputs
    report = check_model(model, reqs, chunks=chunks, retrieved_ids=list(chunks))
    assert report["passed"] is True
    assert report["state_requirements_covered"] == report["state_requirements_total"] == 10
    assert {"unreachable_states", "dead_ends", "nondeterministic_pairs", "transitions_without_req", "safety_unmarked"} <= report.keys()


@pytest.mark.parametrize("mutation,key", [("unreachable", "unreachable_states"), ("dead_end", "dead_ends"), ("duplicate", "nondeterministic_pairs"), ("empty_req", "transitions_without_req"), ("unknown_req", "transitions_without_req")])
def test_model_check_independent_official_failures(model_inputs, mutation, key):
    model, reqs, chunks = copy.deepcopy(model_inputs)
    if mutation == "unreachable":
        model["transitions"] = [r for r in model["transitions"] if r["to"] != "SAFE"]
    elif mutation == "dead_end":
        model["transitions"] = [r for r in model["transitions"] if r["from"] != "COAST"]
    elif mutation == "duplicate":
        model["transitions"].append(dict(model["transitions"][0], id="TR-999"))
    else:
        model["transitions"][0]["req_ids"] = [] if mutation == "empty_req" else ["SRS-99999"]
    report = check_model(model, reqs, chunks=chunks, retrieved_ids=list(chunks))
    assert report[key] and report["passed"] is False


def test_safety_marking_is_reported_without_changing_official_pass_formula(model_inputs):
    model, reqs, chunks = model_inputs
    unsafe = next(t for t in model["transitions"] if t["to"] == "SAFE")
    unsafe["safety_critical"] = False
    model["transitions"][0]["action"] = json.dumps([{"emit": "PYRO_CMD", "payload": {}}])
    report = check_model(model, reqs, chunks=chunks, retrieved_ids=list(chunks))
    assert report["passed"] is True
    assert set(report["safety_unmarked"]) == {unsafe["id"], model["transitions"][0]["id"]}


def test_citation_validation_checks_existing_and_retrieved_evidence(model_inputs):
    model, reqs, chunks = model_inputs
    transition = model["transitions"][0]
    transition["evidence_chunks"] = ["srs:other"]
    report = check_model(model, reqs, chunks=chunks, retrieved_ids=list(chunks))
    assert report["citation_errors"][0]["artifact_id"] == transition["id"]


def test_terminal_and_official_state_set_are_separate_constraints(model_inputs):
    model, reqs, chunks = model_inputs
    model["states"][0]["terminal"] = True
    report = check_model(model, reqs, chunks=chunks, retrieved_ids=list(chunks))
    assert report["invalid_state_flags"]


def test_state_live_requires_stage_permission_before_generation(tmp_path, monkeypatch):
    from avagent import statemodel
    monkeypatch.setattr(statemodel, "generate", lambda *a, **k: pytest.fail("generation must not start"))
    policy = tmp_path / "pending_policy.json"
    policy.write_text(json.dumps({"status": "pending", "approved_by": None, "stages": {"statemodel": {"decisions_approved": False, "external_permission": False}}}), encoding="utf-8")
    output = tmp_path / "out"
    assert main(["--config", str(ROOT / "configs/agent.yaml"), "--arch", str(ROOT / "outputs/arch"), "--spec", str(ROOT / "outputs/spec"), "--policy", str(policy), "--llm", "live", "--output", str(output)]) == 1
    assert not output.exists()


def test_state_replay_missing_cache_does_not_read_key(tmp_path, monkeypatch, capsys):
    import avagent.llm as llm
    monkeypatch.setattr(llm, "load_api_key", lambda *a, **k: pytest.fail("key access forbidden"))
    output = tmp_path / "out"
    assert main(["--config", str(ROOT / "configs/agent.yaml"), "--arch", str(ROOT / "outputs/arch"), "--spec", str(ROOT / "outputs/spec"), "--llm", "replay", "--cache-dir", str(tmp_path / "empty"), "--output", str(output)]) == 1
    assert "missing cache prompt_sha256=" in capsys.readouterr().err


@pytest.mark.parametrize("invalid_citation", [False, True])
def test_state_cli_preserves_call_and_rejects_unsupported_citation(model_inputs, tmp_path, monkeypatch, invalid_citation):
    from avagent import statemodel
    model, _, _ = model_inputs
    actual = [row for row in requirements(ROOT / "outputs/spec") if row["type"] == "state"]
    for row, req in zip(model["transitions"], actual):
        row["req_ids"] = [req["id"]]
        row["evidence_chunks"] = ["srs:" + req["id"]]
    if invalid_citation:
        model["transitions"][0]["req_ids"] = ["SRS-99999"]
    proposal = StateModel.model_validate(model)
    monkeypatch.setattr(statemodel, "generate", lambda *a, **k: (proposal, {"call_id": "CALL-mock-only"}))
    output = tmp_path / "out"
    code = main(["--config", str(ROOT / "configs/agent.yaml"), "--arch", str(ROOT / "outputs/arch"), "--spec", str(ROOT / "outputs/spec"), "--llm", "replay", "--output", str(output)])
    saved = json.loads((output / "state_model.json").read_text(encoding="utf-8"))
    assert all(row["call_id"] == "CALL-mock-only" for row in saved["transitions"])
    assert not any("SRS-99999" in row["req_ids"] for row in saved["transitions"])
    if invalid_citation:
        assert code == 1
        rejected = json.loads((output / "rejected_elements.jsonl").read_text(encoding="utf-8").splitlines()[0])
        assert rejected["call_id"] == "CALL-mock-only" and rejected["artifact_type"] == "transition"
    else:
        assert code == 0
        report = json.loads((output / "model_check.json").read_text(encoding="utf-8"))
        assert report["state_requirements_covered"] == 10


def test_state_cli_separately_enforces_nine_of_ten_state_coverage(model_inputs, tmp_path, monkeypatch):
    from avagent import statemodel
    model, _, _ = model_inputs
    actual = [row for row in requirements(ROOT / "outputs/spec") if row["type"] == "state"]
    for i, row in enumerate(model["transitions"]):
        req = actual[i % 8]
        row["req_ids"] = [req["id"]]
        row["evidence_chunks"] = ["srs:" + req["id"]]
    monkeypatch.setattr(statemodel, "generate", lambda *a, **k: (StateModel.model_validate(model), {"call_id": "CALL-mock-only"}))
    output = tmp_path / "out"
    code = main(["--config", str(ROOT / "configs/agent.yaml"), "--arch", str(ROOT / "outputs/arch"), "--spec", str(ROOT / "outputs/spec"), "--llm", "replay", "--output", str(output)])
    assert code == 1
    report = json.loads((output / "model_check.json").read_text(encoding="utf-8"))
    assert report["passed"] is True and report["state_requirements_covered"] == 8


@pytest.mark.parametrize("section,field,value", [
    ("transitions", "guard", "{"), ("transitions", "action", "[{"),
    ("rules", "guard", "{"), ("rules", "action", "[{")])
def test_generation_schema_rejects_incomplete_json_expression_strings(model_inputs, section, field, value):
    model = copy.deepcopy(model_inputs[0])
    model["rules"] = [{"id": "RULE-fixture", "event": "ANY", "guard": "true", "action": "[]", "req_ids": ["SRS-101"]}]
    model[section][0][field] = value
    with pytest.raises(ValueError):
        StateModel.model_validate(model)


@pytest.mark.parametrize("guard", ["true", '{"op":"==","args":[{"var":"state"},"PAD"]}'])
def test_generation_schema_keeps_complete_json_strings(model_inputs, guard):
    model = copy.deepcopy(model_inputs[0])
    model["transitions"][0].update(guard=guard, action="[]")
    model["rules"] = [{"id": "RULE-fixture", "event": "ANY", "guard": guard, "action": "[]", "req_ids": ["SRS-101"]}]
    parsed = StateModel.model_validate(model)
    assert parsed.transitions[0].guard == parsed.rules[0].guard == guard
    assert parsed.transitions[0].action == parsed.rules[0].action == "[]"
