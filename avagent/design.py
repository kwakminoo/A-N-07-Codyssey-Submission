import argparse
from collections import Counter
from pathlib import Path
import sys

import yaml

from avagent.llm import GenerationError, append_record, generate
from avagent.stage_common import generation_kwargs, inputs, load_config
from avagent.stage_schemas import DesignProposal, MessageFlow, PhysicalArch
from avspec.files import write_json


def hardware_nodes(hardware):
    result = {hardware["processor"]["processor_id"]: "processor"}
    for key, field, kind in (("sensors", "sensor_id", "sensor"), ("actuators", "actuator_id", "actuator"), ("radios", "radio_id", "radio")):
        for row in hardware.get(key, []):
            if row[field] in result:
                raise ValueError("duplicate hardware node")
            result[row[field]] = kind
    return result


def validate_design(physical, flow, arch, interfaces, hardware):
    physical = PhysicalArch.model_validate(physical).model_dump()
    flow = MessageFlow.model_validate(flow).model_dump()
    nodes = {row["id"]: row["kind"] for row in physical["nodes"]}
    if len(nodes) != len(physical["nodes"]) or nodes != hardware_nodes(hardware):
        raise ValueError("physical nodes must exactly match provided hardware")
    modules = {row["id"]: row for row in physical["modules"]}
    if not modules or len(modules) != len(physical["modules"]):
        raise ValueError("unique nonempty modules required")
    component_ids = {row["id"] for row in arch["components"]}
    for module in modules.values():
        if module["node_id"] not in nodes or not set(module["component_ids"]) <= component_ids:
            raise ValueError("invalid module node or logical component reference")
        if len(set(module["component_ids"])) != len(module["component_ids"]):
            raise ValueError("duplicate component reference in module")
    expected = {row["message_id"]: row for row in interfaces["messages"]}
    counts = Counter(row["message_id"] for row in flow["messages"])
    if set(counts) != set(expected) or any(count != 1 for count in counts.values()):
        raise ValueError("every specified message must occur exactly once")
    for message in flow["messages"]:
        consumers = message["consumer_modules"]
        if (message["producer_module"] not in modules or not consumers
                or not set(consumers) <= modules.keys() or len(set(consumers)) != len(consumers)):
            raise ValueError("one valid producer and nonempty unique valid consumers required")
        if message["period_ms"] != expected[message["message_id"]]["period_ms"]:
            raise ValueError("message period differs from interface specification")
        producer_node = modules[message["producer_module"]]["node_id"]
        expected_producer = "RADIO" if message["message_id"] == "GND_CMD" else expected[message["message_id"]]["producer"]
        if producer_node != expected_producer:
            raise ValueError("producer module node differs from interface source")
        if not {modules[consumer]["node_id"] for consumer in consumers} <= set(expected[message["message_id"]]["consumers"]):
            raise ValueError("consumer module node differs from interface destination")
        if message["message_id"] == "GND_CMD" and nodes[producer_node] != "radio":
            raise ValueError("GND_CMD producer must be a RADIO receive module")
    return physical, flow


def main(argv=None):
    parser = argparse.ArgumentParser(description="Generate or replay physical architecture and message flow")
    for name in ("config", "arch", "spec", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--llm", choices=("live", "replay"), required=True)
    parser.add_argument("--cache-dir", type=Path, default=Path("llm_cache"))
    parser.add_argument("--index", type=Path, default=Path("outputs/index"))
    parser.add_argument("--policy", type=Path)
    args = parser.parse_args(argv)
    try:
        config, policy = load_config(args.config, "design", args.llm, args.policy)
        if args.llm == "live" and any((args.output / name).exists() for name in ("physical_arch.json", "message_flow.json")):
            raise GenerationError("design exists; use a separate output directory")
        _, arch, interfaces, hardware, base, retrieved, _ = inputs(args.spec, args.arch, config, args.index)
        prompt = {"task": "Propose physical modules and message flow using only supplied educational evidence and approved design constraints. Preserve every hardware node and every interface message exactly once. Use one producer and at least one consumer module, exact period_ms, and a RADIO receive module for GND_CMD. Do not choose unresolved safety thresholds. call_id is a placeholder replaced by the runner.",
                  "logical_architecture": arch, "interfaces": interfaces, "hardware": hardware,
                  "evidence": base["evidence"], "approved_constraints": policy.get("constraints", {})}
        proposal, metadata = generate(prompt, DesignProposal, **generation_kwargs(config, policy, args, retrieved, "physical_architecture_message_flow"))
        value = proposal.model_dump()
        for row in value["message_flow"]["messages"]:
            row["call_id"] = metadata["call_id"]
        try:
            physical, flow = validate_design(value["physical_arch"], value["message_flow"], arch, interfaces, hardware)
        except ValueError as exc:
            append_record(args.output / "rejected_elements.jsonl", {"artifact_type": "design", "artifact_id": metadata["call_id"], "call_id": metadata["call_id"], "error_type": "inference_error", "reasons": [str(exc)], "artifact": value})
            raise GenerationError("design relationship validation failed; rejection preserved") from exc
        physical["nodes"].sort(key=lambda row: row["id"])
        physical["modules"].sort(key=lambda row: row["id"])
        for row in physical["modules"]:
            row["component_ids"].sort()
        flow["messages"].sort(key=lambda row: row["message_id"])
        for row in flow["messages"]:
            row["consumer_modules"].sort()
        args.output.mkdir(parents=True, exist_ok=True)
        write_json(args.output / "physical_arch.json", physical)
        write_json(args.output / "message_flow.json", flow)
    except (OSError, ValueError, KeyError, TypeError, yaml.YAMLError) as exc:
        message = str(exc) if isinstance(exc, GenerationError) else type(exc).__name__
        print(f"[Fail] design: {message}", file=sys.stderr)
        return 1
    print(f"[Pass] nodes={len(physical['nodes'])} modules={len(physical['modules'])} messages={len(flow['messages'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
