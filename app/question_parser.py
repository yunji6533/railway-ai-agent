# 사용자 질문에서 부재 종류와 수치 정보를 추출하는 파일

import re
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from app.ontology.ontology_engine import COMPONENT_ALIASES

CONTEXT_WORDS = (
    "그 균열",
    "해당 균열",
    "그 등급",
    "그럼",
    "그곳",
    "같은 위치",
    "같은 교각",
    "같은 부재",
    "앞서",
    "이전",
    "심각한가",
    "괜찮",
    "어떤 상태",
)


@dataclass
class ParsedQuestion:
    text: str
    component_type: str | None = None
    width_mm: float | None = None
    measurable: bool | None = None
    trend: str = "unknown"
    confidence: str | None = None
    asset_id: str | None = None
    location: str | None = None
    observed_at: str | None = None
    reported_duration_weeks: int | None = None
    intent: str = "knowledge"
    intent_type: str = "general"
    requested_topic: str | None = None
    wants_source: bool = False
    uses_context: bool = False
    explicit_observation: bool = False

    # 파싱 결과를 딕셔너리로 바꾸는 함수
    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# 질문에서 부재와 관측 정보를 추출하는 함수
def parse_question(question: str) -> ParsedQuestion:
    text = question.strip()
    component_type = _extract_component_type(text)
    width_mm = _extract_width(text)
    measurable = _extract_measurable(text, width_mm)
    trend = _extract_trend(text)
    asset_id = _extract_asset_id(text)
    location = _extract_location(text)
    observed_at = _extract_observed_at(text)
    reported_duration_weeks = _extract_duration_weeks(text)
    intent = _classify_intent(text, component_type, width_mm)
    intent_type = _classify_intent_type(text, intent)
    uses_context = (
        any(word in text for word in CONTEXT_WORDS)
        or (
            "등급" in text
            and any(word in text for word in ("왜", "판단", "이유"))
        )
    ) and not (reported_duration_weeks and "같은 위치의 교량" in text)
    explicit_observation = any(
        value is not None
        for value in (component_type, width_mm, asset_id, location)
    ) or trend != "unknown"

    return ParsedQuestion(
        text=text,
        component_type=component_type,
        width_mm=width_mm,
        measurable=measurable,
        trend=trend,
        confidence="low" if "불확실" in text or "흐릿" in text else None,
        asset_id=asset_id,
        location=location,
        observed_at=observed_at,
        reported_duration_weeks=reported_duration_weeks,
        intent=intent,
        intent_type=intent_type,
        wants_source=intent_type in {"specific_clause", "evidence"},
        uses_context=uses_context,
        explicit_observation=explicit_observation,
    )


# 이전 관측으로 생략된 정보를 보완하는 함수
def apply_conversation_context(
    parsed: ParsedQuestion,
    observations: list[dict[str, Any]],
) -> ParsedQuestion:
    if not observations:
        return parsed

    latest = observations[-1]

    if parsed.uses_context:
        parsed.component_type = parsed.component_type or latest.get("component_type")
        parsed.asset_id = parsed.asset_id or latest.get("asset_id")
        parsed.location = parsed.location or latest.get("location")

        if parsed.width_mm is None and _asks_for_previous_grade(parsed.text):
            parsed.width_mm = latest.get("width_mm")
            parsed.measurable = latest.get("measurable") == 1

    if "같은 위치" in parsed.text and parsed.uses_context:
        parsed.asset_id = parsed.asset_id or latest.get("asset_id")
        parsed.location = parsed.location or latest.get("location")

    return parsed


# 부재 종류를 찾는 함수
def _extract_component_type(text: str) -> str | None:
    normalized = text.upper()

    for component_type, aliases in COMPONENT_ALIASES.items():
        if any(alias.upper() in normalized for alias in aliases):
            return component_type

    return None


# 균열폭 측정값을 찾는 함수
def _extract_width(text: str) -> float | None:
    match = re.search(
        r"(?<![\d.])(\d+(?:\.\d+)?)\s*(?:mm|㎜|밀리미터)",
        text,
        re.IGNORECASE,
    )
    if match:
        return float(match.group(1))

    if "균열폭" in text:
        unitless = re.search(
            r"균열폭(?:은|이|가)?\s*[:=]?\s*(\d+(?:\.\d+)?)",
            text,
        )
        if unitless:
            return float(unitless.group(1))
    return None


# 측정 가능 여부를 찾는 함수
def _extract_measurable(text: str, width_mm: float | None) -> bool | None:
    if any(
        word in text
        for word in (
            "측정 불가",
            "측정불가",
            "측정할 수 없",
            "측정할수 없",
            "폭을 알 수 없",
        )
    ):
        return False
    if width_mm is not None:
        return True
    return None


# 진행성 정보를 찾는 함수
def _extract_trend(text: str) -> str:
    if any(
        word in text
        for word in ("커지", "증가", "확대", "진행", "심화", "악화", "연속")
    ):
        return "increasing"
    if any(word in text for word in ("줄어", "감소")):
        return "decreasing"
    if any(word in text for word in ("변화 없", "동일", "안정")):
        return "stable"
    return "unknown"


