import json
from pathlib import Path

import pytest
import yaml

from avtrace.classify import classify_errors, main


ROOT = Path(__file__).resolve().parents[1]


def test_actual_history_is_separate_from_current_and_replay_deduplicated(tmp_path):
    policy = {"status": "pending", "approved_by": None, "rules": {}, "numeric_direction": None}
    rows, report = classify_errors(ROOT / "outputs/spec", ROOT / "outputs/search_dev", ROOT / "outputs/arch", index=ROOT / "outputs/index", policy=policy, draft=True)
    historical = [r for r in rows if r["event_scope"] == "historical"]
    current = [r for r in rows if r["event_scope"] == "current"]
    assert sum(r["error_type"] == "추론 오류" for r in historical) == 44
    assert sum(r["error_type"] == "형식 오류" for r in historical) == 1
    assert sum(r["error_type"] == "검색 실패" for r in current) == 4
    assert [r["artifact_id"] for r in current if r["error_type"] == "요구사항 누락"] == ["SRS-002"]
    assert not [r for r in current if r["error_type"] in {"추론 오류", "형식 오류"}]
    assert report["numeric_check_status"] == "pending"
    again, _ = classify_errors(ROOT / "outputs/spec", ROOT / "outputs/search_dev", ROOT / "outputs/arch", index=ROOT / "outputs/index", policy=policy, draft=True)
    assert rows == again


def test_classify_final_requires_approved_numeric_policy(tmp_path):
    policy = tmp_path / "policy.yaml"
    policy.write_text(yaml.safe_dump({"status": "pending", "approved_by": None, "rules": {}, "numeric_direction": None}))
    output = tmp_path / "out"
    args = ["--spec", str(ROOT / "outputs/spec"), "--search", str(ROOT / "outputs/search_dev"), "--arch", str(ROOT / "outputs/arch"), "--policy", str(policy), "--output", str(output)]
    assert main(args) == 1 and not output.exists()
    assert main([*args, "--draft"]) == 0
    assert (output / "error_log.csv").exists()


def test_history_deduplicates_incidents_but_preserves_distinct_reasons(tmp_path):
    import shutil
    arch = tmp_path / "arch"
    shutil.copytree(ROOT / "outputs/arch", arch)
    path = arch / "rejected_elements.jsonl"
    original = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    repeated = dict(original[0], reasons=["additional_actual_reason"])
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(repeated) + "\n")
    rows, _ = classify_errors(ROOT / "outputs/spec", ROOT / "outputs/search_dev", arch, index=ROOT / "outputs/index", draft=True)
    incidents = [r for r in rows if r["event_scope"] == "historical" and r["call_id"] == repeated["call_id"] and r["artifact_id"] == repeated["artifact_id"]]
    assert len(incidents) == 1
    assert "additional_actual_reason" in incidents[0]["evidence"]
    assert all(reason in incidents[0]["evidence"] for reason in original[0]["reasons"])


def test_current_schema_error_uses_real_generating_call(tmp_path):
    import shutil
    arch = tmp_path / "arch"
    shutil.copytree(ROOT / "outputs/arch", arch)
    path = arch / "architecture.json"
    value = json.loads(path.read_text(encoding="utf-8"))
    function = value["functions"][0]
    function["inputs"] = "must be a list"
    path.write_text(json.dumps(value), encoding="utf-8")
    rows, _ = classify_errors(ROOT / "outputs/spec", ROOT / "outputs/search_dev", arch, index=ROOT / "outputs/index", draft=True)
    errors = [r for r in rows if r["event_scope"] == "current" and r["error_type"] == "형식 오류"]
    assert len(errors) == 1 and errors[0]["artifact_id"] == function["call_id"]
    assert "inputs" in errors[0]["evidence"]


def test_numeric_id_digits_and_unit_exponents_are_not_values():
    from avtrace.check import numeric_values
    assert numeric_values("SRS-123 FN-7 TR-19 x=6.8 m/s^2") == {6.8}


def test_adoption_excludes_only_non_adopted_field_constant(tmp_path):
    from avtrace.classify import adoption_exclusions, requirement_numbers
    from avtrace.check import detect_candidates
    rows = [{"id": name, "level": "srs", "parent": "P", "text": text, "type": "function", "phase": "ALL", "verify_method": "test"} for name, text in [
        ("SRS-501", "level_x 기준값은 6 V 이고 연속 10개를 확인한다."),
        ("SRS-502", "level_x 기준값은 7 V 이고 주기는 20 ms 이다.")]]
    interfaces = {"messages": [{"message_id": "DATA", "period_ms": 20, "fields": [{"name": "level_x", "unit": "V", "type": "float", "range": [0, 12]}]}]}
    conflicts = detect_candidates(rows, interfaces, {"sensors": []})[0]
    report = tmp_path / "REPORT.md"
    report.write_text("| 채택 요구사항 | 채택 값 |\n| --- | --- |\n| SRS-501 | 6 |\n", encoding="utf-8")
    exclusions = adoption_exclusions(conflicts, report)
    assert requirement_numbers(rows[0], exclusions) == {6, 10}
    assert requirement_numbers(rows[1], exclusions) == {20}
    report.write_text("아직 사람이 채택하지 않았다.", encoding="utf-8")
    with pytest.raises(ValueError, match="adoption"):
        adoption_exclusions(conflicts, report)


