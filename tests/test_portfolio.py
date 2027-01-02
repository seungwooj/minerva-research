from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from minerva_sim.engine import Bar, Costs, Rule, Session, simulate
from minerva_sim.portfolio import simulate_portfolio
from minerva_sim.portfolio_ledger import reconcile
from minerva_sim.research import example


def day(n, *prices, **actions):
    return Session(datetime(2025, 1, n, 14, 30, tzinfo=UTC),
                   tuple(Bar(p, p, p, p) if p else None for p in prices), **actions)


class PortfolioTests(unittest.TestCase):
    def run_case(self, data, rules, cash, limits=None, costs=Costs()):
        events, days = simulate_portfolio(data, rules, cash, limits or dict.fromkeys(data, 100), costs)
        self.assertEqual(reconcile(cash, events, days), 0)
        return events, days

    def test_proportional_with_cost_and_caps(self):
        data = {"A": [day(6, 99, 99)], "B": [day(6, 199, 199)]}
        rules = {s: [Rule("same", 10, 1)] for s in data}
        a = self.run_case(data, rules, 1500, costs=Costs(commission=1))
        self.assertEqual(a, self.run_case(dict(reversed(data.items())), rules, 1500,
                                          costs=Costs(commission=1)))
        self.assertEqual(a[1][0]["positions"], {"A": {"same": 5}, "B": {"same": 5}})
        self.assertEqual(a[1][0]["cash"], 0)
        self.assertEqual(a[1][0]["contributions"], {"same": -10})
        _, capped = self.run_case(data, rules, 5000, {"A": 2, "B": 5})
        self.assertEqual(capped[0]["positions"], {"A": {"same": 2}, "B": {"same": 5}})

    def test_no_recycling_sale_proceeds(self):
        data = {"A": [day(6, 100, 100, 100)], "B": [day(6, 90, 100, 100)]}
        rules = {"A": [Rule("day", 1, 100, True)], "B": [Rule("hold", 1, 100)]}
        events, days = self.run_case(data, rules, 100)
        self.assertEqual([e["kind"] for e in events], ["buy", "sell", "reject", "reject"])
        self.assertEqual([e["reason"] for e in events[-2:]], ["capacity", "end_of_sample"])
        self.assertEqual(days[0]["cash"], 100)

    def test_actions_and_future_change(self):
        rules = {s: [Rule("carry", 2, 100)] for s in "AB"}
        def run(price):
            return self.run_case({
                "A": [day(6, 100, 100), day(7, 50, split=2), day(8, price)],
                "B": [day(6, 100, 100), day(7, 90, dividend=3, pay_day="2025-01-08"),
                      day(8, 90)]}, rules, 400)
        events, days = run(50)
        self.assertEqual([d["equity"] for d in days], [400, 386, 386])
        self.assertEqual([d["cash"] for d in days], [0, 0, 6])
        self.assertEqual(days[1]["positions"]["A"]["carry"], 4)
        other, changed = run(75)
        self.assertEqual(events, other)
        self.assertEqual(days[:2], changed[:2])

    def test_missing_slot_and_calendar(self):
        data = {"A": [day(6, 100, None, 90)], "B": [day(6, 100, 100, 90)]}
        rules = {s: [Rule("x", 1, 100)] for s in data}
        events, _ = self.run_case(data, rules, 100)
        self.assertEqual([e["reason"] for e in events], ["missing_bar", "entry"])
        data["A"] = [day(7, 100, 100, 90)]
        with self.assertRaisesRegex(ValueError, "calendar"):
            self.run_case(data, rules, 100)

    def test_single_symbol_parity(self):
        sessions = [day(6, 100, 105, 95), day(7, 90, 95, 98)]
        rules = [Rule("a", 2, 100, stop=7), Rule("b", 4, 100)]
        old, rows = simulate(sessions, rules, 500, 5)
        events, days = self.run_case({"SYN": sessions}, {"SYN": rules}, 500, {"SYN": 5})
        self.assertEqual(events, old)
        self.assertEqual([d["equity"] for d in days], [d["equity"] for d in rows])

    def test_example_replay(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            a = example(root, "explore")
            self.assertEqual(a, example(root, "explore"))
            b = example(root, "validation")
            self.assertLess(a["days"][-1]["day"], b["days"][0]["day"])
            self.assertEqual([a["difference_cents"], b["difference_cents"]], [0, 0])
