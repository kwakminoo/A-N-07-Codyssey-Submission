# A-N-07 Codyssey — FINAL MASTER (공식 실행은 사람 검토 대기)

요구사항1~12의실행기반을구현했다. 기존199개를포함한전체회귀는 **332 passed in 17.91s**,규정7그룹Pass다. 스키마/검증기/검토큐/결정적생성기/시험·시나리오·폐루프/평가기/제출묶음을합성입력으로검증했으며 **공식전체완료는아니다**. 실제후속모델·코드·시험·시나리오는승인대기다. [최종실행보고](docs/FINAL_EXECUTION_REPORT.md)와 [한곳에모은사람검토](docs/FINAL_HUMAN_REVIEW.md)를따른다.

실제기준arch의필수검토는7개/검토0/대기7이다. codegen은그ID를알리고새출력폴더를만들지않는다. 실제NVIDIA후속호출0회,Live는stage별전송·판단승인전차단,Replay는캐시가없으면hash를알리고실패한다. 기존Phase2 Live/Replay와실제cache는보존했다. 캐시누락을임의응답으로채우지않는다.

## 환경과 재실행

Python3.11·uv·requirements.txt·uv.lock의실제pin을사용한다. 저장소에서 `uv sync --locked` 후Windows의 `.venv\Scripts\python.exe` 또는활성화한가상환경의 `python`을쓴다. 아래공식명령의파일명·키·판정은출력_규격을따른다. 제공자료는루트의원본을수정하지않는다.

```powershell
python -m pytest -q --junitxml=outputs/final_master/pytest_final.xml
python scripts/check_compliance.py
python -m avreview.queue --arch outputs/arch --policy configs/review_policy.yaml --output outputs/review
python -m avreview.status --output outputs/review
```

앞두명령의최종실제결과는332개 통과/규정 7그룹 Pass이다. queue는required7 reviewed0 pending7 invalid0으로종료0, status는pending7을표시하고종료1이다. 현재모델/설계가없으므로queue에그경로를추가하면파일누락으로실패한다. 실제사용자확정전 `accept`/`modify`를만들지않는다.

## 승인 후 공식 실행 순서

아래는실행가이드이며현재성공했다는기록이아니다. H01~H09의필요판단·후속전송범위를확정하고해당pending정책을실제근거로갱신한다. 충돌표가완성되면trace3명령, design/statemodel실제Live와같은cache Replay,모델/설계검사와검토큐갱신,실제사람hash검토,그뒤codegen을실행한다.

```powershell
python -m avtrace.build --spec outputs/spec --arch outputs/arch --output outputs/trace
python -m avtrace.check --spec outputs/spec --arch outputs/arch --output outputs/trace
python -m avtrace.classify --spec outputs/spec --search outputs/search_dev --arch outputs/arch --output outputs/trace
python -m avagent.design --config configs/agent.yaml --arch outputs/arch --spec outputs/spec --llm replay --output outputs/design
python -m avagent.statemodel --config configs/agent.yaml --arch outputs/arch --spec outputs/spec --llm replay --output outputs/model
python -m avreview.queue --arch outputs/arch --design outputs/design --model outputs/model --policy configs/review_policy.yaml --output outputs/review
python -m avreview.status --output outputs/review
python -m avmbd.codegen --model outputs/model --flow outputs/design --review outputs/review --output generated
python -m avmbd.codegen --model outputs/model --flow outputs/design --review outputs/review --output generated --check
```

실제Live는위동일인자에서 `--llm live`와별도새출력/캐시를사용하고승인된기존모델/SDK/설정만쓴다. 원본cache/출력을덮어쓰지않는다. 새로운schema/DSL의실서버호환은아직미측정이다.

직접설계5시험과REPORT설계절은사용자가절차/기대값을확정한뒤실제commit한다. test_design_policy의실제선행commit·파일/REPORT변경일치를검사하며다른출력폴더로이의무를우회하지않는다. 그뒤다음을실행한다.

```powershell
python -m avmbd.testgen --model outputs/model --codegen generated --spec outputs/spec --output generated_tests
python -m pytest generated_tests designed_tests -q --junitxml=outputs/tests/junit.xml
python -m avmbd.run_scenarios --codegen generated --scenarios data/scenarios_dev --output outputs/scenarios_dev
python -m avmbd.run_closed_loop --codegen generated --plant plant --scenarios plant/plant_scenarios.json --output outputs/closed_loop
python -m aveval.evaluate --config configs/dev.yaml --output outputs/dev
```

실제승인된불변식source hash도safety_policy에묶는다. 하네스는현재모델/검토에서재생성한정확한bytes를검증후실행한다. 없는공식generated를mock코드로대체하지않는다. 평가기는실제파일집계를재검사하고누락을실패/사유로기록하며LLM을호출하거나승인을자동생성하지않는다. eval접근전Gitcommit/UTC를기록하고모의평가는공식평가와구분한다.

