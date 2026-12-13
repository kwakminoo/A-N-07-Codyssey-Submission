# 외부 문서와 라이선스

구현은 과제 규격에 맞춰 새로 작성했으며 외부 코드 블록을 복사하지 않았다. 제공 명세·plant·개발 데이터의 라이선스와 재배포 허용 범위는 확인 대기이며 공개 내보내기에서 제외한다.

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

새라이브러리는도입하지않았다. 모델스키마는이미사용하던Pydantic API만재사용하고호출은기존generate한곳이다. Context7은앞선월간쿼터실패상태이므로같은조회재시도를반복하지않았으며새API지원검증에성공했다고쓰지않는다. 전체새후속NVIDIA schema지원성은Live허용전미검증이다.
