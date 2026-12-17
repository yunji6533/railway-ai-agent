"""합성 입력으로 브리핑 SFT 데이터 형식과 수치 보존 검사를 재현한다."""
import json
import re
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, computed_field


class Observation(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    kind: Literal["crack", "thermal"]
    value: Decimal | None = Field(default=None, allow_inf_nan=False)
    previous: Decimal | None = Field(default=None, allow_inf_nan=False)

    @property
    def unit(self) -> str:
        return "mm" if self.kind == "crack" else "°C"

    @computed_field
    @property
    def recent_delta(self) -> Decimal | None:
        """직전 측정과 현재 측정이 모두 있어야 최근 변화량을 계산한다."""
        if self.value is None or self.previous is None:
            return None
        return self.value - self.previous


def render(obs: Observation) -> str:
    subject = "균열 폭" if obs.kind == "crack" else "선로 온도"
    if obs.value is None:
        return f"{subject} 측정 불가"
    current = f"{obs.value}{obs.unit}"
    if obs.previous is None:
        return f"{subject} 첫 관측 {current}"
    return f"{subject} 이전 {obs.previous}{obs.unit}, 현재 {current}"


def preserves_measurements(obs: Observation, text: str) -> bool:
    """관측 순서대로 값과 단위를 대조한다. 등급이나 현장 기준은 사용하지 않는다."""
    if obs.value is None:
        return text.strip() == render(obs)
    found = re.findall(r"([-+]?\d+(?:\.\d+)?)\s*(mm|°C)?", text)
    expected = [(n, obs.unit) for n in (obs.previous, obs.value) if n is not None]
    return [(Decimal(n), unit) for n, unit in found] == expected


def training_row(obs: Observation) -> dict:
    return {"messages": [
        {"role": "system", "content": "가상의 관측을 입력된 값과 단위로 요약합니다."},
        {"role": "user", "content": obs.model_dump_json()},
        {"role": "assistant", "content": render(obs)},
    ]}


if __name__ == "__main__":
    for sample in (
        Observation(kind="crack", value="0.2"),
        Observation(kind="crack", previous="0.2", value="0.3"),
        Observation(kind="thermal", value="-1.0"),
        Observation(kind="thermal"),
    ):
        print(json.dumps(training_row(sample), ensure_ascii=False))
