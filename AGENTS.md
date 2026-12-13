# A-N-07 영구 개발 계약

## 매 작업 시작과 종료

새 채팅·세션·위임 작업은 코드를 읽거나 바꾸기 전에 이 파일, `docs/REQUIREMENTS.md`, `docs/ROADMAP.md`, `docs/STATUS.md`, `docs/DECISIONS.md`를 모두 읽는다. 이어 `A-N-07_전체내용_사진원문.md`, `docs/PROVIDED_README.md`, `출력_규격.md`를 읽는다. 원문과 제공 출력 규격이 구현 편의나 이 문서의 요약보다 우선한다. 불명확하거나 상충하면 근거를 기록하고 사람의 판단을 받는다.

모든 개발에는 Ponytail과 `~/.agents/skills/poteto-mode/SKILL.md`를 적용한다. 필요 없는 기능을 만들지 않고 표준 라이브러리, 플랫폼, 설치된 의존성 순서로 최소 구현을 선택한다. 경계 검증·보안·요청된 동작은 생략하지 않는다. 한계가 있는 의도적 단순화는 `ponytail:` 주석으로 기록한다. 비자명한 로직에는 실행 가능한 검증을 남긴다.

종료 전 실제 명령을 실행하고 `python scripts/check_compliance.py`와 관련 pytest를 실행한다. 실패한 검증은 삭제·완화하지 않는다. `docs/STATUS.md`에 실제 명령, stdout/종료 코드, 미해결 문제, 사람 결정 사항, 다음 작업을 남긴다. 실행하지 않은 시험을 성공으로 보고하거나 후속 기능을 완료로 표시하지 않는다.

## 변경·공개·적용 경계

- 제공 명세, 데이터, `plant/`와 원본 보관본의 내용은 수정하지 않는다. `docs/provided_manifest.json`의 SHA-256 기준을 통과 목적으로 갱신하지 않는다. 오류 실험에는 임시 복사본을 쓴다.
- 공식 CLI 인자, 파일명, JSON/CSV 키, 고정 판정 규칙과 임계값은 변경하지 않는다. 추가 키는 허용되지만 필수 키를 대체하지 않는다.
- Python 3.11 환경과 실제 설치 버전을 `pyproject.toml`, `requirements.txt`, `uv.lock`으로 고정한다. 검색에 LangChain, LangGraph, 벡터 DB, 외부 임베딩 서비스는 도입하지 않는다.
- API 키, 비밀번호, 키 파일, 개인정보와 `eval_data/`는 커밋하지 않는다. 로컬 비공개 원본 보관 이력은 공개 제출 이력과 분리한다. `PUBLICATION.md`를 따른다. 기존 비공개 저장소로의 작업 백업은 아래 상시 승인 범위를 따르며, 사용자 확인 없이 공개 전환하거나 기존 비공개 원본 이력을 공개하지 않는다.
- 사용자의 "앞으로도 구현이 끝나면 깃허브에 저장해줘" 요청에 따라, 이 프로젝트는 각 구현 단계의 검증과 STATUS 기록을 마친 뒤 기존 `origin` GitHub 저장소에 commit·push한다. 같은 비공개 저장소인지 매번 확인하고 키·개인정보·제외 파일이 없는지 검사한 후 일반 push로 저장한다. 재확인을 반복 요청하지 않는다. push 뒤 로컬 HEAD와 원격 브랜치가 같은지 확인하고 커밋을 보고한다. PARTIAL 결과를 저장할 때도 완료로 바꿔 쓰지 않는다.
- 상시 승인은 기존 비공개 저장소의 정상 백업에만 적용한다. 공개 전환, 다른 원격으로 전송, force push, 이력 재작성·삭제, 보호 설정 변경은 포함하지 않는다. 비공개 여부를 확인할 수 없거나 push에 실패하면 그 사실을 보고하고 성공을 꾸미지 않는다.
- 교육용 가상 환경만 다룬다. 실제 기관 명세·장비·비행 자료를 사용하지 않는다. 실제 장비 적용, DAL 배정, 인증 충족·도구 자격 인정 주장 금지. 수치는 교육용이며 실제 성능·인증 근거가 아니다.
- 최신 FINAL MASTER EXECUTION은 Phase3-A Final부터3-B/C/D,4,5 및 제출 준비까지 요구사항1~12 전체의 순차 개발을 승인한다. 이전의 단계 범위 제한과 자동 진입 금지는 이 범위에서 대체한다. 사람 판단·실제 검토·전송 승인에 의존하지 않는 로컬 구현·합성 검증은 계속한다. 검토 대기 상태에서 실제 공식 코드/시험 생성이나 미승인 설계 생성을 수행하지 않는다. 보너스는 기본 작업을 지연시키지 않는 독립 작업만 수행하며 외부 비행 시뮬레이터 연동은 제외한다.

