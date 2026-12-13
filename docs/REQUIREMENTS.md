# 요구사항 기준과 추적

기준은 과제 전사본과 제공 `출력_규격.md` 전체이며, 제공 README는 `docs/PROVIDED_README.md`에 바이트 그대로 보존한다. FINAL MASTER는 요구사항1~12와Phase5·제출준비의순차개발을승인했다. 실제사람판단/검토·외부전송·설계시험선행commit은유지하고, 의존성이없는스키마/검증기/생성기/하네스/평가기합성시험은계속한다. API 허용 범위는 docs/EXTERNAL_API_POLICY.md를 따른다. 최신실제상태는 FINAL_EXECUTION_REPORT를따른다.

| 범위 | 필수 산출물·동작 | 현 상태·검증 경로 |
| --- | --- | --- |
| 환경 | Python3.11, uv, YAML/NumPy/Pandas/sklearn/pytest/Pydantic/Notebook/OpenAI SDK, 실제 버전 고정 | pyproject/uv.lock/requirements; check_compliance; Ollama/Gemini 제거 |
| 1 구조화 | requirements.jsonl 7키, parse_report counts/checks/passed; CSV3 YAML2; 공식8검사; 정상0 오류nonzero | avspec.parse; tests/test_parse.py; 실제 결과 STATUS |
| 1 오류 | 중복ID/없는부모/알수없는type/단위없는필드; 파일명과 무관 | 독립 임시 입력 및 CLI 시험 |
| 1 이해 | 비행7상태·프레임20ms·센서·PYRO/SAFE, safety SRS6개 | REPORT 초안; 위험·심각도 사람 결정 대기 |
| 2 청크 | con12/sys16/srs48/msg10/sensor4/cpu1=91, 4키 | avspec.index; 재현성·스키마 시험 |
| 2 검색 | TF-IDF cosine Top-K; 금지 외부호출; gold는 사후평가만 | avspec.search; 정답교체·네트워크 차단 시험 |
| 2 지표 | k/queries/hits/recall_at_k/failures; dev Top5 24/30 이상 | 실제 CLI 및 compliance, 실패 REPORT |
| 3 | 단일 NVIDIA 호출함수, 스키마·인용·캐시 검증, live2회 구조비교, replay | 공식 검증 완료: Live2회, 구조 일치0.0 차이 보고, Replay2회 동일·API0; 안전성/후속 평가 판정과 구별 |
| 4 | trace_matrix/trace_report, 상태 판정, 충돌/누락/불일치, 사람 채택·보완 | 승인 규칙으로 build/check 구현·검증. 추천안과 사용자 확정 구별, 채택·누락 보완 대기. test_trace_build/check 및 test_conflict_adoption |
| 5 | error_log 4유형 및 rule/review, 현재 요소 재검사 | 방식B 유지, 채택 표 입력 경계 보강. 최종 공식 분류는 사용자 채택 표 완성 후 실행 |
| 6 | physical_arch/message_flow, 메시지10개 배치·주기 | design CLI·스키마·메시지/참조/주기 검증 구현·합성 시험 통과. 실제 설계/Live 대기 |
| 7 | state_model/model_check, 7상태 및 inv_3개 이상 | statemodel/검증기·불변식 초안 3개 구현. 공식 모델·안전 승인 대기 |
| 11 선행 | review queue/records/status, 검토자분리·hash·거부·pending/invalid | 구현·부정 시험 통과, 실제 arch required7/pending7. 승인 없음 |
| 8 | 검토 통과 후 FlightFsm 생성, manifest/trace/--check | 생성기·실행 경계 구현·합성 시험 통과. 공식 생성 차단 |
| 9 | 사람 설계5건 먼저 commit; 생성시험 test30건·전이전체; 열린/폐루프/faulty/by_invariant | testgen/하네스/선행 Git 검사 구현. 직접 설계·공식 시험 실행 대기 |
| 10 | dev/eval 공식 게이트, eval 읽기 전 code commit·시각 | 구현·실제 dev1/5·모의 인터페이스2/6. 공식 eval 미접근 |
| 12 | 코드변경없는 명세 overlay·challenge 보고·실패판단 | 개발 변형 실제 종료0/code_changed=false·충돌delta=-1. 공식 평가·모델 비교 대기 |
| 보너스1~6 | 검색확장/영향분석/검토합의/외부plant/자동문서/개선비교 | 보너스1 BM25 기술 비교 완료(26/30, TF-IDF와 동일), 나머지 NOT_STARTED/외부plant 제외 |

공식 출력 키·CLI·판정의 상세는 원문에서 읽고, AGENTS의 전 단계 불변 조건을 적용한다. 목표 수치를 얻기 위해 입력·정답·시험·게이트를 변경하지 않는다. 이후 단계마다 해당 출력 스키마와 부정 시험을 추가하고 실제 통과 뒤에만 상태를 갱신한다.


## FINAL HUMAN DECISION 최신 판정

H01/H02/H06/기존H09 7건은반영됐다. 현재1PARTIAL/2COMPLETE/3COMPLETE/4COMPLETE(기록·추적)/5PARTIAL(30수치미해석)/6COMPLETE(실제생성·검사)/7PARTIAL(유효모델없음)/8·9BLOCKED/10·11·12PARTIAL이다. 위험·안전속성·직접시험 세부·절차·새 메시지 범위/내용은미확정이다. 구조적인용48/48은미통과모델의인용을포함하며기능검증이아니다. 실제개발게이트2/5,개발시험350개통과를구별한다. 위이전행의'대기/미구현'은이최신절과FINAL_EXECUTION_REPORT로갱신한다.
