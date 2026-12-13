import json
from pathlib import Path
import socket
from types import SimpleNamespace

from pydantic import BaseModel, ConfigDict
import pytest

from avagent import llm


class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    count: int


def options(tmp_path, **changes):
    result = dict(mode="live", cache_dir=tmp_path / "cache", output_dir=tmp_path / "out",
                  model="nvidia/nemotron-3.5-super-vl-120b-a12b", params={"temperature": 0, "seed": 42, "reasoning_effort": "low", "stream": False, "max_tokens": 256},
                  operator="Codex", purpose="synthetic_probe", data_scope="synthetic", max_retries=0,
                  env_path=tmp_path / "absent.env")
    result.update(changes)
    return result


def fake_sdk(monkeypatch, replies):
    calls = []
    def client(**kwargs):
        def create(**request):
            calls.append(request)
            reply = replies.pop(0)
            if isinstance(reply, Exception):
                raise reply
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=reply), finish_reason="stop")], model="test-only-model", usage=None, system_fingerprint="test-only")
        return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)), close=lambda: None)
    monkeypatch.setattr(llm, "_client", client)
    monkeypatch.setenv("NVIDIA_API_KEY", "synthetic-test-key-do-not-use")
    return calls


def test_course_live_denied_before_credentials_or_sdk(tmp_path, monkeypatch):
    monkeypatch.setattr(llm, "load_api_key", lambda *a: pytest.fail("key access forbidden"))
    with pytest.raises(llm.GenerationError, match="permission"):
        llm.generate({"task": "course"}, Answer, **options(tmp_path, data_scope="course"))


def test_live_cache_replay_integrity_and_no_key_network(tmp_path, monkeypatch):
    calls = fake_sdk(monkeypatch, ['{"count":2}'])
    model, metadata = llm.generate({"items": ["apple", "pear"]}, Answer, **options(tmp_path))
    assert model.count == 2 and len(calls) == 1
    assert calls[0]["model"] == "nvidia/nemotron-3.5-super-vl-120b-a12b"
    assert calls[0]["response_format"]["type"] == "json_schema"
    assert calls[0]["response_format"]["json_schema"]["strict"] is True
    assert calls[0]["response_format"]["json_schema"]["schema"]["properties"]["count"]["type"] == "integer"
    cache_path = tmp_path / "cache" / f"{metadata['prompt_sha256']}.json"
    original = cache_path.read_bytes()
    monkeypatch.delenv("NVIDIA_API_KEY")
    monkeypatch.setattr(llm, "load_api_key", lambda *a: pytest.fail("replay read key"))
    monkeypatch.setattr(llm, "_client", lambda **kw: pytest.fail("replay client"))
    monkeypatch.setattr(socket.socket, "connect", lambda *a: pytest.fail("replay network"))
    replay, replay_meta = llm.generate({"items": ["apple", "pear"]}, Answer, **options(tmp_path, mode="replay"))
    assert replay == model and replay_meta["call_id"] == metadata["call_id"]
    assert cache_path.read_bytes() == original
    envelope = json.loads(original)
    envelope["response"] = '{"count":9}'
    cache_path.write_text(json.dumps(envelope))
    with pytest.raises(llm.GenerationError, match="integrity"):
        llm.generate({"items": ["apple", "pear"]}, Answer, **options(tmp_path, mode="replay"))


def test_missing_cache_includes_prompt_hash(tmp_path):
    with pytest.raises(llm.GenerationError, match=r"missing.*[0-9a-f]{64}"):
        llm.generate({"x": 1}, Answer, **options(tmp_path, mode="replay"))


def test_cache_not_overwritten(tmp_path, monkeypatch):
    calls = fake_sdk(monkeypatch, ['{"count":2}'])
    _, meta = llm.generate({"x":1}, Answer, **options(tmp_path))
    before = (tmp_path / "cache" / f"{meta['prompt_sha256']}.json").read_bytes()
    with pytest.raises(llm.GenerationError, match="exists"):
        llm.generate({"x":1}, Answer, **options(tmp_path))
    assert len(calls) == 1
    assert before == (tmp_path / "cache" / f"{meta['prompt_sha256']}.json").read_bytes()


