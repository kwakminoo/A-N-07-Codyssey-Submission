import copy
import json
from pathlib import Path
import subprocess
import sys
import socket
from types import SimpleNamespace
from pydantic import ValidationError

import pytest

from avagent.arch import build_prompt, filter_architecture, main
from avagent.schemas import Architecture
from avagent import llm
from avagent.compare import compare_runs
from avspec.files import write_json, write_jsonl


ROOT = Path(__file__).resolve().parents[1]


def example():
    return {"functions": [{"id":"FN-001","call_id":"model-placeholder","name":"count","req_ids":["SRS-001"],"inputs":[],"outputs":[],"evidence_chunks":["srs:SRS-001"]}],
            "components":[{"id":"LC-001","call_id":"placeholder","name":"counter","function_ids":["FN-001"],"req_ids":["SRS-001"],"message_ids":["MSG"],"evidence_chunks":["srs:SRS-001"]}],
            "links":[]}


def context():
    return {"requirements": {"SRS-001","SRS-002"}, "chunks": {"srs:SRS-001":"SRS-001", "srs:SRS-002":"SRS-002"}, "retrieved_ids":["srs:SRS-001"], "message_ids":{"MSG"}, "call_id":"CALL-actual"}


def test_valid_architecture_has_actual_call_and_official_keys():
    arch, rejected = filter_architecture(Architecture.model_validate(example()), **context())
    assert not rejected
    assert arch["functions"][0]["call_id"] == "CALL-actual"
    assert set(arch) == {"functions","components","links"}


@pytest.mark.parametrize("mutation,reason", [
    (lambda a:a["functions"][0].update(req_ids=["SRS-NOT-REAL"]),"unknown_requirement"),
    (lambda a:a["functions"][0].update(req_ids=["SRS-002"]),"requirement_not_in_evidence"),
    (lambda a:a["functions"][0].update(evidence_chunks=["srs:SRS-002"]),"evidence_not_retrieved"),
])
def test_invalid_citations_and_dependent_components_rejected(mutation, reason):
    value=example(); mutation(value)
    arch,rejected=filter_architecture(Architecture.model_validate(value), **context())
    assert not arch["functions"] and not arch["components"]
    assert reason in rejected[0]["reasons"]
    assert all(row["call_id"] == "CALL-actual" for row in rejected)


def test_duplicate_ids_and_dangling_links_rejected():
    value=example(); value["functions"].append(copy.deepcopy(value["functions"][0]))
    value["links"]=[{"from":"LC-001","to":"LC-UNKNOWN","message_id":"MSG"}]
    arch,rejected=filter_architecture(Architecture.model_validate(value), **context())
    assert not any(arch.values())
    assert sum("duplicate_id" in r["reasons"] for r in rejected) == 2


def test_prompt_reuses_ranker_without_gold():
    prompt,retrieved=build_prompt(ROOT / "outputs/index", ROOT / "outputs/spec/requirements.jsonl", 5)
    assert retrieved and prompt["evidence"]
    assert "gold_ids" not in json.dumps(prompt)
    assert prompt == build_prompt(ROOT / "outputs/index", ROOT / "outputs/spec/requirements.jsonl", 5)[0]
    assert set(prompt["allowed_requirement_ids"]) == set(prompt["requirement_evidence"])
    assert set(prompt["requirement_evidence"].values()) <= set(retrieved)
    assert len(prompt["allowed_message_ids"]) == 10


def test_official_live_cli_denied_by_policy(tmp_path):
    import yaml
    output=tmp_path / "blocked"
    config = yaml.safe_load((ROOT / "configs/agent.yaml").read_text(encoding="utf-8"))
    config.update(external_permission=False, policy_reference=None)
    config_path = tmp_path / "blocked.yaml"
    config_path.write_text(yaml.safe_dump(config), encoding="utf-8")
    result=subprocess.run([sys.executable,"-m","avagent.arch","--config",str(config_path),"--index","outputs/index","--llm","live","--output",str(output)],cwd=ROOT,capture_output=True,text=True)
    assert result.returncode != 0 and "permission" in result.stderr.lower()
    assert not (output / "architecture.json").exists()
    assert "Traceback" not in result.stderr