## 노트북·제출

`notebooks/verification.ipynb`는실제저장파일을오프라인조회하며Python3.11 assert를포함한다. 기본전역커널이3.13으로해석되어프로젝트로컬codyssey311커널을등록한뒤재실행했다. 재실행시 `python -m ipykernel install --prefix .local/jupyter --name codyssey311` 후JUPYTER_PATH를그share/jupyter로두고 `python -m nbconvert --to notebook --execute --inplace notebooks/verification.ipynb --ExecutePreprocessor.kernel_name=codyssey311`을사용할수있다. 출력누락은NOT_RUN/MISSING으로보인다.

```powershell
python scripts/build_submission.py --output .local/submission_source
python scripts/build_submission.py --mode private-delivery --output .local/submission_private
```

둘다새폴더만허용하고외부게시하지않는다. 기본은공개검토용source-only이며private-delivery는실제cache·제공자료·outputs를포함한비공개전달전용이다. SUBMISSION_STATUS의missing은.gitkeep만있는폴더를완료로세지않는다. PUBLICATION_REVIEW의권한미확인목록과사람의공개범위확인전게시금지를따른다. 정확한최종묶음경로와격리Replay결과는최종보고에기록한다.

보너스1 BM25는 `python -m avspec.bm25 --index outputs/index --queries data/queries_dev.jsonl --top-k 5 --output outputs/search_bm25`로비교했다. 고정char2~5/k1=1.5/b=.75,동일91청크·30질의에서26/30으로TF-IDF와동일하며새로회복한질의는0이다. 두번실행한결과/지표가바이트동일했다. 공식TF-IDF를교체하거나정답으로튜닝하지않았다.

## 최종 실제 실행과 전달 후보

개발 평가 명령은 종료 1, `[Fail] gates=1/5 kind=development`다. coverage 47/48만 Pass이며 retrieval은 26/30을 얻었지만 공식 error_log 부재로 Fail이다. 모델·시나리오·시험은 승인된 산출물이 없어 Fail이다. 개발용 변형 SRS-008 30→25는 실제 종료 0, `code_changed=false`, 충돌 3→2/상위 누락 4→4/인터페이스 3→3이다. 모의 평가기는 별도 `mock_interface_only`로 2/6이며 공식 평가 자료를 사용하지 않았다. [실제 세 명령](outputs/final_master/phase5_execution.json)을 확인한다.

새 Python 3.11.9 환경에 기존 lock으로 설치하고 실제 캐시의 공식 arch Replay를 두 번 실행했다. 모두 종료 0, SDK/키/네트워크 0회, 원래 Live와 SHA-256이 같았다. 최초 offline 설치는 psutil wheel 캐시 누락으로 실패했고 동일 lock 다운로드 설치 후 검증했다. [격리 Replay 증거](outputs/final_master/isolated_replay.json)에 버전·명령·해시가 있다. root 환경도 Python 3.11.9, OpenAI 3.68.0, Pydantic 2.14.4, sklearn 1.9.1, PyYAML 6.0.4, NumPy 2.4.6, Pandas 3.1.2, pytest 9.2.0, Notebook 7.6.6, uv 0.13.15다.

최종 로컬 후보는 `.local/final_master/submission_source_final`과 `.local/final_master/submission_private_final`이며 후자의 ZIP도 준비한다. 비공개 전달 후보에는 실제 캐시가 포함되지만 필수 산출물 18개가 누락된 부분 결과다. Git 이력·원본 사진·전사본·키·eval 자료는 없다. `PUBLICATION_REVIEW.json`이 공개 불허/재배포 조건 미확인을 명시한다. `SUBMISSION_MANIFEST.json`의 파일 SHA와 `SUBMISSION_STATUS.json`의 누락 목록을 사용한다. 이 후보 생성은 실제 외부 제출이나 공개 게시가 아니다.

현재 사람 검토 7건과 H01~H10의 판단이 남아 있다. 공식 전체 완료/합격을 선언하지 않는다. [최종 보고](docs/FINAL_EXECUTION_REPORT.md), [실행 상태](docs/STATUS.md), [통합 사람 검토](docs/FINAL_HUMAN_REVIEW.md)를 먼저 읽는다. 이전 단계 기록의 제한과 수치는 당시 이력이며 최신 전체 범위와 상태는 이 절을 따른다.

## 이전 Phase3-A Final 기록 (보존)

