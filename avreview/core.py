import csv
import hashlib
import json
import os
from pathlib import Path

from avspec.files import read_jsonl, write_json
from avtrace.common import source_documents

ROOT = Path(__file__).resolve().parents[1]
QUEUE_FIELDS = ("artifact_id", "artifact_type", "reason", "required", "content_sha256", "call_id", "operator")
RECORD_FIELDS = ("artifact_id", "reviewer", "verdict", "error_type", "note", "reviewed_at", "content_sha256")
ERROR_TYPES = {"없음", "검색 실패", "요구사항 누락", "추론 오류", "형식 오류"}


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def content_hash(value):
    return hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()


def file_hash(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def read_json(path):
    value = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"JSON object required: {Path(path).name}")
    return value


def read_csv(path, fields):
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        headers = reader.fieldnames or []
        if not set(fields) <= set(headers) or len(headers) != len(set(headers)):
            raise ValueError(f"invalid CSV columns: {Path(path).name}")
        rows = list(reader)
    if any(None in row or any(row.get(name) is None for name in fields) for row in rows):
        raise ValueError(f"invalid CSV row: {Path(path).name}")
    return [{name: row[name] for name in fields} for row in rows]


def write_csv(path, rows, fields):
    with Path(path).open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def project_path(path):
    return Path(os.path.relpath(Path(path).resolve(), ROOT)).as_posix()


def resolve_project(path):
    return (ROOT / path).resolve()


def collect(arch, design, model, policy, requirements_path, index_path):
    if not isinstance(policy, dict) or policy.get("message_review", "none") not in {"all", "none"}:
        raise ValueError("review policy mapping and message_review=all|none required")
    reqs = read_jsonl(Path(requirements_path))
    if not reqs or len({r["id"] for r in reqs}) != len(reqs):
        raise ValueError("unique requirement IDs required")
    known = {r["id"] for r in reqs}
    safety = {r["id"] for r in reqs if r.get("type") == "safety"}
    chunk_map = {row["chunk_id"]: row["ref_id"] for row in read_jsonl(Path(index_path))}
    spec_dir = Path(requirements_path).parent
    source_documents(spec_dir)
    report_path = spec_dir / "parse_report.json"
    source_dir = (spec_dir / read_json(report_path)["source_dir"]).resolve()
    paths = {"arch": project_path(arch), "design": project_path(design) if design else None,
             "model": project_path(model) if model else None, "requirements": project_path(requirements_path),
             "index": project_path(index_path)}
    source_files = [Path(requirements_path), Path(index_path), report_path, source_dir / "interfaces.yaml", source_dir / "hardware.yaml"]
    artifacts = []
    states = set()
    if model:
        state_value = read_json(Path(model) / "state_model.json")
        states = {r["id"] for r in state_value["states"] if r.get("safety") is True}
    for stage, folder, names in (("arch", arch, ("architecture.json",)), ("design", design, ("physical_arch.json", "message_flow.json")), ("model", model, ("state_model.json",))):
        if folder is None:
            continue
        folder = Path(folder)
        source_files.extend(folder / name for name in names)
        logs_path = folder / "generation_log.jsonl"
        source_files.append(logs_path)
        logs = {}
        for log in read_jsonl(logs_path):
            call_id, operator = log.get("call_id"), log.get("operator")
            if not isinstance(call_id, str) or not call_id or not isinstance(operator, str) or not operator.strip():
                raise ValueError("generating call_id and operator required")
            if call_id in logs and logs[call_id]["operator"] != operator:
                raise ValueError("generating operator changed for call_id")
            if call_id not in logs or log.get("mode") == "live":
                logs[call_id] = log
        if stage == "arch":
            value = read_json(folder / "architecture.json")
            groups = (("function", value["functions"]), ("component", value["components"]))
            shared_context = {"links": value.get("links", [])}
        elif stage == "design":
            shared_context = read_json(folder / "physical_arch.json")
            groups = (("message", read_json(folder / "message_flow.json")["messages"]),)
        else:
            groups = (("transition", state_value["transitions"]),)
            shared_context = {key: value for key, value in state_value.items() if key != "transitions"}
        for kind, rows in groups:
            if not isinstance(rows, list):
                raise ValueError("artifact lists required")
            for row in rows:
                if not isinstance(row, dict):
                    raise ValueError("artifact object required")
                identity = row.get("message_id") if kind == "message" else row.get("id")
                call_id = row.get("call_id")
                if not isinstance(identity, str) or not identity or not isinstance(call_id, str) or call_id not in logs:
                    raise ValueError("artifact ID and actual generating call required")
                if not any(log.get("call_id") == call_id and log.get("mode") == "live" for log in read_jsonl(logs_path)):
                    raise ValueError("original live generating call required")
                references = row.get("req_ids", [])
                if not isinstance(references, list) or any(not isinstance(r, str) for r in references) or not set(references) <= known:
                    raise ValueError("artifact references unknown requirements")
                if kind != "message":
                    evidence = row.get("evidence_chunks", [])
                    if (not references or not isinstance(evidence, list) or any(not isinstance(c, str) for c in evidence)
                            or not set(evidence) <= set(logs[call_id].get("retrieved_ids", []))
                            or not set(evidence) <= chunk_map.keys()
                            or not set(references) <= {chunk_map[c] for c in evidence}):
                        raise ValueError("invalid artifact citation for its generating call")
                reasons = []
                if kind != "message" and set(references) & safety:
                    reasons.append("safety_requirement")
                if kind == "transition":
                    if row.get("safety_critical") is True:
                        reasons.append("safety_critical")
                    if row.get("to") in states:
                        reasons.append("safety_state_entry")
                    if "PYRO_CMD" in canonical(row.get("action", [])):
                        reasons.append("PYRO_CMD")
                if policy.get("require_all_artifacts") is True:
                    reasons.append("approved_all_artifacts" if policy.get("status") == "approved" else "proposed_all_artifacts")
                required = any(not r.startswith("proposed_") for r in reasons)
                if kind == "message" and policy.get("message_review") == "all":
                    if policy.get("status") == "approved":
                        reasons.append("approved_message_scope")
                        required = True
                    else:
                        reasons.append("proposed_message_scope_pending")
                artifacts.append({"artifact_id": identity, "artifact_type": kind, "reason": ";".join(reasons),
                                  "required": str(required).lower(), "content_sha256": content_hash({"artifact": row, "context": shared_context}),
                                  "call_id": call_id, "operator": logs[call_id]["operator"]})
    if len({r["artifact_id"] for r in artifacts}) != len(artifacts):
        raise ValueError("duplicate review artifact ID")
    sources = {project_path(path): file_hash(path) for path in source_files}
    return sorted(artifacts, key=lambda r: (r["artifact_type"], r["artifact_id"])), {"paths": paths, "policy": policy, "source_hashes": sources}


