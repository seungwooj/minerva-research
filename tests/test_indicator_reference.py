"""M4-B independent hand calculations for one synthetic session."""

import unittest
from datetime import UTC, datetime, timedelta
from math import sqrt

from minerva_data.indicators import Candle, calculate


def sample(closes=(100, 106, 103, 109, 103)):
    start = datetime(2024, 1, 3, 14, 30, tzinfo=UTC)
    return [
        Candle(start + timedelta(minutes=i), c, c + 4, c - 1, c, v)
        for i, (c, v) in enumerate(zip(closes, (1, 2, 4, 8, 16), strict=True))
    ]


class IndicatorReferenceTest(unittest.TestCase):
    def test_seed_and_rolling_windows(self):
        rows = calculate(sample(), period=3, minutes=1)
        self.assertEqual(len(rows), 5)
        for key in ("sma", "ema", "upper", "lower", "volume_sma"):
            self.assertEqual([r[key] for r in rows[:2]], [None, None])
        # First window deviations -3, +3, 0 give population variance 6.
        self.assertAlmostEqual(rows[2]["upper"], 103 + 2 * sqrt(6))
        self.assertAlmostEqual(rows[2]["lower"], 103 - 2 * sqrt(6))
        for row, sma, ema, volume in zip(
            rows[2:], (103, 106, 105), (103, 106, 104.5), (7/3, 14/3, 28/3), strict=True
        ):
            self.assertAlmostEqual(row["sma"], sma)
            self.assertAlmostEqual(row["ema"], ema)
            self.assertAlmostEqual(row["volume_sma"], volume)
        # First-close seeding would give 106 instead of the three-bar mean 104.
        jump = calculate(sample((100, 100, 112, 112, 112)), period=3, minutes=1)
        self.assertAlmostEqual(jump[2]["ema"], 104)

    def test_wilder_seed_and_update(self):
        rows = calculate(sample(), period=3, minutes=1)
        self.assertEqual([r["rsi"] for r in rows[:3]], [None] * 3)
        # +6, -3, +6 give mean gain/loss 4 and 1. After -6 both equal 8/3.
        self.assertAlmostEqual(rows[3]["rsi"], 80)
        self.assertAlmostEqual(rows[4]["rsi"], 50)

    def test_flat_rsi(self):
        rows = calculate(sample((100,) * 5), period=3, minutes=1)
        self.assertEqual([r["rsi"] for r in rows[3:]], [50, 50])

    def test_session_vwap(self):
        rows = calculate(sample(), period=3, minutes=1)
        # HLC3 = close + 1. Weighted increments are 101, 214, 416, 880, 1664.
        for row, expected in zip(rows, (101, 315/3, 731/7, 1611/15, 3275/31), strict=True):
            self.assertAlmostEqual(row["vwap"], expected)

    def test_channel_excludes_current_bar_and_future(self):
        bars = sample()
        rows = calculate(bars, period=3, minutes=1)
        self.assertEqual(
            [(r["donchian_high"], r["donchian_low"]) for r in rows],
            [(None, None)] * 3 + [(110, 99), (113, 102)],
        )
        changed = sample((100, 106, 103, 109, 500))
        self.assertEqual(calculate(changed, period=3, minutes=1)[:4], rows[:4])
