import argparse
from collections import Counter
import json
from pathlib import Path
import sys

import yaml

from avagent.llm import BASE_URL, MODEL, GenerationError, append_record, generate
from avagent.schemas import Architecture
from avspec.files import read_jsonl, write_json
from avspec.search import rank_queries


def build_prompt(index, requirements_path, top_k):
    chunks = read_jsonl(Path(index) / "chunks.jsonl")
    requirements = read_jsonl(Path(requirements_path))
    if not requirements or len({r["id"] for r in requirements}) != len(requirements):
        raise ValueError("nonempty unique requirements required")
    ranked = rank_queries(chunks, [r["text"] for r in sorted(requirements, key=lambda r: r["id"])], top_k)
    selected = {match["chunk_id"] for matches in ranked for match in matches}
    selected.update(c["chunk_id"] for c in chunks if c["kind"] == "msg")
    evidence = sorted((c for c in chunks if c["chunk_id"] in selected), key=lambda c: c["chunk_id"])
    prompt = {"task": "Propose a LOGICAL SOFTWARE architecture using only the supplied evidence. Components are software groups of functions, NOT hardware nodes, sensors or processors. Do not resolve conflicting safety values. Use FN-001 and LC-001 style stable sequential IDs. Use call_id placeholder; the runner replaces it. req_ids must use only allowed_requirement_ids. For BOTH functions AND components, evidence_chunks MUST contain requirement_evidence[req_id] for EVERY req_id in that SAME element. A message, sensor or cpu chunk does NOT provide evidence for any requirement ID: include the con:/sys:/srs: requirement chunks explicitly even if you also cite hardware/message chunks. evidence_chunks uses EXACT chunk_id strings including prefixes, never bare ref IDs. A component's req_ids should be supported by its grouped functions, and its evidence_chunks must include the corresponding requirement chunks again. Components reference valid generated functions; links connect generated components and use only allowed_message_ids. Return every required schema field, without Markdown.",
              "allowed_requirement_ids": sorted(r["id"] for r in requirements),
              "requirement_evidence": {c["ref_id"]: c["chunk_id"] for c in evidence if c["kind"] in {"con", "sys", "srs"}},
              "allowed_message_ids": sorted(c["ref_id"] for c in evidence if c["kind"] == "msg"),
              "evidence": evidence}
    return prompt, [c["chunk_id"] for c in evidence]


def filter_architecture(value, *, requirements, chunks, retrieved_ids, message_ids, call_id):
    rejected = []
    result = {"functions": [], "components": [], "links": []}
    rows = value.model_dump(by_alias=True)
    counts = Counter(row["id"] for kind in ("functions", "components") for row in rows[kind])
    for kind in ("functions", "components"):
        function_ids = {row["id"] for row in result["functions"]}
        for row in rows[kind]:
            reasons = []
            if counts[row["id"]] != 1:
                reasons.append("duplicate_id")
            if not set(row["req_ids"]) <= requirements:
                reasons.append("unknown_requirement")
            if not set(row["evidence_chunks"]) <= set(retrieved_ids):
                reasons.append("evidence_not_retrieved")
            if not set(row["evidence_chunks"]) <= chunks.keys():
                reasons.append("unknown_evidence")
            cited = {chunks.get(chunk_id) for chunk_id in row["evidence_chunks"]}
            if not set(row["req_ids"]) <= cited:
                reasons.append("requirement_not_in_evidence")
            if kind == "components":
                if not set(row["function_ids"]) <= function_ids:
                    reasons.append("invalid_function_reference")
                if not set(row["message_ids"]) <= message_ids:
                    reasons.append("unknown_message")
            row["call_id"] = call_id
            if reasons:
                rejected.append({"artifact_id": row["id"], "artifact_type": kind[:-1], "call_id": call_id,
                                 "error_type": "inference_error", "reasons": reasons, "artifact": row})
            else:
                for key in ("req_ids", "evidence_chunks", "function_ids", "message_ids"):
                    if key in row:
                        row[key] = sorted(set(row[key]))
                result[kind].append(row)
        result[kind].sort(key=lambda row: row["id"])
    component_ids = {row["id"] for row in result["components"]}
    seen_links = set()
    for row in rows["links"]:
        signature = (row["from"], row["to"], row["message_id"])
        reasons = []
        if row["from"] not in component_ids or row["to"] not in component_ids:
            reasons.append("invalid_component_reference")
        if row["message_id"] not in message_ids:
            reasons.append("unknown_message")
        if signature in seen_links:
            reasons.append("duplicate_link")
        seen_links.add(signature)
        if reasons:
            rejected.append({"artifact_type": "link", "call_id": call_id, "error_type": "inference_error", "reasons": reasons, "artifact": row})
        else:
            result["links"].append(row)
    result["links"].sort(key=lambda row: (row["from"], row["to"], row["message_id"]))
    return result, rejected


def main(argv=None):
    parser = argparse.ArgumentParser(description="Generate or replay a cited logical architecture")
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--index", required=True, type=Path)
    parser.add_argument("--llm", required=True, choices=("live", "replay"))
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--cache-dir", default=Path("llm_cache"), type=Path)
    args = parser.parse_args(argv)
    try:
        config = yaml.safe_load(args.config.read_text(encoding="utf-8"))
        if not isinstance(config, dict) or config.get("provider") != "nvidia" or config.get("model") != MODEL or config.get("base_url") != BASE_URL:
            raise GenerationError("authorized NVIDIA configuration required")
        if args.llm == "live" and not (config.get("external_permission") is True and isinstance(config.get("policy_reference"), str) and config["policy_reference"].strip()):
            raise GenerationError("external course-data permission is not confirmed")
        requirements_path = Path(config.get("requirements", "outputs/spec/requirements.jsonl"))
        top_k = config.get("retrieval", {}).get("top_k", 5)
        if type(top_k) is not int or top_k <= 0:
            raise GenerationError("retrieval.top_k must be positive")
        if args.llm == "live" and (args.output / "architecture.json").exists():
            raise GenerationError("architecture exists; use a separate output directory")
        prompt, retrieved = build_prompt(args.index, requirements_path, top_k)
        value, metadata = generate(prompt, Architecture, mode=args.llm, cache_dir=args.cache_dir, output_dir=args.output,
                                   model=config["model"], params=config["params"], operator=config["operator"],
                                   purpose="logical_architecture", data_scope="course", retrieved_ids=retrieved,
                                   external_permission=config.get("external_permission", False),
                                   policy_reference=config.get("policy_reference"), max_retries=config.get("max_retries", 3))
        chunks = read_jsonl(args.index / "chunks.jsonl")
        result, rejected = filter_architecture(value,
            requirements={r["id"] for r in read_jsonl(requirements_path)},
            chunks={c["chunk_id"]: c["ref_id"] for c in chunks}, retrieved_ids=retrieved,
            message_ids={c["ref_id"] for c in chunks if c["kind"] == "msg"}, call_id=metadata["call_id"])
        for item in rejected:
            append_record(args.output / "rejected_elements.jsonl", item)
        if not result["functions"] or not result["components"]:
            raise GenerationError("no valid architecture remains after citation and reference validation")
        args.output.mkdir(parents=True, exist_ok=True)
        write_json(args.output / "architecture.json", result)
    except (OSError, ValueError, KeyError, TypeError, yaml.YAMLError) as exc:
        message = str(exc) if isinstance(exc, GenerationError) else type(exc).__name__
        print(f"[Fail] arch: {message}", file=sys.stderr)
        return 1
    print(f"[Pass] functions={len(result['functions'])} components={len(result['components'])} links={len(result['links'])} rejected={len(rejected)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
