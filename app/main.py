"""공개용 HTTP 진입점."""
from fastapi import FastAPI
from fastapi.responses import StreamingResponse

from app.chat_api import _stream_verified_answer, ndjson
from app.service import Query, answer


app = FastAPI(title="Railway briefing · 공개용 합성 자료")


@app.post("/query")
async def query(body: Query):
    return await answer(body)


@app.post("/query/stream")
async def stream(body: Query):
    result = await answer(body)

    async def events():
        yield ndjson({"type": "evidence", **result.model_dump(mode="json", exclude={"text"})})
        async for chunk in _stream_verified_answer(result.text):
            yield chunk
        yield ndjson({"type": "done"})

    return StreamingResponse(events(), media_type="application/x-ndjson")