## 새 공개 제출 저장소의 승인 범위

2026-12-13 사용자는 새 제출 공개 저장소 생성과 제공 자료·캐시·산출물의 공개 제출 허용을 확인했다. PUBLICATION.md의 최신 절과 docs/PUBLIC_RELEASE_APPROVAL.json에 따라 A-N-07-Codyssey-Submission에 현재 제출 파일을 새 이력으로 저장할 수 있다. 기존 origin은 비공개로 유지하며 기존 Git 이력·원본 사진/전사본·키·개인 머신 정보·eval_data는 공개하지 않는다. 사람 설계/검토·후속 전송 게이트는 유지한다. 공개본에는 사진 전사 원문을 포함하지 않으므로 제공 규격·요구사항 문서와 공개 제외 목록을 함께 확인하고 원문 열람을 수행했다고 꾸미지 않는다.

## 전 단계 공통 생성·판단 규칙

- 모든 실제 LLM 호출은 `avagent.llm.generate` 함수 하나를 통한다. Phase2 지시에 따라 Ollama/Gemini SDK를 제거하고 OpenAI SDK 하나만 호출 클라이언트로 사용한다. 모델은 `nvidia/nemotron-3.5-super-vl-120b-a12b`, Base URL은 `https://integrate.api.nvidia.com/v1`, 키는 기존 `.env`의 `NVIDIA_API_KEY`이다. 키·인증 헤더·개인정보를 출력·저장·커밋하거나 `.env`를 덮어쓰지 않는다.
- 초기 생성 설정은 temperature=0, seed=42, reasoning_effort=low, stream=false, response_format=json_schema와 strict=true다. 실제 지원 여부는 합성 API로 검증하며 Pydantic으로 응답을 검사한다. 호환성 수정은 공식 문서에 근거하고 필수 출력 필드·결정성·구조화 요구는 유지한다. 모델 임의 변경과 유료 서비스 전환은 금지한다.
- 실제 과제 Live는 외부 전송 허용 근거가 확인되지 않으면 키·클라이언트·네트워크 접근 전에 실패한다. 합성·mock 응답과 캐시는 공식 과제 Live에서 분리한다. 실제 과제 Live가 없으면 요구사항3은 PARTIAL이다.
- `replay`는 캐시만 읽고 LLM을 절대 호출하지 않는다. 캐시가 없으면 누락 prompt hash를 알리고 실패한다. 검색은 완전 오프라인이며 외부 서비스 호출을 금지한다.
- Replay는 키 없이 동작하며 캐시의 해시·스키마·출처를 검증한다. 무결성 오류도 nonzero다. 실제 생성 call_id를 보존하고 동일 입력·캐시의 architecture.json은 바이트 동일해야 한다. 최초 Live 캐시·출력·거부 응답·실패 기록을 덮어쓰지 않는다.
- 오류 재시도는 최대3회로 제한하고 SDK 자동 재시도도 예산에 포함한다. 서버의 Retry-After를 따르며 병렬 LLM 호출은 하지 않는다. 모든 시도의 상태와 확인 가능한 토큰 사용량을 보존하고 응답·예외에 섞인 키는 기록하지 않는다. 인증·지속 모델 오류·할당량 부족을 다른 모델이나 유료 전환으로 우회하지 않는다.
- 각 구현 단위는 RED→GREEN→REFACTOR와 관련 회귀 검증 후 Git 체크포인트 및 기존 비공개 origin에 저장한다. FINAL MASTER 범위의 다음 독립 작업으로 계속 진행하되 공개 전환·가짜 승인·검토 게이트 우회는 금지한다.
- 최신 Phase3 요청에 따라 A단계는 실제 API 호출0회로 진행한다. 실제 호출은 필요한 사용자 판단이 확보된6·7의 생성 단계에서만 기존 단일 함수·모델·SDK를 사용한다. 단위 시험·자동 검증에서는 호출하지 않는다. Phase2의 출력·캐시·live_check는 SHA-256 기준으로 보존하며 기본 아키텍처는 첫 Live인 outputs/arch다. 다른 판 채택은 비교 근거와 사용자 판단을 기록한 뒤에만 한다.
- 충돌/인터페이스 판정 규칙과 수치 비교 방향은 사용자 승인 전까지 configs/trace_policy.yaml의 pending 상태와 후보 출력으로 유지한다. 후보를 최종 공식 판정으로 표시하지 않는다. 고정된 추적 상태·스키마·자료 관계·시험 기반 구조는 독립 구현할 수 있다. 최종 check/classify는 필요한 승인 없이는 실패하고 명시적 draft만 후보를 출력한다.
- 충돌 채택 값·이유·PR/CR 제기·누락 보완 초안/시험·안전 위험/심각도·안전 속성·배치 원칙·검토 정책은 사람이 결정한다. 검토 자료의 해당 칸은 빈칸으로 남긴다. A 결과와 docs/PHASE3A_REVIEW.md를 제공하고, 의존하는 판단 없이는 후속 생성에 들어가지 않는다. 미검토 항목에 accept/modify를 만들거나 실행자 이름을 바꿔 독립성 규칙을 우회하지 않는다.
- Phase3 및 전체 미션 완료는 필수 실제 사람 검토 완료 전에는 선언하지 않는다. 미승인·reject·hash 변경·invalid는 차단 상태로 관리하고 개인 진행 예외는 실제 개인 진행 확인 없이는 적용하지 않는다. 이번 범위에서 실제 codegen 진입점 차단, 생성기·시험/시나리오/폐루프·평가기 기반을 구현하고 합성 입력으로 검증할 수 있다. 공식 실행은 승인·설계 시험 선행 commit·검토 조건이 갖춰진 뒤에만 수행한다.
- 모든 LLM 출력과 직접 작성한 생성기의 출력은 사용 전 스키마, 인용, 사람 검토 및 해당 실행 시험으로 검증한다. 존재하지 않는 ID나 근거 집합 밖의 요소를 후속 입력에 넣지 않는다. 거부 기록도 보존한다.
- 사람이 직접 작성해야 하는 안전 위험·심각도, 충돌·누락 판정 기준, 채택 값·이유·제기 방식, 보완 요구사항, 안전 속성, 시험 절차·기대값, 검토 기준·정책, 오류 대응·거부 이유·현업 한계는 승인 없이 확정하지 않는다. AI 초안은 결정 필요로 표시한다. 가짜 reviewer·accept 기록은 만들지 않는다.
- `generated/`, `generated_tests/`는 수동 수정하지 않는다. 수정은 모델·생성기에서 하고 다시 생성한다. 직접 시험은 `designed_tests/`에 둔다.
- 직접 설계한 safety/state 요구사항 5건의 시험 설계와 pytest를 자동 생성 시험보다 먼저 commit한다. 그중 1건은 충돌 해소 표의 채택 safety/state 요구사항 및 채택 값으로 검사한다. commit 순서를 검증하며, AI가 작성한 개발 검증을 사람이 설계한 시험으로 사칭하지 않는다.
- 평가 자료 접근 전에 코드 Git commit과 시각을 `eval_run.json`에 남긴다. 정답은 평가에만 쓰며 검색·생성·규칙에 하드코딩하지 않는다. 최초 eval 결과는 commit으로 보존하고 이후 수정 실행은 별도 시험으로 구분한다. 실제 eval 자료가 없으면 개발 자료와 모의 정답으로 인터페이스만 검증하고 공식 평가와 구별한다.