@pytest.mark.parametrize("bad", ["not-json", '{"count":"two"}', '{"wrong":2}'])
def test_schema_rejections_preserved_before_retry(tmp_path, monkeypatch, bad):
    fake_sdk(monkeypatch, [bad, '{"count":2}'])
    answer, meta = llm.generate({"x":1}, Answer, **options(tmp_path, max_retries=1))
    assert answer.count == 2 and meta["schema_failures"] == 1
    errors = [json.loads(line) for line in (tmp_path / "out/rejected_responses.jsonl").read_text().splitlines()]
    if bad == "not-json":
        assert errors[0]["errors"][0]["type"] == "json_invalid"
    assert errors[0]["response"] == bad and errors[0]["call_id"] != meta["call_id"]
    logs = [json.loads(line) for line in (tmp_path / "out/generation_log.jsonl").read_text().splitlines()]
    assert len(logs) == 2
    assert all({"call_id","prompt_sha256","retrieved_ids","response_sha256","mode","operator"} <= row.keys() for row in logs)


def test_secret_never_written_in_response_or_exception(tmp_path, monkeypatch):
    secret = "synthetic-test-key-do-not-use"
    fake_sdk(monkeypatch, [RuntimeError("authorization " + secret)])
    with pytest.raises(llm.GenerationError) as exc:
        llm.generate({"x":1}, Answer, **options(tmp_path))
    assert secret not in str(exc.value)
    assert all(secret.encode() not in p.read_bytes() for p in tmp_path.rglob("*") if p.is_file())


def test_api_status_and_long_retry_hint_are_safe(tmp_path, monkeypatch):
    class QuotaError(Exception):
        status_code = 429
        response = SimpleNamespace(headers={"retry-after": "120"})
    calls = fake_sdk(monkeypatch, [QuotaError("key must never be logged")])
    with pytest.raises(llm.GenerationError, match="429"):
        llm.generate({"x":1}, Answer, **options(tmp_path, max_retries=3))
    assert len(calls) == 1


def test_env_loader_reads_only_named_key_without_modifying(tmp_path, monkeypatch):
    monkeypatch.delenv("NVIDIA_API_KEY", raising=False)
    path = tmp_path / ".env"
    content = b'# local\nOTHER=ignored\nNVIDIA_API_KEY="synthetic-key"\n'
    path.write_bytes(content)
    assert llm.load_api_key(path) == "synthetic-key"
    assert path.read_bytes() == content


def test_requested_settings_and_sdk_retry_budget(tmp_path, monkeypatch):
    clients = []
    calls = fake_sdk(monkeypatch, ['{"count":2}'])
    original = llm._client
    def factory(**kwargs):
        clients.append(kwargs)
        return original(**kwargs)
    monkeypatch.setattr(llm, "_client", factory)
    llm.generate({"items": 2}, Answer, **options(tmp_path))
    assert clients[0]["max_retries"] == 0
    assert clients[0]["base_url"] == "https://integrate.api.nvidia.com/v1"
    assert {k: calls[0][k] for k in ("temperature", "seed", "reasoning_effort", "stream")} == {
        "temperature": 0, "seed": 42, "reasoning_effort": "low", "stream": False}


@pytest.mark.parametrize("status", [401, 403, 404])
def test_auth_or_model_failure_does_not_retry(tmp_path, monkeypatch, status):
    class ApiError(Exception):
        status_code = status
    calls = fake_sdk(monkeypatch, [ApiError("authorization synthetic-test-key-do-not-use")])
    with pytest.raises(llm.GenerationError, match=str(status)):
        llm.generate({"items": 2}, Answer, **options(tmp_path, max_retries=3))
    assert len(calls) == 1


