from datetime import date
import tomllib
import unittest

from check_protocol import PLAN, check


class ProtocolTest(unittest.TestCase):
    def setUp(self):
        self.plan = tomllib.loads(PLAN.read_text())

    def test_draft_counts(self):
        self.assertEqual(check(self.plan), (5, 20))

    def test_no_self_approval(self):
        self.plan["status"] = "approved"
        with self.assertRaisesRegex(ValueError, "draft"):
            check(self.plan)
        self.plan["status"] = "draft"
        self.plan["pending"].pop("rights")
        with self.assertRaisesRegex(ValueError, "pending"):
            check(self.plan)

    def test_date_boundaries(self):
        for start, reason in [(date(2023, 12, 31), "order"), (date(2024, 11, 29), "D04")]:
            self.plan["windows"]["holdout"][0] = start
            with self.assertRaisesRegex(ValueError, reason):
                check(self.plan)

    def test_no_duplicate_experiment(self):
        self.plan["hypotheses"][1]["id"] = self.plan["components"][0]
        with self.assertRaisesRegex(ValueError, "IDs"):
            check(self.plan)

    def test_capital(self):
        for bad in ([50, 50, 10, 0], [-1, 50, 50, 1], [50, 50]):
            self.plan["allocations"]["down"] = bad
            with self.assertRaisesRegex(ValueError, "capital"):
                check(self.plan)

    def test_no_omitted_stress_or_relabeled_control(self):
        self.plan["scenarios"]["joint"] = [5, 0]
        with self.assertRaisesRegex(ValueError, "stress"):
            check(self.plan)
        self.plan["scenarios"].pop("joint")
        with self.assertRaisesRegex(ValueError, "scenarios"):
            check(self.plan)

    def test_invalid_lookback(self):
        self.plan["hypotheses"][2]["entry_period"] = 55.5
        with self.assertRaisesRegex(ValueError, "lookbacks"):
            check(self.plan)

    def test_unregistered_signal(self):
        self.plan["hypotheses"][1]["signal"] = "other"
        with self.assertRaisesRegex(ValueError, "signals"):
            check(self.plan)
