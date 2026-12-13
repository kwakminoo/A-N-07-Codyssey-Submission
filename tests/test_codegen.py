import ast
import importlib.util
import json
import os
from pathlib import Path

import pytest

from avmbd.codegen import main, render_files
from avmbd.runtime import FsmBase, validate_model
from test_review import reviewed_inputs, records, put


def args(inputs, output):
    return ["--model", str(inputs["model"]), "--flow", str(inputs["design"]), "--review", str(inputs["review"]), "--output", str(output)]


def test_codegen_pending_and_invalid_create_no_output(reviewed_inputs, tmp_path):
    output = tmp_path / "never_created"
    assert main(args(reviewed_inputs, output)) != 0 and not output.exists()
    records(reviewed_inputs, reviewer="development_generator")
    assert main(args(reviewed_inputs, output)) != 0 and not output.exists()


def test_codegen_exact_model_hashes_and_byte_reproducibility(reviewed_inputs, tmp_path):
    records(reviewed_inputs)
    first, second = tmp_path / "first", tmp_path / "different" / "depth" / "second"
    assert main(args(reviewed_inputs, first)) == 0
    assert main(args(reviewed_inputs, second)) == 0
    assert {p.name: p.read_bytes() for p in first.iterdir()} == {p.name: p.read_bytes() for p in second.iterdir()}
    assert main([*args(reviewed_inputs, first), "--check"]) == 0
    path = first / "flight_fsm.py"
    module_spec = importlib.util.spec_from_file_location("development_generated", path)
    module = importlib.util.module_from_spec(module_spec)
    module_spec.loader.exec_module(module)
    fsm = module.FlightFsm()
    assert fsm.state == "PAD"
    assert fsm.step({"t_ms": 0, "message_id": "GO", "payload": {}}) == []
    assert fsm.state == "BOOST" and fsm.last_transition_id == "TR-001"
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            assert ast.get_docstring(node).splitlines()[0].startswith("@trace SRS-")
    path.write_text(path.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    assert main([*args(reviewed_inputs, first), "--check"]) != 0


def test_codegen_does_not_trust_forged_status_or_changed_model(reviewed_inputs, tmp_path):
    put(reviewed_inputs["review"] / "review_status.json", {"required": 0, "reviewed": 0, "pending": [], "invalid": [], "passed": True})
    assert main(args(reviewed_inputs, tmp_path / "not_created")) != 0
    records(reviewed_inputs)
    value = json.loads((reviewed_inputs["model"] / "state_model.json").read_text())
    value["transitions"][0]["guard"] = "false"
    put(reviewed_inputs["model"] / "state_model.json", value)
    assert main(args(reviewed_inputs, tmp_path / "still_not_created")) != 0


def test_codegen_revalidates_physical_flow_even_after_fixture_review(reviewed_inputs, tmp_path):
    from avreview.queue import create_queue
    value = json.loads((reviewed_inputs["design"] / "message_flow.json").read_text())
    value["messages"][0]["consumer_modules"] = ["M-missing"]
    put(reviewed_inputs["design"] / "message_flow.json", value)
    create_queue(**{key: reviewed_inputs[key] for key in ("arch", "design", "model", "policy", "review", "requirements_path", "index_path")})
    records(reviewed_inputs)
    output = tmp_path / "no_invalid_flow_code"
    assert main(args(reviewed_inputs, output)) != 0 and not output.exists()


def test_codegen_will_not_overwrite_input_directory(reviewed_inputs):
    records(reviewed_inputs)
    before = (reviewed_inputs["model"] / "state_model.json").read_bytes()
    assert main(args(reviewed_inputs, reviewed_inputs["model"])) != 0
    assert (reviewed_inputs["model"] / "state_model.json").read_bytes() == before
    assert not (reviewed_inputs["model"] / "flight_fsm.py").exists()


def test_codegen_leaf_hardlink_cannot_overwrite_reviewed_input(reviewed_inputs, tmp_path):
    records(reviewed_inputs)
    original = reviewed_inputs["model"] / "state_model.json"
    before = original.read_bytes()
    output = tmp_path / "hardlinked_output"
    output.mkdir()
    os.link(original, output / "flight_fsm.py")
    assert main(args(reviewed_inputs, output)) != 0
    assert original.read_bytes() == before
    assert not (output / "codegen_manifest.json").exists()


def test_codegen_rejects_unknown_auxiliary_requirement_before_writing(reviewed_inputs, tmp_path):
    from avreview.queue import create_queue
    value = json.loads((reviewed_inputs["model"] / "state_model.json").read_text())
    value["rules"] = [{"id": "RULE-001", "event": "GO", "guard": "true", "action": "[]", "req_ids": ["SRS-999"], "period_ms": 0}]
    put(reviewed_inputs["model"] / "state_model.json", value)
    create_queue(**{key: reviewed_inputs[key] for key in ("arch", "design", "model", "policy", "review", "requirements_path", "index_path")})
    records(reviewed_inputs)
    output = tmp_path / "unknown_auxiliary_req"
    assert main(args(reviewed_inputs, output)) != 0 and not output.exists()


def test_codegen_rejects_nonofficial_state_set_even_if_four_checks_pass(reviewed_inputs, tmp_path):
    from avreview.queue import create_queue
    value = json.loads((reviewed_inputs["model"] / "state_model.json").read_text())
    value["states"] = [row for row in value["states"] if row["id"] in {"PAD", "RECOVERY"}]
    value["transitions"] = [{**value["transitions"][0], "from": "PAD", "to": "RECOVERY"}]
    put(reviewed_inputs["model"] / "state_model.json", value)
    create_queue(**{key: reviewed_inputs[key] for key in ("arch", "design", "model", "policy", "review", "requirements_path", "index_path")})
    records(reviewed_inputs)
    output = tmp_path / "nonofficial_state_set"
    assert main(args(reviewed_inputs, output)) != 0 and not output.exists()


def test_runtime_consecutive_ignores_other_types_resets_same_type_and_state():
    guard = {"op": "consecutive", "key": "rise", "message_id": "SENSOR", "condition": {"op": ">=", "args": [{"var": "payload.x"}, 3]}, "count": 2}
    model = {"initial_state": "A", "states": [{"id": "A"}, {"id": "B"}], "transitions": [{"id": "TR-001", "from": "A", "to": "B", "event": "ANY", "guard": json.dumps(guard), "action": json.dumps([{"emit": "NOTICE", "payload": {"value": {"var": "payload.x"}}}]), "req_ids": ["SRS-001"]}]}
    fsm = FsmBase(model)
    assert fsm.step({"t_ms": 0, "message_id": "SENSOR", "payload": {"x": 3}}) == []
    assert fsm.step({"t_ms": 1, "message_id": "OTHER", "payload": {}}) == []
    assert fsm.step({"t_ms": 2, "message_id": "SENSOR", "payload": {"x": 0}}) == []
    assert fsm.step({"t_ms": 3, "message_id": "SENSOR", "payload": {"x": 3}}) == []
    assert fsm.step({"t_ms": 4, "message_id": "SENSOR", "payload": {"x": 4}}) == [{"message_id": "NOTICE", "payload": {"value": 4}}]
    assert fsm.state == "B" and fsm.counters == {}


@pytest.mark.parametrize("guard", ['__import__("os")', '{"op":"exec","args":[]}', '{"var":"__class__"}'])
def test_runtime_rejects_executable_or_unknown_expressions(guard):
    model = {"initial_state": "A", "states": [{"id": "A"}], "transitions": [{"id": "TR-001", "from": "A", "to": "A", "event": "ANY", "guard": guard, "action": "[]", "req_ids": ["SRS-001"]}]}
    with pytest.raises(ValueError):
        validate_model(model)


def test_runtime_self_transition_does_not_reset_state_counter():
    counter = {"op": "consecutive", "key": "samples", "message_id": "SENSOR", "condition": True, "count": 2}
    model = {"initial_state": "A", "states": [{"id": "A"}, {"id": "B"}], "transitions": [
        {"id": "TR-001", "from": "A", "to": "A", "event": "KEEP", "guard": "true", "action": "[]", "req_ids": ["SRS-001"]},
        {"id": "TR-002", "from": "A", "to": "B", "event": "SENSOR", "guard": json.dumps(counter), "action": "[]", "req_ids": ["SRS-001"]}]}
    fsm = FsmBase(model)
    fsm.step({"t_ms": 0, "message_id": "SENSOR", "payload": {}})
    fsm.step({"t_ms": 1, "message_id": "KEEP", "payload": {}})
    fsm.step({"t_ms": 2, "message_id": "SENSOR", "payload": {}})
    assert fsm.state == "B"


@pytest.mark.parametrize("guard", ['1', '"false"', 'null', '{"op":"+","args":[1,2]}'])
def test_guard_requires_boolean_expression_not_truthy_literal(guard):
    model = {"initial_state": "A", "states": [{"id": "A"}], "transitions": [{"id": "TR-001", "from": "A", "to": "A", "event": "ANY", "guard": guard, "action": "[]", "req_ids": ["SRS-001"]}]}
    with pytest.raises(ValueError):
        validate_model(model)


def test_runtime_previous_sample_memory_and_age_are_deterministic():
    model = {"initial_state": "A", "states": [{"id": "A"}, {"id": "B"}], "transitions": [{"id": "TR-001", "from": "A", "to": "B", "event": "SENSOR", "guard": json.dumps({"op": "<", "args": [{"var": "payload.x"}, {"var": "previous.SENSOR.x"}]}), "action": json.dumps([{"set": "lower", "value": True}]), "req_ids": ["SRS-001"]}]}
    fsm = FsmBase(model)
    fsm.step({"t_ms": 0, "message_id": "SENSOR", "payload": {"x": 10}})
    fsm.step({"t_ms": 1, "message_id": "OTHER", "payload": {}})
    fsm.step({"t_ms": 2, "message_id": "SENSOR", "payload": {"x": 9}})
    assert fsm.state == "B" and fsm.memory["lower"] is True
    with pytest.raises(ValueError, match="timestamp"):
        fsm.step({"t_ms": 1, "message_id": "OTHER", "payload": {}})