`ce047f5`의 기능을 유지하며 충돌 채택 표 검증과 다음 단계 검토 자료를 보강했다. 이번 프롬프트의 C1=SRS-005·3, C2=SRS-008·30, C3=SRS-030·6.8은 **추천안**이며 사용자 최종 선택·직접 작성한 이유는 아직 비어 있다. [REPORT](docs/REPORT.md)의 공식 `채택 요구사항`·`채택 값` 칸은 답변된 항목만 채운다. PR은 Problem Report이며 외부 전송은 없다.

공통 판단 기준은 [DECISIONS](docs/DECISIONS.md)의 D21~23, 원문·상위 근거·빈 판단 칸은 [검토 자료](docs/PHASE3A_REVIEW.md)에 있다. [Phase3-B 준비](docs/PHASE3B_PREPARATION.md)에는 원본 노드7개·LC9개·메시지10개, 공식 스키마와 이후 TDD 항목을 정리했다. 모듈 배치·실제 설계/메시지 흐름 생성·새 LLM 호출은 하지 않았다.

추천표만으로 최종 수치 분류를 실행하지 않는다. 사용자 채택 표가 완성된 뒤 아래 공식3명령을 순서대로 실행한다. 그 전까지 기존 오류 집계는 이전 체크포인트의 후보/부분 검사 결과이며 최종 수치 검사 통과가 아니다.

```powershell
python -m avtrace.build --spec outputs/spec --arch outputs/arch --output outputs/trace
python -m avtrace.check --spec outputs/spec --arch outputs/arch --output outputs/trace
python -m avtrace.classify --spec outputs/spec --search outputs/search_dev --arch outputs/arch --output outputs/trace
```

최종 회귀는 **199 passed in 11.53s**(기존168개+신규31개), 규정 검사7그룹 Pass·종료0이다. 채택 표의 invalid/중복 행·중복 헤더·잘못된 ID/값·비유한 수치·명시 쌍/변수 불일치를 검증했다. 임시 합성 표의 CLI 성공을 공식 채택이나 최종 분류로 사용하지 않았다. 이번 단계 LLM 호출0회이며 제공28개와 기존 Phase2파일22개/Phase3-A결과7개의 무결성을 확인했다.

실제 stdout·종료코드는 `outputs/phase3a_final/verification.json`, JUnit은 `pytest.xml`, 판단 대기는 `decision_status.json`에 있다. 현재 단계·미해결 판단은 [STATUS](docs/STATUS.md)의 Phase3-A Final 절을 따른다. 요구사항4/5는 사람 판단과 최종 분류가 남아 PARTIAL이며, 의존적인 Phase3-B 설계 생성과 Phase4는 진입 대기다. 검증 결과는 기존 비공개 origin에 저장하며 공개 전환은 하지 않는다.

## 이전 Phase3-A 검증 기록 (ce047f5, 보존)

`avtrace.build/check/classify`의 기술 구현과 후보 분석을 진행했다. **Phase3 전체 완료는 아니다.** 검출 규칙과 생성 요소→인용 요구사항 수치 방향은 사용자 승인을 반영했다. 충돌 채택·누락 보완·위험/심각도는 별도 결정 대기이며 B/C/D와 Phase4는 진행하지 않았다.

| Phase3-A 실제 검증 | 결과 |
| --- | --- |
| 추적 | SRS48개 중47개 연결, SRS-002 미연결 |
| 현재 상태 | untested29 / linked18 / uncovered1; verified·failed0 |
| 의미 검사 후보 | 충돌3 / 미정제 상위4 / 인터페이스 불일치3 |
| 오류 분류 후보 | 현재 검색4·누락1; 과거 추론44·형식1; 수치 비교 보류 |
| 결정적 재실행 | 공식·후보 결과 파일7개 모두 두 실행 바이트 일치 |
| 오프라인 경계 | 실제 SDK/API·네트워크·키 읽기0회 |
| 보존 | 제공28개 파일 및 Phase2 산출물/캐시22개 SHA-256 통과 |
| 전체 pytest | **168 passed in 10.87s**, 종료0 |
| 규정 검사 | 7그룹 Pass, 미승인 판단·후속 단계 Deferred, 종료0 |

[사용자 검토 자료](docs/PHASE3A_REVIEW.md)에 실제 원문·상위 근거와 빈 판단 칸이 있다. [REPORT](docs/REPORT.md)의 채택 표는 미작성 상태다. 공식 check는 승인된 검출 규칙을 적용하고, 최종 classify는 충돌 채택 표가 없으면 차단한다. `--draft` 분류는 승인된 방향을 기록하면서 수치 검사 adoption_pending을 명시한다. `outputs/trace/error_log.csv`를 완료 산출물로 만들지 않는다.

```powershell
python -m avtrace.build --spec outputs/spec --arch outputs/arch --output outputs/trace
python -m avtrace.check --spec outputs/spec --arch outputs/arch --output outputs/trace
python -m avtrace.check --spec outputs/spec --arch outputs/arch --output outputs/trace_candidates --draft
python -m avtrace.classify --spec outputs/spec --search outputs/search_dev --arch outputs/arch --output outputs/trace_candidates --draft
python -m pytest -q --junitxml=outputs/phase3a/pytest.xml
python scripts/check_compliance.py
```

