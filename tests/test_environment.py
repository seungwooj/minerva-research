import unittest
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb

from check_environment import verify_sample, write_sample


class EnvironmentTest(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "sample.parquet"
        write_sample(self.path)

    def test_round_trip_and_dst(self):
        self.assertEqual(verify_sample(self.path), 8)
        with duckdb.connect() as db:
            db.execute("SET TimeZone = 'UTC'")
            first = db.execute("""
                SELECT symbol, start_utc, open, high, low, close, volume
                FROM read_parquet(?) ORDER BY symbol, start_utc LIMIT 1
            """, [str(self.path)]).fetchall()
            self.assertEqual(first, [
                ("AAPL", datetime(2024, 3, 8, 14, 30, tzinfo=UTC),
                 Decimal("100.01"), Decimal("101.03"), Decimal("99.90"),
                 Decimal("100.25"), 1030)
            ])
            opens = db.execute("""
                SELECT DISTINCT start_utc FROM read_parquet(?)
                WHERE minute(start_utc) = 30 ORDER BY start_utc
            """, [str(self.path)]).fetchall()
        self.assertEqual(opens, [
            (datetime(2024, 3, 8, 14, 30, tzinfo=UTC),),
            (datetime(2024, 3, 11, 13, 30, tzinfo=UTC),),
        ])

    def test_reject_changed_values_or_lost_timezone(self):
        for expression in ("volume + 1 AS volume", "volume::DOUBLE AS volume",
                           "start_utc::TIMESTAMP AS start_utc"):
            with self.subTest(expression=expression), duckdb.connect() as db:
                altered = self.path.with_name(expression.split()[0] + ".parquet")
                db.read_parquet(str(self.path)).project(
                    f"* REPLACE ({expression})"
                ).write_parquet(str(altered))
                with self.assertRaisesRegex(ValueError, "differs"):
                    verify_sample(altered)
