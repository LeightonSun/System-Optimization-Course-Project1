"""Regression tests for performance summaries. Each input is counted once."""

import unittest

from scripts.analysis.selection import classify, timing_summary


def batch(*verdicts):
    names = ("gcc-jq-aggregate", "clang-bc", "gcc-bc", "gcc-gawk-sum")
    rows = [
        {"case": case, "verdict": verdict, "lo_pct": 0}
        for case, verdict in zip(names, verdicts)
    ]
    return classify(rows, names)


class TimingSummaryTests(unittest.TestCase):
    faster = "faster/within-1%"
    within = "inconclusive/within-1%"
    unclear = "inconclusive/unresolved"

    def test_pass_and_single_batch(self):
        primary = batch(self.faster, self.within)
        for batches in ([primary], [primary, batch(self.within, self.within)]):
            result = timing_summary(batches)
            self.assertEqual(result["timing_gate"], "PASS")
            self.assertIs(result["performance_pass"], True)

    def test_unresolved_transfer(self):
        result = timing_summary([batch(self.faster, self.within), batch(self.unclear, self.faster)])
        self.assertEqual(result["timing_gate"], "INCONCLUSIVE")
        self.assertIs(result["performance_pass"], False)
        self.assertEqual(
            result["performance_counts"],
            dict(speedup=2, within_tolerance=1, inconclusive=1, regression=0),
        )

    def test_primary_must_show_speedup(self):
        result = timing_summary([batch(self.within), batch(self.faster)])
        self.assertEqual(result["timing_gate"], "INCONCLUSIVE")

    def test_significant_slowdown_takes_precedence(self):
        for verdict in ("slower/within-1%", "slower/unresolved", "slower/regression"):
            with self.subTest(verdict=verdict):
                result = timing_summary([batch(self.faster, self.within, self.unclear, verdict)])
                self.assertEqual(result["timing_gate"], "FAIL")
                self.assertIs(result["performance_pass"], False)
                self.assertEqual(
                    result["performance_counts"],
                    dict(speedup=1, within_tolerance=1, inconclusive=1, regression=1),
                )

    def test_no_measurement_or_too_few_pairs(self):
        for batches in ([], [None], [None, None]):
            self.assertEqual(
                timing_summary(batches),
                dict(timing_gate=None, performance_pass=None, performance_counts=None),
            )
