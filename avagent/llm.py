import hashlib
import json
import math
import os
from pathlib import Path
import re
import time
import uuid
from email.utils import parsedate_to_datetime
from datetime import datetime, timezone

from pydantic import ValidationError

MODEL = "nvidia/nemotron-3.5-super-vl-120b-a12b"
BASE_URL = "https://integrate.api.nvidia.com/v1"


class GenerationError(ValueError):
    pass


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def redact(value, key=""):
    if isinstance(value, dict):
        return {redact(str(k), key): redact(v, key) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact(v, key) for v in value]
    if isinstance(value, str):
        if key:
            value = value.replace(key, "[REDACTED]")
        return re.sub(r"(?:nvapi-[A-Za-z0-9_-]{12,}|sk-[A-Za-z0-9_-]{20,}|Bearer\s+[^\s\"']+)", "[REDACTED]", value)
    return value


def load_api_key(path=Path(".env")):
    # ponytail: literal KEY=VALUE only; add dotenv interpolation if the project requires it.
    key = os.environ.get("NVIDIA_API_KEY", "").strip()
    if key:
        return key
    try:
        contents = Path(path).read_text(encoding="utf-8-sig")
    except OSError:
        raise GenerationError("NVIDIA_API_KEY unavailable") from None
    for line in contents.splitlines():
        match = re.match(r"^\s*(?:export\s+)?NVIDIA_API_KEY\s*=\s*(.*?)\s*$", line)
        if match:
            value = match.group(1)
            if value.startswith(("'", '"')):
                if len(value) < 2 or value[-1] != value[0]:
                    raise GenerationError("NVIDIA_API_KEY has invalid quoting")
                value = value[1:-1]
            else:
                value = value.split(" #", 1)[0].strip()
            if value:
                return value
    raise GenerationError("NVIDIA_API_KEY unavailable")


def _client(**kwargs):
    from openai import OpenAI
    return OpenAI(**kwargs)


def append_record(path, row, key=""):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as stream:
        stream.write(canonical(redact(row, key)) + "\n")


def retry_delay(exc):
    headers = getattr(getattr(exc, "response", None), "headers", {}) or {}
    value = headers.get("retry-after")
    try:
        if value is None:
            milliseconds = headers.get("retry-after-ms")
            value = float(milliseconds) / 1000 if milliseconds is not None else 1
        seconds = float(value)
    except (ValueError, TypeError):
        try:
            seconds = (parsedate_to_datetime(value) - datetime.now(timezone.utc)).total_seconds()
        except (ValueError, TypeError, OverflowError):
            return None
    return max(0, seconds) if math.isfinite(seconds) else None