새 코드는 `avtrace/{common,build,check,classify}.py`, 판정 대기 설정은 `configs/trace_policy.yaml`, 회귀 시험은 `tests/test_trace_*.py`와 `test_phase3a_compliance.py`다. 실제 명령·종료코드·재현 해시는 `outputs/phase3a/cli_checks.json`, 전체 시험·규정 stdout은 `verification.json`과 `pytest.xml`에 있다. 신규 의존성과 실제 LLM 호출은 없다. 상시 승인에 따라 검증 체크포인트를 기존 비공개 GitHub에 저장하며 공개 전환은 하지 않는다.

## Phase 2 Final 기록 (보존)

공식 요구사항3의 기능과 지정된 Live/Replay 검증을 완료했다. 원문6절의 상용 API 허용,7절의 호출 제약, 최신 사용자 실행 승인을 [전송 근거](docs/EXTERNAL_API_POLICY.md)에 기록했다. 별도 제한은 확인한 저장소 범위에서 발견되지 않았다. 공개 전환·사람 검토 승인·Phase3 진행은 포함하지 않는다.

| 최종 검증 | 실제 결과 |
| --- | --- |
| 공식 Live1 | 기능19·구성요소9·연결31, 현재 인용/참조 거부0 |
| 공식 Live2 | 기능10·구성요소6·연결16, 현재 인용/참조 거부0 |
| 독립 실행 | 동일 프롬프트 해시·설정, 서로 다른 실제 call_id/response hash |
| 구조 일치율 | **0.0**, 차이 목록을 live_check.json과 REPORT에 기록 |
| 공식 Replay2회 | 모두 종료0, 원본 Live와 바이트 동일 |
| Replay 접근 | 키 읽기0·SDK/API0·네트워크0 |
| 오류 보존 | 스키마 거부1, 과거 인용·연쇄 참조 거부44, 현재 두 판 거부0 |
| 모델·SDK | 기존 Nemotron 모델·OpenAI SDK3.68.0 유지 |

두 Live는 동일 temperature0/seed42/reasoning_effort low/stream=false, max_tokens32768, JSON Schema strict 설정으로 각각 `llm_cache`/`outputs/arch`, `llm_cache_run2`/`outputs/arch_run2`에 보존했다. 첫 Live 원본은 `outputs/arch_live_original`에도 보관했다. API 캐시는 로컬 Git 제외 대상이므로 다른 환경에서 Replay하려면 원본 캐시를 별도 비공개 경로로 전달해야 한다.

Replay의 architecture.json SHA-256 두 개는 모두 `a3e32bf43afddacade7ee49b61435ad706e24383ad44958edfe4d1eb07040da7`이다. 환경변수를 비우고 키 loader/SDK factory/socket을 차단한 상태에서 실제 CLI를2회 실행했다.

초기60초 timeout,8192토큰 사용 후 빈 최종 JSON, 잘못된 ID/구성요소 인용을 관찰해 대기600초·출력32768 및 프롬프트/스키마 필드 설명을 수정했다. 검증 규칙과 임계값은 유지했다. 현재 프롬프트는 실제 선정한87개 근거(메시지10개 포함)를 사용하며 gold_ids는 읽지 않는다. 실패 응답·원본 캐시는 고치거나 삭제하지 않았다.

최종 두 성공 호출은 각각34841/26810토큰이다. 진단을 포함해 결과 로그6건과 중단된 재시도1건이 있으며, 확인된 토큰 합계는123241이다. timeout과 중단 요청의 사용량은 회수하지 못했으므로0으로 계산하거나 전체 과금량을 안다고 주장하지 않는다. 상세는 `outputs/phase2_final/live_summary.json`, `execution_issues.json`, `replay_check.json` 및 [STATUS](docs/STATUS.md)에 있다.

구조 일치0.0은 원문이 요구하는 비교 결과이며1로 조작하지 않았다. 두 판에서 기능/구성요소 분해와 req_ids 묶음이 달랐다는 점을 REPORT에 분석했다. 이는 Replay 재현성 실패와 다르며, 전체 안전성·미션 평가·사람 검토의 통과도 의미하지 않는다. Phase3은 별도 지시 전까지 진행하지 않는다.

## 이전 Phase2 PARTIAL 기록 (보존)

요구사항3의 단일 NVIDIA 호출 경계, 구조화 응답·인용 검증, 캐시와 오프라인 Replay, 공식 아키텍처 CLI 및 Live 비교 도구를 구현했다. 실제 과제 자료 전송 허용 근거가 없으므로 **합성 API 검사와 독립 구현까지만 수행**했다. 요구사항3 전체 완료나 Phase3 진입을 선언하지 않는다.

