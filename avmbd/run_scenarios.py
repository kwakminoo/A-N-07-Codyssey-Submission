import argparse
import copy
import csv
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import types

from avspec.files import write_json

ROOT = Path(__file__).resolve().parents[1]


def record_eval_access(paths, output):
    if not any("eval_data" in Path(path).resolve().parts for path in paths):
        return
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    target = Path(output) / "eval_run.json"
    if target.exists():
        existing = json.loads(target.read_text(encoding="utf-8"))
        if existing.get("code_commit") != commit or not isinstance(existing.get("recorded_at"), str):
            raise ValueError("existing evaluation audit differs; use a new output directory")
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    write_json(target, {"code_commit": commit, "recorded_at": datetime.now(timezone.utc).isoformat()})


def load_fsm(codegen):
    folder = Path(codegen).resolve()
    manifest = json.loads((folder / "codegen_manifest.json").read_text(encoding="utf-8"))
    files, hashes = manifest["files"], manifest["file_hashes"]
    if not isinstance(files, list) or not files or set(files) != set(hashes) or "flight_fsm.py" not in files:
        raise ValueError("generated files and hashes required")
    for name in files:
        path = folder / name
        if not isinstance(name, str) or Path(name).is_absolute() or not path.resolve().is_relative_to(folder) or path.is_symlink():
            raise ValueError("generated path escapes output folder")
        if hashlib.sha256(path.read_bytes()).hexdigest() != hashes[name]:
            raise ValueError(f"generated file hash mismatch: {name}")
    sources = {name: (ROOT / manifest[name + "_source"]).resolve() for name in ("model", "flow", "review")}
    if hashlib.sha256((sources["model"] / "state_model.json").read_bytes()).hexdigest() != manifest["model_sha256"]:
        raise ValueError("generated model hash mismatch")
    if hashlib.sha256((sources["review"] / "review_status.json").read_bytes()).hexdigest() != manifest["review_status_sha256"]:
        raise ValueError("generated review status hash mismatch")
    from avmbd.codegen import generate
    verified = generate(sources["model"], sources["flow"], sources["review"], folder, check=True)
    module = types.ModuleType("_av_generated_" + hashlib.sha256(str(folder).encode()).hexdigest())
    module.__file__ = str(folder / "flight_fsm.py")
    # ponytail: codegen emits one self-contained module; execute verified bytes without a .pyc cache.
    exec(compile(verified["flight_fsm.py"], module.__file__, "exec", dont_inherit=True), module.__dict__)
    factory = module.FlightFsm
    if not callable(factory):
        raise ValueError("FlightFsm factory required")
    return factory


def validate_message(row):
    if not isinstance(row, dict) or type(row.get("t_ms")) is not int or row["t_ms"] < 0 or not isinstance(row.get("message_id"), str) or not row["message_id"] or not isinstance(row.get("payload"), dict):
        raise ValueError("message requires nonnegative integer t_ms, message_id and payload")


