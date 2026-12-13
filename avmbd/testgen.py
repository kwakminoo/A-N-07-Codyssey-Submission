import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

import yaml

from avmbd.run_scenarios import load_fsm, validate_message
from avspec.files import read_jsonl, write_json

ROOT = Path(__file__).resolve().parents[1]


def build_tests(model, requirements, cases):
    transitions = model.get("transitions")
    if not isinstance(transitions, list) or not transitions or len({row["id"] for row in transitions}) != len(transitions):
        raise ValueError("unique model transitions required for test coverage")
    transition_ids = {row["id"] for row in transitions}
    requirement_ids = {row["id"] for row in requirements}
    required = {row["id"] for row in requirements if row["level"] == "srs" and row["verify_method"] == "test"}
    if not isinstance(cases, list) or not cases:
        raise ValueError("independent test vector coverage required")
    verified, covered, names = set(), set(), set()
    files, tests = {}, []
    for case in sorted(cases, key=lambda row: row["test_id"]):
        name = case["test_id"]
        if not isinstance(name, str) or not re.fullmatch(r"test_[A-Za-z0-9_]+", name) or name in names:
            raise ValueError("unique pytest test_id required")
        names.add(name)
        verifies, covers = case.get("verifies"), case.get("covers_transitions")
        if not isinstance(verifies, list) or not verifies or not set(verifies) <= requirement_ids or not isinstance(covers, list) or not set(covers) <= transition_ids:
            raise ValueError("test vector references unknown requirements or transitions")
        if not isinstance(case.get("inputs"), list) or not (case.get("state_at") or case.get("emitted")):
            raise ValueError("independent input and expected checkpoints required")
        for message in case["inputs"]:
            validate_message(message)
        verified.update(verifies)
        covered.update(covers)
        data = json.dumps(case, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
        files[name + ".py"] = ("import json\nfrom generated.flight_fsm import FlightFsm\nfrom avmbd.run_scenarios import evaluate_scenario\n\n"
                                  + "CASE = json.loads(" + repr(data) + ")\n\n"
                                  + f"def {name}():\n"
                                  + "    result = evaluate_scenario(FlightFsm(), CASE['inputs'], CASE)\n"
                                  + "    assert result['passed'], result\n"
                                  + "    assert set(CASE['covers_transitions']) <= set(result['executed_transition_ids']), result\n")
        tests.append({"test_id": name, "file": name + ".py", "verifies": sorted(set(verifies)), "covers_transitions": sorted(set(covers))})
    if not required <= verified or covered != transition_ids:
        raise ValueError(f"incomplete test coverage: requirements={sorted(required - verified)} transitions={sorted(transition_ids - covered)}")
    return files, {"tests": tests, "transition_coverage": len(covered) / len(transition_ids), "expectation_source": "independent reviewed test vectors; not derived from model guards"}


def design_section(text):
    match = re.search(r"^## 요구 기반 시험 설계\s*$([\s\S]*?)(?=^## |\Z)", text, re.M)
    if not match:
        raise ValueError("human requirement-based test design section missing")
    return match.group(1).strip()


def validate_design_gate(policy, requirements, repo=ROOT, designed=None, report=None, generated=None):
    if not isinstance(policy, dict) or policy.get("status") != "approved" or policy.get("authorship") != "human" or not isinstance(policy.get("approved_by"), str) or not policy["approved_by"].strip():
        raise ValueError("human test design approval is pending")
    repo = Path(repo).resolve()
    designed = Path(designed or repo / "designed_tests").resolve()
    report = Path(report or repo / "docs/REPORT.md").resolve()
    generated = Path(generated or repo / "generated_tests").resolve()
    selected = policy.get("designed_req_ids")
    by_id = {row["id"]: row for row in requirements}
    if not isinstance(selected, list) or len(selected) != 5 or len(set(selected)) != 5 or any(identity not in by_id or by_id[identity]["type"] not in {"safety", "state"} for identity in selected):
        raise ValueError("five human-designed safety/state requirement tests required")
    try:
        relative_report = report.relative_to(repo).as_posix()
        relative_generated = generated.relative_to(repo).as_posix()
        relative_tests = [(designed / ("test_" + identity.replace("-", "_") + ".py")).relative_to(repo).as_posix() for identity in selected]
    except ValueError as exc:
        raise ValueError("human design and generated test paths must belong to the repository") from exc
    commit = policy.get("designed_commit")
    if not isinstance(commit, str) or not re.fullmatch(r"[0-9a-fA-F]{40}", commit):
        raise ValueError("actual designed_tests Git commit required")

    def git(*args):
        result = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, encoding="utf-8")
        if result.returncode:
            raise ValueError("human design Git evidence is missing or inconsistent")
        return result.stdout

    git("merge-base", "--is-ancestor", commit, "HEAD")
    committed_section = design_section(git("show", commit + ":" + relative_report))
    current_section = design_section(report.read_text(encoding="utf-8"))
    if current_section != committed_section or any(identity not in current_section for identity in selected) or any(marker in current_section for marker in ("[사용자 작성]", "사람 결정 필요", "미작성")):
        raise ValueError("current human test design differs from committed evidence or remains incomplete")
    for relative in relative_tests:
        content = (repo / relative).read_bytes()
        current = subprocess.run(["git", "hash-object", "--path=" + relative, "--stdin"], cwd=repo, input=content, capture_output=True)
        committed = git("rev-parse", commit + ":" + relative).strip()
        if current.returncode or not content or current.stdout.decode().strip() != committed:
            raise ValueError("human-designed pytest file is missing, uncommitted or changed")
    conflict = policy.get("conflict_req_id")
    expected_value = policy.get("conflict_expected_value")
    if conflict not in selected or type(expected_value) not in {int, float}:
        raise ValueError("human conflict-adoption test and numeric expectation required")
    headers, choices = [], []
    for line in report.read_text(encoding="utf-8").splitlines():
        if not line.strip().startswith("|"):
            headers = []
            continue
        cells = [value.strip() for value in line.strip().strip("|").split("|")]
        if "채택 요구사항" in cells and "채택 값" in cells:
            headers = cells
        elif headers and len(headers) == len(cells):
            row = dict(zip(headers, cells))
            if row["채택 요구사항"] == conflict:
                try:
                    choices.append(float(row["채택 값"]))
                except ValueError:
                    raise ValueError("human conflict adopted value must be numeric") from None
    if choices != [expected_value]:
        raise ValueError("human-designed conflict expectation differs from the adopted value")
    for generated_path in {"generated_tests", relative_generated}:
        history = git("log", "--reverse", "--format=%H", "--", ":(glob)" + generated_path + "/**/*.py", generated_path + "/test_manifest.json").splitlines()
        if history:
            if commit == history[0]:
                raise ValueError("human design must be committed before generated tests")
            git("merge-base", "--is-ancestor", commit, history[0])
    return commit


