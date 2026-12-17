"""월별 후속 질문에 쓰는 가상 관측. 서버는 대화 상태를 공유하지 않는다."""
import re
from datetime import datetime, timedelta, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.ontology.ontology_engine import COMPONENT_ALIASES, COMPONENT_MAP


class MonthContext(BaseModel):
    model_config = ConfigDict(extra="forbid")
    month: str = Field(pattern=r"^[1-9]\d{3}-(0[1-9]|1[0-2])$")
    kind: Literal["균열", "열화상"] | None = None
    component_type: str | None = Field(default=None, min_length=1, max_length=32)

    @field_validator("component_type")
    @classmethod
    def known_component(cls, value: str | None) -> str | None:
        if value is not None and value not in COMPONENT_MAP:
            raise ValueError("등록되지 않은 부재입니다.")
        return value


def current_month():
    return datetime.now(timezone(timedelta(hours=9))).date().replace(day=1)


_PERIOD = re.compile(r"이번달|지난달|그중에서|그중에|그중|그가운데")
_REQUEST = re.compile(
    r"(?:의|에)?(균열|열화상)?(?:의)?"
    r"((?:이슈|관측|기록)(?:목록|내역|건수)?|내역|목록|건수)?"
    r"(?:은|는|이|가|을|를|만)?(?:총)?"
    r"(?:몇건(?:이야|인가요|이지|입니까|이에요|이었어|있어|있나요)?|"
    r"(?:보여|알려|정리해)(?:줘요?|주세요))?"
)


def is_aggregate_question(question: str) -> bool:
    # 집계 조건을 해석하지 못했을 때 일반 지침 문서로 답하지 않는다.
    compact = re.sub(r"\s+", "", question)
    return bool(_PERIOD.search(compact) or re.search(r"몇건|건수|\d+월", compact))


def monthly_result(question: str, previous: MonthContext | None, component: str | None = None):
    """정해진 월의 합성 관측에 부재와 관측 종류 필터를 함께 적용한다."""
    compact = re.sub(r"\s+", "", question).rstrip("?.!？").upper()
    if component:
        names = (COMPONENT_MAP[component], *COMPONENT_ALIASES[component])
        aliases = sorted({name.replace(" ", "").upper() for name in names}, key=len, reverse=True)
        compact = re.sub(r"(?:" + "|".join(map(re.escape, aliases)) + r")(?:의|에서)?",
                         "", compact, count=1)
    period = _PERIOD.match(compact)
    if not period:
        return None
    match = _REQUEST.fullmatch(compact[period.end():])
    if not match:
        return None
    kind, topic = match.groups()
    if not (component or kind or topic):
        return None

    start = current_month()
    this_month = start.strftime("%Y-%m")
    last_month = (start - timedelta(days=1)).strftime("%Y-%m")
    if period.group().startswith("그"):
        if previous is None:
            return None
        month = previous.month
        kind = kind or previous.kind
        component = component or previous.component_type
    else:
        month = this_month if period.group() == "이번달" else last_month
    context = MonthContext(month=month, kind=kind, component_type=component)
    rows = [
        (this_month, "C-01", "균열", "A", "PIER"),
        (this_month, "C-02", "균열", "A", "PIER"),
        (this_month, "T-01", "열화상", "B", None),
        (last_month, "T-02", "열화상", "B", None),
    ]
    selected = [
        (key, label, site) for date, key, label, site, part in rows
        if date == month and (kind is None or label == kind)
        and (component is None or part == component)
    ]
    sites = {site for _, _, site in selected}
    scope = f"{COMPONENT_MAP[component]} " if component else ""
    summary = f"{month} {scope}{kind or '전체'} 관측 {len(selected)}건 · {len(sites)}곳"
    details = [f"{key} {site}구역 {label}" for key, label, site in selected]
    return context, [key for key, _, _ in selected], "\n".join([summary, *details])
