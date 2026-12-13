import argparse
import ast
import hashlib
import json
from pathlib import Path
import re
import sys

from avmbd.runtime import validate_model
from avreview.core import ROOT, assert_codegen_ready, canonical, file_hash, project_path, read_json
from avspec.files import read_jsonl
from avtrace.common import source_documents


def trace_symbols(source, req_ids):
    result = []
    def visit(nodes, prefix=""):
        for node in nodes:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                result.append({"symbol": prefix + node.name, "req_ids": req_ids})
            elif isinstance(node, ast.ClassDef):
                visit(node.body, prefix + node.name + ".")
    visit(ast.parse(source).body)
    return result


def render_files(model, *, model_sha256=None, review_provenance=None):
    validate_model(model)
    req_ids = sorted({identity for row in [*model["transitions"], *model.get("rules", [])] for identity in row.get("req_ids", []) if re.fullmatch(r"SRS-\d+", identity)})
    if not req_ids:
        raise ValueError("code generation requires actual SRS trace references")
    runtime = Path(__file__).with_name("runtime.py").read_text(encoding="utf-8").replace("SRS-MODEL", " ".join(req_ids))
    model_text = canonical(model)
    source = runtime + "\n\nMODEL = json.loads(" + repr(model_text) + ")\n\n\nclass FlightFsm(FsmBase):\n    def __init__(self):\n        \"\"\"@trace " + " ".join(req_ids) + "\"\"\"\n        super().__init__(MODEL)\n"
    content = source.encode("utf-8")
    manifest = {"model_sha256": model_sha256 or hashlib.sha256(model_text.encode("utf-8")).hexdigest(),
                "files": ["flight_fsm.py"], "trace_tags": trace_symbols(source, req_ids),
                "file_hashes": {"flight_fsm.py": hashlib.sha256(content).hexdigest()},
                **(review_provenance or {})}
    return {"flight_fsm.py": content, "codegen_manifest.json": (json.dumps(manifest, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf-8")}


def generate(model, flow, review, output, check=False):
    status, context = assert_codegen_ready(model, flow, review)
    model_path = Path(model) / "state_model.json"
    value = read_json(model_path)
    from avagent.statemodel import check_model
    paths = context["paths"]
    requirements = read_jsonl(ROOT / paths["requirements"])
    known = {row["id"] for row in requirements}
    if any(not isinstance(rule.get("req_ids"), list) or not rule["req_ids"] or not set(rule["req_ids"]) <= known for rule in value.get("rules", [])):
        raise ValueError("auxiliary rule cites unknown or empty requirements")
    from avagent.design import validate_design
    interfaces, hardware = source_documents((ROOT / paths["requirements"]).parent)
    validate_design(read_json(Path(flow) / "physical_arch.json"), read_json(Path(flow) / "message_flow.json"),
                    read_json(ROOT / paths["arch"] / "architecture.json"), interfaces, hardware)
    chunks = {row["chunk_id"]: row["ref_id"] for row in read_jsonl(ROOT / paths["index"])}
    logs = read_jsonl(Path(model) / "generation_log.jsonl")
    retrieved = sorted({identity for row in logs for identity in row.get("retrieved_ids", [])})
    model_check = check_model(value, requirements, chunks=chunks, retrieved_ids=retrieved)
    invalid = ("safety_unmarked", "invalid_state_set", "invalid_state_flags", "duplicate_state_ids", "duplicate_transition_ids", "invalid_transition_states", "invalid_expressions", "citation_errors")
    if not model_check["passed"] or any(model_check.get(name) for name in invalid):
        raise ValueError("state model failed official validation")
    provenance = {"review_status_sha256": file_hash(Path(review) / "review_status.json"),
                  "review_source": project_path(review), "model_source": project_path(model), "flow_source": project_path(flow)}
    files = render_files(value, model_sha256=file_hash(model_path), review_provenance=provenance)
    output = Path(output)
    target = output.resolve()
    protected = [ROOT / name for name in ("spec_pkg", "spec_pkg_invalid", "plant", "data", ".git", "docs", "configs", "avspec", "avagent", "avtrace", "avreview", "avmbd", "aveval")]
    protected_source = any(target == p.resolve() or target.is_relative_to(p.resolve()) for p in protected)
    input_directory = target in {Path(model).resolve(), Path(flow).resolve(), Path(review).resolve()}
    linked_path = any(p.is_symlink() for p in (output, *output.parents))
    linked_leaf = any((output / name).is_symlink() or ((output / name).exists() and (output / name).stat().st_nlink > 1) for name in files)
    if protected_source or input_directory or linked_path or linked_leaf:
        raise ValueError("codegen output must not overwrite inputs, source or symlinks")
    if check:
        if not output.is_dir() or any(not (output / name).is_file() or (output / name).read_bytes() != content for name, content in files.items()):
            raise ValueError("generated bytes differ")
        return files
    output.mkdir(parents=True, exist_ok=True)
    for name, content in files.items():
        (output / name).write_bytes(content)
    return files


def main(argv=None):
    parser = argparse.ArgumentParser(description="Generate reviewed model code with deterministic trace metadata")
    for name in ("model", "flow", "review", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    try:
        files = generate(args.model, args.flow, args.review, args.output, args.check)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"[Fail] codegen: {exc}", file=sys.stderr)
        return 1
    print(f"[Pass] files={len(files) - 1} check={str(args.check).lower()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
