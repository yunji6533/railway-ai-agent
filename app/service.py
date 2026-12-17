"""공개용 검색과 생성 경로. 운영 자료 대신 가상 부재 문서만 사용한다."""
import os
import re
from typing import Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.chat_api import _measurements
from app.monthly import PeriodContext, is_aggregate_question, period_result
from app.ontology.ontology_engine import COMPONENT_MAP
from app.question_parser import apply_conversation_context, parse_question
from app.rag.rag_retriever import RagRetriever


class Context(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    component_type: str = Field(min_length=1, max_length=32)
    location: str | None = Field(default=None, max_length=64)


class Query(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    question: str = Field(min_length=1, max_length=500)
    previous: Context | PeriodContext | None = None


class Answer(BaseModel):
    status: Literal["no_match", "extract", "generated", "fallback"]
    context: Context | PeriodContext | None
    width_mm: float | None
    source_ids: list[str]
    text: str


class GroundedSummary(BaseModel):
    """모델은 후보 중 근거와 순서를 고른다. 원문 수치와 문장은 서버가 보존한다."""
    model_config = ConfigDict(extra="forbid")
    source_ids: list[str] = Field(min_length=1, max_length=3)


DOCUMENTS = [
    {"id": "P-01", "component": "교각", "title": "교각 균열 기록",
     "keywords": ["균열", "크랙", "폭", "관측", "기록", "측정"],
     "content": "교각의 균열 폭은 관측 시각과 함께 기록했습니다."},
    {"id": "P-02", "component": "교각", "title": "교각 이력 비교",
     "keywords": ["이력", "관측", "추이", "비교"],
     "content": "이전 관측이 없는 위치는 첫 관측으로 표시했습니다."},
    {"id": "D-01", "component": "RC바닥판", "title": "바닥판 관측",
     "keywords": ["관측", "이력", "기록"],
     "content": "바닥판의 관측 이력을 별도 카드에 정리했습니다."},
]
SEARCH = RagRetriever(DOCUMENTS)


async def select_sources(question: str, evidence: dict[str, str], model: str) -> list[str]:
    # 요청자가 서버 주소를 지정하지 못하도록 루프백으로 고정한다.
    async with httpx.AsyncClient(timeout=15, trust_env=False) as client:
        result = await client.post(
            "http://127.0.0.1:11434/api/chat",
            json={
                "model": model, "stream": False, "format": GroundedSummary.model_json_schema(),
                "messages": [
                    {"role": "system", "content": "질문에 답하는 문서 ID만 중요도 순으로 선택하세요."},
                    {"role": "user", "content": f"질문 {question}\n문서 {evidence}"},
                ],
            },
        )
        result.raise_for_status()
        selection = GroundedSummary.model_validate_json(result.json()["message"]["content"])
    ids = selection.source_ids
    if len(set(ids)) != len(ids) or not set(ids).issubset(evidence):
        raise ValueError("검색 근거와 출처 목록이 일치하지 않습니다.")
    return ids


def _asks_for_width(question: str) -> bool:
    text = re.sub(r"\s+", "", question).lower()
    return bool(re.search(r"몇(?:mm|㎜|밀리)", text) or (
        re.search(r"균열|크랙|폭", text)
        and re.search(r"얼마|수치|측정값|폭(?:은|이|을)?(?:알려|보여|몇|어떻게|[?？]|$)", text)
    ))


async def answer(query: Query) -> Answer:
    parsed = parse_question(query.question)
    period = period_result(
        query.question, query.previous if isinstance(query.previous, PeriodContext) else None,
        parsed.component_type,
    )
    if period is not None:
        context, ids, summary = period
        return Answer(status="extract" if ids else "no_match", context=context, width_mm=None,
                      source_ids=ids, text=summary)
    if is_aggregate_question(query.question):
        return Answer(status="no_match", context=None, width_mm=None, source_ids=[],
                      text="이번 달·지난달 또는 이번 주·지난주 중 조회 기간과 관측 조건을 지정해 주세요.")
    if isinstance(query.previous, Context) and parsed.uses_context:
        if parsed.component_type in (None, query.previous.component_type):
            apply_conversation_context(parsed, [query.previous.model_dump()])
    part = parsed.component_type
    if part not in COMPONENT_MAP:
        return Answer(status="no_match", context=None, width_mm=None, source_ids=[],
                      text="확인할 부재를 지정해 주세요.")
    context = Context(component_type=part, location=parsed.location)
    rows = SEARCH.retrieve(parsed.text, part, top_k=3)
    evidence = {row["id"]: row["content"] for row in rows}
    if _asks_for_width(query.question):
        evidence = {key: text for key, text in evidence.items()
                    if any(unit == "mm" for _, unit in _measurements(text))}
        if not evidence:
            return Answer(status="no_match", context=context, width_mm=None, source_ids=[],
                          text="검색한 기록에서 균열 폭의 실측값(mm)을 확인할 수 없습니다.")
    if not evidence:
        return Answer(status="no_match", context=context, width_mm=parsed.width_mm,
                      source_ids=[], text="해당 부재로 검색된 기록이 없습니다.")
    ids = list(evidence)
    status = "extract"
    model = os.getenv("RAIL_LOCAL_MODEL")
    if model:
        try:
            ids = await select_sources(query.question, evidence, model)
            status = "generated"
        except (httpx.HTTPError, ValidationError, ValueError, KeyError, TypeError):
            status = "fallback"
    return Answer(status=status, context=context, width_mm=parsed.width_mm, source_ids=ids,
                  text=" ".join(evidence[key] for key in ids))
