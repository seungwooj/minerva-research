import json
import unittest
from datetime import UTC, datetime, timedelta

from minerva_data.periods import summarize_periods


def sample():
    rows, sessions = [], {}
    for month, days, hour in (
        (3, range(4, 9), 14),
        (3, range(11, 16), 13),
        (11, (25, 26, 27, 29), 14),
    ):
        for day in days:
            start = datetime(2024, month, day, hour, 30, tzinfo=UTC)
            count = 210 if month == 11 and day == 29 else 390
            sessions[start.date()] = start, start + timedelta(minutes=count)
            for i in range(count):
                rows.append(dict(
                    symbol="AAPL", start_utc=start + timedelta(minutes=i),
                    open=day, high=day + 2, low=day - 1, close=day + 1, volume=2,
                ))
    return rows, sessions


class PeriodTests(unittest.TestCase):
    def test_dst_holiday_and_early_close(self):
        rows, sessions = sample()
        result = summarize_periods(rows[::-1], sessions)
        json.dumps(result, allow_nan=False)
        self.assertEqual(len(result["daily"]), 14)
        self.assertEqual(result["daily"][-1]["volume"], 420)
        self.assertEqual([w["available_at_utc"] for w in result["weekly"]], [
            "2024-03-08T21:00:00+00:00",
            "2024-03-15T20:00:00+00:00",
            "2024-11-29T18:00:00+00:00",
        ])
        self.assertEqual(result["weekly"][-1], dict(
            symbol="AAPL", period_start="2024-11-25",
            available_at_utc="2024-11-29T18:00:00+00:00",
            open=25, high=31, low=24, close=30, volume=2760,
        ))

    def test_gap_duplicate_and_partial_symbol(self):
        rows, sessions = sample()
        rows[1] = rows[0]
        rows.pop()
        rows.extend(dict(row, symbol="MSFT") for row in rows[390:780])
        result = summarize_periods(rows, sessions)
        self.assertEqual(len(result["daily"]), 13)
        self.assertEqual([(w["symbol"], w["period_start"]) for w in result["weekly"]],
                         [("AAPL", "2024-03-11")])

    def test_truncated_calendar(self):
        rows, sessions = sample()
        day = rows[0]["start_utc"].date()
        result = summarize_periods(rows[:390], {day: sessions[day]})
        self.assertEqual(result["weekly"], [])
        self.assertEqual(len(result["daily"]), 1)
