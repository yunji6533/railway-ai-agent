import unittest

import briefing


class BriefingTest(unittest.TestCase):
    def test_local_date(self):
        local = briefing._parse_time("2026-01-01T15:00:00Z")
        self.assertEqual(local.isoformat(), "2026-01-02T00:00:00+09:00")

    def test_signal_review(self):
        config = {"policies": {"minimum_coherence": 0.5}}
        self.assertTrue(briefing._measurement_note({"coherence": 0.4}, config))
        self.assertIsNone(briefing._measurement_note({"coherence": 0.5}, config))

    def test_follow_up(self):
        candidates = [
            [{"asset_id": "P01", "location": "가구역", "component_type": "pier"}],
            [{"asset_id": "P02", "location": "나구역", "component_type": "pier"}],
        ]
        select = briefing._select_reference_candidate
        self.assertEqual(select("2번이요", candidates), candidates[1])
        self.assertEqual(select("가구역", candidates), candidates[0])
        self.assertIsNone(select("교각", candidates))
        self.assertIsNone(select("3번", candidates))

    def test_conversation_order(self):
        turns = [{"input": "이번 달 기록은?", "output": "두 건입니다."}, {"input": "그중 균열은?"}]
        messages = briefing._turns_to_chat_messages(turns)
        self.assertEqual([m["role"] for m in messages], ["user", "assistant", "user"])

    def test_citation(self):
        refs = [{"document": "예시 지침", "page": 3, "section": "점검"}]
        self.assertEqual(briefing._format_source_refs(refs), "예시 지침 p.3 점검")
