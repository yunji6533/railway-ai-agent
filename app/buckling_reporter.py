"""설정값 검증과 온도 편차 구간 분류."""
from typing import Any


def _event_thresholds(detail: dict[str, Any], settings: dict[str, Any]) -> dict[str, float] | None:
    thresholds = {
        "observe": _optional_float(detail.get(settings["observe_field"])),
        "approach": _optional_float(detail.get(settings["approach_field"])),
        "exceed": _optional_float(detail.get(settings["exceed_field"])),
    }
    if any(value is None for value in thresholds.values()):
        return None
    observe, approach, exceed = (thresholds[key] for key in ("observe", "approach", "exceed"))
    if not 0 <= observe < approach < exceed:
        raise ValueError("API 임계값은 k_observe < k_approach < k_exceed 순서여야 합니다.")
    return thresholds


def _score_severity(score: float, thresholds: dict[str, float]) -> str | None:
    if score >= thresholds["exceed"]:
        return "exceed"
    if score >= thresholds["approach"]:
        return "approach"
    if score >= thresholds["observe"]:
        return "observe"
    return None


def _optional_float(value: Any) -> float | None:
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError) as error:
        raise ValueError(f"숫자 형식이 올바르지 않습니다: {value}") from error
