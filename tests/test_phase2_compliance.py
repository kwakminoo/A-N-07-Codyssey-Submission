import pytest
import yaml
from pathlib import Path

from scripts.check_compliance import agent_rules


def scaffold(root):
    (root / "avagent").mkdir()
    (root / "configs").mkdir()
    (root / "configs/agent.yaml").write_text("model: nvidia/nemotron-3.5-super-vl-120b-a12b\n")
    (root / "avagent/llm.py").write_text("def generate(client):\n    return client.chat.completions.create()\n")


def test_multiple_actual_call_sites_fail(tmp_path):
    scaffold(tmp_path)
    (tmp_path / "avagent/other.py").write_text("def duplicate(client):\n    return client.chat.completions.create()\n")
    with pytest.raises(ValueError, match="single"):
        agent_rules(tmp_path)


def test_sdk_outside_boundary_fails(tmp_path):
    scaffold(tmp_path)
    (tmp_path / "avagent/other.py").write_text("from openai import OpenAI\n")
    with pytest.raises(ValueError, match="boundary"):
        agent_rules(tmp_path)


def test_documented_external_permission_is_accepted(tmp_path):
    scaffold(tmp_path)
    config = yaml.safe_load((Path(__file__).resolve().parents[1] / "configs/agent.yaml").read_text(encoding="utf-8"))
    config.update(external_permission=True, policy_reference="policy.md")
    (tmp_path / "policy.md").write_text("User request authorizes the scoped course-data Live validation.")
    (tmp_path / "configs/agent.yaml").write_text(yaml.safe_dump(config))
    agent_rules(tmp_path)


def test_external_permission_without_policy_is_rejected(tmp_path):
    scaffold(tmp_path)
    config = yaml.safe_load((Path(__file__).resolve().parents[1] / "configs/agent.yaml").read_text(encoding="utf-8"))
    config.update(external_permission=True, policy_reference="missing-policy.md")
    (tmp_path / "configs/agent.yaml").write_text(yaml.safe_dump(config))
    with pytest.raises(ValueError, match="policy"):
        agent_rules(tmp_path)


def test_official_artifact_check_rejects_replay_api_calls(tmp_path):
    import json
    from scripts.check_compliance import phase2_artifacts
    out = tmp_path / "outputs/phase2_final"
    out.mkdir(parents=True)
    (tmp_path / "outputs/live_check.json").write_text(json.dumps({"runs": 2, "structure_match": 1, "schema_failures": 0}))
    (out / "replay_check.json").write_text(json.dumps({"api_calls": 1, "network_calls": 0, "key_reads": 0, "identical": True}))
    with pytest.raises(ValueError, match="Replay"):
        phase2_artifacts(tmp_path)
