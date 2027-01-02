"""Hand-calculated two-symbol ledger, with one strategy trading both symbols."""

import unittest

from minerva_sim.portfolio_ledger import reconcile


def event(day, symbol, kind, position, cash, qty=0, price=0, fee=0, amount=0):
    at = day + "T14:30:00+00:00"
    signal = at if kind == "buy" else None
    return dict(day=day, at=at, symbol=symbol, strategy="s", kind=kind,
                position=position, cash=cash, qty=qty, price=price, fee=fee,
                amount=amount, signal_at=signal, eligible_at=signal, unfilled=0)


class PortfolioLedgerTest(unittest.TestCase):
    def setUp(self):
        first, second = "2024-01-02", "2024-01-03"
        self.events = [
            event(first, "A", "buy", 1, 9, 1, 90, 1),
            event(first, "A", "accrue", 1, 9, amount=2),
            event(second, "A", "split", 2, 9, 2),
            event(second, "A", "sell", 0, 108, 2, 50, 1),
            event(second, "A", "pay", 0, 110, amount=2),
            event(second, "B", "buy", 1, 99, 1, 11),
        ]
        self.days = [
            dict(day=first, closes={"A": 95, "B": 10}, cash=9,
                 positions={"A": {"s": 1}, "B": {"s": 0, "t": 0}},
                 receivable=2, equity=106, pnl=6, fees=1,
                 contributions={"s": 6, "t": 0}, net_return=0.06),
            dict(day=second, closes={"A": 50, "B": 10}, cash=99,
                 positions={"A": {"s": 0}, "B": {"s": 1, "t": 0}},
                 receivable=0, equity=109, pnl=3, fees=1,
                 contributions={"s": 3, "t": 0}, net_return=3 / 106),
        ]

    def test_exact_replay_twice(self):
        for _ in range(2):
            self.assertEqual(reconcile(100, self.events, self.days), 0)

    def test_same_time_sale_locked_even_after_payment(self):
        self.events[-1].update(price=12, cash=98)
        self.days[-1].update(cash=98, equity=108, pnl=2,
                             contributions={"s": 2, "t": 0}, net_return=2 / 106)
        with self.assertRaisesRegex(ValueError, r"events\[5\].*available cash"):
            reconcile(100, self.events, self.days)
        self.events[-1]["at"] = "2024-01-03T14:31:00+00:00"
        self.assertEqual(reconcile(100, self.events, self.days), 0)

    def test_first_invalid_event(self):
        for i, change in [(0, {"symbol": None}), (0, {"qty": True}),
                          (0, {"eligible_at": None}), (1, {"cash": 8}),
                          (2, {"position": 1}), (3, {"fee": -1}),
                          (3, {"qty": 3}), (4, {"symbol": "B"}),
                          (5, {"at": "2024-01-03T14:29:00+00:00"})]:
            with self.subTest(change=change):
                events = self.events.copy()
                events[i] = events[i] | change
                with self.assertRaisesRegex(ValueError, rf"events\[{i}\]"):
                    reconcile(100, events, self.days)

    def test_daily_tampering(self):
        for key, value in dict(cash=10, receivable=1, fees=0, pnl=5, equity=105,
                               closes={"A": 95}, positions={"A": {"s": 2}, "B": {"s": 0, "t": 0}},
                               contributions={"s": 5, "t": 1}, net_return=0.05).items():
            with self.subTest(key=key):
                with self.assertRaisesRegex(ValueError, "2024-01-02.*" + key):
                    reconcile(100, self.events, [self.days[0] | {key: value}, self.days[1]])
