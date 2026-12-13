import argparse
import hashlib
from importlib.metadata import version
import json
from pathlib import Path
import sys
from typing import Literal

from pydantic import BaseModel, ConfigDict

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from avagent.llm import generate


class SyntheticCount(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    label: Literal["synthetic"]
    total: int


def probe(output, work_dir):
    output, work_dir = output.resolve(), work_dir.resolve()
    if output.exists() or work_dir.exists():
        raise ValueError("Use a new output and work directory to preserve previous evidence")
    settings = {"temperature": 0, "seed": 42, "reasoning_effort": "low", "stream": False, "max_tokens": 2048}
    report = {"scope": "unrelated_synthetic", "model": "nvidia/nemotron-3.5-super-vl-120b-a12b",
              "base_url": "https://integrate.api.nvidia.com/v1", "sdk": version("openai"),
              "settings_requested": settings, "json_schema_requested": True, "strict_requested": True,
              "course_data_transmitted": False, "billing_settings_changed": False,
              "official_arch_live_runs": 0, "model_access": "not_verified", "schema_valid": False}
    prompt = {"task": "Count two blue cubes and three red cubes. Return total and label synthetic.",
              "data_classification": "unrelated_synthetic"}
    try:
        result, metadata = generate(prompt, SyntheticCount, mode="live", cache_dir=work_dir / "cache",
                                    output_dir=work_dir / "logs", model=report["model"], params=settings,
                                    operator="Codex", purpose="synthetic_probe", data_scope="synthetic",
                                    max_retries=0, retrieved_ids=[], env_path=ROOT / ".env")
    except Exception as exc:
        report.update(status="failed", error_type=type(exc).__name__)
    else:
        report.update(status="passed" if result.total == 5 else "semantic_failure", model_access="call_succeeded",
                      schema_valid=True, total_matches=result.total == 5, settings_accepted_by_api=True)
        report["validated_response_sha256"] = hashlib.sha256(result.model_dump_json().encode()).hexdigest()
        report["model_version"] = metadata.get("model_version")
        report["usage"] = metadata.get("usage")
        report["call_id"] = metadata.get("call_id")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(report, ensure_ascii=False))
    return 0 if report["status"] == "passed" else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Probe only unrelated synthetic data through the single NVIDIA boundary")
    parser.add_argument("--output", type=Path, default=ROOT / "outputs/phase2_nvidia/synthetic_probe.json")
    parser.add_argument("--work-dir", type=Path, default=ROOT / ".local/phase2_nvidia/synthetic_probe")
    args = parser.parse_args()
    try:
        raise SystemExit(probe(args.output, args.work_dir))
    except (OSError, ValueError) as exc:
        parser.exit(1, f"probe failed: {type(exc).__name__}\n")
