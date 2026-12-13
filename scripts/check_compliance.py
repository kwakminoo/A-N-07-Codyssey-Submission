import ast
from collections import Counter
import hashlib
from importlib.metadata import version
import json
from pathlib import Path
import re
import subprocess
import sys
import tomllib

import yaml

ROOT = Path(__file__).resolve().parents[1]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def integrity(root):
    manifest = json.loads((root / "docs/provided_manifest.json").read_text(encoding="utf-8"))
    source = root / manifest["source_directory"]
    require(source.is_dir(), "original provided archive missing")
    original_names = set()
    for name, expected in manifest["files"].items():
        relative = "README.md" if name == "docs/PROVIDED_README.md" else name
        original_names.add(relative)
        for path in (root / name, source / relative):
            require(path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == expected,
                    f"provided material changed or missing: {path.relative_to(root)}")
    require({p.relative_to(source).as_posix() for p in source.rglob("*") if p.is_file()} == original_names,
            "original archive file set changed")
    for directory in ("spec_pkg", "spec_pkg_invalid", "data", "plant"):
        actual = {p.relative_to(root).as_posix() for p in (root / directory).rglob("*")
                  if p.is_file() and "__pycache__" not in p.parts}
        expected = {name for name in manifest["files"] if name.startswith(directory + "/")}
        require(actual == expected, f"provided file set changed: {directory}")


def environment(root):
    require(sys.version_info[:2] == (3, 11), "run with Python 3.11 project environment")
    project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    lock = tomllib.loads((root / "uv.lock").read_text(encoding="utf-8"))
    exported = (root / "requirements.txt").read_text(encoding="utf-8")
    for dependency in project["project"]["dependencies"]:
        name, pin = dependency.split("==")
        require(version(name) == pin, f"installed version differs: {name}")
        require(any(p["name"] == name and p["version"] == pin for p in lock["package"]), f"lock differs: {name}")
        require(f"{name}=={pin}" in exported, f"requirements differs: {name}")
    clients = {dep.split("==")[0] for dep in project["project"]["dependencies"]} & {"openai", "ollama", "google-genai"}
    require(clients == {"openai"}, "OpenAI SDK must be the only LLM client dependency")
    require(not any(p["name"] in {"ollama", "google-genai"} for p in lock["package"]), "obsolete LLM SDK remains in lock")


def source_rules(root):
    for name in ("AGENTS.md", "docs/REQUIREMENTS.md", "docs/ROADMAP.md", "docs/STATUS.md", "docs/DECISIONS.md"):
        require((root / name).is_file(), f"missing permanent guidance: {name}")
    banned = {"ollama", "openai", "requests", "httpx", "urllib", "socket", "http", "subprocess", "langchain", "langgraph"}
    for path in (root / "avspec").glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            modules = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""] if isinstance(node, ast.ImportFrom) else []
            require(not any(m.split(".")[0] in banned for m in modules), f"forbidden runtime dependency: {path.name}")
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                require(node.func.id not in {"eval", "exec", "__import__"}, f"dynamic execution in {path.name}")
    from scripts.build_submission import submission_files
    secret = re.compile(r"(?:sk-[A-Za-z0-9_-]{20,}|nvapi-[A-Za-z0-9_-]{30,}|AIza[A-Za-z0-9_-]{30,}|-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----)")
    for path in submission_files(root):
        require(not secret.search(path.read_text(encoding="utf-8")), f"possible secret in {path.relative_to(root)}")
    require((root / ".githooks/pre-push").is_file(), "local push guard missing")
    ignored = subprocess.run(["git", "check-ignore", "--quiet", "--", ".env"], cwd=root, capture_output=True)
    tracked = subprocess.check_output(["git", "ls-files", "-z", "--", ".env"], cwd=root)
    require(ignored.returncode == 0 and not tracked, ".env must be ignored and untracked")


