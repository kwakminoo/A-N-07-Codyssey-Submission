# JSON 모델 표현과 생성기 계약

FINAL MASTER의 기술 선택이다. guard/action은 JSON을 담은 문자열이며 임의 Python 식·함수 호출을 실행하지 않는다. 공식 파일 키와 CLI는 유지한다.

- guard: JSON bool 또는 `{"op":">=","args":[{"var":"payload.accel_z"},30]}`. 비교·논리·기본산술 연산은 whitelist로 검증한다.
- 변수: payload 필드, t_ms, state, memory 필드, previous.MESSAGE.field. previous는 상태와 무관한 직전 동종 입력이다.
- consecutive: key/message_id/condition/count를 명시한다. 다른 메시지는 횟수를 유지, 같은 종류의 false는0, 상태 변경은0으로 만든다. 같은 step의 반복 평가가 중복 증가시키지 않는다.
- age_ms: 특정 메시지의 마지막 수신 시각과 현재 시각 차이를 표현한다.
- action: JSON list의 emit/payload 또는 set/value. 메시지 payload는 표현식을 포함할 수 있다.
- event: 메시지 ID 또는 구현에서 정한 ANY. 주기/입력 처리·entry/memory는 명시된 추가 모델 키로 담고 지원하지 않는 구조는 거부한다.

이는 일반 인터프리터의 문법이다. 채택 수치·안전 정책·요구 기반 기대값·사람 검토를 자동 결정하지 않는다. 실제 모델 생성 전 사용자 판단/전송 승인을 확인하고, 생성 뒤 스키마·인용·모델 검사·사람 검토를 거친다. 실제 공식 코드 생성은 검토 게이트 이후다. 합성 개발 모델의 성공을 공식 비행 모델의 성공으로 보고하지 않는다.
