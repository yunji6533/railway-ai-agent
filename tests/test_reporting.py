import json
import unittest

from app import buckling_reporter as thermal, crack_reporter as crack
from app.chat_api import _measurements, _stream_verified_answer


class ReportingTest(unittest.IsolatedAsyncioTestCase):
    async def test_stream_preserves_units_and_newlines(self):
        expected = "관측값 1.5㎜\n기록 두 건"
        lines = [chunk async for chunk in _stream_verified_answer(expected)]
        self.assertTrue(all(chunk.endswith(b"\n") for chunk in lines))
        self.assertEqual("".join(json.loads(chunk)["text"] for chunk in lines), expected)
        self.assertEqual(_measurements(expected), {("1.5", "mm")})

    def test_custom_interval_boundary(self):
        rules = [{"min_mm": 0, "max_mm": 2, "grade": "X"}, {"min_mm": 2, "grade": "Y"}]
        self.assertEqual(crack._band_grade(2, rules), "Y")
        self.assertIsNone(crack._difference(None, 2))

    def test_missing_and_unordered_thresholds(self):
        fields = {"observe_field": "a", "approach_field": "b", "exceed_field": "c"}
        self.assertIsNone(thermal._event_thresholds({}, fields))
        with self.assertRaises(ValueError):
            thermal._event_thresholds({"a": 1, "b": 3, "c": 2}, fields)
        limits = thermal._event_thresholds({"a": 1, "b": 2, "c": 3}, fields)
        self.assertEqual(thermal._score_severity(2, limits), "approach")