def test_current_req_ids_schema_error_is_logged_before_trace_mapping(tmp_path):
    import shutil
    arch = tmp_path / "arch"
    shutil.copytree(ROOT / "outputs/arch", arch)
    path = arch / "architecture.json"
    value = json.loads(path.read_text(encoding="utf-8"))
    function = value["functions"][0]
    function["req_ids"] = "SRS-001"
    path.write_text(json.dumps(value), encoding="utf-8")
    rows, _ = classify_errors(ROOT / "outputs/spec", ROOT / "outputs/search_dev", arch, index=ROOT / "outputs/index", draft=True)
    errors = [r for r in rows if r["event_scope"] == "current" and r["error_type"] == "형식 오류"]
    assert any(r["artifact_id"] == function["call_id"] and "req_ids" in r["evidence"] for r in errors)


@pytest.mark.parametrize("change", ["wrong_k", "missing_results", "wrong_hits", "wrong_failure"])
def test_search_evidence_must_be_consistent_top_five(tmp_path, change):
    import shutil
    search = tmp_path / "search"
    shutil.copytree(ROOT / "outputs/search_dev", search)
    path = search / "retrieval_metrics.json"
    value = json.loads(path.read_text(encoding="utf-8"))
    if change == "wrong_k":
        value["k"] = 10
    elif change == "missing_results":
        (search / "retrieval_results.jsonl").unlink()
    elif change == "wrong_hits":
        value["hits"] += 1
    else:
        value["failures"][0]["retrieved_ids"] = ["not_actual_result"]
    path.write_text(json.dumps(value), encoding="utf-8")
    with pytest.raises((ValueError, OSError)):
        classify_errors(ROOT / "outputs/spec", search, ROOT / "outputs/arch", index=ROOT / "outputs/index", draft=True)


@pytest.mark.parametrize("bad_call_id", [[], {}, None, 7, False])
def test_invalid_current_call_id_is_schema_error_without_citation_crash(tmp_path, bad_call_id):
    import shutil
    arch = tmp_path / "arch"
    shutil.copytree(ROOT / "outputs/arch", arch)
    path = arch / "architecture.json"
    value = json.loads(path.read_text(encoding="utf-8"))
    value["functions"][0]["call_id"] = bad_call_id
    path.write_text(json.dumps(value), encoding="utf-8")
    rows, _ = classify_errors(ROOT / "outputs/spec", ROOT / "outputs/search_dev", arch, index=ROOT / "outputs/index", draft=True)
    errors = [r for r in rows if r["event_scope"] == "current" and r["error_type"] == "형식 오류"]
    assert any(r["artifact_id"] == "architecture.json" and r["call_id"] == "" and "call_id" in r["evidence"] for r in errors)
    assert not any(r["event_scope"] == "current" and r["error_type"] == "추론 오류" and r["artifact_id"] == value["functions"][0]["id"] for r in rows)


@pytest.mark.parametrize('text', [
    'temperature 가 6 V 미만이면 동작한다.',
    'PAD 상태에서 level_x 가 6 mV 미만이면 동작한다.',
    'BOOST 상태에서 level_x 가 6 V 미만이면 동작한다.',
    'PAD 상태에서 level_x 가 직전 값과의 차이 6 V 미만이면 동작한다.',
    'PAD 상태에서 level_x 가 6 V 이상이면 동작한다.',
])
def test_same_numeric_value_is_not_support_for_wrong_variable_unit_condition(text):
    from avtrace.classify import numeric_mismatches
    source = {'id':'SRS-601','text':'PAD 상태에서 level_x 가 6 V 미만이면 동작한다.','phase':'PAD'}
    interfaces = {'messages':[{'fields':[{'name':'level_x','unit':'V'},{'name':'temperature','unit':'C'}]}]}
    element = {'name':text}
    assert numeric_mismatches(element, [source], interfaces, {})


def test_no_claim_or_no_numbers_is_not_numeric_omission_error():
    from avtrace.classify import numeric_mismatches
    source = {'id':'SRS-601','text':'level_x 가 6 V 미만이면 10개를 처리한다.','phase':'ALL'}
    interfaces = {'messages':[{'fields':[{'name':'level_x','unit':'V'}]}]}
    assert numeric_mismatches({'name':'level_x 확인 기능','call_id':'CALL-123'}, [source], interfaces, {}) == []
    assert numeric_mismatches({'guard':'level_x < 6 V'}, [source], interfaces, {}) == []
    assert numeric_mismatches({'guard':'level_x < 7 V'}, [source], interfaces, {})


