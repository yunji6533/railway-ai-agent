"""외부에서 구간과 순위를 전달받아 측정 이력을 비교한다."""
from typing import Any


def _band_grade(value: float, rules: list[dict[str, Any]]) -> str | None:
    """수치가 속한 구간의 등급을 반환한다."""
    for rule in rules:
        if value >= float(rule["min_mm"]) and (rule.get("max_mm") is None or value < float(rule["max_mm"])):
            return str(rule["grade"])
    return None


def _ratio_grade(value: float, rules: list[dict[str, Any]]) -> str | None:
    """균열률이 속한 구간의 등급을 반환한다."""
    for rule in rules:
        if value >= float(rule["min_pct"]) and (rule.get("max_pct") is None or value < float(rule["max_pct"])):
            return str(rule["grade"])
    return None


def _worse(left: str | None, right: str | None, config: dict[str, Any]) -> str | None:
    """두 등급 중 더 나쁜 등급을 선택한다."""
    if left is None:
        return right
    if right is None:
        return left
    return max((left, right), key=lambda grade: _grade_rank(grade, config))


def _grade_rank(grade: str | None, config: dict[str, Any]) -> int:
    """등급을 심각도 비교용 순번으로 변환한다."""
    return config["policies"]["grade_order"].index(grade) if grade else -1


def _difference(first: float | None, latest: float | None) -> float | None:
    """두 선택적 측정값의 차이를 계산한다."""
    return round(latest - first, 1) if first is not None and latest is not None else None


def _elapsed_period(days: int) -> str:
    """경과 일수를 읽기 쉬운 일 또는 주 단위로 표현한다."""
    return f"{days // 7}주" if days >= 7 and days % 7 == 0 else f"{days}일"
