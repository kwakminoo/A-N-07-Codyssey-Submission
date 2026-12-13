# 외부 문서와 라이선스

구현은 과제 규격에 맞춰 새로 작성했으며 외부 코드 블록을 복사하지 않았다. 제공 명세·plant·개발 데이터·실제 캐시/산출물의 공개 제출 허용은 사용자가 확인했다. PUBLIC_RELEASE_APPROVAL과 PUBLICATION의 최신 범위를 따른다. 이는 제3자 권한을 독립적으로 법률 검증한 기록이 아니다.

참고 문서(2026-12-13 확인):

- [Scikit-learn TfidfVectorizer](https://scikit-learn.org/stable/modules/generated/sklearn.feature_extraction.text.TfidfVectorizer.html), [cosine_similarity](https://scikit-learn.org/stable/modules/generated/sklearn.metrics.pairwise.cosine_similarity.html). Scikit-learn BSD-3-Clause.
- [PyYAML safe_load](https://pyyaml.org/wiki/PyYAMLDocumentation). PyYAML MIT.
- [uv 프로젝트](https://docs.astral.sh/uv/guides/projects/), [lock export](https://docs.astral.sh/uv/concepts/projects/export/). uv MIT 또는 Apache-2.0.
- [Python csv](https://docs.python.org/3.11/library/csv.html), [argparse](https://docs.python.org/3.11/library/argparse.html), [hashlib](https://docs.python.org/3.11/library/hashlib.html). Python PSF License.
- [pytest](https://docs.pytest.org/en/stable/). pytest MIT.

Context7은 조회 도중 월간 한도 오류로 추가 문서 확인이 불가했다. 공식 웹 문서를 직접 확인했다. 이후 외부 코드를 차용한다면 해당 파일·URL·저작권·라이선스·변경점을 여기에 기록한다. 의존성 버전은 requirements/uv.lock에 고정하고 실제 설치 환경에서도 대조한다.

## Phase2 NVIDIA 참고

- [지정 NVIDIA 모델 API Reference](https://build.nvidia.com/nvidia/nemotron-3.5-super-vl-120b-a12b/apireference): endpoint, seed, reasoning_effort, response_format/json_schema/strict. 문서 지원과 실제 API 검사는 별도로 기록한다.
- [OpenAI Python SDK](https://github.com/openai/openai-python): OpenAI 호환 API의 base_url, chat.completions.create, 예외, max_retries=0, timeout. SDK 라이선스 Apache-2.0이며 NVIDIA 모델의 사용 조건이나 과제 자료 전송 허가를 대신하지 않는다.
- [Pydantic models](https://docs.pydantic.dev/latest/concepts/models/): 응답 모델 및 JSON Schema 생성/검증.

기존 Gemini 프롬프트는 사용자가 취소하고 NVIDIA 프롬프트로 대체했다. 재사용 가능한 공급자 독립 검증 요구만 보존하며 Gemini 호출 성공이나 캐시를 NVIDIA 실측으로 취급하지 않는다. 외부 코드 블록은 복사하지 않고 규격에 맞춰 새로 작성한다.

## Phase3-A 참고와 구현 범위

과제 원문·출력 규격의 요구사항4/5를 기준으로 표준 csv/json/re/hashlib/xml.etree.ElementTree와 이미 설치된 PyYAML/Pydantic을 사용했다. 외부 코드 차용·신규 의존성은 없다. Context7은 기존 조회에서 월간 한도 오류였으며 추가 확인에 성공했다고 기록하지 않는다. 명시적 필드·문구를 대상으로 한 검출은 사용자의 D19/D20 승인 범위를 적용하며 자연어 의미 판단 전체를 증명하지 않는다.

## Phase3-A Final NASA 판단·변경 관리 참고

2026-12-13에 NASA 공식 페이지를 조회했다. SWE-051 Rev D 페이지는 열기 오류여서 내용을 확인했다고 쓰지 않고, 열람 가능한 아래 NASA Handbook 판을 사용했다. SWE-053은 Rev D를 열람했다.

- [SWE-051 — Software Requirements Analysis](https://swehb.nasa.gov/spaces/7150/pages/16450593/SWE-051%2B-%2BSoftware%2BRequirements%2BAnalysis): 상위 요구·하드웨어 사양에 근거해 정확성·일관성·명확성·완전성·추적성·실현성·검증 가능성을 분석하는 방법을 참고했다. 이 페이지는 2017년 수정 이력이 있는 판이며 최신 판이라고 주장하지 않는다.
- [SWE-053 — Manage Requirements Changes, Ver D](https://swehb.nasa.gov/spaces/SWEHBVD/pages/102695435/SWE-053%2B-%2BManage%2BRequirements%2BChanges): 제안·평가·결정·반영, 관련 설계/시험/문서 영향과 변경·추적 기록 보존을 참고했다.

교육용 검토 방법 참고만 수행했다. 외부 코드 복사는 없고 NASA 예시의 수치·안전 주장을 이 가상 과제에 옮기지 않는다. 실제 인증, 특정 채택 값의 안전성, 담당자 통지 완료를 주장하지 않는다.

## FINAL MASTER 추가 참고 (2026-12-13 열람)

| 자료 | 판·열람 결과 | 사용 범위·한계 |
| --- | --- | --- |
| [NASA SWE-052](https://swehb.nasa.gov/spaces/SWEHBVD/pages/102695427/SWE-052%2B-%2BBidirectional%2BTraceability) | Handbook Ver D 공식페이지열람 | 상하위요구·설계·시험의연결/변경영향방법만참고 |
| [NASA SWE-143](https://swehb.nasa.gov/spaces/SWEHBVD/pages/102695501/SWE-143%2B-%2BSoftware%2BArchitecture%2BReview) | Ver D 공식페이지열람 | 아키텍처검토·결과/조치추적방법참고.NASA내부전용체크리스트는열람하지않음 |
| [NASA Systems Engineering Handbook](https://www.nasa.gov/reference/systems-engineering-handbook/) | 공식Rev2안내/목차열람 | 요구분해·검증/확인·기술관리방법의참고. 전체전문열람주장없음 |
| [FAA AC20-115D](https://www.faa.gov/documentLibrary/media/Advisory_Circular/AC_20-115D.pdf) | 2017-07-21,공식PDF도입/참고문서부분열람 | DO-178C/DO-330/DO-331명칭·관계확인. AC의인정이이프로젝트인증을의미하지않음 |
| DO-178C/DO-330/DO-331 | AC20-115D가인용하는2011문서.유료전문미열람 | 세부목표·조항·TQL/DAL·인증충족을추측하거나구현완료로주장하지않음 |
| [FAA AC25.1309-1B](https://www.faa.gov/documentLibrary/media/Advisory_Circular/AC_25.1309-1B.pdf) | 공식PDF3.1.1~3.1.5열람 | 고장효과기반5분류를공식과제한국어분류와대조.수송범주비행기기준을가상로켓실제안전성으로전용하지않음 |
| [nbconvert 실행문서](https://nbconvert.readthedocs.io/en/stable/execute_api.html) | 공식CLI실행/timeout/kernel_name문서열람 | 노트북실제실행방법확인.설치환경의실제버전/커널은별도로측정 |

새라이브러리는도입하지않았다. 모델스키마는이미사용하던Pydantic API만재사용하고호출은기존generate한곳이다. Context7은앞선월간쿼터실패상태이므로같은조회재시도를반복하지않았으며새API지원검증에성공했다고쓰지않는다. 후속 NVIDIA schema의 실제 지원 여부는 각 단계의 실제 Live 결과로 확인한다. 이번 사용자 전송 허가를 서버 검증 성공으로 취급하지 않는다.


## FINAL HUMAN DECISION & EXECUTION의 판단 출처

이번 작업은 위에 기록된 NASA/FAA 공식 자료의 기존 열람 결과를 재사용했다. 동일 기준을 위해 새 조사를 반복하거나 유료 DO-178C/330/331 전문을 열람했다고 주장하지 않았다. NASA/FAA가 이 교육용 명세의 3·30·6.8 또는 개별 심각도를 직접 권고했다는 의미가 아니다.

| 출처 | 확인한 내용 | 기록의 성격·한계 |
| --- | --- | --- |
| 현재 대화의 사용자 첨부 `FINAL HUMAN DECISION & EXECUTION` | H01 세 채택 요구사항/값과 공통 이유, H02 재시작 저장 비교 시험 방법 | 실제 사용자 전달 판단. 개별 상세 기술 이유·저장 기능의 구현/시험 결과는 아님 |
| 같은 사용자 첨부 H06 | Phase3-B/C에 필요한 교육용 명세와 설계 근거의 지정 NVIDIA 전송 허용 | 단계별 전송 권한. 사진·전체 전사본·개인정보·인증정보·평가자료·불필요 자료 제외. 상충 제한 발견 시 중단 |
| 같은 사용자 첨부 H09 및 기존 FINAL_HUMAN_REVIEW의 해시 표 | 기존 논리 아키텍처 7건에 대한 실제 사용자 accept | 기존 내용 해시·call_id·operator가 같을 때만 적용. 개별 이유는 미작성. 새 생성물은 사전 승인하지 않음 |
| 같은 사용자 첨부 H03/H04/H07/H08 | 위험 분석 초안 요청, 인터페이스 기술 추천 관리, AI 한계·향후 학습 방향, 일반 시험 원칙과 현실 적용 한계 | 개별 심각도·불변식·세부 직접 시험 벡터의 최종 승인이 아님 |
| 기존 NASA SWE-051/052/053/143 및 Systems Engineering Handbook | 요구 분석·추적·변경 관리·아키텍처 검토 방법 | 교육용 방법 참고. 기관의 특정 수치 권고·인증 충족·실제 장비 안전성 입증 아님 |
| 기존 FAA AC25.1309-1B의 효과 분류 | 알림 누락과 안전 상태 교란처럼 다른 고장 효과를 구별하는 분석 | 실제 장비·운용 환경·확률 정보가 없어 사용자 심각도 확정이나 정량 위험 분석을 대체하지 못함 |

RAG 개선·In-Context Learning·SFT·부분 파인튜닝은 사용자 제안의 향후 개선 방향으로만 기록한다. 새 모델 학습이나 미실행 성능 개선 주장은 없다. 결정적 불변식 검사는 LLM 학습과 구별하며 속성 정의와 검출 범위의 불완전성을 기록한다. 실행 성공/실패·토큰·스키마/인용 거부는 실제 outputs와 생성로그가 근거다.


## 2026-12-14 실제 검증 출처 보완

기존NASA/FAA열람자료와제한을재사용했으며새항공표준을확인했다고주장하지않는다. 실제추가근거는outputs/human_final의사용자판정receipt,6회NVIDIA요청/응답·검사·Replay·회귀·평가다. 문자열Field(pattern)는기존프로젝트의동일PydanticAPI를재사용한최소경계수정이며실제네트워크결과에서닫힌문자열생성을관찰했지만완전한DSL/기능정확성을증명하지않는다. 현재모델실패와공식입력조건누락은원문규격과실행진단을대조해기록했다. 포맷예시디버깅과별개로RAG/ICL독립성능실험·SFT/부분파인튜닝은미실행이다.
