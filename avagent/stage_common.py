import json
from pathlib import Path

import yaml

from avagent.arch import build_prompt
from avagent.llm import BASE_URL, MODEL, GenerationError
from avspec.files import read_jsonl
from avtrace.common import architecture, requirements, source_documents


def load_config(path, stage, mode, policy_path=None):
    config = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    if not isinstance(config, dict) or config.get("provider") != "nvidia" or config.get("model") != MODEL or config.get("base_url") != BASE_URL:
        raise GenerationError("authorized NVIDIA configuration required")
    policy_path = Path(policy_path or config.get("generation_policy", "configs/generation_policy.yaml"))
    policy = yaml.safe_load(policy_path.read_text(encoding="utf-8"))
    stages = policy.get("stages", {}) if isinstance(policy, dict) else {}
    if not isinstance(stages, dict):
        raise GenerationError("stages policy mapping required")
    stage_policy = stages.get(stage, {})
    if not isinstance(stage_policy, dict):
        raise GenerationError("stage policy mapping required")
    if mode == "live":
        if (not isinstance(policy, dict) or policy.get("status") != "approved"
                or not isinstance(policy.get("approved_by"), str) or not policy["approved_by"].strip()
                or not isinstance(stage_policy, dict) or stage_policy.get("decisions_approved") is not True
                or stage_policy.get("external_permission") is not True):
            raise GenerationError(f"{stage} decisions and stage-specific external permission are pending")
        reference = stage_policy.get("policy_reference")
        if not isinstance(reference, str) or not reference.strip() or not Path(reference).is_file():
            raise GenerationError("stage-specific policy_reference document required")
    return config, stage_policy


def inputs(spec, arch, config, index):
    reqs = requirements(spec)
    logical = architecture(arch)
    interfaces, hardware = source_documents(spec)
    retrieval = config.get("retrieval", {})
    if not isinstance(retrieval, dict):
        raise GenerationError("retrieval configuration mapping required")
    top_k = retrieval.get("top_k", 5)
    if type(top_k) is not int or top_k <= 0:
        raise GenerationError("retrieval.top_k must be positive")
    base, retrieved = build_prompt(index, Path(spec) / "requirements.jsonl", top_k)
    chunks = {row["chunk_id"]: row["ref_id"] for row in read_jsonl(Path(index) / "chunks.jsonl")}
    return reqs, logical, interfaces, hardware, base, retrieved, chunks


def generation_kwargs(config, stage_policy, args, retrieved, purpose):
    return dict(mode=args.llm, cache_dir=args.cache_dir, output_dir=args.output,
                model=config["model"], params=config["params"], operator=config["operator"],
                purpose=purpose, data_scope="course", retrieved_ids=retrieved,
                external_permission=stage_policy.get("external_permission", False),
                policy_reference=stage_policy.get("policy_reference"), max_retries=config.get("max_retries", 3))


def parse_expression(text, kind):
    value = json.loads(text)
    if kind == "guard" and not isinstance(value, (bool, dict)):
        raise ValueError("guard must encode a JSON boolean or expression object")
    if kind == "action" and (not isinstance(value, list) or any(not isinstance(item, dict) for item in value)):
        raise ValueError("action must encode a JSON list of action objects")
    return value