def main(argv=None):
    parser = argparse.ArgumentParser(description="Generate tests from reviewed independent vectors after human design commits")
    for name in ("model", "codegen", "spec", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--policy", type=Path, default=Path("configs/test_design_policy.yaml"))
    args = parser.parse_args(argv)
    try:
        policy = yaml.safe_load(args.policy.read_text(encoding="utf-8"))
        if not isinstance(policy, dict) or policy.get("status") != "approved":
            raise ValueError("human test design approval is pending")
        requirements = read_jsonl(args.spec / "requirements.jsonl")
        design_commit = validate_design_gate(policy, requirements, generated=args.output)
        load_fsm(args.codegen)
        model_path = args.model / "state_model.json"
        model = json.loads(model_path.read_text(encoding="utf-8"))
        manifest = json.loads((args.codegen / "codegen_manifest.json").read_text(encoding="utf-8"))
        if hashlib.sha256(model_path.read_bytes()).hexdigest() != manifest["model_sha256"]:
            raise ValueError("test model differs from generated code model")
        files, result = build_tests(model, requirements, policy.get("cases"))
        target = args.output.resolve()
        protected = [ROOT / name for name in ("spec_pkg", "spec_pkg_invalid", "plant", "data", ".git", "docs", "configs", "avspec", "avagent", "avtrace", "avreview", "avmbd", "aveval")]
        if any(target.is_relative_to(path.resolve()) for path in protected):
            raise ValueError("generated tests must not overwrite source or provided material")
        if args.output.exists():
            raise ValueError("generated test output already exists; use a new output directory")
        args.output.mkdir(parents=True)
        for name, content in files.items():
            (args.output / name).write_text(content, encoding="utf-8", newline="\n")
        result["designed_commit"] = design_commit
        write_json(args.output / "test_manifest.json", result)
    except (OSError, ValueError, KeyError, TypeError, ImportError, AttributeError, yaml.YAMLError) as exc:
        print(f"[Fail] testgen: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print(f"[Pass] tests={len(result['tests'])} transition_coverage={result['transition_coverage']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
