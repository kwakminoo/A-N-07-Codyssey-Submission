import math

APPROVAL_STATUS = "pending"


def _records(records):
    if not isinstance(records, list):
        raise ValueError("invariant input must be a record list")
    previous = -1
    for row in records:
        if not isinstance(row, dict) or type(row.get("t_ms")) is not int or row["t_ms"] < 0 or row["t_ms"] < previous or not isinstance(row.get("state"), str) or not isinstance(row.get("in_msg"), dict) or not isinstance(row.get("out_msgs"), list):
            raise ValueError("invariant records require ordered times, state and messages")
        previous = row["t_ms"]
    return records


def inv_pyro_once(records):
    """@trace SRS-015
    위험: 위험, 한 비행에서 점화 명령이 반복될 위험
    AI 추천 초안이며 실제 사람의 속성·심각도 확정은 대기 중이다.
    """
    count, violations = 0, []
    for row in _records(records):
        for output in row["out_msgs"]:
            if output["message_id"] == "PYRO_CMD":
                count += 1
                if count > 1:
                    violations.append(row["t_ms"])
    return sorted(set(violations))


def inv_pyro_states(records):
    """@trace SRS-014 SRS-015 SRS-025
    위험: 위험, 지정된 정점·안전 상태 이외에서 점화할 위험
    AI 추천 초안이며 실제 사람의 속성·심각도 확정은 대기 중이다.
    """
    return [row["t_ms"] for row in _records(records) if row["state"] not in {"APOGEE", "SAFE"}
            and any(output["message_id"] == "PYRO_CMD" for output in row["out_msgs"])]


def inv_recovery_landing(records):
    """@trace SRS-018 SRS-027
    위험: 중대, 착지 조건이 확인되기 전에 회수 상태로 진입할 위험
    AI 추천 초안이며 실제 사람의 속성·심각도 확정은 대기 중이다.
    """
    previous_altitude, previous_state, stable_count = None, "PAD", 0
    violations = []
    for row in _records(records):
        message = row["in_msg"]
        is_baro = message.get("message_id") == "BARO_DATA"
        if is_baro:
            altitude = message["payload"]["altitude_m"]
            if type(altitude) not in {int, float} or (type(altitude) is float and not math.isfinite(altitude)):
                raise ValueError("BARO altitude must be numeric")
            stable_count = stable_count + 1 if previous_state in {"DESCENT", "SAFE"} and previous_altitude is not None and abs(altitude - previous_altitude) <= 0.1 else 0
            previous_altitude = altitude
        if row["state"] == "RECOVERY" and previous_state != "RECOVERY" and (not is_baro or stable_count < 50):
            violations.append(row["t_ms"])
        if row["state"] != previous_state:
            stable_count = 0
        previous_state = row["state"]
    return violations
