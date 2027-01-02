import unittest

from minerva_data.check_actions import EXPECTED, FIELDS, reconcile


class ActionChecks(unittest.TestCase):
    def setUp(self):
        self.rows = [dict(zip(FIELDS, r)) for r in reversed(EXPECTED)]

    def test_order_independent(self):
        reconcile({"cash_dividends": self.rows, "forward_splits": []})

    def test_missing_duplicate_and_substitution(self):
        rows = self.rows
        for sample in (rows[:-1], rows + rows[:1], rows[:-1] + rows[:1]):
            with self.assertRaises(ValueError):
                reconcile({"cash_dividends": sample})

    def test_wrong_field(self):
        for key in FIELDS:
            with self.subTest(key=key), self.assertRaises(ValueError):
                reconcile({"cash_dividends": [self.rows[0] | {key: None}, *self.rows[1:]]})

    def test_unexpected_event(self):
        for kind in ("forward_splits", "reverse_splits", "stock_dividends"):
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                reconcile({"cash_dividends": self.rows, kind: [{}]})
