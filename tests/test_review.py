import csv
import hashlib
import json
from pathlib import Path

import pytest

from avreview.queue import create_queue
from avreview.status import compute_status


def put(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False) + "\n", encoding="utf-8")


@pytest.fixture
def reviewed_inputs(tmp_path):
    arch, design, model, review = [tmp_path / name for name in ("arch", "design", "model", "review")]
    reqs = [{"id": "SRS-001", "type": "state"}, {"id": "SRS-002", "type": "safety"}]
    req_path = tmp_path / "requirements.jsonl"
    req_path.write_text("".join(json.dumps(row) + "\n" for row in reqs), encoding="utf-8")
    chunks_path = tmp_path / "chunks.jsonl"
    chunks_path.write_text("".join(json.dumps({"chunk_id": "srs:" + row["id"], "ref_id": row["id"]}) + "\n" for row in reqs), encoding="utf-8")
    put(tmp_path / "parse_report.json", {"source_dir": "."})
    put(tmp_path / "interfaces.yaml", {"messages": [{"message_id": "GO", "producer": "OBC", "consumers": ["OBC"], "period_ms": 0, "fields": []}]})
    put(tmp_path / "hardware.yaml", {"processor": {"processor_id": "OBC", "frame_ms": 20}, "sensors": [], "actuators": [], "radios": []})
    log = {"call_id": "CALL-development", "mode": "live", "operator": "development_generator", "retrieved_ids": ["srs:SRS-001", "srs:SRS-002"]}
    for folder in (arch, design, model):
        folder.mkdir()
        (folder / "generation_log.jsonl").write_text(json.dumps(log) + "\n", encoding="utf-8")
    put(arch / "architecture.json", {"functions": [{"id": "FN-001", "call_id": log["call_id"], "name": "development", "req_ids": ["SRS-002"], "inputs": [], "outputs": [], "evidence_chunks": ["srs:SRS-002"]}], "components": [{"id": "LC-001", "call_id": log["call_id"], "name": "development", "req_ids": ["SRS-002"], "function_ids": ["FN-001"], "message_ids": ["GO"], "evidence_chunks": ["srs:SRS-002"]}], "links": []})
    put(design / "physical_arch.json", {"nodes": [{"id": "OBC", "kind": "processor"}], "modules": [{"id": "M-001", "node_id": "OBC", "component_ids": ["LC-001"]}]})
    put(design / "message_flow.json", {"messages": [{"message_id": "GO", "call_id": log["call_id"], "producer_module": "M-001", "consumer_modules": ["M-001"], "period_ms": 0}]})
    states = ["PAD", "BOOST", "COAST", "APOGEE", "DESCENT", "SAFE", "RECOVERY"]
    transitions = [{"id": f"TR-{i:03}", "call_id": log["call_id"], "from": before, "to": after, "event": "GO", "guard": "true", "action": "[]", "req_ids": ["SRS-001"], "evidence_chunks": ["srs:SRS-001"], "safety_critical": after == "SAFE"} for i, (before, after) in enumerate(zip(states, states[1:]), 1)]
    put(model / "state_model.json", {"initial_state": "PAD", "states": [{"id": state, "terminal": state == "RECOVERY", "safety": state == "SAFE"} for state in states], "transitions": transitions})
    policy = {"status": "approved", "approved_by": "development_fixture_only", "safety_decisions_approved": True, "message_review": "all", "require_all_artifacts": True}
    create_queue(arch, design, model, policy, review, requirements_path=req_path, index_path=chunks_path)
    return {"arch": arch, "design": design, "model": model, "review": review, "policy": policy, "requirements_path": req_path, "index_path": chunks_path}


def records(inputs, reviewer="development_reviewer", verdict="accept", identities=None):
    path = inputs["review"] / "review_queue.csv"
    with path.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    target = inputs["review"] / "review_records.csv"
    with target.open("a", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=("artifact_id", "reviewer", "verdict", "error_type", "note", "reviewed_at", "content_sha256"))
        for row in rows:
            if identities is None or row["artifact_id"] in identities:
                writer.writerow({"artifact_id": row["artifact_id"], "reviewer": reviewer, "verdict": verdict, "error_type": "없음", "note": "development fixture only", "reviewed_at": "2026-01-01T00:00:00+00:00", "content_sha256": row["content_sha256"]})
    return rows


def test_new_queue_is_pending_and_does_not_fabricate_records(reviewed_inputs):
    status = compute_status(reviewed_inputs["review"])
    assert status["required"] == 9 and status["reviewed"] == 0
    assert len(status["pending"]) == 9 and not status["passed"]
    assert len((reviewed_inputs["review"] / "review_records.csv").read_text(encoding="utf-8").splitlines()) == 1


def test_exact_hash_accept_and_modify_pass(reviewed_inputs):
    records(reviewed_inputs, verdict="modify")
    status = compute_status(reviewed_inputs["review"])
    assert status["passed"] and status["reviewed"] == 9