최신 저장 규칙: 사용자의 상시 요청에 따라 구현·검증·상태 기록이 끝나면 기존 비공개 GitHub origin에 commit·push하고 원격 동기화를 확인한다. 공개 전환은 별도 승인이 필요하다. 아래의 과거 로컬 저장 제한은 이 비공개 백업 승인으로 대체되었다.

현재 LLM SDK는 `openai==3.68.0` 하나다. Ollama/Gemini 전용 SDK를 의존성과 lock에서 제거했다. 기존 Python3.11.9 환경과 다른 직접 의존성 버전은 유지했다. 아래 Phase1 기록의 Ollama 버전은 당시 이력이며 현재 의존성이 아니다.

## Phase2 실제 API 검사

| 항목 | 실제 결과 |
| --- | --- |
| 요청 모델 | nvidia/nemotron-3.5-super-vl-120b-a12b |
| Endpoint | https://integrate.api.nvidia.com/v1 |
| 인증·모델 접근·응답 생성 | 무관한 합성 데이터로 성공1회 |
| 설정 | temperature0, seed42, reasoning_effort low, stream false, max_tokens2048 |
| 구조화 출력 | json_schema, strict=true 지정 호출 성공, Pydantic 검증 통과 |
| 실제 서버 model 식별자 | private/nvidia/nemotron-3.5-super-120b-a12b (요청 모델 자동 변경 없음) |
| 사용량 | 입력44, 출력105, 총149토큰; 실제 API1회 |
| 합성 실제 캐시 Replay | 2회 응답 해시 일치, 키 읽기0·SDK0·네트워크0 |
| 공식 과제 Live | 0회, 전송 승인 미확인으로 차단 |
| 공식 기능/구성요소/연결 수·거부 수 | 미측정; 과제 아키텍처 미생성 |
| 공식 Live 구조 일치율·아키텍처 Replay 해시 | 미측정; 실제 과제 Live 캐시 없음 |

설정을 API가 수락한 사실이 모든 반복 호출의 동일성을 보증하지는 않는다. Rate Limit/서버·인증 오류는 mock 시험으로 검증했으며 실제 서버 오류를 겪었다고 주장하지 않는다. 유료 전환·결제 설정 변경·모델 전환은 하지 않았다.

키는 기존 `.env`의 `NVIDIA_API_KEY`에서 읽었다. `.env`는 Git 제외·미추적이며 바이트가 변경되지 않았다. 키·인증 헤더는 로그나 산출물에 저장하지 않는다. 합성 캐시/원본 로그는 `.local/phase2_nvidia/`에 분리했고 요약은 `outputs/phase2_nvidia/`에 있다. 취소된 Gemini 작업의 실적을 NVIDIA 결과에 합치지 않았다.

```powershell
python scripts/probe_nvidia.py
```

이 명령은 실제 API를 사용한다. 기존 증거가 있으면 덮어쓰지 않고 종료한다. 다시 검사가 필요할 때만 `--output`과 `--work-dir`로 새 경로를 지정한다.

## Phase2 구현과 실행

`avagent/llm.py`의 `generate`에 실제 SDK 호출 지점이 하나 있다. SDK 자동 재시도는0이며 수동 재시도는 최대3회, 즉 요청당 최대4시도로 제한한다. 서버 Retry-After가 허용 대기 범위를 넘으면 빨리 재시도하지 않고 중단한다. API 오류·스키마 거부·응답 토큰 사용량을 시도별 보존하며, 실패를 성공 재시도로 덮어쓰지 않는다.

`avagent/schemas.py`는 공식 필드와 FN-/LC- ID를 검사한다. `avagent/arch.py`는 Phase1 ranker를 요구사항 문장 질의에 재사용한다. 실제 프롬프트에 넣은 chunk_id를 retrieved_ids로 기록하고 gold_ids를 읽지 않는다. 존재하지 않는 요구사항, 근거 밖 요구사항, 검색 밖 근거, 중복 ID, 제거된 기능을 참조하는 구성요소·잘못된 연결을 거부하고 `rejected_elements.jsonl`에 기록한다. 실제 call_id를 산출물에 부여한다.

캐시는 프롬프트·모델·설정·스키마·실제 근거·용도를 결정적으로 직렬화한 SHA-256 이름이다. 응답과 전체 캐시의 해시를 검증하며 기존 Live 캐시를 덮어쓰지 않는다. Replay는 키·SDK·네트워크를 사용하지 않고 실제 생성 call_id를 유지한다. mock 응답은 pytest 임시 폴더에만 존재한다.

현재 공식 CLI 실행 결과는 다음과 같다.