# 교량 식별자를 찾는 함수
def _extract_asset_id(text: str) -> str | None:
    patterns = (
        r"(?:교량\s*(?:ID|아이디)|asset_id)\s*[:=]?\s*([\w가-힣-]+)",
        r"([가-힣A-Za-z0-9_-]+(?:대교|교량))",
    )

    for pattern in patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            return match.group(1)

    return None


# 교량 내 위치를 찾는 함수
def _extract_location(text: str) -> str | None:
    parts: list[str] = []

    for pattern in (
        r"(\d+\s*경간)",
        r"(P\s*\d+)",
        r"(\d+\s*번\s*(?:교각|교대|거더|바닥판))",
        r"(동측|서측|남측|북측|상행선|하행선)",
    ):
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            parts.append(re.sub(r"\s+", "", match.group(1)))

    return " ".join(dict.fromkeys(parts)) or None


# 관측 시각 표현을 찾는 함수
def _extract_observed_at(text: str) -> str:
    now = datetime.now(timezone.utc)
    week_match = re.search(r"(\d+)\s*주\s*전", text)

    if week_match:
        now -= timedelta(weeks=int(week_match.group(1)))
    elif "지난주" in text:
        now -= timedelta(weeks=1)
    elif "어제" in text:
        now -= timedelta(days=1)

    return now.isoformat(timespec="seconds")


# 연속 관측 기간을 찾는 함수
def _extract_duration_weeks(text: str) -> int | None:
    match = re.search(r"(\d+)\s*주\s*연속", text)
    return int(match.group(1)) if match else None


# 질문 의도를 분류하는 함수
def _classify_intent(
    text: str,
    component_type: str | None,
    width_mm: float | None,
) -> str:
    if any(word in text for word in ("안녕", "반가워", "누구야")):
        return "greeting"
    if _asks_for_question_history(text):
        return "question_history"
    if re.fullmatch(r"[a-eA-E]|[a-eA-E]\s*등급", text.strip()):
        return "ambiguous"
    if len(text.strip()) < 2:
        return "ambiguous"
    if width_mm is not None:
        return "assessment"
    if any(word in text for word in ("기준", "법칙", "규정", "지침")) and any(
        word in text for word in ("설명", "알려", "쉽게", "무엇", "뭐")
    ):
        return "knowledge"
    if "등급" in text and any(
        word in text for word in ("왜", "판단", "이유")
    ) and not any(word in text for word in ("기준", "법칙", "규정", "지침")):
        return "assessment"
    if any(word in text for word in ("심각", "위험한가", "괜찮")) and not any(
        word in text for word in ("기준", "법칙", "규정", "지침")
    ):
        return "assessment"
    if component_type and any(
        word in text for word in ("기준", "법칙", "규정", "지침", "설명")
    ):
        return "knowledge"
    if any(
        word in text
        for word in ("전에", "이전", "과거", "기억", "기록", "이력", "위에서", "말했")
    ):
        return "memory"
    if component_type:
        return "assessment"
    if any(word in text for word in ("그 균열", "해당 균열")) and _asks_for_previous_grade(text):
        return "assessment"
    if any(
        word in text
        for word in (
            "균열이",
            "실금이",
            "발견",
            "발생",
            "커지",
            "증가",
            "측정 불가",
            "측정불가",
        )
    ):
        return "assessment"

    return "knowledge"


# 모델을 사용하지 않을 때 질문 목적을 기본 분류하는 함수
def _classify_intent_type(text: str, intent: str) -> str:
    if intent == "assessment":
        return "comparison" if any(word in text for word in ("비교", "이전")) else "status"
    if any(word in text for word in ("왜", "원인")):
        return "cause_analysis"
    if any(word in text for word in ("조항", "몇 조", "몇조")):
        return "specific_clause"
    if any(word in text for word in ("근거", "출처")):
        return "evidence"
    if any(word in text for word in ("방법", "절차", "어떻게")):
        return "procedure"
    if any(word in text for word in ("기준", "법칙", "규정", "지침")):
        return "standard_explanation"
    return "general"


# 전체 질문 목록을 요청하는지 확인하는 함수
def _asks_for_question_history(text: str) -> bool:
    normalized = re.sub(r"\s+", "", text)
    question_words = ("질문", "질의", "물어본", "물어봤")
    request_words = (
        "전부",
        "모두",
        "전체",
        "정리",
        "보여",
        "알려",
        "현재까지",
        "지금까지",
        "여태까지",
        "그동안",
    )
    return any(word in normalized for word in question_words) and any(
        word in normalized for word in request_words
    )


# 이전 관측 등급을 묻는지 확인하는 함수
def _asks_for_previous_grade(text: str) -> bool:
    return any(
        word in text
        for word in ("몇 등급", "판정", "판단", "위험", "심각", "상태", "균열폭")
    )