def test_rejected_constant_cannot_support_element_but_other_field_still_can():
    from avtrace.classify import numeric_mismatches
    source = {'id':'SRS-602','text':'level_x 가 7 V 미만이고 temperature 가 8 C 미만이다.','phase':'ALL'}
    interfaces = {'messages':[{'fields':[{'name':'level_x','unit':'V'},{'name':'temperature','unit':'C'}]}]}
    exclusions = {'SRS-602':[('level_x',7.0)]}
    assert numeric_mismatches({'guard':'level_x < 7 V'}, [source], interfaces, exclusions)
    assert numeric_mismatches({'guard':'temperature < 8 C'}, [source], interfaces, exclusions) == []


def test_approved_direction_draft_reports_adoption_pending_and_final_blocks(tmp_path):
    approved = {'status':'approved','approved_by':'user_test_fixture','rules':{},'numeric_direction':'element_in_requirements'}
    empty = tmp_path / 'REPORT.md'; empty.write_text('채택 대기', encoding='utf-8')
    rows, report = classify_errors(ROOT/'outputs/spec', ROOT/'outputs/search_dev', ROOT/'outputs/arch', index=ROOT/'outputs/index', policy=approved, draft=True, report_path=empty)
    assert report['numeric_direction'] == 'element_in_requirements'
    assert report['numeric_check_status'] == 'adoption_pending'
    assert report['numeric_blocked_reason']
    assert not [r for r in rows if r['event_scope']=='current' and r['error_type']=='추론 오류']
    with pytest.raises(ValueError, match='adoption'):
        classify_errors(ROOT/'outputs/spec', ROOT/'outputs/search_dev', ROOT/'outputs/arch', index=ROOT/'outputs/index', policy=approved, report_path=empty)


def test_other_technical_sample_count_survives_threshold_adoption():
    from avtrace.classify import numeric_mismatches
    source = {'id':'SRS-603','text':'level_x 가 7 V 미만인 표본이 연속 10개 들어오면 동작한다.','phase':'ALL'}
    interfaces = {'messages':[{'fields':[{'name':'level_x','unit':'V'}]}]}
    exclusions = {'SRS-603':[('level_x',7.0)]}
    mismatches = numeric_mismatches({'guard':'level_x < 7 V for 11 samples'}, [source], interfaces, exclusions)
    assert len(mismatches) == 2
    assert {row['claim']['variable'] for row in mismatches} == {'level_x','level_x.sample_count'}
    mismatches = numeric_mismatches({'guard':'level_x < 7 V for 10 samples'}, [source], interfaces, exclusions)
    assert len(mismatches) == 1 and mismatches[0]['claim']['variable'] == 'level_x'


@pytest.mark.parametrize('guard', ['voltage_v >= 7 and armed', 'voltage_v >= 7 for 10 samples'])
def test_boolean_and_duration_connectors_are_not_units(guard):
    from avtrace.classify import numeric_mismatches
    source = {'id':'SRS-701','text':'voltage_v 가 7 V 이상인 표본이 연속 10개 들어오면 동작한다.','phase':'ALL'}
    interfaces = {'messages':[{'fields':[{'name':'voltage_v','unit':'V'}]}]}
    assert numeric_mismatches({'guard':guard}, [source], interfaces, {}) == []


def test_repeated_named_field_claims_keep_original_state_and_armed_context():
    from avtrace.classify import numeric_mismatches
    source = {'id':'SRS-701','text':'PAD 상태에서 무장되어 있고 voltage_v 가 7 V 이상이면 동작한다.','phase':'PAD'}
    interfaces = {'messages':[{'fields':[{'name':'voltage_v','unit':'V'}]}]}
    mismatches = numeric_mismatches({'guard':'PAD 상태에서 무장되어 있고 voltage_v >= 7 V and voltage_v < 99 V'}, [source], interfaces, {})
    assert len(mismatches) == 1 and mismatches[0]['claim']['value'] == 99
    assert mismatches[0]['claim']['phases'] == ['PAD'] and mismatches[0]['claim']['condition'] == 'armed'


def test_unexamined_numbers_are_preserved_by_occurrence_without_identifiers():
    from avtrace.classify import numeric_unexamined
    interfaces = {'messages':[{'fields':[{'name':'voltage_v','unit':'V'}]}]}
    element = {'name':'Controller2 FN-123 m/s^2 scheduler period 7 ms', 'guard':'voltage_v >= 7 V and scheduler period 99 ms'}
    unexamined = numeric_unexamined(element, interfaces)
    assert [row['values'] for row in unexamined] == [[7.0], [99.0]]
    assert 'scheduler period 99 ms' in unexamined[1]['text']
