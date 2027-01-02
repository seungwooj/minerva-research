import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from minerva_data.indicators import Candle, as_of, calculate, example


START = datetime(2025, 1, 6, 14, 30, tzinfo=UTC)


def candles():
    return [Candle(START + timedelta(minutes=i), n, n+3, n-2, n+1, i)
            for i, n in enumerate((100, 105, 98, 120, 110, 115))]


class IndicatorTests(unittest.TestCase):
    def test_completed_buckets_and_minute_vwap(self):
        source = candles()[:5]
        values = calculate(source, period=2, minutes=2)
        self.assertEqual(len(values), 2)
        self.assertEqual([values[0][k] for k in ("opening", "high", "low", "close", "volume")],
                         [100, 108, 98, 106, 1])
        self.assertEqual(values[1]["sma"], (106 + 121) / 2)
        self.assertEqual(values[1]["vwap"], calculate(source)[3]["vwap"])
        self.assertIsNone(calculate(source)[0]["vwap"])
        self.assertEqual(calculate(source, minutes=6), [])

    def test_decision_uses_only_published_bars(self):
        rows = calculate(candles(), minutes=3, lag_seconds=5)
        end = START + timedelta(minutes=3)
        self.assertIsNone(as_of(rows, end))
        self.assertEqual(as_of(rows, end + timedelta(seconds=5)), rows[0])
        self.assertEqual(as_of(rows, end + timedelta(minutes=3)), rows[0])
        self.assertEqual(as_of(rows, end + timedelta(minutes=3, seconds=5)), rows[1])

    def test_prefix_invariance(self):
        source = candles()
        for minutes in (1, 2, 3, 5):
            all_rows = calculate(source, minutes=minutes)
            for i in range(1, len(source) + 1):
                self.assertEqual(calculate(source[:i], minutes=minutes), all_rows[:i//minutes])

    def test_reject_missing_duplicate_or_new_session(self):
        a, b, c = candles()[:3]
        tomorrow = Candle(START + timedelta(days=1), 1, 1, 1, 1, 1)
        for seq in ([a, None, c], [a, c], [a, a], [b, a], [a, tomorrow]):
            with self.subTest(seq=seq), self.assertRaises(ValueError):
                calculate(seq, minutes=3)

    def test_invalid_inputs(self):
        for kwargs in (dict(minutes=0), dict(period=True), dict(lag_seconds=-1)):
            with self.assertRaises(ValueError):
                calculate(candles(), **kwargs)
        for args in ((START, 1, 1, 1, 1, -1), (START, 5, 2, 1, 1, 0),
                     (START.replace(tzinfo=None), 1, 1, 1, 1, 0)):
            with self.assertRaises(ValueError):
                Candle(*args)

    def test_partition_and_reset(self):
        with TemporaryDirectory(dir=".") as tmp:
            root = Path(tmp)
            left = example(root, "explore")
            self.assertEqual(left, example(root, "explore"))
            right = example(root, "validation")
            for report in (left, right):
                rows = report["rows"]
                self.assertEqual(len(rows), 24)
                for first in rows[::6]:
                    self.assertIsNone(first["sma"])
                    self.assertIsNone(first["rsi"])
                    self.assertAlmostEqual(first["vwap"],
                                           (first["high"] + first["low"] + first["close"]) / 3)
            self.assertLess(max(r["end"] for r in left["rows"]),
                            min(r["start"] for r in right["rows"]))
            with self.assertRaises(ValueError):
                example(root, "sealed")
