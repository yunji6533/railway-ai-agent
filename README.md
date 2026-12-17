# 철도 시설물 관제 | Gemma 파인튜닝과 RAG 챗봇

**더픽트 기업부설연구소 · AI 개발 인턴 · 팀 프로젝트**<br>
Python · FastAPI · Gemma 4 E2B · LoRA · PostgreSQL · pgvector · WebSocket

교량 균열과 선로 열화상 관측값을 읽기 쉬운 카드로 만들기 위해 **Gemma 4 E2B를 두 작업에 맞춰 LoRA로 파인튜닝**했습니다. 관제 담당자가 이어서 질문하면 이전 대화의 위치와 부재를 복원하고, 점검 이력과 지침을 검색해 답하는 챗봇을 구현했습니다.

![후속 질문에서 교각과 P4는 남고 균열 폭은 0.2mm에서 0.3mm로 변경](docs/context.svg)

## 제가 맡은 흐름

팀이 드론 영상에서 추출한 관측 결과를 받아 점검 건별 브리핑을 만들고, 누적 카드와 지침을 검색하는 챗봇을 관제 서버에 연결했습니다.

| 처리 단계 | 제가 구현한 부분 |
|---|---|
| 질문 해석 | [부재·위치·균열 폭을 추출](app/question_parser.py)하고 후속 질문에서 바뀐 측정값만 반영 |
| 지침 검색 | [검색 후보와 순위 결정](app/rag/rag_retriever.py) 시 다른 부재의 기준이 섞이지 않도록 필터링 |
| 관측 이력 요약 | [균열 등급과 변화량](app/crack_reporter.py), [열화상 구간](app/buckling_reporter.py)을 입력된 기준으로 계산 |
| 대화 관리 | [대화별 순서와 실패 이력 저장](app/chat/message_repository.py) · [참조 대상 선택과 출처 표기](briefing.py) |
| 답변 전달 | [검증한 문장을 NDJSON으로 분할](app/chat_api.py)해 순서대로 전송 |

## 인턴 프로젝트에서 연결한 두 경로

```mermaid
flowchart LR
    A["팀의 영상 분석 결과"] --> B["측정 상태와 수치 확인"]
    B --> C["균열 · 열화상 LoRA"]
    C --> D{"생성문 검증"}
    D -->|일치| E["브리핑 카드"]
    D -->|불일치| F["규칙 기반 문장"]
    F --> E
    E --> G["관측 이력"]
    H["질문과 이전 대화"] --> I["부재와 기간 추출"]
    I --> J["이력 · 지침 검색"]
    G --> J
    J --> K["출처 대조 후 응답"]
```

## 파인튜닝 데이터에서 발견한 계산 오류

균열 폭이 **0.10 → 0.30 → 0.25 mm**로 변했다고 가정하면 최초 대비로는 0.15 mm 늘었지만 직전 대비로는 0.05 mm 줄었습니다. 학습 데이터의 최근 변화량에 최초 관측값을 쓰면 변화 방향까지 뒤집힐 수 있었습니다.

균열 SFT 데이터를 만들 때 최근 변화량의 기준을 직전 관측값으로 바꾸고, 측정 상태와 등급 변경 여부를 별도 필드로 전달했습니다. 보관된 두 버전에 같은 검사를 다시 적용했습니다.

| 입력 데이터 검사 | 수정 전 | 최종본 |
|---|---:|---:|
| 최근 변화량이 ‘현재 − 직전’과 다른 행 | **396 / 768** | **0 / 768** |
| 측정 상태가 명시된 행 | 168 / 1,032 | 1,032 / 1,032 |

첫 행은 각 버전에서 직전 값이 있는 행만 집계했습니다. 두 수치는 학습 입력의 정합성을 나타냅니다. [가상 관측으로 계산 확인](tests/test_training.py)

## LoRA와 RAG의 역할

브리핑 문장의 형식과 표현은 LoRA로 학습했습니다. 새로 들어오는 관측과 부재별 지침은 질문 시점에 검색해 답변에 반영했습니다.

균열 폭을 처음 측정한 상황과 이전 기록이 있는 상황을 구분했습니다. 측정에 실패했을 때는 0으로 채우지 않고 측정 불가로 남겼습니다. 이 차이가 출력 문장에도 드러나도록 학습 예시를 수정하고 어댑터를 교체하면서 결과를 점검했습니다.

| 담당 작업 | 균열 브리핑 | 열화상 브리핑 |
|---|---|---|
| SFT 데이터 구성 | 균열 폭, 등급, 이전 기록 유무 | 온도, 기준값과의 차이, 측정 상태 |
| 최종 JSONL 행 수 | 1,032행 | 1,032행 |
| 산출물 이력 | LoRA 어댑터 3개 버전 | LoRA 어댑터 2개 버전 |
| 생성 후 검증 | 확정된 등급과 숫자 대조 | 필수 측정값 누락 및 새 숫자 검사 |

행 수는 반복 예시를 포함합니다. 어댑터 버전은 저장된 산출물 기준입니다. 수치나 등급이 어긋나면 검증된 값으로 만든 기본 문장을 카드에 표시했습니다.

[합성 SFT 예시 생성](training/briefing_sft.py) · [수치·단위 보존 테스트](tests/test_training.py)
공개판에서 같은 형식의 가상 대화 4건을 만들 수 있습니다. 학습 원문, 모델 가중치와 실제 판정 기준은 포함하지 않습니다.

## 해당 부재의 근거가 없다면