def generate(prompt, response_model, *, mode, cache_dir, output_dir, model, params,
             operator, purpose, data_scope="course", external_permission=False,
             policy_reference=None, max_retries=3, retrieved_ids=None, env_path=Path(".env")):
    if mode not in {"live", "replay"} or data_scope not in {"course", "synthetic"}:
        raise GenerationError("invalid mode or data scope")
    if mode == "live" and data_scope == "course" and not (external_permission is True and isinstance(policy_reference, str) and policy_reference.strip()):
        raise GenerationError("external course-data permission is not confirmed")
    if model != MODEL:
        raise GenerationError("model must match the authorized NVIDIA model")
    if not isinstance(operator, str) or not operator.strip() or not isinstance(purpose, str) or not purpose.strip():
        raise GenerationError("operator and purpose required")
    if type(max_retries) is not int or not 0 <= max_retries <= 3:
        raise GenerationError("max_retries must be between 0 and 3")
    required_params = {"temperature": 0, "seed": 42, "reasoning_effort": "low", "stream": False}
    if (not isinstance(params, dict) or type(params.get("temperature")) not in {int, float}
            or params.get("temperature") != 0 or type(params.get("seed")) is not int or params.get("seed") != 42
            or params.get("reasoning_effort") != "low" or params.get("stream") is not False):
        raise GenerationError("authorized generation settings required")
    if set(params) - {*required_params, "max_tokens"}:
        raise GenerationError("unsupported generation parameter")
    if "max_tokens" in params and (type(params["max_tokens"]) is not int or params["max_tokens"] <= 0):
        raise GenerationError("max_tokens must be positive")
    retrieved_ids = retrieved_ids if retrieved_ids is not None else []
    if not isinstance(retrieved_ids, list) or any(not isinstance(item, str) or not item for item in retrieved_ids):
        raise GenerationError("invalid retrieved_ids")
    retrieved_ids = sorted(set(retrieved_ids))
    request = {"prompt": prompt, "model": model, "base_url": BASE_URL, "params": params,
               "schema": response_model.model_json_schema(), "purpose": purpose,
               "data_scope": data_scope, "retrieved_ids": retrieved_ids}
    request_text = canonical(request)
    prompt_hash = digest(request_text)
    cache_path = Path(cache_dir) / f"{prompt_hash}.json"
    log_path = Path(output_dir) / "generation_log.jsonl"
    if mode == "replay":
        if not cache_path.is_file():
            raise GenerationError(f"missing cache prompt_sha256={prompt_hash}")
        try:
            envelope = json.loads(cache_path.read_text(encoding="utf-8"))
            if not isinstance(envelope, dict):
                raise ValueError("cache mapping required")
            checksum = envelope.pop("cache_sha256")
            metadata = envelope["metadata"]
            if not isinstance(metadata, dict) or not isinstance(envelope["response"], str):
                raise ValueError("cache metadata and response types")
            if (checksum != digest(canonical(envelope)) or envelope["request"] != request
                    or envelope["origin"] != "nvidia_live" or metadata["prompt_sha256"] != prompt_hash
                    or metadata["response_sha256"] != digest(envelope["response"])
                    or metadata["mode"] != "live" or not metadata["call_id"]):
                raise ValueError("cache integrity")
            parsed = response_model.model_validate_json(envelope["response"])
        except (OSError, ValueError, KeyError, TypeError, ValidationError):
            raise GenerationError(f"cache integrity error prompt_sha256={prompt_hash}") from None
        append_record(log_path, {**metadata, "mode": "replay", "replay_operator": operator})
        return parsed, {**metadata, "mode": "replay"}
    if cache_path.exists():
        raise GenerationError(f"cache exists; use a separate cache directory prompt_sha256={prompt_hash}")
    key = load_api_key(env_path)
    if key in request_text or redact(request_text) != request_text:
        raise GenerationError("credential-like content in request")
    schema_failures = 0
    for attempt in range(max_retries + 1):
        metadata = {"call_id": "CALL-" + uuid.uuid4().hex, "prompt_sha256": prompt_hash,
                    "retrieved_ids": retrieved_ids, "response_sha256": None, "mode": "live",
                    "operator": operator, "purpose": purpose, "model": model,
                    "params": params, "data_scope": data_scope, "attempt": attempt + 1,
                    "schema_failures": schema_failures, "model_version": None, "usage": None,
                    "origin": "nvidia_live"}
        client = None
        try:
            client = _client(api_key=key, base_url=BASE_URL, max_retries=0, timeout=600)
            response = client.chat.completions.create(
                model=model, messages=[{"role": "user", "content": canonical(prompt)}], **params,
                response_format={"type": "json_schema", "json_schema": {
                    "name": response_model.__name__, "schema": request["schema"], "strict": True}})
            raw = response.choices[0].message.content
            if not isinstance(raw, str):
                raw = ""
            metadata["response_sha256"] = digest(raw)
            metadata["model_version"] = getattr(response, "model", None)
            metadata["system_fingerprint"] = getattr(response, "system_fingerprint", None)
            usage = getattr(response, "usage", None)
            if usage is not None:
                metadata["usage"] = {name: getattr(usage, name, None) for name in ("prompt_tokens", "completion_tokens", "total_tokens")}
            safe_raw = redact(raw, key)
            try:
                decoded = json.loads(raw, object_pairs_hook=list)
                safe_decoded = redact(decoded, key)
                if safe_raw != raw or canonical(safe_decoded) != canonical(decoded):
                    safe_raw = canonical(safe_decoded)
                    raise ValueError("credential-like content in response")
                parsed = response_model.model_validate_json(raw)
            except (ValidationError, ValueError) as exc:
                schema_failures += 1
                metadata.update(status="schema_error", schema_failures=schema_failures)
                detail = exc.errors(include_input=False, include_context=False) if isinstance(exc, ValidationError) else [{"type": "json_invalid" if isinstance(exc, json.JSONDecodeError) else "credential_content"}]
                append_record(Path(output_dir) / "rejected_responses.jsonl", {**metadata, "error_type": "format_error", "response": safe_raw, "errors": detail}, key)
                append_record(log_path, metadata, key)
                if attempt < max_retries:
                    continue
                raise GenerationError(f"response schema rejected prompt_sha256={prompt_hash}") from None
            metadata.update(status="success", schema_failures=schema_failures)
            envelope = {"origin": "nvidia_live", "request": request, "response": raw, "metadata": redact(metadata, key)}
            envelope["cache_sha256"] = digest(canonical(envelope))
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            try:
                with cache_path.open("x", encoding="utf-8", newline="\n") as stream:
                    stream.write(canonical(envelope) + "\n")
            except FileExistsError:
                raise GenerationError("cache exists; original response preserved") from None
            append_record(log_path, metadata, key)
            return parsed, redact(metadata, key)
        except GenerationError:
            raise
        except Exception as exc:
            status = getattr(exc, "status_code", None)
            status = status if type(status) is int else None
            delay = retry_delay(exc) if status in {429, 500, 502, 503, 504} else None
            metadata.update(status="api_error", error_class=type(exc).__name__, status_code=status, retry_after_seconds=delay)
            append_record(log_path, metadata, key)
            if attempt < max_retries and delay is not None and delay <= 10:
                time.sleep(delay)
                continue
            raise GenerationError(f"NVIDIA API failure status={status} prompt_sha256={prompt_hash}") from None
        finally:
            if client is not None:
                try:
                    client.close()
                except Exception:
                    pass