def test_reject_and_hash_changes_remain_pending(reviewed_inputs):
    records(reviewed_inputs)
    records(reviewed_inputs, verdict="reject", identities={"FN-001"})
    assert compute_status(reviewed_inputs["review"])["pending"] == ["FN-001"]
    value = json.loads((reviewed_inputs["model"] / "state_model.json").read_text())
    value["transitions"][0]["guard"] = "false"
    put(reviewed_inputs["model"] / "state_model.json", value)
    with pytest.raises(ValueError, match="changed"):
        compute_status(reviewed_inputs["review"])
    create_queue(**{key: reviewed_inputs[key] for key in ("arch", "design", "model", "policy", "review", "requirements_path", "index_path")})
    assert "TR-001" in compute_status(reviewed_inputs["review"])["pending"]


def test_self_review_invalid_cannot_be_hidden_by_later_accept(reviewed_inputs):
    records(reviewed_inputs, reviewer="development_generator", identities={"FN-001"})
    records(reviewed_inputs)
    assert compute_status(reviewed_inputs["review"])["invalid"] == ["FN-001"]
    create_queue(**{key: reviewed_inputs[key] for key in ("arch", "design", "model", "policy", "review", "requirements_path", "index_path")})
    assert compute_status(reviewed_inputs["review"])["invalid"] == ["FN-001"]


def test_self_review_invalid_history_survives_removed_record(reviewed_inputs):
    records(reviewed_inputs, reviewer="development_generator", identities={"FN-001"})
    assert compute_status(reviewed_inputs["review"])["invalid"] == ["FN-001"]
    path = reviewed_inputs["review"] / "review_records.csv"
    path.write_text(path.read_text(encoding="utf-8").splitlines()[0] + "\n", encoding="utf-8")
    records(reviewed_inputs)
    assert compute_status(reviewed_inputs["review"])["invalid"] == ["FN-001"]


def test_self_identity_whitespace_cannot_bypass_independence(reviewed_inputs):
    records(reviewed_inputs, reviewer=" development_generator ")
    assert len(compute_status(reviewed_inputs["review"])["invalid"]) == 9


def test_auxiliary_model_and_physical_context_changes_require_new_review(reviewed_inputs):
    records(reviewed_inputs)
    value = json.loads((reviewed_inputs["model"] / "state_model.json").read_text())
    value["initial_memory"] = {"armed": False}
    put(reviewed_inputs["model"] / "state_model.json", value)
    create_queue(**{key: reviewed_inputs[key] for key in ("arch", "design", "model", "policy", "review", "requirements_path", "index_path")})
    assert {f"TR-{i:03}" for i in range(1, 7)} <= set(compute_status(reviewed_inputs["review"])["pending"])
    physical = json.loads((reviewed_inputs["design"] / "physical_arch.json").read_text())
    physical["modules"].append({"id": "M-002", "node_id": "OBC", "component_ids": []})
    put(reviewed_inputs["design"] / "physical_arch.json", physical)
    create_queue(**{key: reviewed_inputs[key] for key in ("arch", "design", "model", "policy", "review", "requirements_path", "index_path")})
    assert "GO" in compute_status(reviewed_inputs["review"])["pending"]


def test_mandatory_safety_rules_are_not_disabled_by_policy(reviewed_inputs):
    policy = {**reviewed_inputs["policy"], "require_all_artifacts": False, "message_review": "none"}
    create_queue(reviewed_inputs["arch"], reviewed_inputs["design"], reviewed_inputs["model"], policy, reviewed_inputs["review"], requirements_path=reviewed_inputs["requirements_path"], index_path=reviewed_inputs["index_path"])
    status = compute_status(reviewed_inputs["review"])
    assert {"FN-001", "LC-001", "TR-005"} <= set(status["pending"])


def test_queue_tamper_and_missing_operator_are_rejected(reviewed_inputs):
    path = reviewed_inputs["review"] / "review_queue.csv"
    path.write_text(path.read_text(encoding="utf-8").replace("true", "false"), encoding="utf-8")
    with pytest.raises(ValueError, match="queue"):
        compute_status(reviewed_inputs["review"])
    log = reviewed_inputs["model"] / "generation_log.jsonl"
    log.write_text(json.dumps({"call_id": "CALL-development", "mode": "live", "operator": ""}) + "\n")
    with pytest.raises(ValueError, match="operator"):
        create_queue(**{key: reviewed_inputs[key] for key in ("arch", "design", "model", "policy", "review", "requirements_path", "index_path")})


def test_queue_rejects_evidence_outside_generating_call(reviewed_inputs):
    value = json.loads((reviewed_inputs["arch"] / "architecture.json").read_text())
    value["functions"][0]["evidence_chunks"] = ["srs:SRS-001"]
    put(reviewed_inputs["arch"] / "architecture.json", value)
    with pytest.raises(ValueError, match="citation"):
        create_queue(**{key: reviewed_inputs[key] for key in ("arch", "design", "model", "policy", "review", "requirements_path", "index_path")})
