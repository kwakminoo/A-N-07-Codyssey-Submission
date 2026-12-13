import json
from pathlib import Path

import pytest

from avtrace.build import build_matrix, main


def put(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


@pytest.fixture
def inputs(tmp_path):
    spec, arch = tmp_path / "spec", tmp_path / "arch"
    spec.mkdir()
    rows = [{"id": "R", "level": "srs", "parent": "P", "text": "sample", "type": "function", "phase": "ALL", "verify_method": "test"}]
    (spec / "requirements.jsonl").write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    put(arch / "architecture.json", {"functions": [{"id": "F", "req_ids": ["R"]}], "components": [], "links": []})
    return spec, arch, tmp_path


def test_missing_future_inputs_are_blank_and_untested(inputs):
    spec, arch, _ = inputs
    row = build_matrix(spec, arch)[0]
    assert row["status"] == "untested"
    assert row["function_ids"] == "F"
    assert all(row[k] == "" for k in ("transition_ids", "code_symbols", "test_ids"))
    assert set(row) == {"req_id", "req_type", "verify_method", "function_ids", "component_ids", "transition_ids", "code_symbols", "test_ids", "status"}


@pytest.mark.parametrize("method,status", [("test", "untested"), ("analysis", "linked"), ("inspection", "linked")])
def test_method_status_without_actual_test(inputs, method, status):
    spec, arch, _ = inputs
    path = spec / "requirements.jsonl"
    row = json.loads(path.read_text()); row["verify_method"] = method
    path.write_text(json.dumps(row))
    assert build_matrix(spec, arch)[0]["status"] == status


@pytest.mark.parametrize("xml,status", [
    ("<testsuite><testcase name='T'/></testsuite>", "verified"),
    ("<testsuite><testcase name='T'><failure/></testcase></testsuite>", "failed"),
    ("<testsuite><testcase name='T'><error/></testcase></testsuite>", "failed"),
    ("<testsuite><testcase name='T'><skipped/></testcase></testsuite>", "untested"),
    ("<testsuite><testcase name='OTHER'/></testsuite>", "untested"),
])
def test_junit_exact_names_and_real_outcomes(inputs, xml, status):
    spec, arch, base = inputs
    tests = base / "tests"
    put(tests / "test_manifest.json", {"tests": [{"test_id": "T", "file": "test_x.py", "verifies": ["R"], "covers_transitions": []}]})
    result = base / "junit.xml"; result.write_text(xml)
    assert build_matrix(spec, arch, tests=tests, test_results=result)[0]["status"] == status


def test_missing_one_mapped_result_is_not_verified(inputs):
    spec, arch, base = inputs
    put(base / "tests/test_manifest.json", {"tests": [{"test_id": name, "verifies": ["R"]} for name in ("A", "B")]})
    result = base / "junit.xml"; result.write_text("<testsuite><testcase name='A'/></testsuite>")
    assert build_matrix(spec, arch, tests=base / "tests", test_results=result)[0]["status"] == "untested"


def test_transition_only_connection_and_codegen_manifest(inputs):
    spec, arch, base = inputs
    put(arch / "architecture.json", {"functions": [], "components": [], "links": []})
    assert build_matrix(spec, arch)[0]["status"] == "uncovered"
    put(base / "model/state_model.json", {"transitions": [{"id": "TR-9", "req_ids": ["R"]}]})
    put(base / "code/codegen_manifest.json", {"trace_tags": [{"symbol": "FlightFsm.step", "req_ids": ["R"]}]})
    row = build_matrix(spec, arch, model=base / "model", codegen=base / "code")[0]
    assert row["transition_ids"] == "TR-9" and row["code_symbols"] == "FlightFsm.step"
    assert row["status"] == "untested"


def test_real_baseline_and_cli_reproducibility(tmp_path):
    root = Path(__file__).resolve().parents[1]
    rows = build_matrix(root / "outputs/spec", root / "outputs/arch")
    assert len(rows) == 48
    assert [r["req_id"] for r in rows if r["status"] == "uncovered"] == ["SRS-002"]
    assert not any(r["status"] in {"verified", "failed"} for r in rows)
    for folder in (tmp_path / "one", tmp_path / "two"):
        assert main(["--spec", str(root / "outputs/spec"), "--arch", str(root / "outputs/arch"), "--output", str(folder)]) == 0
    assert (tmp_path / "one/trace_matrix.csv").read_bytes() == (tmp_path / "two/trace_matrix.csv").read_bytes()


def test_transition_coverage_maps_test_without_fabricating_results(inputs):
    spec, arch, base = inputs
    put(base / "model/state_model.json", {"transitions": [{"id": "TR-Z", "req_ids": ["R"]}]})
    put(base / "tests/test_manifest.json", {"tests": [{"test_id": "T", "verifies": [], "covers_transitions": ["TR-Z"]}]})
    result = base / "junit.xml"
    result.write_text("<testsuite><testcase name='T'/></testsuite>")
    row = build_matrix(spec, arch, model=base / "model", tests=base / "tests", test_results=result)[0]
    assert row["test_ids"] == "T" and row["status"] == "verified"


@pytest.mark.parametrize("payload", ["[]", "{\"functions\": false, \"components\": [], \"links\": []}"])
def test_malformed_architecture_cli_fails_before_output(inputs, payload):
    spec, arch, base = inputs
    (arch / "architecture.json").write_text(payload, encoding="utf-8")
    output = base / "out"
    assert main(["--spec", str(spec), "--arch", str(arch), "--output", str(output)]) == 1
    assert not output.exists()
