import argparse
import itertools
import json
from pathlib import Path
import re
import sys

import yaml

from avspec.files import write_json
from avtrace.build import build_matrix
from avtrace.common import architecture, policy, policy_metadata, requirements, source_documents

NUMBER = r"-?\d+(?:\.\d+)?"
ID = re.compile(r"\b(?:CON|SYS|SRS|FN|LC|TR)-[A-Za-z0-9_-]+\b")


def numeric_values(text):
    return {float(v) for v in re.findall(r"(?<![\w^])(" + NUMBER + r")", ID.sub("", text))}


def field_tail(text, field, fields=(), start=0):
    match = re.compile(r"\b" + re.escape(field) + r"\b").search(text, start)
    if not match:
        return None
    rest = text[match.end():]
    ends = [len(rest)]
    named = "|".join(re.escape(name) for name in fields)
    if named:
        next_field = re.search(r"\b(?:" + named + r")\b", rest)
        if next_field:
            ends.append(next_field.start())
    boundary = re.search(r"[;,\n!?]|\.(?!\d)", rest)
    if boundary:
        ends.append(boundary.start())
    clause = re.search(r"(?:이고|이며|하고|하며|하지만|그러나)\s", rest)
    if clause:
        ends.append(clause.end())
    return rest[:min(ends)], match.end()


def threshold(row, field, fields=(), allow_values=False, start=0):
    # ponytail: literal named-field extraction leaves semantic equivalence to human review.
    text = ID.sub("", row["text"])
    scoped = field_tail(text, field, fields, start)
    if not scoped:
        return None
    rest, offset = scoped
    number = re.search(r"(?<![\w^])(" + NUMBER + r")", rest)
    if not number or "연속" in rest[:number.start()] or re.search(r"\b(?:samples?|consecutive)\b", rest[:number.start()], re.I):
        return None
    if not allow_values and not re.search(r"이상|이하|미만|초과|기준|threshold|[<>=]|\d\s*(?:이고|이면|일 때)", rest, re.I):
        return None
    if allow_values and not re.search(r"이상|이하|미만|초과|기준|threshold|[<>=]", rest, re.I) and re.search(r"[A-Za-z가-힣]", re.sub(r"기준값|은|는|가|이", "", rest[:number.start()])):
        return None
    if re.search(r"직전|차이|difference|delta", rest[:number.start()], re.I):
        context = "delta"
    else:
        context = "absolute"
    unit = re.match(r"\s*([A-Za-z°][A-Za-z0-9/²³^]*)", rest[number.end():])
    observed_unit = unit.group(1) if unit else ""
    if observed_unit.lower() in {"and", "or", "for", "if", "then", "when", "else", "is", "sample", "samples"}:
        observed_unit = ""
    operator = "threshold"
    for pattern, value in ((r">=|이상", "ge"), (r"<=|이하", "le"), (r"(?<![<>=])>(?!=)|초과", "gt"), (r"(?<![<>=])<(?!=)|미만", "lt"), (r"==|(?<![<>=])=(?!=)|\d\s*(?:이고|이면|일 때)", "eq")):
        if re.search(pattern, rest):
            operator = value
            break
    prefix = text[:offset]
    state = re.search(r"([A-Z][A-Z_]*(?:\s*,\s*[A-Z][A-Z_]*)*)\s*상태에서", prefix)
    phases = sorted(set(re.findall(r"[A-Z][A-Z_]*", state.group(1)))) if state else []
    if not phases and row.get("phase", "ALL") != "ALL":
        phases = [row["phase"]]
    condition = "unarmed" if re.search(r"비무장|unarmed|disarmed", prefix, re.I) else "armed" if re.search(r"무장되어|\barmed\b", prefix, re.I) else ""
    return {"value": float(number.group(1)), "unit": observed_unit, "context": context,
            "operator": operator, "phases": phases, "condition": condition,
            "number_span": (offset + number.start(1), offset + number.end(1))}


def compatible_constraints(left, right, strict_operator=False):
    if left["context"] != right["context"] or left["unit"] != right["unit"]:
        return False
    if left["phases"] and right["phases"] and not set(left["phases"]) & set(right["phases"]):
        return False
    if left["condition"] and right["condition"] and left["condition"] != right["condition"]:
        return False
    if strict_operator:
        return left["operator"] == right["operator"] or "threshold" in {left["operator"], right["operator"]}
    groups = {"ge": "lower", "gt": "lower", "le": "upper", "lt": "upper"}
    a, b = groups.get(left["operator"]), groups.get(right["operator"])
    return not a or not b or a == b


