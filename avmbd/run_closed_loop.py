import argparse
import hashlib
import importlib.util
import inspect
import json
from pathlib import Path
import subprocess
import sys

import yaml

from avmbd import invariants as invariant_module
from avmbd.run_scenarios import load_fsm, record_eval_access
from avspec.files import write_json


def apply_invariants(records, invariants):
    if not isinstance(invariants, dict) or not invariants or any(not name.startswith("inv_") or not callable(fn) for name, fn in invariants.items()):
        raise ValueError("at least one named invariant is required")
    if not isinstance(records, list) or not records:
        raise ValueError("nonempty closed-loop records required")
    times = [row["t_ms"] for row in records]
    if any(type(time) is not int or time < 0 for time in times) or times != sorted(times):
        raise ValueError("closed-loop records require ordered integer times")
    violations = []
    for name, function in sorted(invariants.items()):
        try:
            returned = function(records)
        except Exception as exc:
            raise ValueError(f"invariant {name} failed: {type(exc).__name__}: {exc}") from exc
        if not isinstance(returned, list) or any(type(time) is not int or time not in set(times) for time in returned):
            raise ValueError(f"invariant {name} must return integer times from its input records")
        violations.extend({"invariant_id": name, "t_ms": time} for time in sorted(set(returned)))
    return sorted(violations, key=lambda row: (row["t_ms"], row["invariant_id"]))


def run_closed_loop(factory, scenarios, run_scenario, invariants, faulty_factory, defects, faulty_checks):
    identities = [scenario["scenario_id"] for scenario in scenarios]
    if not identities or len(set(identities)) != len(identities) or not defects or len(set(defects)) != len(defects) or set(faulty_checks) != set(defects) or not set(faulty_checks.values()) <= set(identities):
        raise ValueError("unique scenarios, defects and designated faulty checks required")
    results = []
    for scenario in scenarios:
        records = run_scenario(factory(), scenario)
        violations = apply_invariants(records, invariants)
        results.append({"scenario_id": scenario["scenario_id"], "violations": violations, "passed": not violations})
    faulty, by_invariant = [], {name: [] for name in sorted(invariants)}
    for defect in sorted(defects):
        designated = set()
        for scenario in scenarios:
            violations = apply_invariants(run_scenario(faulty_factory(defect), scenario), invariants)
            if scenario["scenario_id"] == faulty_checks[defect]:
                designated.update(row["invariant_id"] for row in violations)
        detected_by = sorted(designated)
        faulty.append({"defect": defect, "detected_by": detected_by, "detected": bool(detected_by)})
        for name in detected_by:
            by_invariant[name].append(defect)
    return {"results": results, "faulty": faulty, "by_invariant": [{"invariant_id": name, "defects": defects} for name, defects in by_invariant.items()],
            "faulty_detected": all(row["detected"] for row in faulty), "passed_count": sum(row["passed"] for row in results), "total": len(results),
            "nominal_passed": any(row["scenario_id"] == "nominal" and row["passed"] for row in results)}


def load_module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def approved_invariants(policy_path):
    policy = yaml.safe_load(Path(policy_path).read_text(encoding="utf-8"))
    if not isinstance(policy, dict) or policy.get("status") != "approved" or not isinstance(policy.get("approved_by"), str) or not policy["approved_by"].strip():
        raise ValueError("human safety invariant approval is pending")
    source_hash = hashlib.sha256(Path(invariant_module.__file__).read_bytes()).hexdigest()
    if policy.get("invariants_sha256") != source_hash:
        raise ValueError("approved safety invariant hash does not match current source")
    functions = {name: fn for name, fn in vars(invariant_module).items() if name.startswith("inv_") and inspect.isfunction(fn)}
    if len(functions) < 3:
        raise ValueError("at least three approved safety invariants required")
    return functions


def main(argv=None):
    parser = argparse.ArgumentParser(description="Execute reviewed code and approved invariants against a supplied plant")
    for name in ("codegen", "plant", "scenarios", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--safety-policy", type=Path, default=Path("configs/safety_policy.yaml"))
    args = parser.parse_args(argv)
    try:
        record_eval_access([args.scenarios, args.plant], args.output)
        functions = approved_invariants(args.safety_policy)
        factory = load_fsm(args.codegen)
        plant = load_module(args.plant / "plant.py", "_av_supplied_plant")
        faulty = load_module(args.scenarios.parent / "faulty_fsm.py", "_av_supplied_faulty")
        data = json.loads(args.scenarios.read_text(encoding="utf-8"))
        result = run_closed_loop(factory, plant.load_scenarios(args.scenarios), plant.run_scenario, functions, faulty.FaultyFsm, faulty.FAULTY_DEFECTS, data["faulty_checks"])
        args.output.mkdir(parents=True, exist_ok=True)
        write_json(args.output / "closed_loop_report.json", result)
    except (OSError, ValueError, KeyError, TypeError, ImportError, AttributeError, subprocess.SubprocessError) as exc:
        print(f"[Fail] closed loop: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    passed = result["passed_count"] == result["total"] and result["faulty_detected"]
    print(f"[{'Pass' if passed else 'Fail'}] closed_loop={result['passed_count']}/{result['total']} faulty_detected={result['faulty_detected']}")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