```text
python -m avagent.arch --config configs/agent.yaml --index outputs/index --llm live --output outputs/arch
[Fail] arch: external course-data permission is not confirmed
종료 코드 1, 실제 과제 자료 전송 없음

python -m avagent.arch --config configs/agent.yaml --index outputs/index --llm replay --output outputs/arch
[Fail] arch: missing cache prompt_sha256=489321da013cc88e8e7ee27e8e536ff43241bcb669861b886f8a99f8153a2a4d
종료 코드 1, LLM/네트워크 호출 없음
```

`configs/agent.yaml`의 외부 전송 허가는 false, 근거는 null이다. 운영진 허용 근거가 확인되기 전에는 변경하지 않는다. 공식 두 번째 Live의 `--cache-dir llm_cache_run2 --output outputs/arch_run2`도 실행하지 않았다. 실제 과제 Live2회가 생긴 뒤에만 다음 비교 명령을 사용할 수 있다.

```powershell
python -m avagent.compare --first outputs/arch --second outputs/arch_run2 --output outputs/live_check.json
```

비교는 기능·구성요소의 `(kind, id, 정렬한 req_ids)` 집합 교집합/합집합이다. call_id와 설명 문장은 제외한다. 같은 경로·복제된 호출·합성 또는 Replay 기록을 독립 Live2회로 세지 않는다. 현재 `outputs/live_check.json`을 만들거나 일치율을 임의 기입하지 않았다.

## Phase2 검증 및 남은 사항

시험은 RED→GREEN으로 구현했다. 최초 모듈 미구현 상태의 수집 오류를 확인했고, 독립 검토에서 Unicode escape 키 유출·잘못된 캐시 루트 오류를 재현한 뒤 회귀시험으로 수정했다. Phase1의56개 시험과 제공 자료28개 SHA-256도 유지한다. 최종 pytest·규정 검사의 실제 결과는 `docs/STATUS.md`와 `outputs/phase2_nvidia/`를 참조한다.

변경 파일은 `avagent/{llm,schemas,arch,compare}.py`, `configs/agent.yaml`, `scripts/probe_nvidia.py`, 규정·내보내기·환경 검증 스크립트, 관련 pytest, 의존성 잠금과 영구 문서다. 요구사항4~12·보너스·안전 판단·사람 승인 기록은 구현하거나 확정하지 않았다.

요구사항3은 **PARTIAL**이다. 남은 일은 과제 자료 외부 전송 허용 근거 확인, 실제 과제 Live2회 및 구조 비교, 실제 과제 캐시로 공식 Replay2회 검증이다. 검증된 변경은 로컬 Git 체크포인트에만 기록하며 push·공개 전환·Phase3 자동 진입은 하지 않는다.

## Phase1 기록 (보존)

명세 구조화와 오프라인 TF-IDF 검색을 구현했다. 2026-12-13 KST 실제 실행에서 정상8검사 통과, 오류4종 검출, 청크91개, 검색26/30 적중, pytest56개 통과를 확인했다. 후속 단계는 미구현이다.

작업 시작 시 [AGENTS](AGENTS.md), [REQUIREMENTS](docs/REQUIREMENTS.md), [ROADMAP](docs/ROADMAP.md), [STATUS](docs/STATUS.md), [DECISIONS](docs/DECISIONS.md)를 읽는다. 과제 원문·[제공 README](docs/PROVIDED_README.md)·[출력 규격](출력_규격.md)이 최우선 기준이다.

## 환경

| 항목 | 실제 설치 버전 |
| --- | --- |
| Python | 3.11.9 |
| uv(프로젝트 환경) | 0.13.15 |
| PyYAML | 6.0.4 |
| NumPy | 2.4.6 |
| Pandas | 3.1.2 |
| Scikit-learn | 1.9.1 |
| pytest | 9.2.0 |
| Pydantic | 2.14.4 |
| Jupyter Notebook | 7.6.6 |
| Ollama Python Client | 0.6.5 |

직접 의존성은 pyproject의 exact pin, 전이 의존성·플랫폼 조건은 uv.lock/requirements.txt로 고정했다. 전역 uv0.12.18로 최초 설치한 뒤 프로젝트 uv0.13.15로 잠금·동기화·내보내기를 실행했다. lock의 다른 운영체제용 조건부 패키지를 제외한 실제 Windows 설치는107개다. `uv lock --check`, `uv pip check`, `python -m notebook --version`도 통과했다. Ollama는 설치만 했고 LLM 호출·모델 다운로드는 하지 않았다.

저장소 최상위 PowerShell에서 실행한다.

```powershell
uv sync --locked
.\.venv\Scripts\Activate.ps1
$env:PYTHONIOENCODING = 'utf-8'
python scripts/setup_materials.py
git config --local core.hooksPath .githooks
```