def detect_candidates(rows, interfaces, hardware):
    messages = interfaces.get("messages", [])
    fields = sorted({f["name"] for m in messages for f in m["fields"]})
    constraints = []
    for row in rows:
        if row["level"] == "srs":
            for field in fields:
                found = threshold(row, field, fields)
                if found:
                    constraints.append((row, field, found))
    conflicts = []
    for (left, field_a, a), (right, field_b, b) in itertools.combinations(constraints, 2):
        if field_a != field_b or a["value"] == b["value"] or not compatible_constraints(a, b):
            continue
        conflicts.append({"req_a": left["id"], "req_b": right["id"], "parameter": field_a,
                          "value_a": a["value"], "value_b": b["value"], "comparison_context": a["context"], "unit": a["unit"],
                          "parents": [left["parent"], right["parent"]], "conditions": [{k: v for k, v in claim.items() if k in {"operator", "phases", "condition"}} for claim in (a, b)]})
    parents = {r["parent"] for r in rows if r["parent"]}
    unrefined = sorted(r["id"] for r in rows if r["level"] != "srs" and r["id"] not in parents)
    mismatches = {}

    def mismatch(message, field, source_a, detail):
        key = (message, field)
        value = mismatches.setdefault(key, {"message_id": message, "field": field, "source_a": source_a,
                                           "source_b": "interfaces.yaml", "detail": [], "sources": []})
        value["detail"].append(detail)
        value["sources"].append(source_a)

    for row in rows:
        if row["level"] != "srs" or row["type"] != "interface":
            continue
        text = row["text"]
        for message in messages:
            identity = message["message_id"]
            if not re.search(r"\b" + re.escape(identity) + r"\b", text):
                continue
            period = re.search(r"(" + NUMBER + r")\s*ms\s*(?:주기|period)", text, re.I)
            if period and float(period.group(1)) != message["period_ms"]:
                mismatch(identity, "period_ms", row["id"], f"period_ms {period.group(1)} != {message['period_ms']}")
            for field in message["fields"]:
                name = field["name"]
                scoped = field_tail(text, name, fields)
                if not scoped:
                    continue
                rest, _ = scoped
                unit = re.search(r"(?:은|는|의)?\s*([A-Za-z][A-Za-z0-9/^]*)\s*단위", rest)
                if unit and unit.group(1) != field["unit"]:
                    mismatch(identity, name, row["id"], f"unit {unit.group(1)} != {field['unit']}")
                bounds = re.search(r"(" + NUMBER + r")\s*[A-Za-z/^0-9]*\s*(?:부터|to|~)\s*(" + NUMBER + r")", rest, re.I)
                if bounds:
                    values = [float(bounds.group(1)), float(bounds.group(2))]
                    if values != field["range"]:
                        mismatch(identity, name, row["id"], f"range {values} != {field['range']}")
    for sensor in hardware.get("sensors", []):
        for message in messages:
            if sensor.get("output_message") != message["message_id"]:
                continue
            source = f"hardware.yaml:{sensor['sensor_id']}"
            if sensor["period_ms"] != message["period_ms"]:
                mismatch(message["message_id"], "period_ms", source, f"sensor period_ms {sensor['period_ms']} != {message['period_ms']}")
            for observed in sensor.get("fields", []):
                field = next((f for f in message["fields"] if f["name"] == observed.get("name")), None)
                if field:
                    for key in ("unit", "range"):
                        if key in observed and observed[key] != field[key]:
                            mismatch(message["message_id"], field["name"], source, f"sensor {key} {observed[key]} != {field[key]}")
    for value in mismatches.values():
        value["detail"] = "; ".join(sorted(set(value["detail"])))
        value["sources"] = sorted(set(value["sources"]))
    return sorted(conflicts, key=lambda r: (r["req_a"], r["req_b"], r["parameter"])), unrefined, [mismatches[k] for k in sorted(mismatches)]


def interface_type_advisories(rows, interfaces):
    fields = [field["name"] for message in interfaces.get("messages", []) for field in message["fields"]]
    result = []
    for row in rows:
        if row.get("type") != "interface":
            continue
        for message in interfaces.get("messages", []):
            if not re.search(r"\b" + re.escape(message["message_id"]) + r"\b", row["text"]):
                continue
            for field in message["fields"]:
                scoped = field_tail(row["text"], field["name"], fields)
                if scoped and "정수" in scoped[0] and field["type"] != "int":
                    result.append({"message_id": message["message_id"], "field": field["name"], "source": row["id"], "detail": f"type int != {field['type']}", "official_gate": False})
    return result


