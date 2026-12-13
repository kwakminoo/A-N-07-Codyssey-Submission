import csv
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest
import yaml

from avspec.parse import parse_spec


ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def spec(tmp_path):
    target = tmp_path / "arbitrary_name"
    shutil.copytree(ROOT / "spec_pkg", target)
    return target


def failed_names(report):
    return {check["name"] for check in report["checks"] if not check["passed"]}


def edit_csv(path, mutation):
    with path.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        headers, rows = reader.fieldnames, list(reader)
    mutation(rows)
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=headers)
        writer.writeheader()
        writer.writerows(rows)


def edit_yaml(path, mutation):
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    mutation(data)
    path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")


def test_official_normal_and_schema():
    rows, report = parse_spec(ROOT / "spec_pkg")
    assert report["passed"] is True
    assert len(report["checks"]) == 8
    assert report["counts"] == {"con": 12, "sys": 16, "srs": 48, "messages": 10, "sensors": 4}
    assert len(rows) == 76
    assert all(set(row) == {"id", "level", "parent", "text", "type", "phase", "verify_method"} for row in rows)
    assert all(row["type"] == row["verify_method"] == "" for row in rows if row["level"] != "srs")


def test_official_invalid_has_four_independent_failures():
    _, report = parse_spec(ROOT / "spec_pkg_invalid")
    assert report["passed"] is False
    assert failed_names(report) == {"unique_ids", "parents_exist", "valid_types", "message_fields"}


@pytest.mark.parametrize("error,expected", [("duplicate", "unique_ids"), ("parent", "parents_exist"), ("type", "valid_types"), ("unit", "message_fields"), ("verify", "valid_verify_methods"), ("period", "sensor_periods")])
def test_isolated_errors_do_not_depend_on_filenames(spec, error, expected):
    if error == "duplicate":
        edit_csv(spec / "software_requirements.csv", lambda rows: rows[1].update(srs_id=rows[0]["srs_id"]))
    elif error in {"parent", "type", "verify"}:
        key, value = {"parent": ("parent", "SYS-DOES-NOT-EXIST"), "type": ("type", "unknown"), "verify": ("verify_method", "unknown")}[error]
        edit_csv(spec / "software_requirements.csv", lambda rows: rows[0].update({key: value}))
    elif error == "unit":
        edit_yaml(spec / "interfaces.yaml", lambda data: data["messages"][0]["fields"][0].pop("unit"))
    else:
        edit_yaml(spec / "hardware.yaml", lambda data: data["sensors"][0].update(period_ms=21))
    _, report = parse_spec(spec)
    assert failed_names(report) == {expected}


@pytest.mark.parametrize("field,value", [("unit", None), ("unit", " "), ("unit", 2), ("range", None), ("range", []), ("range", [2, 1]), ("range", [False, 1]), ("range", [float("nan"), 1]), ("type", ["float"]), ("name", None)])
def test_bad_message_fields_are_rejected(spec, field, value):
    edit_yaml(spec / "interfaces.yaml", lambda data: data["messages"][0]["fields"][0].update({field: value}))
    _, report = parse_spec(spec)
    assert "message_fields" in failed_names(report)


@pytest.mark.parametrize("value", [None, 0, -20, True, "20", 21, float("inf")])
def test_bad_sensor_periods_are_rejected(spec, value):
    edit_yaml(spec / "hardware.yaml", lambda data: data["sensors"][0].update(period_ms=value))
    _, report = parse_spec(spec)
    assert "sensor_periods" in failed_names(report)


@pytest.mark.parametrize("contents", ["[broken", "null", "[]", "messages: null", "messages: [null]", "messages: wrong"])
def test_malformed_yaml_is_a_reported_failure(spec, contents):
    (spec / "interfaces.yaml").write_text(contents, encoding="utf-8")
    _, report = parse_spec(spec)
    assert report["passed"] is False
    assert "files_readable" in failed_names(report)


def test_missing_file_and_broken_csv(spec):
    (spec / "hardware.yaml").unlink()
    (spec / "conops.csv").write_text("con_id,text,phase\nCON-001,only two\n", encoding="utf-8")
    _, report = parse_spec(spec)
    assert report["passed"] is False
    assert "files_readable" in failed_names(report)


@pytest.mark.parametrize("source,code,fails", [("spec_pkg", 0, 0), ("spec_pkg_invalid", 1, 4), ("missing-package", 1, None)])
def test_parse_cli_stdout_and_exit(tmp_path, source, code, fails):
    output = tmp_path / "out"
    result = subprocess.run([sys.executable, "-m", "avspec.parse", "--input", str(ROOT / source), "--output", str(output)], cwd=ROOT, env={**os.environ, "PYTHONIOENCODING": "utf-8"}, capture_output=True, text=True, encoding="utf-8")
    assert result.returncode == code
    assert "Traceback" not in result.stderr
    lines = result.stdout.splitlines()
    assert len(lines) == 8
    assert all(line.startswith(("[Pass]", "[Fail]")) for line in lines)
    assert all(f"{key}=" in lines[-1] for key in ("con", "sys", "srs", "messages", "sensors"))
    if fails is not None:
        assert sum(line.startswith("[Fail]") for line in lines) == fails
    report = json.loads((output / "parse_report.json").read_text(encoding="utf-8"))
    assert report["passed"] == (code == 0)


@pytest.mark.parametrize("filename,code", [("hardware.yaml", 1), ("interfaces.yaml", 0)])
def test_large_yaml_integer_does_not_overflow_cli(spec, tmp_path, filename, code):
    if filename == "hardware.yaml":
        edit_yaml(spec / filename, lambda data: data["sensors"][0].update(period_ms=10**400 + 1))
    else:
        edit_yaml(spec / filename, lambda data: data["messages"][0]["fields"][0].update(range=[0, 10**400]))
    output = tmp_path / "large-number-output"
    result = subprocess.run([sys.executable, "-m", "avspec.parse", "--input", str(spec), "--output", str(output)], cwd=ROOT, env={**os.environ, "PYTHONIOENCODING": "utf-8"}, capture_output=True, text=True, encoding="utf-8")
    assert result.returncode == code
    assert "Traceback" not in result.stderr
    assert len(result.stdout.splitlines()) == 8
    assert json.loads((output / "parse_report.json").read_text(encoding="utf-8"))["passed"] == (code == 0)
