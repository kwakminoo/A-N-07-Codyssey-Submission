import argparse
from collections import Counter, defaultdict
from pathlib import Path
import sys

import yaml

from avagent.llm import GenerationError, append_record, generate
from avagent.stage_common import generation_kwargs, inputs, load_config, parse_expression
from avagent.stage_schemas import StateModel
from avspec.files import write_json

STATES = {"PAD", "BOOST", "COAST", "APOGEE", "DESCENT", "RECOVERY", "SAFE"}


def check_model(model, requirements, *, chunks=None, retrieved_ids=None):
    model = StateModel.model_validate(model).model_dump(by_alias=True)
    reqs = {row["id"]: row for row in requirements}
    states = {row["id"]: row for row in model["states"]}
    ids = [row["id"] for row in model["transitions"]]
    duplicates = sorted(identity for identity, count in Counter(ids).items() if count > 1)
    invalid_states = sorted(set(states) ^ STATES)
    flags = sorted(row["id"] for row in model["states"] if row["terminal"] != (row["id"] == "RECOVERY") or row["safety"] != (row["id"] == "SAFE"))
    edges = defaultdict(set)
    signatures = defaultdict(list)
    without_req, safety_unmarked, citation_errors, invalid_transitions, invalid_expressions = [], [], [], [], []
    covered = set()
    for row in model["transitions"]:
        identity = row["id"]
        if row["from"] not in states or row["to"] not in states:
            invalid_transitions.append(identity)
        else:
            edges[row["from"]].add(row["to"])
        signatures[(row["from"], row["event"], row["guard"])].append(identity)
        req_ids = set(row["req_ids"])
        if not req_ids or not req_ids <= reqs.keys():
            without_req.append(identity)
        covered.update(req_ids & reqs.keys())
        reasons = []
        if len(req_ids) != len(row["req_ids"]):
            reasons.append("duplicate_requirement")
        if chunks is not None:
            if not set(row["evidence_chunks"]) <= chunks.keys():
                reasons.append("unknown_evidence")
            if not req_ids <= {chunks.get(chunk) for chunk in row["evidence_chunks"]}:
                reasons.append("requirement_not_in_evidence")
        if retrieved_ids is not None and not set(row["evidence_chunks"]) <= set(retrieved_ids):
            reasons.append("evidence_not_retrieved")
        if reasons:
            citation_errors.append({"artifact_id": identity, "reasons": reasons})
        try:
            parse_expression(row["guard"], "guard")
            actions = parse_expression(row["action"], "action")
        except ValueError:
            invalid_expressions.append(identity)
            actions = []
        emits_pyro = any(action.get("emit") == "PYRO_CMD" for action in actions)
        if (states.get(row["to"], {}).get("safety") or emits_pyro) and not row["safety_critical"]:
            safety_unmarked.append(identity)
    reachable, pending = set(), [model["initial_state"]]
    while pending:
        current = pending.pop()
        if current in states and current not in reachable:
            reachable.add(current)
            pending.extend(edges[current] - reachable)
    unreachable = sorted(set(states) - reachable)
    dead_ends = sorted(identity for identity, state in states.items() if not state["terminal"] and not edges[identity])
    nondeterministic = [sorted(group) for _, group in sorted(signatures.items()) if len(group) > 1]
    state_reqs = {row["id"] for row in requirements if row.get("type") == "state"}
    return {"unreachable_states": unreachable, "dead_ends": dead_ends, "nondeterministic_pairs": nondeterministic,
            "transitions_without_req": sorted(set(without_req)), "safety_unmarked": sorted(set(safety_unmarked)),
            "state_requirements_covered": len(covered & state_reqs), "state_requirements_total": len(state_reqs),
            "passed": not any((unreachable, dead_ends, nondeterministic, without_req)),
            "invalid_state_set": invalid_states, "duplicate_state_ids": len(states) != len(model["states"]),
            "invalid_state_flags": flags, "duplicate_transition_ids": duplicates,
            "invalid_transition_states": sorted(set(invalid_transitions)), "invalid_expressions": sorted(set(invalid_expressions)),
            "citation_errors": citation_errors, "citation_check": "checked" if chunks is not None and retrieved_ids is not None else "partial_without_chunk_context"}


