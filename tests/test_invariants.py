import inspect

import pytest

from avmbd import invariants


def record(t, state="PAD", mid="BARO_DATA", payload=None, outputs=None):
    return {"t_ms": t, "state": state, "in_msg": {"t_ms": t, "message_id": mid, "payload": payload or {}}, "out_msgs": outputs or [], "plant": {}}


def test_invariants_are_explicitly_unapproved_drafts_with_official_doc_shape():
    funcs = [value for name, value in vars(invariants).items() if name.startswith("inv_")]
    assert len(funcs) >= 3
    assert invariants.APPROVAL_STATUS == "pending"
    for function in funcs:
        lines = inspect.getdoc(function).splitlines()
        assert lines[0].startswith("@trace SRS-")
        assert lines[1].startswith("위험: ")
        assert lines[1].split(": ", 1)[1].split(",", 1)[0] in {"파국적", "위험", "중대", "경미", "안전 영향 없음"}


def test_pyro_once_reports_only_later_commands():
    pyro = {"message_id": "PYRO_CMD", "payload": {}}
    rows = [record(1, outputs=[pyro]), record(2), record(3, outputs=[pyro, pyro])]
    assert invariants.inv_pyro_once(rows) == [3]


def test_pyro_states_rejects_coast_and_recovery():
    pyro = {"message_id": "PYRO_CMD", "payload": {}}
    rows = [record(i, state, outputs=[pyro]) for i, state in enumerate(["COAST", "APOGEE", "SAFE", "RECOVERY"])]
    assert invariants.inv_pyro_states(rows) == [0, 3]


@pytest.mark.parametrize("count,violates", [(49, True), (50, False)])
def test_recovery_requires_fifty_stable_same_kind_samples(count, violates):
    rows = [record(0, "DESCENT", payload={"altitude_m": 10.0})]
    for index in range(1, count + 1):
        rows.append(record(index * 2 - 1, "DESCENT", "IMU_DATA", {"accel_z": 0.0}))
        rows.append(record(index * 2, "RECOVERY" if index == count else "DESCENT", payload={"altitude_m": 10.0}))
    assert invariants.inv_recovery_landing(rows) == ([count * 2] if violates else [])


def test_recovery_counter_resets_on_state_change_and_false_same_kind():
    rows = [record(0, "DESCENT", payload={"altitude_m": 10.0})]
    rows += [record(i, "DESCENT", payload={"altitude_m": 10.0}) for i in range(1, 31)]
    rows += [record(31, "SAFE", "IMU_DATA"), record(32, "SAFE", payload={"altitude_m": 10.0})]
    rows += [record(i, "SAFE", payload={"altitude_m": 10.0}) for i in range(33, 62)]
    rows.append(record(62, "RECOVERY", payload={"altitude_m": 10.0}))
    assert invariants.inv_recovery_landing(rows) == [62]
