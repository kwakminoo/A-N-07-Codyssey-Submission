import csv
import json
from pathlib import Path

import pytest

from avtrace.classify import adoption_exclusions, main, numeric_mismatches, requirement_numbers


ROOT = Path(__file__).resolve().parents[1]


CONFLICTS = [
    {"req_a": "SRS-701", "req_b": "SRS-702", "parameter": "level_x", "value_a": 6.0, "value_b": 7.0},
    {"req_a": "SRS-703", "req_b": "SRS-704", "parameter": "level_y", "value_a": 10.0, "value_b": 11.0},
]


def report(tmp_path, rows, headers=("채택 요구사항", "채택 값")):
    path = tmp_path / "REPORT.md"
    lines = ["| " + " | ".join(headers) + " |", "| " + " | ".join(["---"] * len(headers)) + " |"]
    lines += ["| " + " | ".join(row) + " |" for row in rows]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def test_complete_adoptions_exclude_only_the_other_requirement_constant(tmp_path):
    path = report(tmp_path, [("SRS-701", "6"), ("SRS-704", "11")])
    assert adoption_exclusions(CONFLICTS, path) == {"SRS-702": [("level_x", 7.0)], "SRS-703": [("level_y", 10.0)]}


@pytest.mark.parametrize("rows", [
    [("SRS-701", "6")],
    [("SRS-999", "6"), ("SRS-704", "11")],
    [("SRS-701", "99"), ("SRS-704", "11")],
    [("SRS-701", "7"), ("SRS-704", "11")],
    [("SRS-701", "6 V"), ("SRS-704", "11")],
    [("SRS-701", "NaN"), ("SRS-704", "11")],
    [("SRS-701", "inf"), ("SRS-704", "11")],
    [("SRS-701", "-inf"), ("SRS-704", "11")],
    [("", "6"), ("SRS-704", "11")],
    [("SRS-701", ""), ("SRS-704", "11")],
    [("SRS-701", "6"), ("SRS-702", "7"), ("SRS-704", "11")],
])
def test_incomplete_or_invalid_adoption_table_fails(tmp_path, rows):
    with pytest.raises(ValueError, match="adoption"):
        adoption_exclusions(CONFLICTS, report(tmp_path, rows))


def test_recommendation_columns_do_not_confirm_adoption(tmp_path):
    path = report(tmp_path, [("SRS-701", "6"), ("SRS-704", "11")], headers=("추천 요구사항", "추천 값"))
    with pytest.raises(ValueError, match="adoption"):
        adoption_exclusions(CONFLICTS, path)


@pytest.mark.parametrize("headers,row", [
    (("채택 요구사항", "채택 값", "채택 값"), ("SRS-701", "99", "6")),
    (("채택 요구사항", "채택 요구사항", "채택 값"), ("SRS-999", "SRS-701", "6")),
    (("충돌 요구사항", "충돌 요구사항", "채택 요구사항", "채택 값"), ("SRS-703 / SRS-704", "SRS-701 / SRS-702", "SRS-701", "6")),
    (("변수", "변수", "채택 요구사항", "채택 값"), ("level_y", "level_x", "SRS-701", "6")),
])
def test_duplicate_consumed_headers_cannot_overwrite_invalid_cells(tmp_path, headers, row):
    with pytest.raises(ValueError, match="adoption"):
        adoption_exclusions(CONFLICTS[:1], report(tmp_path, [row], headers=headers))


@pytest.mark.parametrize("extra", [("SRS-701", "99"), ("SRS-701", "6 V"), ("SRS-999", "6"), ("SRS-701", "6"), ("SRS-701",), ("SRS-701", "6", "extra")])
def test_invalid_or_duplicate_row_cannot_hide_behind_an_older_valid_row(tmp_path, extra):
    path = report(tmp_path, [("SRS-701", "6"), ("SRS-704", "11"), extra])
    with pytest.raises(ValueError, match="adoption"):
        adoption_exclusions(CONFLICTS, path)


@pytest.mark.parametrize("value", ["9" * 400, "-" + "9" * 400])
def test_adopted_numeric_value_must_be_finite(tmp_path, value):
    conflicts = [{**CONFLICTS[0], "value_a": float(value)}]
    with pytest.raises(ValueError, match="adoption"):
        adoption_exclusions(conflicts, report(tmp_path, [("SRS-701", value)]))


