import copy
import json
from pathlib import Path

import pytest
import yaml

from avtrace.check import detect_candidates, architecture_review, main


def req(identity, text, parent="P", kind="function"):
    return {"id": identity, "level": "srs", "parent": parent, "text": text, "type": kind, "phase": "ALL", "verify_method": "test"}


@pytest.fixture
def documents():
    interfaces = {"messages": [{"message_id": "DATA", "period_ms": 20, "fields": [{"name": "level_x", "type": "float", "unit": "V", "range": [0, 12]}]}]}
    hardware = {"sensors": [{"sensor_id": "S", "period_ms": 20, "output_message": "DATA"}]}
    return interfaces, hardware


def test_content_threshold_conflict_not_ids_or_counts(documents):
    interfaces, hardware = documents
    rows = [req("renamed-a", "level_x 가 6.1 V 미만이면 SAFE 로 간다."), req("other-b", "level_x 기준값은 6.5 V 로 한다.")]
    conflicts, _, mismatches = detect_candidates(rows, interfaces, hardware)
    assert len(conflicts) == 1 and not mismatches
    assert {conflicts[0]["value_a"], conflicts[0]["value_b"]} == {6.1, 6.5}
    rows[1]["text"] = "level_x 기준값은 6.1 V 로 한다."
    assert detect_candidates(rows, interfaces, hardware)[0] == []


def test_different_parent_same_variable_conflicts_but_sample_count_does_not(documents):
    interfaces, hardware = documents
    rows = [req("A", "level_x 가 6 V 미만이다."), req("B", "level_x 기준값은 7 V 로 한다.", parent="OTHER"), req("C", "level_x 표본이 연속 10개 들어오면 동작한다.")]
    conflicts = detect_candidates(rows, interfaces, hardware)[0]
    assert len(conflicts) == 1 and {conflicts[0]["req_a"], conflicts[0]["req_b"]} == {"A", "B"}


@pytest.mark.parametrize("text,field", [("DATA 의 level_x 는 mV 단위 정수로 보낸다.", "level_x"), ("DATA 의 level_x 는 -5 V 부터 15 V 까지 표현한다.", "level_x"), ("DATA 는 40 ms 주기로 받는다.", "period_ms")])
def test_independent_interface_candidates(documents, text, field):
    interfaces, hardware = documents
    _, _, mismatch = detect_candidates([req("NEW", text, kind="interface")], interfaces, hardware)
    assert len(mismatch) == 1 and mismatch[0]["message_id"] == "DATA" and mismatch[0]["field"] == field


def test_unit_and_type_difference_one_field_incident(documents):
    interfaces, hardware = documents
    _, _, mismatch = detect_candidates([req("X", "DATA 의 level_x 는 mV 단위 정수로 보낸다.", kind="interface")], interfaces, hardware)
    assert len(mismatch) == 1 and "unit" in mismatch[0]["detail"] and "type" not in mismatch[0]["detail"]


def test_unrefined_is_direct_parent_graph(documents):
    interfaces, hardware = documents
    rows = [dict(req("P", "parent"), level="sys", parent="C"), dict(req("U", "unrefined"), level="sys", parent="C"), req("child", "level_x 가 6 V 미만이다.")]
    assert detect_candidates(rows, interfaces, hardware)[1] == ["U"]


def test_additional_quality_checks_are_separate_advisories():
    arch = {"functions": [{"id": "F", "req_ids": ["R"]}, {"id": "UNOWNED", "req_ids": []}], "components": [{"id": "A", "req_ids": [], "function_ids": ["F"], "message_ids": []}, {"id": "B", "req_ids": [], "function_ids": ["F"], "message_ids": []}], "links": [{"from": "A", "to": "B", "message_id": "MSG"}]}
    report = architecture_review([req("R", "source")], arch)
    assert report["official_gate"] is False
    assert report["orphan_functions"] == ["UNOWNED"]
    assert report["multiply_assigned_functions"][0]["function_id"] == "F"
    assert report["link_message_inconsistencies"]


