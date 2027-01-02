import unittest

from minerva_sim.ledger import reconcile


def event(day, strategy, kind, cash, qty=0, price=0, fee=0, amount=0):
    return dict(day=day, at=day + "T14:30:00Z", strategy=strategy, kind=kind,
                cash=cash, qty=qty, price=price, fee=fee, amount=amount)


class LedgerTests(unittest.TestCase):
    def setUp(self):
        a, b, c, d = [f"2024-03-0{i}" for i in range(4, 8)]
        self.events = [
            event(a, "X", "buy", 799, 2, 100, 1),
            event(a, "Y", "buy", 697, 1, 100, 2),
            event(a, "Y", "sell", 806, 1, 110, 1),
            event(a, "X", "reject", 806),
            event(b, "X", "split", 806, 2),
            event(b, "X", "accrue", 806, amount=12),
            event(b, "X", "sell", 919, 2, 57, 1),
            event(d, "X", "pay", 931, amount=12),
        ]
        self.days = [
            dict(day=a, close=110, cash=806, positions=dict(X=2, Y=0),
                 receivable=0, equity=1026, pnl=26, fees=4, contributions=dict(X=19, Y=7)),
            dict(day=b, close=54, cash=919, positions=dict(X=2, Y=0),
                 receivable=12, equity=1039, pnl=13, fees=1, contributions=dict(X=13, Y=0)),
            dict(day=c, close=50, cash=919, positions=dict(X=2, Y=0),
                 receivable=12, equity=1031, pnl=-8, fees=0, contributions=dict(X=-8, Y=0)),
            dict(day=d, close=50, cash=931, positions=dict(X=2, Y=0),
                 receivable=0, equity=1031, pnl=0, fees=0, contributions=dict(X=0, Y=0)),
        ]

    def test_hand_calculation_repeat(self):
        for _ in range(2):
            self.assertEqual(reconcile(1000, self.events, self.days), 0)

    def test_first_difference(self):
        self.events[1]["cash"] += 1
        self.days[0]["fees"] += 1
        with self.assertRaisesRegex(ValueError, r"events\[1\].*2024-03-04T14:30:00Z.*cash"):
            reconcile(1000, self.events, self.days)

    def test_daily_checks(self):
        for key, value in dict(positions=dict(X=1, Y=1), contributions=dict(X=12, Y=1),
                               fees=True, cash=918, equity=1040, pnl=12, receivable=11).items():
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "2024-03-05.*" + key):
                days = self.days.copy()
                days[1] = days[1] | {key: value}
                reconcile(1000, self.events, days)

    def test_invalid_events(self):
        for i, change, field in [
            (0, dict(qty=11), "cash"),
            (1, dict(at="2024-03-04T14:29:00Z"), "at"),
            (2, dict(qty=2), "positions"),
            (3, dict(fee=1), "fee"),
            (4, dict(qty=1), "split"),
            (7, dict(strategy="Y"), "receivable"),
            (7, dict(day="2024-03-08"), "2024-03-07.*cash"),
        ]:
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, field):
                events = self.events.copy()
                events[i] = events[i] | change
                reconcile(1000, events, self.days)
