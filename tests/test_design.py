import copy
import json
from pathlib import Path

import pytest
import yaml

from avagent.design import main, validate_design
from avagent.stage_schemas import DesignProposal
from avagent.stage_common import load_config
from avtrace.common import architecture, source_documents


ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def design_inputs():
    arch = architecture(ROOT / "outputs/arch")
    interfaces, hardware = source_documents(ROOT / "outputs/spec")
    nodes = [{"id": hardware["processor"]["processor_id"], "kind": "processor"}]
    for key, field, kind in (("sensors", "sensor_id", "sensor"), ("actuators", "actuator_id", "actuator"), ("radios", "radio_id", "radio")):
        nodes += [{"id": row[field], "kind": kind} for row in hardware[key]]
    physical = {"nodes": nodes, "modules": [{"id": "MOD-" + node["id"], "node_id": node["id"], "component_ids": [c["id"] for c in arch["components"]] if node["kind"] == "processor" else []} for node in nodes]}
    flow = {"messages": [{"message_id": row["message_id"], "call_id": "CALL-fixture", "producer_module": "MOD-" + ("RADIO" if row["producer"] == "GROUND" else row["producer"]), "consumer_modules": ["MOD-" + node for node in row["consumers"]], "period_ms": row["period_ms"]} for row in interfaces["messages"]]}
    return physical, flow, arch, interfaces, hardware


def test_design_validates_actual_message_set_and_hardware(design_inputs):
    physical, flow, arch, interfaces, hardware = design_inputs
    DesignProposal.model_validate({"physical_arch": physical, "message_flow": flow})
    validate_design(physical, flow, arch, interfaces, hardware)
    assert len(flow["messages"]) == 10


@pytest.mark.parametrize("mutation", ["duplicate", "missing", "extra", "producer", "consumer", "period", "ground", "unknown_node", "unknown_component", "duplicate_module"])
def test_design_rejects_mutated_relationships(design_inputs, mutation):
    physical, flow, arch, interfaces, hardware = copy.deepcopy(design_inputs)
    if mutation == "duplicate":
        flow["messages"].append(copy.deepcopy(flow["messages"][0]))
    elif mutation == "missing":
        flow["messages"].pop()
    elif mutation == "extra":
        flow["messages"][0]["message_id"] = "UNKNOWN"
    elif mutation == "producer":
        flow["messages"][0]["producer_module"] = "UNKNOWN"
    elif mutation == "consumer":
        flow["messages"][0]["consumer_modules"] = []
    elif mutation == "period":
        next(row for row in flow["messages"] if row["message_id"] == "GND_CMD")["period_ms"] = 1
    elif mutation == "ground":
        next(row for row in flow["messages"] if row["message_id"] == "GND_CMD")["producer_module"] = "MOD-OBC"
    elif mutation == "unknown_node":
        physical["modules"][0]["node_id"] = "GROUND"
    elif mutation == "unknown_component":
        physical["modules"][0]["component_ids"] = ["LC-999999"]
    else:
        physical["modules"].append(copy.deepcopy(physical["modules"][0]))
    with pytest.raises(ValueError):
        validate_design(physical, flow, arch, interfaces, hardware)


def test_phase2_permission_does_not_authorize_design_live(tmp_path, monkeypatch):
    from avagent import design
    monkeypatch.setattr(design, "generate", lambda *a, **k: pytest.fail("generation must not start"))
    policy = tmp_path / "pending_policy.json"
    policy.write_text(json.dumps({"status": "pending", "approved_by": None, "stages": {"design": {"decisions_approved": False, "external_permission": False}}}), encoding="utf-8")
    out = tmp_path / "out"
    assert main(["--config", str(ROOT / "configs/agent.yaml"), "--arch", str(ROOT / "outputs/arch"), "--spec", str(ROOT / "outputs/spec"), "--policy", str(policy), "--llm", "live", "--output", str(out)]) == 1
    assert not out.exists()


def test_design_replay_missing_cache_never_loads_key(tmp_path, monkeypatch, capsys):
    import avagent.llm as llm
    monkeypatch.setattr(llm, "load_api_key", lambda *a, **k: pytest.fail("key access forbidden"))
    out = tmp_path / "out"
    code = main(["--config", str(ROOT / "configs/agent.yaml"), "--arch", str(ROOT / "outputs/arch"), "--spec", str(ROOT / "outputs/spec"), "--llm", "replay", "--cache-dir", str(tmp_path / "empty"), "--output", str(out)])
    assert code == 1 and "missing cache prompt_sha256=" in capsys.readouterr().err
    assert not (out / "physical_arch.json").exists()


def test_design_mock_generation_preserves_call_and_determinism(design_inputs, tmp_path, monkeypatch):
    from avagent import design
    physical, flow, *_ = design_inputs
    value = DesignProposal.model_validate({"physical_arch": physical, "message_flow": flow})
    monkeypatch.setattr(design, "generate", lambda *a, **k: (value, {"call_id": "CALL-fixture"}))
    results = []
    for name in ("one", "two"):
        out = tmp_path / name
        assert main(["--config", str(ROOT / "configs/agent.yaml"), "--arch", str(ROOT / "outputs/arch"), "--spec", str(ROOT / "outputs/spec"), "--llm", "replay", "--output", str(out)]) == 0
        results.append([(out / filename).read_bytes() for filename in ("physical_arch.json", "message_flow.json")])
        assert all(row["call_id"] == "CALL-fixture" for row in json.loads(results[-1][1])["messages"])
    assert results[0] == results[1]


def test_live_and_replay_use_identical_approved_constraints(tmp_path):
    policy = tmp_path / "policy.yaml"
    policy.write_text(yaml.safe_dump({"status": "approved", "approved_by": "development_fixture_only", "stages": {"design": {"external_permission": True, "decisions_approved": True, "policy_reference": str(ROOT / "docs/EXTERNAL_API_POLICY.md"), "constraints": {"module_placement": "fixture"}}}}), encoding="utf-8")
    _, live = load_config(ROOT / "configs/agent.yaml", "design", "live", policy)
    _, replay = load_config(ROOT / "configs/agent.yaml", "design", "replay", policy)
    assert live["constraints"] == replay["constraints"]


def test_design_rejects_valid_reference_on_wrong_hardware_node(design_inputs):
    physical, flow, arch, interfaces, hardware = design_inputs
    flow["messages"][0]["producer_module"] = "MOD-OBC"
    with pytest.raises(ValueError, match="producer"):
        validate_design(physical, flow, arch, interfaces, hardware)


def test_invalid_stage_policy_mapping_fails_cleanly(tmp_path, monkeypatch, capsys):
    from avagent import design
    policy = tmp_path / "policy.yaml"
    policy.write_text("status: pending\nstages: []\n", encoding="utf-8")
    monkeypatch.setattr(design, "generate", lambda *a, **k: pytest.fail("generation must not start"))
    assert main(["--config", str(ROOT / "configs/agent.yaml"), "--arch", str(ROOT / "outputs/arch"), "--spec", str(ROOT / "outputs/spec"), "--llm", "live", "--policy", str(policy), "--output", str(tmp_path / "out")]) == 1
    assert "[Fail]" in capsys.readouterr().err