def evaluate_scenario(fsm, input_rows, expected):
    if not isinstance(input_rows, list) or not isinstance(expected, dict):
        raise ValueError("scenario input list and expected mapping required")
    for row in input_rows:
        validate_message(row)
    states, emissions = expected.get("state_at"), expected.get("emitted")
    if not isinstance(states, list) or not isinstance(emissions, list) or not (states or emissions):
        raise ValueError("nonempty expected state_at or emitted checkpoints required")
    for row in states:
        if not isinstance(row, dict) or type(row.get("t_ms")) is not int or row["t_ms"] < 0 or not isinstance(row.get("state"), str):
            raise ValueError("invalid expected state checkpoint")
    for row in emissions:
        if not isinstance(row, dict) or type(row.get("t_ms")) is not int or row["t_ms"] < 0 or not isinstance(row.get("message_id"), str) or not isinstance(row.get("match"), dict):
            raise ValueError("invalid expected emission")
    initial_state = fsm.state
    history, actual, transitions = [], [], []
    for message in sorted(input_rows, key=lambda row: row["t_ms"]):
        try:
            outputs = fsm.step(copy.deepcopy(message))
            if not isinstance(fsm.state, str) or not isinstance(outputs, list):
                raise ValueError("FSM state/output interface mismatch")
            for output in outputs:
                if not isinstance(output, dict) or not isinstance(output.get("message_id"), str) or not isinstance(output.get("payload"), dict):
                    raise ValueError("FSM emitted message interface mismatch")
                actual.append({**copy.deepcopy(output), "t_ms": message["t_ms"]})
            history.append((message["t_ms"], fsm.state))
            transition = getattr(fsm, "last_transition_id", None)
            if transition is not None:
                if not isinstance(transition, str):
                    raise ValueError("FSM transition observation must be a string or None")
                transitions.append(transition)
        except Exception as exc:
            return {"passed": False, "state_mismatches": len(states), "emitted_mismatches": len(emissions), "first_diff_t_ms": message["t_ms"], "execution_error": f"{type(exc).__name__}: {exc}", "executed_transition_ids": transitions}
    diffs = []
    for checkpoint in states:
        observed = initial_state
        for time, state in history:
            if time > checkpoint["t_ms"]:
                break
            observed = state
        if observed != checkpoint["state"]:
            diffs.append(checkpoint["t_ms"])
    candidates = [[index for index, output in enumerate(actual) if output["message_id"] == item["message_id"]
                   and abs(output["t_ms"] - item["t_ms"]) <= 20
                   and all(key in output["payload"] and output["payload"][key] == value for key, value in item["match"].items())]
                  for item in emissions]
    assigned = {}

    def match(index, visited):
        for output in candidates[index]:
            if output in visited:
                continue
            visited.add(output)
            if output not in assigned or match(assigned[output], visited):
                assigned[output] = index
                return True
        return False

    missed = [emissions[index]["t_ms"] for index in range(len(emissions)) if not match(index, set())]
    return {"passed": not (diffs or missed), "state_mismatches": len(diffs), "emitted_mismatches": len(missed), "first_diff_t_ms": min(diffs + missed) if diffs or missed else None, "executed_transition_ids": transitions}


def read_inputs(path):
    rows = []
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != ["t_ms", "message_id", "payload_json"]:
            raise ValueError("scenario CSV header mismatch")
        for row in reader:
            item = {"t_ms": int(row["t_ms"]), "message_id": row["message_id"], "payload": json.loads(row["payload_json"])}
            validate_message(item)
            rows.append(item)
    return rows


def run_scenarios(factory, scenarios):
    folders = sorted(path for path in Path(scenarios).iterdir() if path.is_dir())
    if not folders:
        raise ValueError("at least one scenario required")
    results = []
    for folder in folders:
        expected = json.loads((folder / "expected.json").read_text(encoding="utf-8"))
        result = evaluate_scenario(factory(), read_inputs(folder / "input.csv"), expected)
        results.append({"scenario_id": folder.name, **result})
    return {"scenario_set": Path(scenarios).name, "results": results, "passed_count": sum(row["passed"] for row in results), "total": len(results), "nominal_passed": any(row["scenario_id"] == "nominal" and row["passed"] for row in results)}


def main(argv=None):
    parser = argparse.ArgumentParser(description="Execute reviewed generated code against open-loop scenarios")
    for name in ("codegen", "scenarios", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        record_eval_access([args.scenarios], args.output)
        result = run_scenarios(load_fsm(args.codegen), args.scenarios)
        args.output.mkdir(parents=True, exist_ok=True)
        write_json(args.output / "scenario_report.json", result)
    except (OSError, ValueError, KeyError, TypeError, ImportError, AttributeError, subprocess.SubprocessError) as exc:
        print(f"[Fail] scenarios: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print(f"[{'Pass' if result['passed_count'] == result['total'] else 'Fail'}] scenarios={result['passed_count']}/{result['total']} nominal_passed={result['nominal_passed']}")
    return 0 if result["passed_count"] == result["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