활성화가 제한된 환경에서는 python 대신 `.\.venv\Scripts\python.exe`, uv 대신 `.\.venv\Scripts\uv.exe`를 쓴다. setup은 기존 원본 보관 폴더에서 공식 경로로 복사하며 변경된 자료를 덮어쓰거나 SHA 기준을 재설정하지 않는다. 제공28개 파일의 기준은 [provided_manifest.json](docs/provided_manifest.json)이다.

## 변경 파일과 프로젝트 구조

```text
AGENTS.md, PUBLICATION.md        영구 계약·공개 분리
avspec/                         files.py, parse.py, index.py, search.py
tests/                          test_parse.py, test_retrieval.py, test_compliance.py
scripts/                        setup_materials.py, check_compliance.py,
                                verify_phase1.py, build_submission.py
docs/                           REQUIREMENTS, ROADMAP, STATUS, DECISIONS,
                                REPORT, REVIEW_PROCEDURE, SOURCES,
                                PROVIDED_README.md, provided_manifest.json
spec_pkg/, spec_pkg_invalid/     제공 CSV3개·YAML2개씩, 내용 불변
data/, plant/, 출력_규격.md       제공 자료 그대로
outputs/spec*/                  requirements.jsonl, parse_report.json
outputs/index*/                 chunks.jsonl, index_config.json
outputs/search_dev/             retrieval_results.jsonl, retrieval_metrics.json
outputs/search_word/            단어 기반 비교 결과
outputs/search_repeat/          재현 비교 결과
outputs/verification/           실제 stdout/stderr, phase1.json, pytest.xml
pyproject.toml, requirements.txt, uv.lock, .python-version
.githooks/pre-push, .gitignore  공개·키·평가자료 보호
avagent/, avtrace/, avreview/, avmbd/, aveval/, configs/,
designed_tests/, notebooks/, llm_cache/, generated/, generated_tests/
                                공식 구조의 빈 자리, 후속 기능 없음
```

기존 사진31장·전사본·제공 자료 보관 폴더는 비공개 원본으로 보존한다. 공개 후보는 별도 허용 목록으로 만들며 원본·제공 자료·파생 outputs·Git 이력을 포함하지 않는다.

## 정상 명세 검증

실제 명령과 표준 출력 원문이다.

```text
python -m avspec.parse --input spec_pkg --output outputs/spec
[Pass] 파일 읽힘: 5개 읽음
[Pass] ID 고유성: 중복 0개
[Pass] 부모 연결: 존재하지 않는 부모 0개
[Pass] type 값: 다섯 가지 이외의 값 0개
[Pass] verify_method 값: 세 가지 이외의 값 0개
[Pass] 메시지 필드: 단위나 범위 등 필드 오류 0개
[Pass] 센서 주기: 프레임 주기 오류 0개
[Pass] counts con=12 sys=16 srs=48 messages=10 sensors=4
종료 코드 0
```

requirements.jsonl은 CSV76건만 담고 YAML은 포함하지 않는다. CON/SYS에 없는 type/verify_method는 빈 문자열로 보존한다. 구조 검사 통과가 의미상 충돌·누락·불일치 검사의 완료를 뜻하지 않는다.

## 오류 명세 검증

```text
python -m avspec.parse --input spec_pkg_invalid --output outputs/spec_invalid
[Pass] 파일 읽힘: 5개 읽음
[Fail] ID 고유성: 중복 1개
[Fail] 부모 연결: 존재하지 않는 부모 1개
[Fail] type 값: 다섯 가지 이외의 값 1개
[Pass] verify_method 값: 세 가지 이외의 값 0개
[Fail] 메시지 필드: 단위나 범위 등 필드 오류 1개
[Pass] 센서 주기: 프레임 주기 오류 0개
[Pass] counts con=12 sys=16 srs=48 messages=10 sensors=4
종료 코드 1 (지정 오류에 대한 정상적인 실패 판정)
```

파일명 분기가 없으며 임시 입력에서 중복ID·부모·type·필드 오류를 각각 독립 검증했다. 누락 파일, 깨진 CSV/YAML, 잘못된 필드/주기, 큰 정수 overflow 회귀시험도 포함한다.

## 색인·검색 검증

```text
python -m avspec.index --input outputs/spec --output outputs/index
[Pass] chunks=91
종료 코드 0
python -m avspec.search --index outputs/index --queries data/queries_dev.jsonl --top-k 5 --output outputs/search_dev
[Pass] queries=30 hits=26 Recall@5=0.8666666666666667
종료 코드 0
```