부재명으로 후보를 좁힌 다음 주제도 대조합니다. 가상 교각 문서에는 균열과 관측 이력이 있습니다. “교각의 온도는?”처럼 근거가 없는 질문은 모델을 호출하지 않고 `no_match`를 반환합니다.

아래는 교각 문서 하나를 넣고 교각과 바닥판을 차례로 조회한 결과입니다. 바닥판에 대해서는 빈 목록을 반환합니다.

```python
from app.question_parser import parse_question, apply_conversation_context
from app.rag.rag_retriever import RagRetriever

first = parse_question("P4 교각의 균열 폭은 0.2mm")
follow = parse_question("같은 위치의 균열 폭은 0.3mm")
current = apply_conversation_context(follow, [first.to_dict()])
print(current.component_type, current.location, current.width_mm)

docs = [{"id": "A", "component": "교각", "category": "component_threshold",
         "title": "교각 균열 관측 예시"}]
search = RagRetriever(docs)
for part in (current.component_type, "RC_DECK"):
    hits = search.retrieve("균열", part, "component_threshold")
    print(part, [doc["id"] for doc in hits])
```

```text
PIER P4 0.3
PIER ['A']
RC_DECK []
```

## 관제 서버에 연결한 방식

| 경로 | 동작 |
|---|---|
| 답변 전달 · HTTP | 검증을 마친 문장을 어절별 NDJSON 이벤트로 전송합니다. [전송 테스트](tests/test_reporting.py)에서 단위와 줄바꿈이 보존되는지 검사합니다. |
| 목록 갱신 · WebSocket | 팀의 기존 관제 이벤트를 구독해 새 점검 건이 들어오면 브리핑 목록을 다시 조회하도록 연결했습니다. |
| 후속 질문 · 대화 이력 | 대화 ID별 순번을 부여하고 실패한 요청도 기록합니다. [저장소 테스트](tests/test_message_repository.py)에서 순서와 중복을 확인합니다. |

### 요청이 동시에 들어오면

[대화 저장 모듈](app/chat/message_repository.py)은 SQLite의 `BEGIN IMMEDIATE`로 다음 순번 조회와 저장을 한 트랜잭션 안에서 처리합니다. 대화 ID와 순번 조합에도 고유 제약을 걸었습니다. [동시 쓰기 테스트](tests/test_message_repository.py)에서는 작업자 4개가 같은 대화에 12건을 저장해 순번과 요청 누락을 확인합니다.

### 검색 결과에서 누락된 두 건을 찾은 과정

특정 날짜에 조회된 관측 네 건 중 두 건만 답변에 남았습니다. DB에 기록된 측정 시각과 생성된 요약을 대조해 빠진 기록을 복구했습니다. 같은 날짜로 다시 조회했을 때 **답변에 포함된 기록이 2/4건에서 4/4건으로 늘었습니다.**

## 공개 코드 실행

인턴 당시의 질문 파서·부재 검색·스트리밍 모듈을 독립적으로 시험할 수 있도록 [FastAPI 경로](app/main.py)와 [근거 검증](app/service.py)을 추가했습니다. 공개판의 검색은 가상 문서의 부재 필터와 키워드 순위를 사용합니다. 실제 서버의 벡터 DB와 분리돼 있습니다.

```sh
python -m pip install -r requirements.txt
python -m training.briefing_sft
python -m unittest discover -s tests -v
python -m uvicorn app.main:app --host 127.0.0.1
```

[로컬 API 문서](http://127.0.0.1:8000/docs)에서 `POST /query`와 `POST /query/stream`에 아래 요청을 보냅니다.

```json
{
  "question": "같은 위치의 균열 폭은 0.3mm",
  "previous": {"component_type": "PIER", "location": "P4"}
}
```

스트림은 `evidence` → `token` → `done` 순서입니다. 첫 이벤트에서 교각 P4와 새 측정값 0.3, 검색된 문서 ID를 확인할 수 있습니다.

### 월별 후속 질문 실행

`POST /query`에 `{"question":"이번 달 이슈는 몇 건이야?"}`를 보낸 뒤 응답의 `context`를 다음 요청의 `previous`에 넣습니다. [가상 관측](app/monthly.py)은 한국 시간으로 이번 달과 지난달에 배치됩니다.

| 순서 | 질문 | 관측 수 · 위치 수 | 출처 |
|---|---|---|---|
| 1 | 이번 달 이슈는 몇 건이야? | 3건 · 2곳 | C-01, C-02, T-01 |
| 2 | 그중 균열만 보여 줘 | 2건 · 1곳 | C-01, C-02 |
| 3 | 지난달 이슈는 몇 건이야? | 1건 · 1곳 | T-02 |

월을 새로 지정하면 이전 필터를 초기화합니다. 이 API는 요청에 담긴 문맥만 사용하며 대화 저장 모듈과 별개로 동작합니다.

- 기본 실행은 검색된 문장을 그대로 반환합니다. 등록되지 않은 부재와 근거가 없는 질문은 `no_match`로 처리합니다.
- 로컬 Ollama를 실행하고 서버 시작 전에 `RAIL_LOCAL_MODEL`에 설치한 모델 이름을 지정하면 모델이 근거 ID를 선택합니다. 응답은 원문에서 조립합니다. 없는 ID, 중복 ID, 시간 초과는 기본 검색 결과로 복구합니다.
- [통합 테스트](tests/test_service.py)는 외부 서버 없이 후속 질문과 근거 선택, 응답 실패를 검증합니다. 모델 응답은 테스트에서 모의 처리합니다.