def create_queue(arch, design=None, model=None, policy=None, review=Path("outputs/review"), *, requirements_path=Path("outputs/spec/requirements.jsonl"), index_path=Path("outputs/index/chunks.jsonl")):
    rows, context = collect(arch, design, model, policy or {}, requirements_path, index_path)
    review = Path(review)
    review.mkdir(parents=True, exist_ok=True)
    write_csv(review / "review_queue.csv", rows, QUEUE_FIELDS)
    write_json(review / "review_context.json", context)
    if not (review / "review_records.csv").exists():
        write_csv(review / "review_records.csv", [], RECORD_FIELDS)
    return compute_status(review)


def current_queue(review):
    review = Path(review)
    context = read_json(review / "review_context.json")
    for name, expected in context["source_hashes"].items():
        path = resolve_project(name)
        if not path.is_file() or file_hash(path) != expected:
            raise ValueError(f"review source changed: {name}")
    paths = context["paths"]
    expected, rebuilt = collect(resolve_project(paths["arch"]), resolve_project(paths["design"]) if paths["design"] else None,
                                resolve_project(paths["model"]) if paths["model"] else None, context["policy"],
                                resolve_project(paths["requirements"]), resolve_project(paths["index"]))
    actual = read_csv(review / "review_queue.csv", QUEUE_FIELDS)
    if actual != expected or context != rebuilt:
        raise ValueError("review queue or context does not match actual artifacts")
    return actual, context


def compute_status(review):
    review = Path(review)
    queue, context = current_queue(review)
    records = read_csv(review / "review_records.csv", RECORD_FIELDS)
    prior = read_json(review / "review_status.json") if (review / "review_status.json").exists() else {}
    invalid_hashes = {(r["artifact_id"], r["content_sha256"]) for r in prior.get("invalid_hashes", [])}
    by_id = {row["artifact_id"]: row for row in queue}
    latest = {}
    for row in records:
        if row["verdict"] not in {"accept", "modify", "reject"} or row["error_type"] not in ERROR_TYPES or not row["reviewer"].strip() or not row["reviewed_at"].strip():
            raise ValueError("invalid human review record")
        current = by_id.get(row["artifact_id"])
        if current:
            if row["reviewer"].strip().casefold() == current["operator"].strip().casefold():
                invalid_hashes.add((row["artifact_id"], row["content_sha256"]))
            latest[row["artifact_id"]] = row
    pending, invalid = [], []
    reviewed = 0
    for row in queue:
        identity = row["artifact_id"]
        if (identity, row["content_sha256"]) in invalid_hashes:
            invalid.append(identity)
        record = latest.get(identity)
        accepted = record and record["content_sha256"] == row["content_sha256"] and record["verdict"] in {"accept", "modify"}
        if row["required"] == "true":
            if not accepted:
                pending.append(identity)
            elif record["reviewer"].strip().casefold() != row["operator"].strip().casefold():
                reviewed += 1
    status = {"required": sum(r["required"] == "true" for r in queue), "reviewed": reviewed,
              "pending": sorted(pending), "invalid": sorted(invalid), "passed": not pending and not invalid,
              "review_queue_sha256": file_hash(review / "review_queue.csv"),
              "review_records_sha256": file_hash(review / "review_records.csv"),
              "review_context_sha256": file_hash(review / "review_context.json"),
              "invalid_hashes": [{"artifact_id": identity, "content_sha256": digest} for identity, digest in sorted(invalid_hashes)]}
    write_json(review / "review_status.json", status)
    return status


def assert_codegen_ready(model, flow, review):
    status = compute_status(review)
    if status["pending"] or status["invalid"]:
        raise ValueError("unfinished review artifact_ids=" + ",".join(sorted(set(status["pending"] + status["invalid"]))))
    _, context = current_queue(review)
    policy = context["policy"]
    if policy.get("status") != "approved" or not isinstance(policy.get("approved_by"), str) or not policy["approved_by"].strip():
        raise ValueError("human review policy approval is pending")
    if policy.get("safety_decisions_approved") is not True:
        raise ValueError("human safety decisions are pending")
    for name, path in (("model", model), ("design", flow)):
        expected = context["paths"].get(name)
        if not expected or resolve_project(expected) != Path(path).resolve():
            raise ValueError(f"review does not cover the supplied {name}")
    return status, context
