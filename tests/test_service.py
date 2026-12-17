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

    async def test_monthly_count_accepts_particle_and_spacing_variants(self):
        for text in ("이번 달 이슈가 몇 건이야?", "이번달 이슈는 몇건인가요?",
                     "이번 달에 이슈가 총 몇 건 있어?", "이번 달 이슈 건수 알려주세요"):
            with self.subTest(text=text):
                data = (await self.client.post("/query", json={"question": text})).json()
                self.assertEqual(data["source_ids"], ["C-01", "C-02", "T-01"])

    async def test_component_filter_survives_monthly_followup(self):
        for text in ("이번 달 교각 균열은 몇 건이야?", "교각의 이번 달 균열 건수",
                     "이번달 교각 관측 목록"):
            data = (await self.client.post("/query", json={"question": text})).json()
            self.assertEqual(data["source_ids"], ["C-01", "C-02"])
            self.assertEqual(data["context"]["component_type"], "PIER")
            self.assertIn("2건 · 1곳", data["text"])
        body = {"question": "그중 열화상만 보여줘", "previous": data["context"]}
        result = (await self.client.post("/query", json=body)).json()
        self.assertEqual(result["source_ids"], [])
        self.assertEqual(result["status"], "no_match")

    @patch("app.service.select_sources")
    async def test_general_keywords_cannot_override_subject_or_period(self, select):
        os.environ["RAIL_LOCAL_MODEL"] = "test"
        for text in ("교각 온도 기록을 보여줘", "교각의 온도 이력을 알려줘", "교각 진동 측정 기록",
                     "교각 풍속 측정 기록", "이번 달 교대 균열 건수", "교각 균열은 몇 건이야?", "지난달 교각 균열 건수",
                     "이번 달 교각 균열 중 가장 큰 값은?", "그중 교각 균열만 보여줘"):
            with self.subTest(text=text):
                result = (await self.client.post("/query", json={"question": text})).json()
                self.assertEqual((result["status"], result["source_ids"]), ("no_match", []))
        select.assert_not_called()

    async def test_explicit_subject_keeps_only_matching_records(self):
        for text, ids in (("교각 균열 기록을 보여줘", ["P-01"]),
                          ("교각의 최근 이력을 알려줘", ["P-02"]),
                          ("바닥판 관측 이력을 보여줘", ["D-01"])):
            data = (await self.client.post("/query", json={"question": text})).json()
            self.assertEqual(data["source_ids"], ids)

    @patch("app.monthly.current_date", return_value=date(2027, 1, 1))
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

    @patch("app.monthly.current_date", return_value=date(2027, 1, 7))
    async def test_period_only_followup_keeps_filters_across_new_year(self, _):
        first = (await self.client.post("/query", json={"question": "이번 달 교각 균열은 몇 건이야?"})).json()
        for question in ("그럼 지난달은?", "그러면 지난 달에는 몇 건이었어?", "지난달 건수는?"):
            body = {"question": question, "previous": first["context"]}
            result = (await self.client.post("/query", json=body)).json()
            self.assertEqual(result["context"], {"month": "2026-12", "component_type": "PIER", "kind": "균열"})
            self.assertEqual(result["source_ids"], [])
            self.assertIn("교각 균열 관측 0건", result["text"])
        alone = (await self.client.post("/query", json={"question": "그럼 지난달은?"})).json()
        self.assertIsNone(alone["context"])

    @patch("app.monthly.current_date", return_value=date(2026, 12, 17))
    async def test_weekly_sources_and_stream_match_the_date_range(self, _):
        body = {"question": "지난주 교각 균열 기록을 알려줘"}
        result = (await self.client.post("/query", json=body)).json()
        self.assertEqual(result["context"]["week_start"], "2026-12-07")
        self.assertEqual(result["source_ids"], ["C-01"])
        self.assertIn("2026-12-07 ~ 2026-12-13", result["text"])
        self.assertIn("2026-12-10", result["text"])
        stream = await self.client.post("/query/stream", json=body)
        events = list(map(json.loads, stream.text.splitlines()))
        self.assertEqual(events[0]["context"], result["context"])
        self.assertEqual("".join(e["text"] for e in events[1:-1]), result["text"])
        follow = {"question": "그럼 이번 주는?", "previous": result["context"]}
        current = (await self.client.post("/query", json=follow)).json()
        self.assertEqual(current["source_ids"], ["C-02"])
        follow["previous"]["week_start"] = "2026-12-08"
        self.assertEqual((await self.client.post("/query", json=follow)).status_code, 422)

    @patch("app.monthly.current_date", return_value=date(2027, 1, 4))
    async def test_week_crossing_year_boundary_and_subset(self, _):
        week = (await self.client.post("/query", json={"question": "지난주 관측 목록"})).json()
        self.assertEqual(week["context"]["week_start"], "2026-12-28")
        self.assertEqual(set(week["source_ids"]), {"T-02", "C-01"})
        body = {"question": "그중 균열만 보여 줘", "previous": week["context"]}
        cracks = (await self.client.post("/query", json=body)).json()
        self.assertEqual(cracks["source_ids"], ["C-01"])
        follow = {"question": "그중 열화상만 보여줘", "previous": cracks["context"]}
        conflict = (await self.client.post("/query", json=follow)).json()
        self.assertEqual(conflict["source_ids"], [])
        self.assertEqual(conflict["context"], cracks["context"])

    @patch("app.service.select_sources")
    async def test_no_unverified_numeric_answers_or_unrelated_periods(self, select):
        os.environ["RAIL_LOCAL_MODEL"] = "test"
        for text in ("교각의 균열 폭은 몇 mm인가요?", "교각 균열폭이 얼마야?", "교각 균열 폭 알려줘",
                     "지난해 교각 균열 기록", "어제 교각 균열", "교각 균열 온도 기록을 보여줘"):
            with self.subTest(text=text):
                result = (await self.client.post("/query", json={"question": text})).json()
                self.assertEqual(result["status"], "no_match")
                self.assertEqual(result["source_ids"], [])
                self.assertIsNone(result["width_mm"])
        select.assert_not_called()

    async def test_numeric_request_keeps_only_evidence_with_width(self):
        from app.rag.rag_retriever import RagRetriever
        docs = [{"id": key, "component": "교각", "title": "교각 균열 폭", "content": text,
                 "keywords": ["균열", "폭"]} for key, text in (
                     ("A", "균열 폭을 기록했습니다."), ("B", "교각 균열 폭 0.35 mm"),
                     ("C", "관측 시 기온 18°C"))]
        with patch("app.service.SEARCH", RagRetriever(docs)):
            body = {"question": "교각의 균열 폭은 몇 mm인가요?"}
            result = (await self.client.post("/query", json=body)).json()
        self.assertEqual(result["source_ids"], ["B"])
        self.assertIn("0.35 mm", result["text"])

    @patch("app.monthly.current_date", return_value=date(2026, 12, 17))
    async def test_count_and_presence_share_filters(self, _):
        for question in ("이번 달 교각의 균열이 몇 건 발생했어?", "이번 달 교각 균열이 있었어?"):
            data = (await self.client.post("/query", json={"question": question})).json()
            self.assertEqual(data["source_ids"], ["C-01", "C-02"])
            self.assertIn("교각 균열 관측 2건", data["text"])
        self.assertIn("기록이 있습니다", data["text"])
        none = (await self.client.post("/query", json={"question": "지난달 교각 균열이 있었어?"})).json()
        self.assertIn("기록이 없습니다", none["text"])
        self.assertEqual(none["source_ids"], [])

    @patch("app.monthly.current_date", return_value=date(2026, 12, 17))
    async def test_latest_keeps_date_ties_inside_the_requested_scope(self, _):
        first = (await self.client.post("/query", json={"question": "이번 달 이슈 목록"})).json()
        for question, ids in (("그중 가장 최근 건은?", ["C-02", "T-01"]),
                              ("그중 균열의 최신 기록을 보여줘", ["C-02"])):
            body = {"question": question, "previous": first["context"]}
            data = (await self.client.post("/query", json=body)).json()
            self.assertEqual(data["source_ids"], ids)
            self.assertIn("2026-12-17", data["text"])
            self.assertNotIn("C-01", data["text"])

    @patch("app.monthly.current_date", return_value=date(2027, 1, 7))
    async def test_comparison_uses_same_filters_and_keeps_original_period(self, _):
        first = (await self.client.post("/query", json={"question": "이번 달 이슈 목록"})).json()
        for question, ids in (("지난달과 비교하면?", ["C-01", "C-02", "T-01", "T-02"]),
                              ("지난주와 비교하면?", [])):
            body = {"question": question, "previous": first["context"]}
            data = (await self.client.post("/query", json=body)).json()
            self.assertEqual(data["source_ids"], ids)
        body = {"question": "그중 균열만 보여줘", "previous": first["context"]}
        subset = (await self.client.post("/query", json=body)).json()
        body = {"question": "지난달과 비교하면?", "previous": subset["context"]}
        result = (await self.client.post("/query", json=body)).json()
        self.assertEqual(result["context"], subset["context"])
        self.assertEqual(result["source_ids"], ["C-01", "C-02"])
        self.assertIn("2027-01 2건, 2026-12 0건", result["text"])
        self.assertIn("2건 증가", result["text"])
        alone = (await self.client.post("/query", json={"question": "지난달과 비교하면?"})).json()
        self.assertEqual(alone["status"], "no_match")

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
