from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "faults"))

from stats import mean_ci95, percentile, summarize  # noqa: E402


class StatsTests(unittest.TestCase):
    def test_percentile_nearest_rank(self) -> None:
        values = list(range(1, 101))
        self.assertEqual(percentile(values, 0.50), 50)
        self.assertEqual(percentile(values, 0.99), 99)
        self.assertEqual(percentile(values, 0.999), 100)
        self.assertNotEqual(percentile([], 0.5), percentile([], 0.5))  # NaN

    def test_mean_ci95(self) -> None:
        res = mean_ci95([10, 10, 10, 10, 10])
        self.assertAlmostEqual(res["mean"], 10)
        self.assertAlmostEqual(res["ci95"], 0.0)
        res = mean_ci95([9, 10, 11, 10, 10])
        self.assertAlmostEqual(res["mean"], 10.0)
        self.assertAlmostEqual(res["ci95"], 2.776 * (0.7071067811865476 / (5 ** 0.5)), places=6)

    def test_summarize_window(self) -> None:
        records = [(0.5, 10.0, True), (1.5, 20.0, True), (2.5, 30.0, False), (3.5, 40.0, True)]
        s = summarize(records, 1.0, 3.0)
        self.assertEqual(s["requests"], 2)
        self.assertEqual(s["errors"], 1)
        self.assertAlmostEqual(s["error_rate"], 0.5)
        self.assertEqual(s["p50_ms"], 20.0)
        self.assertEqual(s["p999_ms"], 20.0)


if __name__ == "__main__":
    unittest.main()
