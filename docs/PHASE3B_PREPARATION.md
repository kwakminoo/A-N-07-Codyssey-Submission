# Phase3-B 준비 자료 — 설계 생성·배치 승인 전

첫 Live `outputs/arch`의 기능19/구성요소9/연결31과 원본 hardware/interfaces를 읽었다. 원본3개 SHA-256과 읽은 자료는 `outputs/phase3a_final/phase3b_inputs.json`에 있다. 이 파일은 검토용 입력 목록이며 `physical_arch.json`이나 `message_flow.json`이 아니다. 모듈 배치·실제 메시지 흐름·실제 API 호출은 수행하지 않았다.

## 하드웨어 사실과 미정인 모듈

| 노드 | 종류 | 원본 연결·주기 | 사용자 모듈 배치 기준·이유 |
| --- | --- | --- | --- |
| IMU | sensor | IMU_DATA, 20 ms | |
| BARO | sensor | BARO_DATA, 40 ms | |
| GNSS | sensor | GNSS_DATA, 200 ms | |
| BATT | sensor | BATT_DATA, 100 ms | |
| OBC | processor | frame_ms=20 | |
| PYRO | actuator | PYRO_CMD 수신 | |
| RADIO | radio | STATE_EVT/FAULT_EVT/TELEMETRY/BEACON 수신 | |

노드7개는 제공 사양의 사실이다. 모듈 수·ID, 노드 배치, 구성요소 묶음, 입력 검증/상태 관리/안전 동작/송수신의 책임 경계는 사용자가 기준을 정해야 한다. 특정 모듈 이름이나 모든 LC의 OBC 배치를 자동 확정하지 않는다. GROUND는 hardware 노드가 아니며, 공식 규약상 GND_CMD 생산자는 RADIO에 놓는 수신 모듈이어야 한다. 이 사실은 모듈의 이름·분해·다른 메시지 소비자를 정하는 승인이 아니다.

## 논리 구성요소 관찰 목록

| 구성요소 | 현재 이름 | 소속 기능 수 | 검토할 경계 |
| --- | --- | --- | --- |
| LC-001 | InputProcessingComponent | 3 | 센서·명령 검증과 후속 처리 책임 |
| LC-002 | FlightStateComponent | 1 | 상태 관리와 각 상태 동작의 책임 |
| LC-003 | ArmingComponent | 3 | ARM/DISARM 및 발사 준비 조건 |
| LC-004 | AscentComponent | 2 | 이륙·추진 종료 조건 |
| LC-005 | ApogeeDeploymentComponent | 2 | 정점 판단·점화 책임 |
| LC-006 | DescentRecoveryComponent | 2 | 하강·회수 상태 |
| LC-007 | FaultSafeComponent | 3 | 고장 감시·SAFE·안전 동작 |
| LC-008 | TelemetryBeaconComponent | 2 | 주기 송신·회수 위치 신호 |
| LC-009 | FlightDataComponent | 1 | 기록 기능의 미정제 SYS-013 |

이는 현재 이름과 연결을 정리한 관찰이며 물리 모듈 배치 추천이나 승인 기록이 아니다. SRS-002 미연결, LC-003/005의 기능 인용 차이, LC-008→LC-002 TELEMETRY 목록 차이와 LC-009 연결 차수0은 먼저 사용자 검토가 필요하다. 실제 근거는 PHASE3A_REVIEW의 품질 검토 절에 있다.

## 원본 메시지와 검토할 흐름

| 메시지 | 원본 생산 노드 | 원본 소비 노드 | period_ms | 생산/소비 모듈·배치 원칙(사용자) |
| --- | --- | --- | --- | --- |
| IMU_DATA | IMU | OBC | 20 | |
| BARO_DATA | BARO | OBC | 40 | |
| GNSS_DATA | GNSS | OBC | 200 | |
| BATT_DATA | BATT | OBC | 100 | |
| GND_CMD | GROUND | OBC | 0 | |
| PYRO_CMD | OBC | PYRO | 0 | |
| STATE_EVT | OBC | RADIO | 0 | |
| FAULT_EVT | OBC | RADIO | 0 | |
| TELEMETRY | OBC | RADIO | 100 | |
| BEACON | OBC | RADIO | 1000 | |

원본 노드 관계를 모듈 관계로 복사해 완성했다고 표시하지 않는다. 각 메시지의 생산 모듈1개·소비 모듈1개 이상·실재 모듈/노드 연결, 공식10개 각각1회, 주기 원본 일치를 이후 확인해야 한다. 0은 비주기 메시지의 실제 사양이며 누락 값이 아니다. 인터페이스 단위·범위3건의 처리 방향이 비어 있어 변환·제한·거부 동작을 임의로 추가하지 않는다.

## 공식 스키마와 이후 TDD 항목

출력_규격.md 요구사항6의 필드명은 다음과 같다. 이 절은 스키마 준비 문서이며 실행 스키마 검증이나 요구사항6 구현 완료 기록이 아니다.

| 파일 | 필수 구조 |
| --- | --- |
| physical_arch.json | nodes: id, kind(sensor/processor/actuator/radio); modules: id, node_id, component_ids |
| message_flow.json | messages: message_id, call_id, producer_module, consumer_modules, period_ms |
| generation_log.jsonl | 공통 호출 경계의 실제 call_id/prompt hash/retrieved IDs/response hash/mode/operator |

이후 구현할 TDD 목록이며 아직 실행하지 않았다.

| 입력 변형 | 기대 동작 |
| --- | --- |
| 승인된 배치와 모든10개 메시지·참조·주기 일치 | 구조 검증 통과 |
| 메시지 중복/누락/추가, 생산자 없음, 빈 소비자 | 실패, 문제 메시지 식별 |
| 없는 모듈/노드/LC 참조, 잘못된 kind | 실패, 문제 참조 식별 |
| GND_CMD 생산자를 GROUND 노드나 RADIO 밖 모듈로 지정 | 실패 |
| 주기1개 변경, 원본0을 임의 주기로 변경 | 실패 |
| 미승인 배치/전송 범위 또는 필요한 판단 누락 | 키·클라이언트·네트워크 접근 전 차단 |
| Replay 캐시 누락/변조 또는 동일 캐시2회 | 전자는 실패, 후자는 출력 해시 일치·API0 |

## 실제 생성 전 필요한 판단·전송 범위

충돌 확정·누락 보완·안전6건 판단·인터페이스3건 처리·SRS-002와 논리 품질 의견·배치 원칙은 별도 사용자 결정 대기다. 위 입력 파일의 전체 내용이 자동 전송 승인된 것은 아니다. 실제 호출 전 `docs/EXTERNAL_API_POLICY.md`에 근거해 필요한 교육용 명세·승인된 설계 근거·선정 청크를 명시하고 불필요한 전체 원문·사진·개인정보·인증정보·평가자료를 제외한다. 새 제한 발견 시 중단한다. 지정 NVIDIA 모델/SDK와 단일 generate 함수는 유지한다.

현재는 검토 준비만 가능하고 의존적인 Phase3-B 설계 생성은 대기다. outputs/design 및 실제 call_id를 만들지 않았으며 Phase4 코드/시험 생성에도 진입하지 않았다.
