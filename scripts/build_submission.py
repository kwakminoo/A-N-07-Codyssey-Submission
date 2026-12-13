"""Prepare an unpublished source candidate or private delivery bundle."""
import argparse
import hashlib
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
ROOT_FILES = ["AGENTS.md", "README.md", "PUBLICATION.md", "pyproject.toml",
              "requirements.txt", "uv.lock", ".python-version", ".gitignore", ".githooks/pre-push"]
DOC_FILES = ["REQUIREMENTS.md", "ROADMAP.md", "STATUS.md", "DECISIONS.md",
             "REVIEW_PROCEDURE.md", "SOURCES.md"]
PACKAGES = ("avspec", "avagent", "avtrace", "avreview", "avmbd", "aveval")
PRIVATE_DIRS = (*PACKAGES, "scripts", "tests", "configs", "notebooks", "docs", "spec_pkg", "spec_pkg_invalid",
                "data", "plant", "outputs", "generated", "generated_tests", "designed_tests")
EXCLUDED_PARTS = {".git", ".local", ".venv", "venv", "eval_data", "__pycache__", ".pytest_cache", ".ipynb_checkpoints"}
EXCLUDED_SUFFIXES = {".pem", ".key", ".pfx", ".p12", ".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".tif", ".tiff", ".heic", ".pyc"}
CREDENTIAL = re.compile(rb"\b(?:nvapi-|gh[pousr]_|github_pat_)[A-Za-z0-9_-]{20,}|-----BEGIN (?:RSA |EC |OPENSSH |ENCRYPTED )?PRIVATE KEY-----|Authorization\s*[:=]\s*[\"']?(?:Bearer|Basic)\s+[A-Za-z0-9+/_.=-]{12,}", re.I)
OFFICIAL_ARTIFACTS = ("outputs/spec/requirements.jsonl", "outputs/spec/parse_report.json", "outputs/index/chunks.jsonl",
                      "outputs/search_dev/retrieval_results.jsonl", "outputs/search_dev/retrieval_metrics.json", "outputs/live_check.json",
                      "outputs/arch/architecture.json", "outputs/arch/generation_log.jsonl", "outputs/design/physical_arch.json",
                      "outputs/design/message_flow.json", "outputs/design/generation_log.jsonl", "outputs/model/state_model.json",
                      "outputs/model/model_check.json", "outputs/model/generation_log.jsonl", "outputs/trace/trace_matrix.csv",
                      "outputs/trace/trace_report.json", "outputs/trace/error_log.csv", "outputs/review/review_queue.csv",
                      "outputs/review/review_records.csv", "outputs/review/review_status.json", "outputs/tests/junit.xml",
                      "outputs/scenarios_dev/scenario_report.json", "outputs/closed_loop/closed_loop_report.json",
                      "outputs/dev/eval_metrics.json", "outputs/eval/eval_metrics.json", "outputs/eval/eval_run.json",
                      "generated/flight_fsm.py", "generated/codegen_manifest.json", "generated_tests/test_manifest.json")


def excluded(path, root):
    relative = path.relative_to(root)
    return (any(part in EXCLUDED_PARTS or part.startswith((".env", "A-N-07_")) for part in relative.parts)
            or path.name in {".gitkeep", ".DS_Store", "Thumbs.db"} or path.suffix.lower() in EXCLUDED_SUFFIXES)


def descendants(root, directories):
    files = []
    for name in directories:
        directory = root / name
        for path in [directory, *sorted(directory.rglob("*"))] if directory.exists() else []:
            if path.is_symlink():
                raise ValueError(f"Symlink in submission candidate: {path.name}")
            if path.is_file() and not excluded(path, root):
                files.append(path)
    return files


def artifact_present(name, payload):
    names = [key for key, value in payload.items() if value and (key == name or key.startswith(name + "/"))]
    if name == "notebooks":
        return any(key.endswith(".ipynb") for key in names)
    if name == "generated":
        return all(payload.get(key) for key in ("generated/flight_fsm.py", "generated/codegen_manifest.json"))
    if name in {"generated_tests", "designed_tests"}:
        return any(Path(key).name.startswith("test_") and key.endswith(".py") for key in names)
    if name == "llm_cache":
        return any(key.endswith(".json") for key in names)
    return bool(names)


def submission_files(root=ROOT, mode="source-only"):
    files = [root / name for name in ROOT_FILES]
    if mode == "source-only":
        files += [root / "docs" / name for name in DOC_FILES]
        files += [p for p in descendants(root, ("configs",)) if p.suffix.lower() in {".yaml", ".yml", ".json"}]
        files += [p for p in descendants(root, (*PACKAGES, "scripts", "tests")) if p.suffix == ".py"]
    elif mode == "private-delivery":
        files = [p for p in files if p.is_file()]
        files += descendants(root, PRIVATE_DIRS)
        files += descendants(root, sorted(p.name for p in root.glob("llm_cache*") if p.is_dir()))
        if (root / "출력_규격.md").is_file():
            files.append(root / "출력_규격.md")
    else:
        raise ValueError("Unknown submission mode")
    for path in files:
        if any(part.is_symlink() for part in [path, *path.parents]):
            raise ValueError(f"Symlink in submission candidate: {path.name}")
        if not path.resolve().is_relative_to(root.resolve()):
            raise ValueError(f"Input path escapes submission root: {path.name}")
        if not path.is_file():
            raise ValueError(f"Missing authored file: {path.name}")
    return sorted(set(files))


def build(output, root=ROOT, mode="source-only"):
    output = Path(output)
    if any(path.is_symlink() for path in [output, *output.parents]):
        raise ValueError("Symlink in submission target")
    root = Path(root).resolve()
    target = output.resolve()
    if target.exists() or root.resolve().is_relative_to(target):
        raise ValueError("Output must be a new directory, outside all existing material")
    protected = [root / name for name in (".git", *PRIVATE_DIRS)]
    protected += list(root.glob("llm_cache*"))
    protected += list(root.glob("A-N-07_*"))
    if any(target.is_relative_to(path.resolve()) for path in protected):
        raise ValueError("Output must not be inside source or provided material")
    files = submission_files(root, mode)
    payload = {}
    for path in files:
        content = path.read_bytes()
        if CREDENTIAL.search(content):
            raise ValueError(f"Possible credential in submission payload: {path.relative_to(root).as_posix()}")
        payload[path.relative_to(root).as_posix()] = content
    provided = root / "docs/provided_manifest.json"
    if mode == "private-delivery" and provided.is_file():
        for name, expected in json.loads(provided.read_text(encoding="utf-8"))["files"].items():
            if name not in payload or hashlib.sha256(payload[name]).hexdigest() != expected:
                raise ValueError(f"Provided material integrity mismatch: {name}")
    required = [*PACKAGES, "configs", "notebooks", "spec_pkg", "spec_pkg_invalid", "data", "plant", "outputs", "llm_cache",
                "generated", "generated_tests", "designed_tests", "README.md", "requirements.txt", "출력_규격.md", "docs/REPORT.md", "docs/REVIEW_PROCEDURE.md", *OFFICIAL_ARTIFACTS]
    present = [name for name in required if artifact_present(name, payload)]
    missing = [name for name in required if name not in present]
    status = {"mode": mode, "assessment": "file_presence_only", "complete": not missing, "present": present, "missing": missing,
              "mission_completion": "not_assessed", "limitations": ["File presence does not establish human approval, successful evaluation or publication rights"]}
    groups = {"provided_materials": sorted(name for name in payload if name.startswith(("spec_pkg/", "spec_pkg_invalid/", "data/", "plant/")) or name in {"출력_규격.md", "docs/PROVIDED_README.md"}),
              "llm_cache": sorted(name for name in payload if name.split("/")[0].startswith("llm_cache")),
              "derived_outputs": sorted(name for name in payload if name.startswith(("outputs/", "generated/", "generated_tests/")))}
    publication = {"publication_allowed": False, "private_delivery_only": mode == "private-delivery", "rights_unconfirmed": groups,
                   "notice": "UNPUBLISHED. Confirm redistribution, privacy and exact file list before any external publication."}
    for name, value in (("SUBMISSION_STATUS.json", status), ("PUBLICATION_REVIEW.json", publication)):
        payload[name] = (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    target.mkdir(parents=True)
    manifest = {}
    for name, content in sorted(payload.items()):
        destination = target / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(content)
        manifest[name] = hashlib.sha256(content).hexdigest()
    (target / "SUBMISSION_MANIFEST.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Prepared {len(files)} payload files in {mode} mode without Git history")
    print(f"File-presence missing: {', '.join(missing) if missing else 'none'}")
    print("UNPUBLISHED: human review of rights, privacy and exact file list is still required")
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--mode", choices=("source-only", "private-delivery"), default="source-only")
    args = parser.parse_args()
    try:
        build(args.output, mode=args.mode)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{exc}\n")
