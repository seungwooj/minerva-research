from datetime import UTC, datetime
import unittest

from minerva_sim.engine import Bar, Costs, Rule, Session, simulate
from minerva_sim.ledger import reconcile


def day(n, *prices, **kwargs):
    return Session(datetime(2024, 11, n, 14, 30, tzinfo=UTC),
                   tuple(Bar(p, p, p, p) if isinstance(p, int) else p for p in prices),
                   **kwargs)


class SimulationTests(unittest.TestCase):
    def check(self, sessions, rules, cash=10000, limit=1000, **kwargs):
        events, days = simulate(sessions, rules, cash, limit, **kwargs)
        self.assertEqual(reconcile(cash, events, days), 0)
        for e in events:
            if e["signal_at"] and e["eligible_at"]:
                self.assertLessEqual(e["signal_at"], e["eligible_at"])
                self.assertLessEqual(e["eligible_at"], e["at"])
        return events, days

    def test_stop_first_and_delay(self):
        s = [day(1, 100, Bar(105, 115, 94, 96), 90)]
        r = [Rule("s", 2, 100, stop=10, target=5)]
        events, days = self.check(s, r, costs=Costs(commission=1))
        self.assertEqual([e["price"] for e in events], [105, 95])
        self.assertEqual(days[0]["pnl"], -24)
        self.assertEqual(self.check(s, r, delay=1)[0][0]["price"], 90)

    def test_missing_entry_and_exit(self):
        r = [Rule("s", 2, 100)]
        events, _ = self.check([day(1, 100, None, 90)], r)
        self.assertEqual([e["reason"] for e in events], ["missing_bar"])
        with self.assertRaisesRegex(ValueError, "unpriced"):
            self.check([day(1, 100, 105, None)], r)

    def test_allocation_and_costs(self):
        rules = [Rule("a", 80, 1), Rule("b", 120, 1)]
        a = self.check([day(1, 1, 1)], rules, 100)
        self.assertEqual(a[1][0]["positions"], {"a": 40, "b": 60})
        self.assertEqual(a, self.check([day(1, 1, 1)], rules[::-1], 100))
        b = self.check([day(1, 100, 100)], rules, 1010, costs=Costs(commission=1))
        self.assertEqual(b[1][0]["positions"], {"a": 4, "b": 6})
        self.assertEqual(b[1][0]["cash"], 0)
        c = self.check([day(1, 1, 1)], rules, limit=3)
        self.assertEqual(c[1][0]["positions"], {"a": 1, "b": 2})

    def test_early_close_overnight_and_future_invariance(self):
        rules = [Rule("d", 2, 100, True), Rule("s", 3, 100), Rule("l", 5, 100)]
        short = day(29, *([100] * 210))
        def scenario(price):
            return self.check([short, Session(datetime(2024, 12, 2, 14, 30, tzinfo=UTC),
                                              (Bar(price, price, price, price),))], rules)
        events, days = scenario(95)
        self.assertEqual(days[0]["positions"], {"d": 0, "s": 3, "l": 5})
        self.assertEqual(events[3]["at"], "2024-11-29T17:59:00+00:00")
        self.assertEqual(days[1]["contributions"], {"d": 0, "s": -15, "l": -25})
        self.assertEqual(days[1]["pnl"], -40)
        later, changed = scenario(125)
        self.assertEqual(changed[0], days[0])
        self.assertEqual(events[:4], later[:4])

    def test_dividend_and_gap(self):
        s = [day(4, 100, 100), day(5, 90, dividend=3, pay_day="2024-11-06"), day(6, 90)]
        _, d = self.check(s, [Rule("s", 6, 100, stop=5)], 600, costs=Costs(sell_tax=1))
        self.assertEqual([x["cash"] for x in d], [0, 534, 552])
        self.assertEqual([x["receivable"] for x in d], [0, 18, 0])
        self.assertEqual([x["pnl"] for x in d], [0, -48, 0])

    def test_split(self):
        _, d = self.check([day(4, 100, 100), day(5, 50, split=2)],
                          [Rule("s", 8, 100, stop=10)], 800)
        self.assertEqual(d[1]["positions"], {"s": 16})
        self.assertEqual(d[1]["basis"], {"s": 50})
        self.assertEqual(d[1]["equity"], 800)

    def test_no_same_slot_sale_funding(self):
        r = [Rule("a", 1, 100, exit_below=110), Rule("b", 1, 105)]
        events, d = self.check([day(1, 100, 105, 90)], r, 105)
        self.assertEqual([e["reason"] for e in events], ["entry", "capacity", "exit"])
        self.assertEqual(d[0]["cash"], 90)

    def test_cost_stress(self):
        r = [Rule("d", 1, 100, True)]
        for scale in (1, 2):
            _, d = self.check([day(1, 100, 100, 110)], r,
                              costs=Costs(scale, scale, scale, scale))
            self.assertEqual(d[0]["pnl"], 10 - 7 * scale)

    def test_regime_stops_entries_without_forcing_sales(self):
        rules = [Rule("s", 8, 100, prior_close_min=100)]
        sessions = [day(4, 100, 100), day(5, 100, 90), day(6, 120, 121)]
        events, d = self.check(sessions, rules)
        self.assertEqual([x["active"]["s"] for x in d], [False, True, False])
        self.assertEqual(d[-1]["positions"]["s"], 8)
        self.assertEqual(events[0]["day"], "2024-11-05")
        self.assertEqual(self.check(sessions[:2] + [day(6, 80, 80)], rules)[1][:2], d[:2])

    def test_last_minute_signal_and_overnight_open(self):
        events, _ = self.check([day(4, 90, 100), day(5, 115)], [Rule("s", 1, 100)])
        self.assertEqual(events[0]["signal_at"], "2024-11-04T14:32:00+00:00")
        self.assertEqual(events[0]["eligible_at"], "2024-11-05T14:30:00+00:00")
        self.assertEqual(events[0]["price"], 115)

    def test_new_entry_rejected_after_regime_change(self):
        r = [Rule("s", 1, 85, prior_close_min=100)]
        e, _ = self.check([day(4, 105), day(5, 90), day(6, 120)], r)
        self.assertEqual([x["reason"] for x in e], ["regime"])

    def test_invalid_calendar_and_fractional_split(self):
        with self.assertRaises(ValueError):
            self.check([day(5, 101), day(4, 100)], [Rule("s", 1, 100)])
        with self.assertRaisesRegex(ValueError, "fractional"):
            self.check([day(4, 101, 101), day(5, 50, split=2)], [Rule("s", 1, 100)])

    def test_replay_and_hand_calculated_costs(self):
        from minerva_sim.__main__ import example
        report = example()
        self.assertEqual(report, example())
        self.assertEqual([run["days"][-1]["equity"] for run in report["runs"]],
                         [1960, 1922, 1884])
        self.assertEqual([run["difference_cents"] for run in report["runs"]], [0, 0, 0])

    def test_rejects_early_fill_and_wrong_return(self):
        events, days = self.check([day(4, 100, 100)], [Rule("s", 1, 100)])
        events[0]["signal_at"] = "2024-11-04T14:32:00+00:00"
        with self.assertRaisesRegex(ValueError, "timing"):
            reconcile(10000, events, days)
        events[0]["signal_at"] = events[0]["at"]
        days[0]["net_return"] = 0.1
        with self.assertRaisesRegex(ValueError, "net_return"):
            reconcile(10000, events, days)

    def test_target_and_unused_cash(self):
        events, days = self.check([day(4, 100, Bar(100, 110, 99, 99))],
                                  [Rule("s", 1, 100, target=5)])
        self.assertEqual(events[-1]["reason"], "target")
        self.assertEqual(days[0]["cash"], 10005)
        self.assertEqual(days[0]["positions"]["s"], 0)
