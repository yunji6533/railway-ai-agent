import asyncio
import json
import os
import unittest
from datetime import date
from unittest.mock import patch

import httpx

from app.main import app


class QueryIntegrationTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
        self.addAsyncCleanup(self.client.aclose)
        env = patch.dict(os.environ, {"RAIL_LOCAL_MODEL": ""})
        env.start()
        self.addCleanup(env.stop)

    async def test_stream_keeps_context_and_updates_width(self):
        first = (await self.client.request("POST", "/query", json={"question": "P4 교각의 균열 폭은 0.2mm"})).json()
        self.assertEqual(first["status"], "extract")
        body = {"previous": first["context"], "question": "같은 위치의 균열 폭은 0.3mm"}
        response = (await self.client.request("POST", "/query/stream", json=body))
        self.assertEqual(response.status_code, 200)
        events = list(map(json.loads, response.text.splitlines()))
        self.assertEqual(events[0]["type"], "evidence")
        self.assertEqual(events[0]["context"], {"component_type": "PIER", "location": "P4"})
        self.assertEqual(events[0]["width_mm"], 0.3)
        self.assertEqual(events[-1]["type"], "done")
        self.assertEqual("".join(e["text"] for e in events[1:-1]), first["text"])

    async def test_empty_input_and_missing_component(self):
        self.assertEqual((await self.client.request("POST", "/query", json={"question": " "})).status_code, 422)
        for text in ["같은 위치", "교대 균열"]:
            data = (await self.client.request("POST", "/query", json={"question": text})).json()
            self.assertEqual(data["source_ids"], [])
            self.assertEqual(data["status"], "no_match")

    async def test_component_change_does_not_copy_old_location(self):
        body = {"previous": {"component_type": "PIER", "location": "P4"},
                "question": "같은 위치의 바닥판 관측"}
        data = (await self.client.request("POST", "/query", json=body)).json()
        self.assertIsNone(data["context"]["location"])
        self.assertEqual(data["source_ids"], ["D-01"])

    @patch("app.service.select_sources")
    async def test_component_name_alone_cannot_trigger_generation(self, select):
        os.environ["RAIL_LOCAL_MODEL"] = "test"
        for text in ("교각의 온도는?", "교각 근처 맛집이 어디야?", "교각", "교각 폭우 예보", "바닥판의 균열 폭"):
            result = (await self.client.post("/query", json={"question": text})).json()
            self.assertEqual((result["status"], result["source_ids"]), ("no_match", []))
        select.assert_not_called()

    @patch("app.monthly.current_month", return_value=date(2027, 1, 1))
    async def test_monthly_followups_are_isolated_across_new_year(self, _):
        async def query(question, previous=None):
            return (await self.client.post("/query", json={
                "question": question, "previous": previous,
            })).json()

        now, last = await asyncio.gather(query("이번 달 이슈는 몇 건이야?"), query("지난달 이슈 목록"))
        self.assertEqual(now["context"]["month"], "2027-01")
        self.assertIn("3건 · 2곳", now["text"])
        self.assertEqual(last["context"]["month"], "2026-12")
        self.assertEqual(last["source_ids"], ["T-02"])
        follow = "그중 균열만 보여 줘"
        self.assertEqual((await query(follow))["status"], "no_match")
        for a, b in [(now, last), (last, now)]:
            result = await asyncio.gather(*[query(follow, q["context"]) for q in (a, b)])
            by_month = {r["context"]["month"]: r for r in result}
            self.assertEqual(by_month["2027-01"]["source_ids"], ["C-01", "C-02"])
            self.assertEqual(by_month["2026-12"]["status"], "no_match")
        changed = await query("지난달 이슈는 몇 건이야?", by_month["2027-01"]["context"])
        self.assertEqual(changed["source_ids"], ["T-02"])
        self.assertEqual((await query("그중 식당은?", now["context"]))["source_ids"], [])
        self.assertEqual((await query("교각의 이력", now["context"]))["source_ids"], ["P-02"])

    async def test_monthly_stream_and_invalid_context(self):
        res = await self.client.post("/query", json={"question": "이번 달 이슈는 몇 건이야?"})
        body = {"question": "그중 균열만 보여 줘", "previous": res.json()["context"]}
        stream = await self.client.post("/query/stream", json=body)
        events = list(map(json.loads, stream.text.splitlines()))
        self.assertEqual(events[0]["source_ids"], ["C-01", "C-02"])
        self.assertIn("2건 · 1곳", "".join(item["text"] for item in events[1:-1]))
        self.assertEqual(events[-1]["type"], "done")
        body["previous"]["month"] = "2026-13"
        self.assertEqual((await self.client.post("/query", json=body)).status_code, 422)

    @patch("app.service.httpx.AsyncClient.post")
    async def test_model_output_is_restricted_to_retrieved_ids(self, post):
        os.environ["RAIL_LOCAL_MODEL"] = "test"
        for ids, status in [(["P-02"], "generated"), (["D-01"], "fallback"),
                            (["P-01", "P-01"], "fallback"), ([], "fallback")]:
            post.return_value = httpx.Response(
                200, request=httpx.Request("POST", "http://localhost"),
                json={"message": {"content": json.dumps({"source_ids": ids})}},
            )
            data = (await self.client.request("POST", "/query", json={"question": "교각 이력"})).json()
            self.assertEqual(data["status"], status)
            self.assertNotIn("D-01", data["source_ids"])
            if status == "generated":
                self.assertEqual(data["source_ids"], ids)

    @patch("app.service.httpx.AsyncClient.post", side_effect=httpx.ReadTimeout("timeout"))
    async def test_failure_keeps_original_evidence(self, post):
        os.environ["RAIL_LOCAL_MODEL"] = "test"
        result = (await self.client.request("POST", "/query", json={"question": "교각 균열"})).json()
        self.assertEqual(result["status"], "fallback")
        self.assertIn("P-01", result["source_ids"])