def agent_rules(root=ROOT):
    sites = []
    for path in (root / "avagent").glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            modules = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""] if isinstance(node, ast.ImportFrom) else []
            require(not any(m.split(".")[0] in {"ollama", "google"} for m in modules), "obsolete LLM SDK in boundary")
            require(path.name == "llm.py" or not any(m.split(".")[0] == "openai" for m in modules), "OpenAI SDK outside single boundary")
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "create":
                sites.append((path.name, node))
    require(len(sites) == 1 and sites[0][0] == "llm.py", "exactly one actual SDK call site in single boundary required")
    tree = ast.parse((root / "avagent/llm.py").read_text(encoding="utf-8"))
    functions = [node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name == "generate"]
    require(len(functions) == 1 and any(isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "create" for n in ast.walk(functions[0])), "actual call must be inside generate boundary")
    config = yaml.safe_load((root / "configs/agent.yaml").read_text(encoding="utf-8"))
    require(config.get("model") == "nvidia/nemotron-3.5-super-vl-120b-a12b", "configured model differs from requested NVIDIA model")
    require(config.get("provider") == "nvidia" and config.get("base_url") == "https://integrate.api.nvidia.com/v1", "NVIDIA endpoint differs")
    if config.get("external_permission") is True:
        reference = config.get("policy_reference")
        require(isinstance(reference, str) and bool(reference.strip()), "external permission requires a policy reference")
        policy = (root / reference).resolve()
        require(policy.is_relative_to(root.resolve()) and policy.is_file() and bool(policy.read_text(encoding="utf-8").strip()), "external permission policy document is missing")
    else:
        require(config.get("external_permission") is False and config.get("policy_reference") is None, "unapproved transmission must remain denied without a policy")
    required = {"temperature": 0, "seed": 42, "reasoning_effort": "low", "stream": False}
    require(all(config["params"].get(k) == v and type(config["params"].get(k)) is type(v) for k, v in required.items()), "configured deterministic settings differ")


def artifacts(root):
    def read(name):
        return json.loads((root / name).read_text(encoding="utf-8"))

    def lines(name):
        return [json.loads(line) for line in (root / name).read_text(encoding="utf-8").splitlines()]

    report = read("outputs/spec/parse_report.json")
    invalid = read("outputs/spec_invalid/parse_report.json")
    require(report["passed"] is True and len(report["checks"]) == 8 and all(c["passed"] for c in report["checks"]), "normal parse failed")
    require(invalid["passed"] is False, "invalid spec accepted")
    require({c["name"] for c in invalid["checks"] if not c["passed"]} == {"unique_ids", "parents_exist", "valid_types", "message_fields"}, "invalid spec four checks differ")
    rows = lines("outputs/spec/requirements.jsonl")
    keys = {"id", "level", "parent", "text", "type", "phase", "verify_method"}
    require(len(rows) == 76 and all(keys <= r.keys() for r in rows), "requirements schema/count differs")
    require(len({r["id"] for r in rows}) == len(rows), "duplicate output requirement")
    chunks = lines("outputs/index/chunks.jsonl")
    require(len(chunks) == 91 and all({"chunk_id", "kind", "ref_id", "text"} <= c.keys() for c in chunks), "chunk schema/count differs")
    require(Counter(c["kind"] for c in chunks) == {"con": 12, "sys": 16, "srs": 48, "msg": 10, "sensor": 4, "cpu": 1}, "chunk kinds/counts differ")
    metrics = read("outputs/search_dev/retrieval_metrics.json")
    results = lines("outputs/search_dev/retrieval_results.jsonl")
    queries = lines("data/queries_dev.jsonl")
    require(metrics["k"] == 5 and metrics["queries"] == len(queries) == len(results) == 30, "query counts differ")
    by_query = {q["query_id"]: q for q in queries}
    require({r["query_id"] for r in results} == set(by_query), "result query IDs differ")
    failures = []
    known = {c["chunk_id"]: c for c in chunks}
    for result in results:
        matches = result["results"]
        require(len(matches) == 5, "Top5 result count differs")
        require(matches == sorted(matches, key=lambda m: (-m["score"], m["chunk_id"])), "ranking order differs")
        require(all(m["chunk_id"] in known and known[m["chunk_id"]]["ref_id"] == m["ref_id"] for m in matches), "unknown retrieved chunk")
        retrieved = [m["ref_id"] for m in matches]
        query = by_query[result["query_id"]]
        hit = bool(set(query["gold_ids"]) & set(retrieved))
        require(result["retrieved_ids"] == retrieved and result["hit"] == hit, "result evaluation differs")
        if not hit:
            failures.append({"query_id": query["query_id"], "gold_ids": query["gold_ids"], "retrieved_ids": retrieved})
    hits = 30 - len(failures)
    require(metrics["hits"] == hits >= 24 and metrics["recall_at_k"] == hits / 30 and metrics["failures"] == failures, "retrieval performance or metrics differ")