def main(argv=None):
    parser = argparse.ArgumentParser(description="Generate or replay a cited state transition model")
    for name in ("config", "arch", "spec", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--llm", choices=("live", "replay"), required=True)
    parser.add_argument("--cache-dir", type=Path, default=Path("llm_cache"))
    parser.add_argument("--index", type=Path, default=Path("outputs/index"))
    parser.add_argument("--policy", type=Path)
    args = parser.parse_args(argv)
    try:
        config, policy = load_config(args.config, "statemodel", args.llm, args.policy)
        if args.llm == "live" and (args.output / "state_model.json").exists():
            raise GenerationError("state model exists; use a separate output directory")
        reqs, arch, interfaces, hardware, base, retrieved, chunks = inputs(args.spec, args.arch, config, args.index)
        prompt = {"task": "Propose only an educational cited state model. Use exactly PAD/BOOST/COAST/APOGEE/DESCENT/RECOVERY/SAFE; only RECOVERY terminal, SAFE safety. Preserve supplied approved conflict choices; never choose pending safety values. Each transition must cite real req_ids and their exact retrieved requirement chunks. guard/action are JSON strings, not Python code. guard encodes boolean or op/args expression using approved JSON DSL; action encodes a list of emit/payload or set/value records. Mark transitions into SAFE or emitting PYRO_CMD safety_critical. call_id is a placeholder replaced by the runner.",
                  "logical_architecture": arch, "interfaces": interfaces, "hardware": hardware, "evidence": base["evidence"],
                  "requirement_evidence": base["requirement_evidence"], "approved_constraints": policy.get("constraints", {})}
        proposal, metadata = generate(prompt, StateModel, **generation_kwargs(config, policy, args, retrieved, "state_transition_model"))
        model = proposal.model_dump(by_alias=True)
        for row in model["transitions"]:
            row["call_id"] = metadata["call_id"]
        report = check_model(model, reqs, chunks=chunks, retrieved_ids=retrieved)
        rejected_ids = {row["artifact_id"] for row in report["citation_errors"]} | set(report["transitions_without_req"])
        if rejected_ids:
            for row in model["transitions"]:
                if row["id"] in rejected_ids:
                    reasons = [reason for error in report["citation_errors"] if error["artifact_id"] == row["id"] for reason in error["reasons"]]
                    if row["id"] in report["transitions_without_req"]:
                        reasons.append("unknown_or_empty_requirement")
                    append_record(args.output / "rejected_elements.jsonl", {"artifact_id": row["id"], "artifact_type": "transition", "call_id": metadata["call_id"], "error_type": "inference_error", "reasons": reasons, "artifact": row})
            model["transitions"] = [row for row in model["transitions"] if row["id"] not in rejected_ids]
            report = check_model(model, reqs, chunks=chunks, retrieved_ids=retrieved)
        model["states"].sort(key=lambda row: row["id"])
        model["transitions"].sort(key=lambda row: row["id"])
        for row in model["transitions"]:
            row["req_ids"] = sorted(set(row["req_ids"]))
            row["evidence_chunks"] = sorted(set(row["evidence_chunks"]))
        args.output.mkdir(parents=True, exist_ok=True)
        write_json(args.output / "state_model.json", model)
        write_json(args.output / "model_check.json", report)
        failures = (not report["passed"] or report["safety_unmarked"] or report["invalid_state_set"] or report["invalid_state_flags"]
                    or report["duplicate_state_ids"] or report["duplicate_transition_ids"] or report["invalid_transition_states"] or report["invalid_expressions"]
                    or report["state_requirements_total"] != 10 or report["state_requirements_covered"] < 9)
        if failures:
            raise GenerationError("state model checks failed; diagnostic outputs preserved")
    except (OSError, ValueError, KeyError, TypeError, yaml.YAMLError) as exc:
        message = str(exc) if isinstance(exc, GenerationError) else type(exc).__name__
        print(f"[Fail] statemodel: {message}", file=sys.stderr)
        return 1
    print(f"[Pass] states={len(model['states'])} transitions={len(model['transitions'])} state_requirements={report['state_requirements_covered']}/{report['state_requirements_total']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