def test_official_replay_missing_cache(tmp_path):
    assert main(["--config",str(ROOT / "configs/agent.yaml"),"--index",str(ROOT / "outputs/index"),"--llm","replay","--cache-dir",str(tmp_path / "missing"),"--output",str(tmp_path / "out")]) == 1


def test_mock_cli_live_and_replay_bytes_in_temporary_dirs(tmp_path, monkeypatch):
    import yaml
    index = tmp_path / "index"
    index.mkdir()
    write_jsonl(index / "chunks.jsonl", [
        {"chunk_id": "srs:SRS-001", "kind": "srs", "ref_id": "SRS-001", "text": "count fruit"},
        {"chunk_id": "msg:MSG", "kind": "msg", "ref_id": "MSG", "text": "fruit count message"}])
    requirements = tmp_path / "requirements.jsonl"
    write_jsonl(requirements, [{"id": "SRS-001", "text": "count fruit"}])
    config = yaml.safe_load((ROOT / "configs/agent.yaml").read_text())
    config.update(requirements=str(requirements), external_permission=True, policy_reference="pytest synthetic fixture only")
    config_path = tmp_path / "agent.yaml"
    config_path.write_text(yaml.safe_dump(config))
    calls = []
    def client(**kwargs):
        def create(**request):
            calls.append(request)
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(example())))], model="test-only-model", usage=None)
        return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)), close=lambda: None)
    monkeypatch.setattr(llm, "_client", client)
    monkeypatch.setenv("NVIDIA_API_KEY", "synthetic-test-key-do-not-use")
    output, cache = tmp_path / "architecture", tmp_path / "cache"
    args = ["--config", str(config_path), "--index", str(index), "--cache-dir", str(cache), "--output", str(output)]
    assert main([*args, "--llm", "live"]) == 0
    original = (output / "architecture.json").read_bytes()
    monkeypatch.delenv("NVIDIA_API_KEY")
    monkeypatch.setattr(llm, "load_api_key", lambda *a: pytest.fail("replay credential access"))
    monkeypatch.setattr(llm, "_client", lambda **kw: pytest.fail("replay SDK access"))
    monkeypatch.setattr(socket.socket, "connect", lambda *a: pytest.fail("replay network access"))
    for _ in range(2):
        assert main([*args, "--llm", "replay"]) == 0
        assert (output / "architecture.json").read_bytes() == original
    assert len(calls) == 1


def test_compare_metric_and_synthetic_exclusion(tmp_path):
    for name in ("first", "second"):
        directory = tmp_path / name
        directory.mkdir()
        value = example()
        for element in [*value["functions"], *value["components"]]:
            element["call_id"] = "CALL-fixture-" + name
        write_json(directory / "architecture.json", value)
        write_jsonl(directory / "generation_log.jsonl", [{"call_id": "CALL-fixture-" + name, "mode": "live", "status": "success",
            "origin": "nvidia_live", "model": llm.MODEL, "data_scope": "course", "purpose": "logical_architecture", "params": {"temperature": 0}}])
    first, second = tmp_path / "first", tmp_path / "second"
    assert compare_runs(first, second)["structure_match"] == 1
    copied = tmp_path / "copied"
    import shutil
    shutil.copytree(first, copied)
    with pytest.raises(llm.GenerationError, match="independent Live"):
        compare_runs(first, copied)
    value = json.loads((second / "architecture.json").read_text())
    value["functions"][0]["req_ids"] = ["SRS-002"]
    write_json(second / "architecture.json", value)
    assert compare_runs(first, second)["structure_match"] == 1 / 3
    logs = [json.loads((second / "generation_log.jsonl").read_text())]
    logs[0]["data_scope"] = "synthetic"
    write_jsonl(second / "generation_log.jsonl", logs)
    with pytest.raises(llm.GenerationError, match="real course"):
        compare_runs(first, second)


@pytest.mark.parametrize("missing", ["req_ids", "inputs", "outputs", "evidence_chunks", "call_id"])
def test_architecture_required_fields_not_relaxed(missing):
    value = example()
    value["functions"][0].pop(missing)
    with pytest.raises(ValidationError):
        Architecture.model_validate(value)


def test_link_requires_official_from_key():
    value = example()
    value["links"] = [{"source": "LC-001", "to": "LC-001", "message_id": "MSG"}]
    with pytest.raises(ValidationError):
        Architecture.model_validate(value)
