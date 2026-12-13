import argparse
from collections import Counter
import csv
import hashlib
import json
import math
from pathlib import Path
import re
import sys

import yaml
from pydantic import ValidationError

from avagent.schemas import Architecture
from avagent.stage_common import parse_expression
from avagent.stage_schemas import StateModel
from avspec.files import read_jsonl, write_json
from avtrace.check import ID, NUMBER, compatible_constraints, detect_candidates, numeric_values, threshold
from avtrace.common import elements, policy, policy_metadata, read_json, requirements, source_documents, write_csv

FIELDS = ("error_id", "artifact_id", "error_type", "evidence", "detected_by", "event_scope", "call_id")
ERROR_TYPES = {"검색 실패", "요구사항 누락", "추론 오류", "형식 오류"}


def adoption_exclusions(conflicts, report):
    adoptions = []
    headers = []
    for line in Path(report).read_text(encoding="utf-8").splitlines():
        if not line.strip().startswith("|"):
            headers = []
            continue
        cells = [cell.strip().strip("`") for cell in line.strip().strip("|").split("|")]
        if "채택 요구사항" in cells and "채택 값" in cells:
            if any(cells.count(name) > 1 for name in ("채택 요구사항", "채택 값", "충돌 요구사항", "변수")):
                raise ValueError("human adoption table has duplicate headers")
            headers = cells
        elif headers:
            if len(cells) != len(headers):
                raise ValueError("human adoption table has an incomplete or malformed row")
            if all(re.fullmatch(r":?-+:?", cell) for cell in cells) or not any(cells):
                continue
            row = dict(zip(headers, cells))
            if not re.fullmatch(NUMBER, row["채택 값"]):
                raise ValueError("human adoption table requires a numeric adopted value")
            choice = (row["채택 요구사항"], float(row["채택 값"]))
            matches = [conflict for conflict in conflicts if choice in {
                (conflict["req_a"], conflict["value_a"]), (conflict["req_b"], conflict["value_b"])}]
            if "충돌 요구사항" in row:
                pair = ID.findall(row["충돌 요구사항"])
                matches = [conflict for conflict in matches if len(pair) == 2 and set(pair) == {conflict["req_a"], conflict["req_b"]}]
            if "변수" in row:
                variable = re.match(r"[A-Za-z_]\w*", row["변수"])
                matches = [conflict for conflict in matches if variable and conflict["parameter"] == variable.group()]
            if not math.isfinite(choice[1]) or not matches:
                raise ValueError("human adoption table contains an unknown requirement or invalid adopted value")
            adoptions.append((choice, matches))
    excluded = {}
    for conflict in conflicts:
        choices = [choice for choice, matches in adoptions if conflict in matches]
        if len(choices) != 1:
            raise ValueError(f"human adoption table incomplete or ambiguous: {conflict['req_a']}/{conflict['req_b']}")
        rejected, value = (conflict["req_b"], conflict["value_b"]) if choices[0][0] == conflict["req_a"] else (conflict["req_a"], conflict["value_a"])
        excluded.setdefault(rejected, []).append((conflict["parameter"], value))
    return excluded


def requirement_numbers(row, exclusions):
    text = ID.sub("", row["text"])
    spans = []
    for field, value in exclusions.get(row["id"], []):
        constraint = threshold({"text": text}, field)
        if constraint and constraint["value"] == value:
            spans.append(constraint["number_span"])
    for start, end in sorted(set(spans), reverse=True):
        text = text[:start] + " " + text[end:]
    return numeric_values(text)


def element_texts(row):
    texts = []
    for key in ("name", "inputs", "outputs", "guard", "action", "value", "parameters"):
        value = row.get(key)
        if isinstance(value, str):
            texts.append(value)
        elif isinstance(value, list):
            texts.extend(item for item in value if isinstance(item, str))
        elif isinstance(value, dict):
            texts.append(json.dumps(value, ensure_ascii=False))
    return texts


