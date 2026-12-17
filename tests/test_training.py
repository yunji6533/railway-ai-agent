import unittest
from decimal import Decimal

from training.briefing_sft import Observation, audit_deltas, preserves_measurements, render, training_row


class TrainingTest(unittest.TestCase):
    def test_delta_compares_adjacent_observations(self):
        widths = ["0.10", "0.30", "0.25"]
        obs = Observation(kind="crack", previous=widths[-2], value=widths[-1])
        self.assertEqual(obs.recent_delta, Decimal("-0.05"))
        self.assertIsNone(Observation(kind="crack", value="0.10").recent_delta)
        self.assertIsNone(Observation(kind="crack", previous="0.10").recent_delta)

    def test_audit_uses_only_comparable_rows(self):
        unchanged = Observation(kind="crack", previous="0.30", value="0.30")
        decrease = Observation(kind="crack", previous="0.30", value="0.25")
        first = Observation(kind="crack", value="0.30")
        rows = [(unchanged, Decimal("0.20")), (decrease, Decimal("0.15")),
                (decrease, Decimal("-0.05")), (first, Decimal("0"))]
        self.assertEqual(audit_deltas(rows), {
            "checked": 3, "mismatches": 2, "unchanged_mismatches": 1,
        })

    def test_value_order_and_units(self):
        obs = Observation(kind="crack", value="0.3", previous="0.2")
        self.assertTrue(preserves_measurements(obs, render(obs)))
        for wrong in ("0.3mm, 0.2mm", "0.2°C, 0.3mm", "0.2mm, 0.3mm, 4", "0.3mm"):
            self.assertFalse(preserves_measurements(obs, wrong))

    def test_first_and_missing_measurements_are_distinct(self):
        first = Observation(kind="thermal", value="-1.0")
        missing = Observation(kind="thermal")
        self.assertIn("첫 관측", render(first))
        self.assertTrue(preserves_measurements(first, render(first)))
        self.assertIn("측정 불가", render(missing))
        self.assertFalse(preserves_measurements(missing, "0°C"))
        row = training_row(missing)
        self.assertEqual([m["role"] for m in row["messages"]], ["system", "user", "assistant"])
        self.assertTrue(preserves_measurements(missing, row["messages"][-1]["content"]))