def architecture_review(rows, arch):
    functions = {r["id"]: r for r in arch["functions"]}
    components = {r["id"]: r for r in arch["components"]}
    owners = {identity: [] for identity in functions}
    consistency = []
    for component in arch["components"]:
        grouped = set()
        for identity in component.get("function_ids", []):
            if identity in functions:
                owners[identity].append(component["id"])
                grouped.update(functions[identity]["req_ids"])
        cited = set(component["req_ids"])
        if cited != grouped:
            consistency.append({"component_id": component["id"], "component_only_req_ids": sorted(cited - grouped), "functions_only_req_ids": sorted(grouped - cited)})
    link_issues = []
    degrees = {identity: {"incoming": 0, "outgoing": 0} for identity in components}
    for link in arch["links"]:
        for endpoint, direction in (("from", "outgoing"), ("to", "incoming")):
            component = components.get(link.get(endpoint))
            if component:
                degrees[component["id"]][direction] += 1
            if component is None or link.get("message_id") not in component.get("message_ids", []):
                link_issues.append({**link, "endpoint": endpoint, "reason": "message_not_listed_on_component"})
    covered = {identity for row in [*arch["functions"], *arch["components"]] for identity in row["req_ids"]}
    return {"official_gate": False, "decision_status": "advisory", "uncovered_requirement_sources": [r for r in rows if r["level"] == "srs" and r["id"] not in covered],
            "component_requirement_differences": consistency, "link_message_inconsistencies": link_issues,
            "orphan_functions": sorted(k for k, v in owners.items() if not v),
            "multiply_assigned_functions": [{"function_id": k, "component_ids": sorted(v)} for k, v in sorted(owners.items()) if len(v) > 1],
            "complexity": {"functions": len(functions), "components": len(components), "links": len(arch["links"]), "unique_messages": len({r["message_id"] for r in arch["links"]}), "component_degrees": degrees}}


def make_report(spec, arch, model=None, policy_value=None, draft=False):
    rows = requirements(spec)
    interfaces, hardware = source_documents(spec)
    conflicts, unrefined, mismatches = detect_candidates(rows, interfaces, hardware)
    matrix = build_matrix(spec, arch, model=model)
    uncovered = [r["req_id"] for r in matrix if r["status"] == "uncovered"]
    return {"summary": {"requirements": len(matrix), "linked": len(matrix) - len(uncovered), "uncovered": len(uncovered), "unrefined": len(unrefined), "conflicts": len(conflicts), "interface_mismatches": len(mismatches)},
            "uncovered_requirements": uncovered, "unrefined_requirements": unrefined, "conflicts": conflicts, "interface_mismatches": mismatches,
            "interface_type_advisories": interface_type_advisories(rows, interfaces),
            **policy_metadata(policy_value, draft),
            "extraction_rules": ["same explicit technical variable, literal unit, comparable direction/context and overlapping explicit trigger states; parent is evidence, not a required equality", "absolute and relative-delta thresholds are separate; sample counts excluded", "official interface differences are unit/range/period; type differences are separate advisory only; no unit conversion", "direct parent graph for CON/SYS unrefined requirements"],
            "limitations": ["Natural language extraction is conservative, not a general semantic proof", "Only named interface fields, supported literal wording, explicit trigger states and armed/unarmed conditions are extracted", "Unstated or unsupported semantic conditions require review; rule approval does not adopt conflict values or accept generated artifacts"]}


def main(argv=None):
    parser = argparse.ArgumentParser(description="Check trace coverage and approved rules, or explicitly emit draft candidates")
    for name in ("spec", "arch", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--model", type=Path)
    parser.add_argument("--policy", type=Path, default=Path("configs/trace_policy.yaml"))
    parser.add_argument("--draft", action="store_true")
    args = parser.parse_args(argv)
    try:
        rules = policy(args.policy, args.draft)
        report = make_report(args.spec, args.arch, args.model, rules, args.draft)
        quality = architecture_review(requirements(args.spec), architecture(args.arch))
        quality["interface_type_advisories"] = report["interface_type_advisories"]
        args.output.mkdir(parents=True, exist_ok=True)
        write_json(args.output / "trace_report.json", report)
        write_json(args.output / "architecture_review.json", quality)
    except (OSError, ValueError, KeyError, TypeError, yaml.YAMLError) as exc:
        print(f"[Fail] trace check: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print(f"[Pass] decision_status={report['decision_status']} " + " ".join(f"{k}={v}" for k, v in report["summary"].items()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