def technical_claims(row, interfaces, element=False, include_sources=False):
    fields = sorted({field["name"] for message in interfaces.get("messages", []) for field in message["fields"]})
    units = {name: {field["unit"] for message in interfaces.get("messages", []) for field in message["fields"] if field["name"] == name} for name in fields}
    texts = element_texts(row) if element else [row["text"]]
    result = []
    for original in texts:
        text = ID.sub("", original)
        local = []
        for field in fields:
            for match in re.finditer(r"\b" + re.escape(field) + r"\b", text):
                claim = threshold({"text": text, "phase": row.get("phase", "ALL")}, field, fields, allow_values=True, start=match.start())
                if claim:
                    span = claim.pop("number_span")
                    claim["variable"] = field
                    if not claim["unit"] and len(units[field]) == 1:
                        claim["unit"] = next(iter(units[field]))
                    if include_sources:
                        claim.update(_text=original, _number_span=span)
                    local.append(claim)
        for count in re.finditer(r"연속\s*(\d+)\s*개|(?:for\s+)?(\d+)\s+(?:consecutive\s+)?samples?", text, re.I):
            preceding = [(match.start(), field) for field in fields for match in re.finditer(r"\b" + re.escape(field) + r"\b", text[:count.start()])]
            if preceding:
                field = max(preceding)[1]
                associated = next((claim for claim in local if claim["variable"] == field), None)
                if associated:
                    claim = {**associated, "variable": field + ".sample_count", "value": float(count.group(1) or count.group(2)), "unit": "count", "operator": "eq", "context": "absolute"}
                    if include_sources:
                        claim["_number_span"] = count.span(1 if count.group(1) else 2)
                    local.append(claim)
        result.extend(local)
    return result


def numeric_unexamined(element, interfaces):
    claims = technical_claims(element, interfaces, element=True, include_sources=True)
    unexamined = []
    for text in element_texts(element):
        consumed = {tuple(claim["_number_span"]) for claim in claims if claim["_text"] == text}
        values = [float(match.group(1)) for match in re.finditer(r"(?<![\w^])(" + NUMBER + r")", ID.sub("", text)) if match.span(1) not in consumed]
        if values:
            unexamined.append({"text": text, "values": values})
    return unexamined


def numeric_mismatches(element, cited_rows, interfaces, exclusions):
    source = []
    for row in cited_rows:
        for claim in technical_claims(row, interfaces):
            if (claim["variable"], claim["value"]) not in exclusions.get(row["id"], []):
                source.append(claim)
    return [{"claim": claim, "reason": "no cited technical claim matches variable/value/unit/context/operator/explicit condition"}
            for claim in technical_claims(element, interfaces, element=True)
            if not any(claim["variable"] == required["variable"] and claim["value"] == required["value"]
                       and compatible_constraints(claim, required, strict_operator=True) for required in source)]


def retrieval_failures(search):
    metrics = read_json(Path(search) / "retrieval_metrics.json")
    if type(metrics.get("k")) is not int or metrics["k"] != 5:
        raise ValueError("error classification requires actual Top-5 retrieval results")
    rows = read_jsonl(Path(search) / "retrieval_results.jsonl")
    failures = metrics.get("failures")
    if (not isinstance(failures, list) or any(not isinstance(row, dict) or not isinstance(row.get("query_id"), str)
            or not isinstance(row.get("gold_ids"), list) or not row["gold_ids"]
            or any(not isinstance(identity, str) for identity in row["gold_ids"]) for row in failures)):
        raise ValueError("retrieval failures list required")
    by_id = {}
    for row in rows:
        results = row.get("results")
        if not isinstance(row.get("query_id"), str) or row["query_id"] in by_id or type(row.get("hit")) is not bool or not isinstance(results, list) or len(results) > 5:
            raise ValueError("invalid or duplicate Top-5 retrieval result")
        if any(not isinstance(result, dict) or not isinstance(result.get("ref_id"), str) for result in results) or row.get("retrieved_ids") != [r["ref_id"] for r in results]:
            raise ValueError("retrieved_ids disagree with ranked retrieval results")
        by_id[row["query_id"]] = row
    hits = sum(row["hit"] for row in rows)
    if type(metrics.get("queries")) is not int or type(metrics.get("hits")) is not int or metrics["queries"] != len(rows) or metrics["hits"] != hits or not rows or metrics.get("recall_at_k") != hits / len(rows):
        raise ValueError("retrieval counts disagree with actual results")
    if {row.get("query_id") for row in failures} != {row["query_id"] for row in rows if not row["hit"]} or len(failures) != len(rows) - hits:
        raise ValueError("retrieval failures disagree with actual results")
    for failure in failures:
        if failure.get("retrieved_ids") != by_id[failure["query_id"]]["retrieved_ids"] or set(failure["gold_ids"]) & set(failure["retrieved_ids"]):
            raise ValueError("retrieval failure evidence disagrees with actual results")
    return failures