con12+sys16+srs48+msg10+sensor4+cpu1=91개다. YAML은 파싱 입력에서 읽으며 source CSV가 바뀌면 재파싱을 요구한다. 색인은 청크와 분석기 설정을 보존하고 검색은 청크 텍스트에서 로컬 TF-IDF를 다시 적합한다. 실행 코드/pickle을 로드하지 않는다. 순위 함수에는 질의 문자열만 전달하고 gold_ids는 순위 확정 후 평가한다. 동점은 chunk_id 오름차순이다.

| 분석기 | 일반 설정 | 적중 | Recall@5 |
| --- | --- | --- | --- |
| 문자(기본) | char_wb, ngram=(2,5), lowercase | 26/30 | 0.8666666666666667 |
| 단어 | word, ngram=(1,2), lowercase | 26/30 | 0.8666666666666667 |

```powershell
python -m avspec.search --index outputs/index --queries data/queries_dev.jsonl --top-k 5 --output outputs/search_word --analyzer word
```

두 방식 모두 Q-DEV-27~30을 놓쳤다. [REPORT](docs/REPORT.md)에 실패 사례를 기록했다. 최소 목표24/30은 통과했으며 미공개 평가 질의의 성능 보장은 아니다.

## 재현성·pytest·규정 검증

```powershell
python scripts/verify_phase1.py
python -m pytest -q --junitxml=outputs/verification/pytest.xml
python scripts/check_compliance.py
```

최종 전체 pytest는 실제 `56 passed in 9.61s`, 종료0이었다. 시험 제거·skip·xfail이나 목표 완화는 없다. 색인·검색을 두 번 실행한 chunks/index_config/retrieval_results/retrieval_metrics 네 파일이 모두 바이트 단위로 같았다. 제공28개 파일 SHA-256, 출력 스키마·수량·독립 재집계 지표, 오프라인 및 gold 변경 순위 불변 시험을 통과했다.

```text
[Pass] provided SHA-256 and file sets
[Pass] Python and exact dependency pins
[Pass] permanent guidance and offline source boundary
[Pass] official Phase 1 artifacts and Recall@5
[Deferred] Req3-12/bonus runtime gates, human judgments and publication approval
[Limit] Static scans are supplemented by pytest; they do not prove arbitrary code or secrets absent
종료 코드 0
```

실행별 stdout/stderr/종료 코드와 재현 SHA는 [phase1.json](outputs/verification/phase1.json), JUnit은 [pytest.xml](outputs/verification/pytest.xml)에 있다. 재실행하면 최신 기록으로 갱신된다. 정적 검사는 모든 우회나 비밀정보의 부재를 증명하지 않으며 사람 검토를 대신하지 않는다.

## 영구 규칙과 공개 분리

AGENTS는 요구사항1~12·보너스6개, 단일 LLM 경계, replay 호출 금지, 사람 검토 전 생성 금지, 설계시험 선행 commit, 평가 전 commit 기록, 원본 불변과 실제 실행 보고를 후속 세션 계약으로 정했다. 후속 runtime 강제는 미구현이며 각 단계의 부정 시험을 먼저 추가해야 한다.

원격은 조회 시점 private=true였다. 최초 commit2774ab7에 사진·전사본이 있으므로 기존 이력을 공개하지 않는다. `.githooks/pre-push`를 이 로컬 저장소에 설정해 push를 차단했다. 실제 push·공개 전환은 하지 않았다.

```powershell
python scripts/build_submission.py --output .local/submission_candidate
```

새 폴더에 직접 작성 파일과 SHA 목록만 만들며 기존 폴더를 덮어쓰지 않는다. 게시·push 기능은 없다. 자료가 제외되어 후보 묶음만으로 파이프라인을 재현할 수 없다는 한계가 있다. 자료 재배포 권한과 최종 공개 파일은 사용자가 확인해야 한다. [PUBLICATION](PUBLICATION.md)을 따른다.

## 미해결·사람 판단·다음 단계

- 위험과 심각도는 REPORT에서 사람 결정 필요로 남겼다. 충돌 채택 값·누락 보완·안전 속성·요구 기반 시험·검토 기준도 미확정이다.
- 생성 담당자, 독립 검토자, 판단 기록 담당자는 사용자가 지정해야 한다. 구현·개발 검증은 Codex가 수행했으며 사람 검토 승인을 사칭하지 않았다.
- LLM 모델·버전·라이선스·실행자·호출 승인은 미결정이다. 설치 외 호출은 없다.
- 검색4건 실패가 남았다. 질의별 정답 하드코딩 없이 후속 개선 여부를 결정한다.
- 요구사항3~12·보너스·비행코드·모델·시험 생성·평가자료 실행은 미구현이다. 신규 commit/push/공개 전환은 하지 않았다.

Phase2의 기술적 선행 조건인 파싱·오류 검출·개발 검색 목표는 충족했다. 사람 판단 확정 및 사용자의 별도 지시 후 진입할 수 있으며 자동 진입하지 않았다.
