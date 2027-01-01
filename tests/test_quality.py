import json
import unittest
from datetime import UTC, date, datetime, timedelta

from minerva_data.quality import audit, sessions


FRIDAY = date(2024, 11, 29)
BAR = dict(t="2024-11-29T14:30:00Z", o=101.25, h=103, l=100, c=102.5,
           v=1234, n=37, vw=101.7)


class QualityTests(unittest.TestCase):
    def test_calendar(self):
        march = sessions(date(2024, 3, 4), date(2024, 3, 15))
        self.assertEqual(len(march), 10)
        for day, hour in [(8, 14), (11, 13)]:
            self.assertEqual(march[date(2024, 3, day)], (
                datetime(2024, 3, day, hour, 30, tzinfo=UTC),
                datetime(2024, 3, day, hour + 7, tzinfo=UTC),
            ))
        november = sessions(date(2024, 11, 25), FRIDAY)
        self.assertEqual([day.day for day in november], [25, 26, 27, 29])
        self.assertEqual(november[FRIDAY][1], datetime(2024, 11, 29, 18, tzinfo=UTC))
        for start, end in [(FRIDAY, date(2024, 11, 30)), (FRIDAY, date(2024, 11, 25)),
                           (date(2024, 3, 4), FRIDAY)]:
            with self.assertRaises(ValueError):
                sessions(start, end)

    def test_short_session_and_reconciliation(self):
        first = datetime(2024, 11, 29, 14, 30, tzinfo=UTC)
        rows = [dict(BAR, t=(first + timedelta(minutes=i)).isoformat())
                for i in reversed(range(210))]
        extra = [BAR, dict(BAR, t="2024-11-29T18:00:00Z"), dict(BAR, t="2024-11-29T14:29:00Z")]
        result, rejected, report = audit({"MSFT": rows, "AAPL": rows + extra}, FRIDAY, FRIDAY)
        self.assertEqual(rejected, [])
        self.assertEqual(result[0], dict(
            symbol="AAPL", start_utc=datetime(2024, 11, 29, 14, 30, tzinfo=UTC),
            open=101.25, high=103, low=100, close=102.5, volume=1234,
            trade_count=37, vwap=101.7,
        ))
        self.assertEqual(result[-1]["symbol"], "MSFT")
        self.assertEqual(result[-1]["start_utc"], datetime(2024, 11, 29, 17, 59, tzinfo=UTC))
        self.assertEqual(report["status"], "pass")
        self.assertEqual((report["input_rows"], report["accepted"], report["duplicates"],
                          report["excluded_extended"]), (423, 420, 1, 2))
        json.dumps(report, allow_nan=False)

    def test_conflict_and_unexplained_gap(self):
        rows = [BAR, BAR, dict(BAR, c=101)]
        accepted, rejected, report = audit({"AAPL": rows}, FRIDAY, FRIDAY)
        self.assertEqual(accepted, [])
        self.assertEqual([r["reason"] for r in rejected], ["conflicting_key"] * 3)
        self.assertEqual(report["status"], "hold")
        self.assertEqual(report["gaps"], 420)
        self.assertEqual(report["gap_cause"], "unknown")
        self.assertEqual(report["sessions"][1]["missing_utc"][0], "2024-11-29T14:30:00+00:00")

    def test_invalid_values(self):
        for change in [dict(v=1234.0), dict(v=True), dict(v=-1), dict(h=102),
                       dict(l=0), dict(o=float("nan")), dict(c="102"), dict(vw=float("inf")),
                       dict(n=False), dict(t="2024-11-29T14:30:00.000000001Z"),
                       dict(t="2024-11-29T14:30:00"), dict(t="2024-11-29T14:30:01Z")]:
            with self.subTest(change=change):
                result, rejected, report = audit({"MSFT": [dict(BAR, **change)]}, FRIDAY, FRIDAY)
                self.assertFalse(result)
                self.assertEqual(len(rejected), 1)
                self.assertEqual(report["status"], "hold")

    def test_missing_fields_and_closed_day(self):
        rows = [{k: v for k, v in BAR.items() if k not in omitted}
                for omitted in ({"n", "vw"}, {"v"}, {"h"})]
        rows[1]["t"] = "2024-11-29T14:31:00Z"
        rows[2]["t"] = "2024-11-29T14:32:00Z"
        rows.append(dict(BAR, t="2024-11-28T15:00:00Z"))
        result, rejected, report = audit({"MSFT": rows}, date(2024, 11, 28), FRIDAY)
        self.assertIsNone(result[0]["trade_count"])
        self.assertIsNone(result[0]["vwap"])
        self.assertEqual({item["reason"] for item in rejected},
                         {"closed_day", "invalid_volume", "invalid_price"})
        self.assertEqual(report["gaps"], 419)