## FINAL MASTER 실행·제출 상태

기준선은2f7ba263ddd47356796da69ba286dffb9678f53f/199개 시험이며 현재 실제 결과로 갱신한다. 기술 선택은 공식 규격에 근거해 진행하고 인간 고유 판단은 추천·대안·근거·위험과 함께 docs/FINAL_HUMAN_REVIEW.md 한 곳에 모은다. docs/FINAL_EXECUTION_REPORT.md에 COMPLETE/PARTIAL/BLOCKED/NOT_STARTED와 실제 결과를 기록한다. 이전 외부 API 허용을 전체 단계로 자동 확대하지 않는다. 제출 후보는 비공개 원본 Git 이력·사진·키·평가자료를 제외하고, 실제 캐시는 재현용 비공개 전달 묶음에 보존하며 공개 권한 미확인 자료는 별도 목록화한다. 외부 공개 게시와 저장소 공개 전환은 별도 사용자 승인 전 금지한다.

## 요구사항별 불변 조건

1. `avspec.parse`: CSV 3개만 requirements에 모으고 YAML 2개는 별도 검사한다. 공식 7개 requirement 키, counts/checks/passed, 검사 8줄의 Pass/Fail, 정상 0/오류 nonzero를 지킨다. ID 중복·없는 부모·type 오류·메시지 단위 누락을 내용으로 검출한다. 센서 주기는 20 ms 프레임의 정수배이다. 수량 5개가 모두 양수여야 한다. REPORT 대상 시스템 이해에 safety SRS 6건과 위험·심각도 사람 결정 항목을 둔다.
2. `avspec.index/search`: con/sys/srs/msg/sensor/cpu 건당 하나, 제공 입력은 청크 91개. TF-IDF 코사인 유사도, 안정적 동점 정렬, 동일 입력의 청크·결과 바이트 재현성을 지킨다. `gold_ids`는 순위 확정 뒤 평가에만 쓴다. 공식 적중은 Top-K ref_id에 gold 하나 이상 포함, recall은 반올림 전 hits/queries이다. 개발 30질의 Top-5는 최소 24적중이고 실패 목록을 남긴다.
3. 생성 호출 경계: live 구조화 출력·결정성 설정·응답 스키마 검증, 캐시와 generation_log의 call_id/prompt hash/retrieved IDs/response hash/mode/operator를 보존한다. 별도 cache/output의 live 2회 구조 일치율·실패 수를 기록하고 차이를 보고한다. replay 2회 해시가 같아야 한다. req_ids는 실재하고 evidence_chunks에 포함되며 근거는 해당 호출 retrieved_ids 안에 있어야 한다.
4. 추적·명세 검사: 미구현 열은 빈 값, 선택 입력은 공식 생략 규약을 따른다. uncovered/untested/failed/verified/linked와 JUnit testcase name 매핑은 출력 규격 그대로다. 집계는 SRS 48개 기준. 명세의 unrefined와 생성물 uncovered는 구별한다. 충돌 3/미정제 상위 4/불일치 3의 답을 하드코딩하지 않는다. REPORT 충돌 표의 `채택 요구사항`, 숫자만인 `채택 값`, 부모·CON 근거, 담당에게 PR(문제 보고)/CR(변경 통지), 전이 ID를 기록한다. 누락 1건 이상 보완 초안·시험은 사람 결정이다.
5. 오류 분류: 검색 실패/요구사항 누락/추론 오류/형식 오류와 rule/review만 사용한다. 남아 있는 요소도 다시 검사한다. 수치 비교의 채택하지 않은 충돌 변수 제외 범위와 비교 방향을 기록한다. 사람 검토 오류를 합쳐도 현재 산출물의 rule 오류와 섞어 세지 않는다.
6. 물리 설계: 명세 메시지 10개가 정확히 한 번, 생산자 하나·소비자 하나 이상, 동일 period_ms. GND_CMD 생산자는 RADIO 수신 모듈이다. 호출은 공통 경계를 따른다.
7. 상태 모델·안전 속성: PAD/BOOST/COAST/APOGEE/DESCENT/RECOVERY/SAFE 7개, RECOVERY만 terminal. 도달 불가·비종료 dead end·같은 from/event/guard·없는/빈 req가 0일 때 공식 passed. 안전 상태 진입/PYRO_CMD 전이는 safety_critical=true. state SRS 10건 인용 수를 센다. inv_ 함수 3개 이상, 첫 줄 @trace SRS-, 둘째 줄 `위험: <파국적|위험|중대|경미|안전 영향 없음>, <위험>`, 반환은 위반 t_ms 목록이다. 안전 속성은 사람 승인 필요다.
8. 코드 생성: 요구사항 11을 먼저 구현한다. pending 또는 invalid가 있으면 ID를 알리고 출력 폴더도 만들지 않은 채 nonzero. FlightFsm 무인자 생성, step(msg)/state 규약, 모든 함수·메서드 @trace, 모델 hash/files/trace_tags manifest, 동일 모델 바이트 재현 및 --check를 지킨다.
9. 시험·시뮬레이션: test SRS 30건 및 전이 전부 연결, test_manifest와 실제 JUnit을 사용한다. 설계·생성 시험 함께 실행. 열린 고리는 입력 시각·동시각 순서, 기대 상태와 출력 20 ms 허용 규칙을 지킨다. 폐루프는 시나리오마다 새 FSM, 모든 inv_ 적용, 제공 faulty_checks가 정한 결함 시나리오에서만 detected_by 집계. faulty 결과는 results에 넣지 않는다. by_invariant에 모든 inv_와 빈 defects도 기록하며 REPORT에 실제 검출 근거를 적는다.
10. 평가: 출력 규격의 게이트 이름·포함 조건을 그대로 구현한다. dev retrieval 24/30, eval 21/30, coverage 43/48, model passed 및 9/10 state, 시나리오 dev 5/6·eval 4/6(열린/폐루프 각각 nominal 통과·faulty 모두 검출), traceability 시험 30건·태그 누락0·전이1.0, eval challenge 8/10 이상·오탐3 이하. 게이트는 반올림 전 값과 정수로 판정한다. 모의 eval은 개발 자료와 직접 만든 모의 정답표만 쓰고 eval_data는 제외한다.
11. 사람 검토: function/component/transition 중 safety req 인용, safety_critical, 안전 상태행, PYRO_CMD행은 필수. message 범위는 사람 결정이다. call_id/operator/hash를 대조하고 생성 실행자와 검토자를 분리한다. 같은 hash의 자기 검토 invalid는 유지한다. reject/미검토/hash 변경은 pending, hash가 바뀌면 재검토. accept/modify는 정확히 그 hash의 사용 승인이다. REVIEW_PROCEDURE에 기준·거부 처리·재검토·출력 검증 근거·인증 활동 대응과 한계를 사람이 작성한다. 개인 진행 예외는 사용자 확인 없이는 적용하지 않는다.
12. 변형·실패 보고: 코드 변경 없이 SRS-005~010 변형 CSV만 overlay하고 나머지는 원본을 쓴다. 기본 arch와 비교하며 --model 없이 명세 세 목록만 검사한다. challenge에서 평가 게이트를 계산하지 않는다. code_changed=false 및 summary deltas, trace_report를 기록한다. 실패 원인은 명세 해석/모델/생성으로 판단하며 명세 해석 수정은 받은 명세를 고치는 뜻이 아니다.

