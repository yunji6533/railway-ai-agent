"""철도 점검 브리핑과 후속 질문 처리 함수 발췌본."""

import re
from datetime import datetime, timedelta, timezone
from typing import Any

KST = timezone(timedelta(hours=9))
# 공개 예제에서 사용하는 가상 설비 분류
COMPONENT_MAP = {"pier": "교각", "deck": "상판"}


def _parse_time(value: Any) -> datetime:
    """ISO 8601 측정 시각을 한국 표준시로 변환한다."""
    if not isinstance(value, str):
        raise ValueError("captured_at이 필요합니다.")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise ValueError("captured_at은 ISO 8601 형식이어야 합니다.") from error
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(KST)


def _measurement_note(item: dict[str, Any], config: dict[str, Any]) -> str | None:
    minimum = config["policies"].get("minimum_coherence")
    if minimum is not None and item["coherence"] is not None and item["coherence"] < float(minimum):
        return "온도 이상 신호가 흩어져 있어 측정 결과를 확인해야 합니다."
    return None


def _select_reference_candidate(
    text: str,
    candidates: list[list[dict[str, Any]]],
) -> list[dict[str, Any]] | None:
    normalized = re.sub(r"[^0-9a-z가-힣]+$", "", re.sub(r"\s+", "", text).lower())
    number = re.fullmatch(r"(\d+)(?:번|번이요|번요)?", normalized)
    if number and 1 <= int(number.group(1)) <= len(candidates):
        return candidates[int(number.group(1)) - 1]

    matches = []
    for candidate in candidates:
        latest = candidate[-1]
        labels = (
            latest.get("asset_id"),
            latest.get("location"),
            COMPONENT_MAP.get(latest.get("component_type")),
        )
        if any(
            re.sub(r"\s+", "", str(label)).lower() in normalized
            for label in labels
            if label
        ):
            matches.append(candidate)
    return matches[0] if len(matches) == 1 else None


def _turns_to_chat_messages(
    turns: list[dict[str, Any]],
) -> list[dict[str, str]]:
    messages: list[dict[str, str]] = []

    for turn in turns:
        messages.append({"role": "user", "content": str(turn["input"])})

        if turn.get("output"):
            messages.append(
                {"role": "assistant", "content": str(turn["output"])}
            )

    return messages


def _format_source_refs(source_refs: list[dict[str, Any]]) -> str:
    return "; ".join(
        f"{item.get('document')} p.{item.get('page')} {item.get('section')}"
        for item in source_refs
    )