@pytest.mark.parametrize("status", [429, 500, 503])
def test_rate_or_server_error_has_bounded_retry_and_usage_log(tmp_path, monkeypatch, status):
    class ApiError(Exception):
        status_code = status
        response = SimpleNamespace(headers={"retry-after": "0"})
    calls = fake_sdk(monkeypatch, [ApiError("do not expose response"), '{"count":2}'])
    answer, _ = llm.generate({"items": 2}, Answer, **options(tmp_path, max_retries=1))
    assert answer.count == 2 and len(calls) == 2
    logs = [json.loads(line) for line in (tmp_path / "out/generation_log.jsonl").read_text().splitlines()]
    assert logs[0]["status_code"] == status and logs[1]["status"] == "success"


def test_response_secret_is_redacted_and_rejected(tmp_path, monkeypatch):
    secret = "synthetic-test-key-do-not-use"
    fake_sdk(monkeypatch, [json.dumps({"count": 2, "leak": secret})])
    with pytest.raises(llm.GenerationError, match="schema"):
        llm.generate({"items": 2}, Answer, **options(tmp_path))
    assert not list((tmp_path / "cache").glob("*.json"))
    assert all(secret.encode() not in p.read_bytes() for p in tmp_path.rglob("*") if p.is_file())


def test_cache_metadata_tamper_is_rejected(tmp_path, monkeypatch):
    fake_sdk(monkeypatch, ['{"count":2}'])
    _, metadata = llm.generate({"items": 2}, Answer, **options(tmp_path))
    path = tmp_path / "cache" / f"{metadata['prompt_sha256']}.json"
    envelope = json.loads(path.read_text())
    envelope["metadata"]["call_id"] = "altered"
    path.write_text(json.dumps(envelope))
    with pytest.raises(llm.GenerationError, match="integrity"):
        llm.generate({"items": 2}, Answer, **options(tmp_path, mode="replay"))


@pytest.mark.parametrize("position", ["field_name", "field_value"])
def test_unicode_escaped_secret_is_rejected_without_logging(tmp_path, monkeypatch, position):
    secret = "synthetic-test-key-do-not-use"
    encoded = "".join(f"\\u{ord(char):04x}" for char in secret)
    class TextAnswer(BaseModel):
        model_config = ConfigDict(extra="forbid", strict=True)
        value: str
    raw = '{"value":"safe","' + encoded + '":0}' if position == "field_name" else '{"value":"' + encoded + '"}'
    fake_sdk(monkeypatch, [raw])
    with pytest.raises(llm.GenerationError, match="schema"):
        llm.generate({"items": 2}, TextAnswer, **options(tmp_path))
    for path in tmp_path.rglob("*"):
        if path.is_file():
            contents = path.read_text()
            assert secret not in contents and encoded not in contents
    assert not list((tmp_path / "cache").glob("*.json"))


@pytest.mark.parametrize("root", [None, 0, "wrong-root"])
def test_malformed_cache_root_is_integrity_error(tmp_path, monkeypatch, root):
    fake_sdk(monkeypatch, ['{"count":2}'])
    _, metadata = llm.generate({"items": 2}, Answer, **options(tmp_path))
    path = tmp_path / "cache" / f"{metadata['prompt_sha256']}.json"
    path.write_text(json.dumps(root))
    with pytest.raises(llm.GenerationError, match="integrity"):
        llm.generate({"items": 2}, Answer, **options(tmp_path, mode="replay"))


def test_schema_failure_retry_budget_preserves_every_attempt(tmp_path, monkeypatch):
    calls = fake_sdk(monkeypatch, ["bad"] * 4)
    with pytest.raises(llm.GenerationError, match="schema"):
        llm.generate({"items": 2}, Answer, **options(tmp_path, max_retries=3))
    assert len(calls) == 4
    assert len((tmp_path / "out/rejected_responses.jsonl").read_text().splitlines()) == 4
