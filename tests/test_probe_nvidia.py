import json

import pytest

from scripts import probe_nvidia


def test_probe_uses_only_synthetic_data_and_records_success(tmp_path, monkeypatch):
    calls = []
    def fake_generate(prompt, response_model, **kwargs):
        calls.append((prompt, kwargs))
        return response_model(label="synthetic", total=5), {"call_id": "test-only", "model_version": "test-model", "usage": {"total_tokens": 10}}
    monkeypatch.setattr(probe_nvidia, "generate", fake_generate)
    path = tmp_path / "report.json"
    assert probe_nvidia.probe(path, tmp_path / "work") == 0
    report = json.loads(path.read_text())
    assert report["status"] == "passed" and report["course_data_transmitted"] is False
    assert calls[0][1]["data_scope"] == "synthetic"
    assert calls[0][1]["params"] == {"temperature": 0, "seed": 42, "reasoning_effort": "low", "stream": False, "max_tokens": 2048}
    assert "SRS-" not in json.dumps(calls[0][0])
    with pytest.raises(ValueError):
        probe_nvidia.probe(path, tmp_path / "work")


def test_probe_does_not_record_exception_text(tmp_path, monkeypatch, capsys):
    secret = "never-record-this-test-secret"
    def fail(*args, **kwargs):
        raise RuntimeError(secret)
    monkeypatch.setattr(probe_nvidia, "generate", fail)
    path = tmp_path / "report.json"
    assert probe_nvidia.probe(path, tmp_path / "work") == 1
    assert secret not in path.read_text() + capsys.readouterr().out
    report = json.loads(path.read_text())
    assert report["schema_valid"] is False and report["model_access"] == "not_verified"