## 보너스와 후속 범위

보너스도 동일한 데이터 불변·LLM 경계·검토·재현·정답 분리·공개 경계를 지킨다. 자동 진입하거나 완료로 표시하지 않는다.

1. BM25/로컬 임베딩은 같은 chunks/개발 질의로 TF-IDF 대비 유형별 적중을 비교하고 모델 라이선스를 확인한다. 외부 임베딩 서비스를 사용하지 않는다.
2. 변경 영향 분석은 같은 추적 행렬과 변형 명세로 영향을 받는 기능/구성요소/전이/코드/시험을 찾고 전체·부분 재생성 시간을 실제로 비교한다.
3. 두 실제 검토자의 판정·일치율·불일치 합의 처리 근거를 남긴다. 자동 승인하지 않는다.
4. 외부 공개 시뮬레이터는 제공 plant를 수정하지 않는 별도 어댑터로 같은 FSM·불변식·결함 조건을 비교한다. 실제 장비로 연결하지 않는다.
5. `avdoc.report`는 공식 CLI로 trace/scenarios에서 SRS 48개 상태를 포함한 `docs/generated/VERIFICATION_AUTO.md`를 만든다. 수동 보고서를 대체해 사람 판단을 꾸미지 않는다.
6. REPORT 개선 절에 명세 해석/모델/생성의 수정 위치·이유와 시나리오 수·전이 커버리지 전후를 실제 측정한다. 별도 실험의 코드를 제출·후속 입력과 섞지 않는다.

## 자동 검증 범위의 정직성

`scripts/check_compliance.py`는 현재 구현의 자료 무결성, 문서·의존성 고정, 오프라인 경계, Phase 1 산출물 형식·성능을 검사한다. `tests/`는 정상·오류·변형·재현·정답 분리 동작을 검사한다. 후속 replay/검토/codegen/eval 규칙은 각 기능 구현 시 부정 시험을 먼저 추가해야 한다. 현재 문서화만 된 후속 규칙을 자동 강제 완료로 주장하지 않는다. 키 검사나 허용 목록은 사람의 공개 검토를 대체하지 않는다.
