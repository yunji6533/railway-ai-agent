"""기간별 후속 질문에 쓰는 가상 관측. 서버는 대화 상태를 공유하지 않는다."""
import re
from datetime import date, datetime, timedelta, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.ontology.ontology_engine import COMPONENT_ALIASES, COMPONENT_MAP


class ObservationFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["균열", "열화상"] | None = None
    component_type: str | None = Field(default=None, min_length=1, max_length=32)

    @field_validator("component_type")
    @classmethod
    def known_component(cls, value: str | None) -> str | None:
        if value is not None and value not in COMPONENT_MAP:
            raise ValueError("등록되지 않은 부재입니다.")
        return value


class MonthContext(ObservationFilters):
    month: str = Field(pattern=r"^[1-9]\d{3}-(0[1-9]|1[0-2])$")


class WeekContext(ObservationFilters):
    week_start: date

    @field_validator("week_start")
    @classmethod
    def valid_monday(cls, value: date) -> date:
        if value.weekday() != 0 or value > date.max - timedelta(days=6):
            raise ValueError("한 주의 시작일은 월요일이어야 합니다.")
        return value


PeriodContext = MonthContext | WeekContext


def current_date() -> date:
    return datetime.now(timezone(timedelta(hours=9))).date()


_PERIOD = re.compile(r"이번달|지난달|이번주|지난주|그중에서|그중에|그중|그가운데")
_REQUEST = re.compile(
    r"(?:의|에|엔)?(균열|열화상)?(?:의)?"
    r"((?:이슈|관측|기록)(?:목록|내역|건수)?|내역|목록|건수)?"
    r"(?:은|는|이|가|을|를|만)?(?:총)?"
    r"(?:몇건(?:이야|인가요|이지|입니까|이에요|이었어|있어|있나요)?|"
    r"(?:보여|알려|정리해)(?:줘요?|주세요))?"
)


def is_aggregate_question(question: str) -> bool:
    """지원하지 않는 기간도 일반 지침 검색으로 흘려보내지 않는다."""
    compact = re.sub(r"\s+", "", question)
    return bool(_PERIOD.search(compact) or re.search(
        r"몇건|건수|오늘|어제|그제|금주|전주|금월|전월|올해|작년|지난해|이번분기|"
        r"(?:최근|지난)?\d+(?:개월|주|월|일|년)|\d{4}[-./]\d{1,2}", compact
    ))


def _observations(today: date):
    """월별 표본 수를 유지하면서 같은 표본을 주 단위로도 조회한다."""
    start = today.replace(day=1)
    return [
        (max(start, today - timedelta(days=7)), "C-01", "균열", "A", "PIER"),
        (today, "C-02", "균열", "A", "PIER"),
        (today, "T-01", "열화상", "B", None),
        (start - timedelta(days=1), "T-02", "열화상", "B", None),
    ]


def _period_context(period: str, today: date, filters: ObservationFilters) -> PeriodContext:
    if period.endswith("주"):
        offset = today.weekday() + (7 if period == "지난주" else 0)
        return WeekContext(week_start=today - timedelta(days=offset), **filters.model_dump())
    day = today if period == "이번달" else today.replace(day=1) - timedelta(days=1)
    return MonthContext(month=day.strftime("%Y-%m"), **filters.model_dump())


def _in_period(day: date, context: PeriodContext) -> bool:
    if isinstance(context, WeekContext):
        return 0 <= (day - context.week_start).days < 7
    return day.strftime("%Y-%m") == context.month


def period_result(question: str, previous: PeriodContext | None, component: str | None = None):
    """기간만 바꾸는 질문은 필터를 유지하고, '그중'은 직전 집합 안에서만 찾는다."""
    compact = re.sub(r"\s+", "", question).rstrip("?.!？").upper()
    compact = re.sub(r"^(?:그럼|그러면|그렇다면)[,，]?", "", compact)
    if component:
        names = (COMPONENT_MAP[component], *COMPONENT_ALIASES[component])
        aliases = sorted({name.replace(" ", "").upper() for name in names}, key=len, reverse=True)
        compact = re.sub(r"(?:" + "|".join(map(re.escape, aliases)) + r")(?:의|에서)?",
                         "", compact, count=1)
    match = _PERIOD.match(compact)
    if not match:
        return None
    period = match.group()
    request = _REQUEST.fullmatch(compact[match.end():])
    if not request:
        return None
    kind, topic = request.groups()
    today = current_date()
    if period.startswith("그"):
        if previous is None or not (component or kind or topic):
            return None
        if ((kind and previous.kind and kind != previous.kind)
                or (component and previous.component_type and component != previous.component_type)):
            return previous, [], "직전 결과 안에 요청한 종류나 부재가 없습니다."
        context = previous.model_copy(update={
            "kind": kind or previous.kind,
            "component_type": component or previous.component_type,
        })
    else:
        if not (component or kind) and topic in (None, "건수", "목록", "내역"):
            if previous is None:
                return None
            kind, component = previous.kind, previous.component_type
        filters = ObservationFilters(kind=kind, component_type=component)
        context = _period_context(period, today, filters)

    selected = [
        (day, key, label, site) for day, key, label, site, part in _observations(today)
        if _in_period(day, context) and (context.kind is None or label == context.kind)
        and (context.component_type is None or part == context.component_type)
    ]
    if isinstance(context, WeekContext):
        span = f"{context.week_start} ~ {context.week_start + timedelta(days=6)}"
    else:
        span = context.month
    sites = {site for _, _, _, site in selected}
    scope = f"{COMPONENT_MAP[context.component_type]} " if context.component_type else ""
    summary = f"{span} {scope}{context.kind or '전체'} 관측 {len(selected)}건 · {len(sites)}곳"
    details = [f"{key} {day} {site}구역 {label}" for day, key, label, site in selected]
    return context, [key for _, key, _, _ in selected], "\n".join([summary, *details])
