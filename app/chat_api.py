"""검증을 마친 답변의 측정 단위 추출과 NDJSON 전송."""
import asyncio
import json
import re


_ANSWER_MEASURE_RE = re.compile(r"(-?\d+(?:\.\d+)?)\s*(mm|㎜|°C)", re.IGNORECASE)
_ANSWER_TOKEN_RE = re.compile(r"\S+\s*|\s+")


def ndjson(event: dict) -> bytes:
    return (json.dumps(event, ensure_ascii=False) + "\n").encode("utf-8")


def _measurements(text: str) -> set[tuple[str, str]]:
    return {(value, "mm" if unit.lower() in {"mm", "㎜"} else unit.lower())
            for value, unit in _ANSWER_MEASURE_RE.findall(text)}


async def _stream_verified_answer(text: str):
    """검증을 마친 답변만 어절 단위로 흘려 원시 모델 토큰 노출을 막는다."""
    for token in _ANSWER_TOKEN_RE.findall(text):
        yield ndjson({"type": "token", "text": token})
        await asyncio.sleep(0.006)