def phase2_artifacts(root=ROOT):
    from avagent.arch import filter_architecture
    from avagent.compare import compare_runs
    from avagent.llm import canonical
    from avagent.schemas import Architecture

    def read(path):
        return json.loads(path.read_text(encoding="utf-8"))

    def rows(path):
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]

    replay = read(root / "outputs/phase2_final/replay_check.json")
    require(replay.get("api_calls") == replay.get("network_calls") == replay.get("key_reads") == 0 and replay.get("identical") is True, "Replay must have zero API/network/key access and identical hashes")
    first, second = root / "outputs/arch", root / "outputs/arch_run2"
    comparison = read(root / "outputs/live_check.json")
    require(canonical(comparison) == canonical(compare_runs(first, second)), "Live comparison differs from actual artifacts")
    require(len(replay["runs"]) == 2 and all(r["exit_code"] == 0 and r["matches_live"] for r in replay["runs"]), "Replay two successful runs required")
    current_hash = hashlib.sha256((first / "architecture.json").read_bytes()).hexdigest()
    require(all(r["sha256"] == current_hash for r in replay["runs"]), "Replay hashes differ from actual architecture")
    require((root / "outputs/arch_live_original/architecture.json").read_bytes() == (first / "architecture.json").read_bytes(), "Original Live architecture changed during replay")
    requirements = {r["id"] for r in rows(root / "outputs/spec/requirements.jsonl")}
    chunks = rows(root / "outputs/index/chunks.jsonl")
    for directory in (first, second):
        value = Architecture.model_validate(read(directory / "architecture.json"))
        logs = {r["call_id"]: r for r in rows(directory / "generation_log.jsonl") if r.get("mode") == "live" and r.get("status") == "success"}
        calls = {r.call_id for r in [*value.functions, *value.components]}
        require(len(calls) == 1 and calls <= logs.keys(), "Architecture requires an actual successful generating call")
        call_id = next(iter(calls))
        checked, rejected = filter_architecture(value, requirements=requirements,
            chunks={c["chunk_id"]: c["ref_id"] for c in chunks}, retrieved_ids=logs[call_id]["retrieved_ids"],
            message_ids={c["ref_id"] for c in chunks if c["kind"] == "msg"}, call_id=call_id)
        require(not rejected and checked == value.model_dump(by_alias=True), "Current architecture contains invalid citations or references")


def phase3a_rules(root=ROOT):
    banned = {"openai", "ollama", "google", "requests", "httpx", "httpx2", "urllib", "socket", "subprocess"}
    for path in (root / "avtrace").glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            modules = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""] if isinstance(node, ast.ImportFrom) else []
            require(not any(m.split(".")[0] in banned for m in modules), "Phase3-A must remain offline without API clients")
    manifest_path = root / "outputs/phase3a/phase2_baseline_manifest.json"
    if manifest_path.exists():
        for name, expected in json.loads(manifest_path.read_text(encoding="utf-8")).items():
            path = root / name
            require(path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == expected, f"Phase2 preserved artifact changed: {name}")


def main():
    checks = [("provided SHA-256 and file sets", integrity), ("Python and exact dependency pins", environment),
              ("permanent guidance and offline source boundary", source_rules), ("official Phase 1 artifacts and Recall@5", artifacts),
              ("single NVIDIA generation boundary and model", agent_rules)]
    if (ROOT / "outputs/live_check.json").exists():
        checks.append(("official Live comparison, citations and zero-call Replay", phase2_artifacts))
    if (ROOT / "avtrace/build.py").exists():
        checks.append(("Phase3-A offline boundary and Phase2 preservation", phase3a_rules))
    failed = False
    for name, check in checks:
        try:
            check(ROOT)
        except (OSError, ValueError, KeyError, TypeError, SyntaxError) as exc:
            print(f"[Fail] {name}: {exc}")
            failed = True
        else:
            print(f"[Pass] {name}")
    print("[Deferred] Human safety/invariant/direct-test/review-policy decisions, new artifact reviews and dependent code/scenario/evaluation runs")
    print("[Limit] Static scans are supplemented by pytest; they do not prove arbitrary code or secrets absent")
    return int(failed)


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    raise SystemExit(main())
