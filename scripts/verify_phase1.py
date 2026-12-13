import hashlib
from importlib.metadata import version
import json
import os
from pathlib import Path
import platform
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def verify():
    destination = ROOT / "outputs/verification"
    destination.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}
    commands = [
        ("parse", ["-m", "avspec.parse", "--input", "spec_pkg", "--output", "outputs/spec"], 0),
        ("parse_invalid", ["-m", "avspec.parse", "--input", "spec_pkg_invalid", "--output", "outputs/spec_invalid"], 1),
        ("index", ["-m", "avspec.index", "--input", "outputs/spec", "--output", "outputs/index"], 0),
        ("search", ["-m", "avspec.search", "--index", "outputs/index", "--queries", "data/queries_dev.jsonl", "--top-k", "5", "--output", "outputs/search_dev"], 0),
        ("index_repeat", ["-m", "avspec.index", "--input", "outputs/spec", "--output", "outputs/index_repeat"], 0),
        ("search_repeat", ["-m", "avspec.search", "--index", "outputs/index_repeat", "--queries", "data/queries_dev.jsonl", "--top-k", "5", "--output", "outputs/search_repeat"], 0),
        ("search_word", ["-m", "avspec.search", "--index", "outputs/index", "--queries", "data/queries_dev.jsonl", "--top-k", "5", "--output", "outputs/search_word", "--analyzer", "word"], 0),
        ("pytest", ["-m", "pytest", "-q", "--junitxml=outputs/verification/pytest.xml"], 0),
        ("compliance", ["scripts/check_compliance.py"], 0),
    ]
    evidence = {"python": platform.python_version(), "versions": {name: version(name) for name in
                ("uv", "PyYAML", "numpy", "pandas", "scikit-learn", "pytest", "pydantic", "notebook", "openai")}, "commands": []}
    success = True
    for name, args, expected in commands:
        result = subprocess.run([sys.executable, *args], cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8")
        (destination / f"{name}.stdout.txt").write_text(result.stdout, encoding="utf-8", newline="\n")
        (destination / f"{name}.stderr.txt").write_text(result.stderr, encoding="utf-8", newline="\n")
        evidence["commands"].append({"name": name, "command": "python " + " ".join(args), "exit_code": result.returncode,
                                      "expected_exit_code": expected, "stdout": result.stdout, "stderr": result.stderr})
        success &= result.returncode == expected
        print(f"[{name}] exit={result.returncode} expected={expected}", flush=True)
        print(result.stdout, end="", flush=True)
        if result.stderr:
            print(result.stderr, file=sys.stderr, end="", flush=True)
    comparisons = {}
    for first, second in (("index/chunks.jsonl", "index_repeat/chunks.jsonl"),
                          ("index/index_config.json", "index_repeat/index_config.json"),
                          ("search_dev/retrieval_results.jsonl", "search_repeat/retrieval_results.jsonl"),
                          ("search_dev/retrieval_metrics.json", "search_repeat/retrieval_metrics.json")):
        left, right = ROOT / "outputs" / first, ROOT / "outputs" / second
        equal = left.exists() and right.exists() and left.read_bytes() == right.read_bytes()
        comparisons[first] = {"byte_identical": equal, "sha256": hashlib.sha256(left.read_bytes()).hexdigest() if left.exists() else None}
        success &= equal
    evidence["reproducibility"] = comparisons
    evidence["passed"] = bool(success)
    (destination / "phase1.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"Reproducibility: {all(c['byte_identical'] for c in comparisons.values())}")
    return 0 if success else 1


if __name__ == "__main__":
    raise SystemExit(verify())