@pytest.mark.parametrize("pair,variable", [("SRS-703 / SRS-704", "level_x"), ("SRS-701 / SRS-702", "level_y")])
def test_explicit_pair_and_variable_must_match_the_adopted_requirement(tmp_path, pair, variable):
    path = report(tmp_path, [(pair, variable, "SRS-701", "6")], headers=("충돌 요구사항", "변수", "채택 요구사항", "채택 값"))
    with pytest.raises(ValueError, match="adoption"):
        adoption_exclusions(CONFLICTS[:1], path)


def test_same_adopted_requirement_can_resolve_different_explicit_pairs(tmp_path):
    conflicts = [CONFLICTS[0], {"req_a": "SRS-701", "req_b": "SRS-703", "parameter": "level_y", "value_a": 6.0, "value_b": 8.0}]
    path = report(tmp_path, [("SRS-701 / SRS-702", "level_x", "SRS-701", "6"), ("SRS-701 / SRS-703", "level_y", "SRS-701", "6")], headers=("충돌 요구사항", "변수", "채택 요구사항", "채택 값"))
    assert adoption_exclusions(conflicts, path) == {"SRS-702": [("level_x", 7.0)], "SRS-703": [("level_y", 8.0)]}


def test_exclusion_preserves_other_variables_equal_numbers_and_sample_count(tmp_path):
    exclusions = adoption_exclusions(CONFLICTS[:1], report(tmp_path, [("SRS-701", "6")]))
    source = {"id": "SRS-702", "text": "level_x 가 7 V 미만인 표본이 연속 10개 들어오면 동작한다. level_y 기준값은 7 V 이다.", "phase": "ALL"}
    interfaces = {"messages": [{"fields": [{"name": "level_x", "unit": "V"}, {"name": "level_y", "unit": "V"}]}]}
    assert requirement_numbers(source, exclusions) == {7.0, 10.0}
    assert numeric_mismatches({"guard": "level_y = 7 V"}, [source], interfaces, exclusions) == []
    assert numeric_mismatches({"guard": "level_x < 6 V for 10 samples"}, [source], interfaces, exclusions)[0]["claim"]["variable"] == "level_x"
    mismatches = numeric_mismatches({"guard": "level_x < 7 V for 11 samples"}, [source], interfaces, exclusions)
    assert {row["claim"]["variable"] for row in mismatches} == {"level_x", "level_x.sample_count"}


@pytest.mark.parametrize("complete", [False, True])
def test_final_classify_cli_uses_only_complete_development_fixture_adoptions(tmp_path, complete):
    conflicts = json.loads((ROOT / "outputs/trace/trace_report.json").read_text(encoding="utf-8"))["conflicts"]
    choices = [(row["req_a"], str(row["value_a"])) for row in conflicts]
    adopted = report(tmp_path, choices if complete else choices[:1])
    policy = tmp_path / "policy.yaml"
    policy.write_text("status: approved\napproved_by: development_fixture_only\nnumeric_direction: element_in_requirements\nrules: {}\n", encoding="utf-8")
    output = tmp_path / "development_fixture_output"
    code = main(["--spec", str(ROOT / "outputs/spec"), "--search", str(ROOT / "outputs/search_dev"), "--arch", str(ROOT / "outputs/arch"),
                 "--index", str(ROOT / "outputs/index"), "--policy", str(policy), "--report", str(adopted), "--output", str(output)])
    if not complete:
        assert code != 0 and not output.exists()
    else:
        assert code == 0
        with (output / "error_log.csv").open(encoding="utf-8", newline="") as stream:
            errors = list(csv.DictReader(stream))
        assert len(errors) == 50
        assert {"error_id", "artifact_id", "error_type", "evidence", "detected_by"} <= errors[0].keys()
        classification = json.loads((output / "classification_report.json").read_text(encoding="utf-8"))
        assert classification["numeric_check_status"] == "checked"
        assert classification["numeric_unexamined"] == []
        assert classification["counts"]["current"] == {"검색 실패": 4, "요구사항 누락": 1}