def test_pending_policy_blocks_final_but_draft_records_candidates(tmp_path):
    root = Path(__file__).resolve().parents[1]
    policy = tmp_path / "policy.yaml"
    policy.write_text(yaml.safe_dump({"status": "pending", "approved_by": None, "rules": {}, "numeric_direction": None}))
    output = tmp_path / "final"
    base = ["--spec", str(root / "outputs/spec"), "--arch", str(root / "outputs/arch"), "--policy", str(policy), "--output", str(output)]
    assert main(base) == 1 and not output.exists()
    assert main([*base, "--draft"]) == 0
    report = json.loads((output / "trace_report.json").read_text(encoding="utf-8"))
    assert report["decision_status"] == "candidate"
    assert report["uncovered_requirements"] == ["SRS-002"]
    assert {"requirements", "linked", "uncovered", "unrefined", "conflicts", "interface_mismatches"} <= report["summary"].keys()


def test_field_extraction_stops_before_other_named_field():
    interfaces = {"messages": [{"message_id": "DATA", "period_ms": 20, "fields": [
        {"name": "temperature", "unit": "C", "type": "float", "range": [-20, 80]},
        {"name": "voltage_v", "unit": "V", "type": "float", "range": [0, 12]}]}]}
    rows = [req("A", "temperature 를 확인하고 voltage_v 가 7 V 미만이면 SAFE."), req("B", "temperature 기준값은 6 V 이다.")]
    assert detect_candidates(rows, interfaces, {"sensors": []})[0] == []
    rows = [req("X", "DATA 의 temperature 는 C 단위이고 voltage_v 는 mV 단위 정수로 보낸다.", kind="interface")]
    mismatch = detect_candidates(rows, interfaces, {"sensors": []})[2]
    assert len(mismatch) == 1 and mismatch[0]["field"] == "voltage_v"
    assert "unit" in mismatch[0]["detail"] and "type" not in mismatch[0]["detail"]


def test_field_extraction_stops_at_sentence_boundary(documents):
    interfaces, hardware = documents
    rows = [req("A", "level_x 를 확인한다. 다른 항목 기준은 7 V 미만이다."), req("B", "level_x 기준값은 6 V 이다.")]
    assert detect_candidates(rows, interfaces, hardware)[0] == []


@pytest.mark.parametrize('second', [
    'BOOST 상태에서 level_x 가 7 V 미만이면 SAFE.',
    'PAD 상태에서 level_x 가 7 mV 미만이면 SAFE.',
    'PAD 상태에서 level_x 가 직전 값과의 차이 7 V 미만이면 SAFE.',
    'PAD 상태에서 level_x 가 7 V 이상이면 ARM 을 수락한다.',
])
def test_incomparable_conditions_units_and_meanings_do_not_conflict(documents, second):
    rows = [req('A', 'PAD 상태에서 level_x 가 6 V 미만이면 SAFE.'), req('B', second, parent='OTHER')]
    assert detect_candidates(rows, *documents)[0] == []


def test_type_only_difference_is_separate_advisory(documents):
    from avtrace.check import interface_type_advisories
    rows = [req('NEW', 'DATA 의 level_x 는 V 단위 정수로 보낸다.', kind='interface')]
    assert detect_candidates(rows, *documents)[2] == []
    advisory = interface_type_advisories(rows, documents[0])
    assert len(advisory) == 1 and advisory[0]['field'] == 'level_x'


@pytest.mark.parametrize('key,value', [('unit', 'mV'), ('range', [-5, 15])])
def test_sensor_field_unit_range_variants_are_official_mismatches(documents, key, value):
    interfaces, hardware = copy.deepcopy(documents)
    field = dict(interfaces['messages'][0]['fields'][0])
    field[key] = value
    hardware['sensors'][0]['fields'] = [field]
    mismatch = detect_candidates([], interfaces, hardware)[2]
    assert len(mismatch) == 1 and key in mismatch[0]['detail']
