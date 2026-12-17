# 철도 시설물 관제 | 브리핑과 멀티턴 RAG 챗봇

**더픽트 기업부설연구소 · AI 개발 인턴 · 팀 프로젝트**<br>
Python · FastAPI · PostgreSQL · pgvector · React · WebSocket

“같은 위치의 균열 폭은 0.3mm.” 이 한 문장을 처리하려면 앞서 말한 교각과 위치를 기억하면서 이전 측정값은 새 값으로 바꿔야 합니다. **질문에서 검색 조건을 복원하고, 해당 부재에 맞는 지침만 답변의 근거로 사용했습니다.**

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

## 해당 부재의 근거가 없다면

질문의 단어가 비슷해도 교각과 바닥판에는 서로 다른 지침이 적용될 수 있습니다. 부재별 기준을 묻는 경우 먼저 부재명을 정규화하고, 일치하는 문서가 있을 때만 제목과 키워드로 순위를 매깁니다.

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

## 누락된 두 건을 찾은 과정

특정 날짜에 조회된 관측 네 건 중 두 건만 답변에 남았습니다. DB에 기록된 측정 시각과 생성된 요약을 대조해 빠진 기록을 복구했습니다. 같은 날짜로 다시 조회했을 때 **답변에 포함된 기록이 2/4건에서 4/4건으로 늘었습니다.**

공개판은 가상 지침과 임시 SQLite를 사용합니다. 저장소 루트에서 부재 필터, 후속 질문, 측정 구간과 스트리밍을 확인할 수 있습니다.

```sh
python -m unittest discover -s tests -v
```