def classify_errors(spec, search, arch, model=None, review=None, index=Path("outputs/index"), policy=None, draft=False, report_path=Path("docs/REPORT.md")):
    policy = policy or {"status": "pending", "approved_by": None, "rules": {}, "numeric_direction": None}
    if not draft and not (policy.get("status") == "approved" and isinstance(policy.get("approved_by"), str) and policy["approved_by"].strip()):
        raise ValueError("human approval of trace policy is pending")
    direction = policy.get("numeric_direction")
    if not draft and direction != "element_in_requirements":
        raise ValueError("human approval of numeric comparison direction is pending")
    reqs = requirements(spec)
    by_id = {r["id"]: r for r in reqs}
    arch_value = read_json(Path(arch) / "architecture.json")
    model_value = read_json(Path(model) / "state_model.json") if model else None
    usable = {kind: [row for row in arch_value.get(kind, []) if isinstance(row, dict)
                    and isinstance(row.get("id"), str) and row["id"] and isinstance(row.get("req_ids"), list)
                    and all(isinstance(identity, str) for identity in row["req_ids"])]
              if isinstance(arch_value.get(kind), list) else [] for kind in ("functions", "components")}
    generated = elements(usable, model_value)
    exclusions = {}
    numeric_status = "pending"
    blocked_reason = "numeric comparison direction is not approved"
    interfaces = None
    if direction == "element_in_requirements":
        interfaces, hardware = source_documents(spec)
        conflicts = detect_candidates(reqs, interfaces, hardware)[0]
        try:
            exclusions = adoption_exclusions(conflicts, report_path)
        except (ValueError, OSError) as exc:
            if not draft:
                raise
            numeric_status = "adoption_pending"
            blocked_reason = str(exc)
        else:
            numeric_status = "checked"
            blocked_reason = None
    chunks = {r["chunk_id"]: r["ref_id"] for r in read_jsonl(Path(index) / "chunks.jsonl")}
    logs = {}
    folders = [Path(arch)] + ([Path(model)] if model else [])
    for folder in folders:
        path = folder / "generation_log.jsonl"
        if path.is_file():
            for row in read_jsonl(path):
                if row.get("mode") == "live" or row.get("call_id") not in logs:
                    logs[row["call_id"]] = row
    events = {}
    unexamined = []

    def add(artifact, kind, evidence, scope="current", call_id="", detected="rule", identity=None):
        if kind not in ERROR_TYPES:
            raise ValueError("unknown error classification")
        identity = identity if identity is not None else [scope, call_id, artifact, kind, evidence, detected]
        token = json.dumps(identity, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        error_id = "ERR-" + hashlib.sha256(token.encode()).hexdigest()[:16]
        if error_id in events:
            previous = json.loads(events[error_id]["evidence"])
            records = previous.get("records", [previous])
            records.append(evidence)
            evidence = {"records": [json.loads(r) for r in sorted({json.dumps(r, ensure_ascii=False, sort_keys=True) for r in records})]}
        events[error_id] = {"error_id": error_id, "artifact_id": artifact, "error_type": kind,
                            "evidence": json.dumps(evidence, ensure_ascii=False, sort_keys=True), "detected_by": detected,
                            "event_scope": scope, "call_id": call_id}

    for schema, value, filename in ((Architecture, arch_value, "architecture.json"), (StateModel, model_value, "state_model.json")):
        if value is None:
            continue
        errors = []
        try:
            schema.model_validate(value)
        except ValidationError as exc:
            errors.extend(exc.errors(include_url=False, include_context=False))
        model_calls = set()
        if schema is StateModel:
            expressions = []
            for collection in ("transitions", "rules"):
                rows = value.get(collection, [])
                if not isinstance(rows, list):
                    continue
                for position, row in enumerate(rows):
                    if not isinstance(row, dict):
                        continue
                    if collection == "transitions" and isinstance(row.get("call_id"), str) and row["call_id"]:
                        model_calls.add(row["call_id"])
                    for field in ("guard", "action"):
                        expressions.append(((collection, position, field), row.get(field), field))
            entries = value.get("state_entry_actions", {})
            if isinstance(entries, dict):
                expressions.extend((("state_entry_actions", state), action, "action") for state, action in entries.items())
            for location, expression, field in expressions:
                if not isinstance(expression, str):
                    continue
                try:
                    parse_expression(expression, field)
                except ValueError as exc:
                    errors.append({"loc": location, "type": "json_expression", "msg": str(exc)})
        grouped = {}
        for error in errors:
            location = error["loc"]
            item = value.get(location[0], []) if location else []
            item = item[location[1]] if len(location) > 1 and isinstance(location[1], int) and location[1] < len(item) else {}
            call_id = item.get("call_id", "") if isinstance(item, dict) else ""
            if not isinstance(call_id, str):
                call_id = ""
            if not call_id and len(model_calls) == 1:
                call_id = next(iter(model_calls))
            grouped.setdefault(call_id, []).append(error)
        for call_id, errors in grouped.items():
            add(call_id or filename, "형식 오류", {"reason": "current_schema_error", "errors": errors}, call_id=call_id,
                identity=["current", call_id, "형식 오류"])

    for failure in retrieval_failures(search):
        add(failure["query_id"], "검색 실패", failure)
    covered = {identity for _, row in generated for identity in row["req_ids"]}
    for row in reqs:
        if row["level"] == "srs" and row["id"] not in covered:
            add(row["id"], "요구사항 누락", {"reason": "uncovered_requirement"})
    for folder in folders:
        path = folder / "rejected_elements.jsonl"
        if path.is_file():
            for row in read_jsonl(path):
                artifact = row["artifact"]
                identity = row.get("artifact_id") or "link:" + ":".join(str(artifact.get(k, "")) for k in ("from", "to", "message_id"))
                call_id = row["call_id"]
                add(identity, "추론 오류", {"reasons": sorted(set(row["reasons"])), "artifact": artifact}, "historical", call_id,
                    identity=["historical", call_id, row.get("artifact_type"), identity, "추론 오류"])
        path = folder / "rejected_responses.jsonl"
        if path.is_file():
            for row in read_jsonl(path):
                add(row["call_id"], "형식 오류", {"reason": "schema_rejected", "errors": row.get("errors", []), "response_sha256": row.get("response_sha256")},
                    "historical", row["call_id"], identity=["historical", row["call_id"], "형식 오류"])
    for kind, element in generated:
        call_id = element.get("call_id", "")
        if not isinstance(call_id, str) or not call_id:
            continue
        if interfaces is not None:
            unexamined.extend({"artifact_id": element["id"], **entry} for entry in numeric_unexamined(element, interfaces))
        reasons = []
        ids = set(element["req_ids"])
        evidence = element.get("evidence_chunks", [])
        if not isinstance(evidence, list) or any(not isinstance(v, str) for v in evidence):
            add(element.get("call_id", "") or element["id"], "형식 오류", {"reason": "invalid_evidence_chunks", "kind": kind})
            continue
        source_call = logs.get(call_id)
        if not ids <= by_id.keys():
            reasons.append("unknown_requirement")
        if not ids <= {chunks.get(c) for c in evidence}:
            reasons.append("requirement_not_in_evidence")
        if any(c not in chunks for c in evidence):
            reasons.append("unknown_evidence")
        if source_call is None:
            reasons.append("unknown_generating_call")
        elif not set(evidence) <= set(source_call.get("retrieved_ids", [])):
            reasons.append("evidence_not_retrieved")
        numeric_evidence = {}
        if numeric_status == "checked":
            mismatches = numeric_mismatches(element, [by_id[r] for r in sorted(ids) if r in by_id], interfaces, exclusions)
            if mismatches:
                reasons.append("numeric_mismatch")
                numeric_evidence = {"direction": direction, "mismatches": mismatches}
        if reasons:
            add(element["id"], "추론 오류", {"reasons": reasons, "kind": kind, **numeric_evidence}, call_id=call_id,
                identity=["current", call_id, kind, element["id"], "추론 오류"])
    if review:
        with (Path(review) / "review_records.csv").open(encoding="utf-8-sig", newline="") as stream:
            for row in csv.DictReader(stream):
                if row["error_type"] != "없음":
                    add(row["artifact_id"], row["error_type"], {k: row.get(k, "") for k in ("reviewer", "note", "reviewed_at", "content_sha256")}, "review", detected="review")
    rows = sorted(events.values(), key=lambda r: (r["event_scope"], r["error_type"], r["artifact_id"], r["call_id"], r["error_id"]))
    counts = {scope: dict(Counter(r["error_type"] for r in rows if r["event_scope"] == scope)) for scope in ("current", "historical", "review")}
    return rows, {**policy_metadata(policy, draft), "counts": counts, "events": len(rows),
                  "numeric_direction": direction, "numeric_check_status": "checked_with_unexamined" if numeric_status == "checked" and unexamined else numeric_status, "numeric_blocked_reason": blocked_reason,
                  "numeric_unexamined": unexamined,
                  "numeric_exclusions": exclusions,
                  "deduplication": "one incident per scope/call_id/artifact_type/artifact identity/error_type; combined reasons; Replay does not duplicate historical incidents",
                  "gate_scope": "Only current rule inference errors from retained artifacts belong to the current-output retrieval gate; historical rejected elements are separate",
                  "limitations": ["Approved numeric direction does not adopt conflict values or approve artifacts", "Only explicit named-field technical claims in name/inputs/outputs/guard/action/value/parameters are compared; no missing requirement number is itself an error", "Literal units/operators, absolute versus delta, explicit trigger states and armed/unarmed conditions are compared; unsupported natural language or unbound numbers are unexamined", "No unit conversion or general semantic inference is claimed; identifiers and unit exponents are not technical assertions", "No human review approval or missing model/test artifact is synthesized"]}


def main(argv=None):
    parser = argparse.ArgumentParser(description="Classify current and historical errors without calling an LLM")
    for name in ("spec", "search", "arch", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    for name in ("model", "review"):
        parser.add_argument("--" + name, type=Path)
    parser.add_argument("--index", type=Path, default=Path("outputs/index"))
    parser.add_argument("--policy", type=Path, default=Path("configs/trace_policy.yaml"))
    parser.add_argument("--draft", action="store_true")
    parser.add_argument("--report", type=Path, default=Path("docs/REPORT.md"))
    args = parser.parse_args(argv)
    try:
        rules = policy(args.policy, args.draft, numeric=True)
        rows, report = classify_errors(args.spec, args.search, args.arch, args.model, args.review, args.index, rules, args.draft, args.report)
        args.output.mkdir(parents=True, exist_ok=True)
        write_csv(args.output / "error_log.csv", rows, FIELDS)
        write_json(args.output / "classification_report.json", report)
    except (OSError, ValueError, KeyError, TypeError, yaml.YAMLError) as exc:
        print(f"[Fail] trace classify: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print(f"[Pass] decision_status={report['decision_status']} events={len(rows)} numeric_check_status={report['numeric_check_status']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
