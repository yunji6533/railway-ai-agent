"""월별 후속 질문에 쓰는 가상 관측. 서버는 대화 상태를 공유하지 않는다."""
import re
from datetime import datetime, timedelta, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class MonthContext(BaseModel):
    model_config = ConfigDict(extra="forbid")
    month: str = Field(pattern=r"^[1-9]\d{3}-(0[1-9]|1[0-2])$")
    kind: Literal["균열", "열화상"] | None = None


def current_month():
    return datetime.now(timezone(timedelta(hours=9))).date().replace(day=1)


def monthly_result(question: str, previous: MonthContext | None):
    """지원하는 집계 질문만 처리하고 나머지는 문서 검색으로 넘긴다."""
    compact = re.sub(r"\s+", "", question).rstrip("?.!")
    match = re.fullmatch(
        r"(이번달|지난달|그중에서|그중|그가운데)(?:의)?(균열|열화상)?"
        r"((?:이슈|관측|기록)(?:목록|내역|건수)?|내역|목록)?(?:은|는|이|을|를|만)?"
        r"(?:몇건(?:이야|인가요|이지)?|보여줘|알려줘|정리해줘)?",
        compact,
    )
    if not match:
        return None
    period, kind, topic = match.groups()
    if not (kind or topic):
        return None
    start = current_month()
    this_month = start.strftime("%Y-%m")
    last_month = (start - timedelta(days=1)).strftime("%Y-%m")
    if period.startswith("그"):
        if previous is None:
            return None
        month = previous.month
        kind = kind or previous.kind
    else:
        month = this_month if period == "이번달" else last_month
    context = MonthContext(month=month, kind=kind)
    rows = [
        (this_month, "C-01", "균열", "A"),
        (this_month, "C-02", "균열", "A"),
        (this_month, "T-01", "열화상", "B"),
        (last_month, "T-02", "열화상", "B"),
    ]
    selected = [(key, label, site) for date, key, label, site in rows
                if date == month and (kind is None or label == kind)]
    sites = {site for _, _, site in selected}
    summary = f"{month} {kind or '전체'} 관측 {len(selected)}건 · {len(sites)}곳"
    details = [f"{key} {site}구역 {label}" for key, label, site in selected]
    return context, [key for key, _, _ in selected], "\n".join([summary, *details])
