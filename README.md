# A-N-07 Codyssey — 제출 저장소

공식 요구사항 1~12의 구현 기반, 제공 명세·개발 데이터·plant, 실제 LLM 캐시와 검증 결과를 포함한다. **전체 미션은 PARTIAL/BLOCKED**이며 미생성 산출물을 임의 파일로 대체하지 않았다.

## 제출 자료와 실제 검증

- [최종 실행 보고서](docs/FINAL_EXECUTION_REPORT.md): 요구사항 1~12별 상태, 오류·API·시험·한계.
- [통합 사람 검토 자료](docs/FINAL_HUMAN_REVIEW.md): 미완료 판단, 추천안·근거·정확한 검토 해시.
- [과제 보고서](docs/REPORT.md), [검토 절차](docs/REVIEW_PROCEDURE.md), [출력 규격](출력_규격.md).
- [공개본 재실행 JUnit](outputs/public_submission/pytest.xml): 332 passed in 26.87s / 실패·skip·xfail 0.
- [규정·무결성 증거](outputs/final_master/verification_final.json): 7그룹 Pass; 제공28개/Phase2 22개/Phase3-A 7개 SHA 보존.
- [개발 평가](outputs/dev/eval_metrics.json): 공식 게이트 1/5 통과. coverage47/48만 Pass; retrieval26/30이지만 최종 error_log 부재로 Fail. 모델·시나리오·시험 미생성.
- [실제 격리 Replay](outputs/final_master/final_candidate_replay.json): 두 번 모두 원래 Live와 SHA 동일, SDK·키·네트워크 0회.
- [제출 누락 목록](SUBMISSION_STATUS.json): 필수 산출물 18개 누락. 실제 모델/코드/시험/시나리오·공식 eval은 승인 대기 또는 미실행.

현재 arch의 실제 필수 사람 검토 7건은 모두 pending이다. 충돌값·위험/심각도·안전 속성·직접 설계 시험·후속 API 전송 승인은 미확정이다. 이번 공개 승인은 이 게이트들을 통과한 것으로 간주하지 않는다.

## 환경과 실행

Python **3.11**을 사용한다. 실제 설치 pin은 pyproject.toml, requirements.txt, uv.lock에 고정했다. NumPy/Pandas/scikit-learn/PyYAML/pytest/Pydantic/Notebook/OpenAI SDK/uv를 사용하며 추가 LLM 호출 없이 실제 캐시 Replay가 가능하다.

```powershell
git clone https://github.com/kwakminoo/A-N-07-Codyssey-Submission.git
cd A-N-07-Codyssey-Submission
uv sync --locked
.venv\Scripts\Activate.ps1
python -m pytest -q
python scripts/check_compliance.py
python -m avagent.arch --config configs/agent.yaml --index outputs/index --llm replay --output outputs/replay_submission
```

Linux/macOS는 `source .venv/bin/activate`를 사용한다. Replay에는 API 키가 필요하지 않으며 캐시가 없거나 변조되면 실패한다. 새 Live는 단계별 전송 승인과 기존 단일 모델/SDK 경계에 따른다. 승인 대기인 codegen·testgen·closed_loop 명령은 의도대로 nonzero다.

정상 명세 parse는 종료0, 오류 명세 parse는 지정4종 검출/종료1이다. 청크91개, 개발 검색26/30·Recall@5=0.8666666666666667, 추적47/48이다. 기존 실제 Live 두 판의 구조 일치율0.0과 실패/거부 기록을 그대로 보존했다. 이번 최종 개발의 실제 추가 LLM 호출은0회다. BM25 보너스 비교는26/30으로 TF-IDF와 같았다. 모의평가는 공식 평가가 아니다.

## 공개 범위와 이력

사용자가 제공 자료·실제 캐시·파생 산출물의 공개 제출 허용을 확인했다. [공개 승인 기록](docs/PUBLIC_RELEASE_APPROVAL.json)과 [공개 파일 검사](PUBLICATION_REVIEW.json)를 참조한다. 이 저장소는 현재 제출 파일만 새로 기록한 독립 이력이다. 기존 비공개 Git 이력, 원본 사진/사진 전사본, 키·인증정보·개인 머신 식별 정보·eval_data·가상환경은 포함하지 않는다. 제공 자료 보관 사본은 기존 원본 SHA 검사를 유지하기 위해 같은 바이트로 포함했다.

공개 내보내기에서 개인 경로·머신 이름을 가린 파일은 [내보내기 기록](PUBLIC_EXPORT.json)에 목록과 원래/공개 SHA를 남긴다. 프로그램 소스·제공 자료·실제 LLM 캐시·원래 Phase2/Phase3-A 보호 산출물의 의미/판정값은 변경하지 않는다. 과거 문서의 공개 대기 기록은 당시 이력이며 최신 사용자 확인은 PUBLIC_RELEASE_APPROVAL이 우선한다.

항공 인증·실제 장비 안전성·도구 자격 인정을 획득한 결과가 아니다. 교육용 가상 환경의 부분 구현 및 실제 실행 증거를 제출한다.


### 공개 내보내기 무결성의 구분

원래 개발 환경의 규정 검사는 7그룹 Pass다. 공개본에서는 과거 outputs/phase2_final/pytest.xml의 개인 PC 이름만 가렸으므로 그 파일의 SHA는 원래 비공개 보존 기준과 다르다. 엄격한 기존 check_compliance의 해당 보존 그룹은 이 차이를 Fail로 보고한다. 검사 기준·원래 baseline·제공 자료·실제 캐시는 바꾸지 않았다. 공개본 파일 SHA와 변환 전/후 관계는 PUBLIC_EXPORT/SUBMISSION_MANIFEST에 기록하며, 이 공개 내보내기 차이를 비행/모델 성능 실패나 가짜 시험 성공으로 바꾸어 쓰지 않는다.

공개본 실제 재검증은 [verification.json](outputs/public_submission/verification.json)에 있다. pytest332개 통과, 실제 Replay2회 종료0/원래Live해시동일을 확인했다. 공개 규정 검사는 6그룹 Pass/역사 XML의 개인정보 가림으로 보존그룹1 Fail이며 기준을 완화하지 않았다. [공개본 Replay 증거](outputs/public_submission/replay_check.json)를 포함한다.
