import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import duckdb

from minerva_data.__main__ import main
from minerva_data.pipeline import fixture, run


class PipelineTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_default_is_offline(self):
        with patch("sys.argv", ["minerva_data"]), patch("builtins.print"), \
                patch("minerva_data.__main__.credentials") as keys, \
                patch("minerva_data.__main__.Client") as client, \
                patch("minerva_data.__main__.Path", return_value=self.root):
            self.assertEqual(main(), 0)
            keys.assert_not_called()
            client.assert_not_called()

    def test_complete_replay_and_corruption(self):
        report = run(self.root, "v1", "synthetic", fixture)
        self.assertEqual(report["status"], "pass")
        self.assertEqual(report, run(self.root, "v1", "synthetic", None))
        for name, minutes, days, weeks in [("march", 7800, 20, 4), ("november", 2760, 8, 2)]:
            window = report["windows"][name]
            self.assertEqual(window["quality"]["accepted"], minutes)
            self.assertEqual(len(window["periods"]["daily"]), days)
            self.assertEqual(len(window["periods"]["weekly"]), weeks)
        with duckdb.connect(str(self.root / "catalog.duckdb")) as db:
            self.assertEqual(db.execute("SELECT feed,status FROM samples").fetchall(),
                             [("synthetic", "pass")])
        path = self.root / "synthetic/v1/march.parquet"
        path.write_bytes(b"bad")
        with self.assertRaisesRegex(ValueError, "differs"):
            run(self.root, "v1", "synthetic", None)

    def test_d04_exclusion_includes_legacy_pass_and_held_samples(self):
        with duckdb.connect(str(self.root / "catalog.duckdb")) as db:
            db.execute("CREATE TABLE samples (feed VARCHAR, version VARCHAR, status VARCHAR, "
                       "report JSON, PRIMARY KEY(feed, version))")
            db.execute("INSERT INTO samples VALUES ('sip', 'old', 'pass', '{}'), "
                       "('iex', 'old', 'hold', '{}')")
        run(self.root, "v1", "synthetic", fixture)
        with duckdb.connect(str(self.root / "catalog.duckdb"), read_only=True) as db:
            self.assertEqual(db.execute(
                "SELECT feed, quality_status FROM d04_usage_v1 WHERE "
                "purpose='quality_only' AND NOT strategy_eligible AND first_received_at "
                "IS NULL AND last_corrected_at IS NULL ORDER BY feed"
            ).fetchall(), [("iex", "hold"), ("sip", "pass"), ("synthetic", "pass")])
            self.assertEqual(db.execute(
                "SELECT report FROM samples WHERE version='old'"
            ).fetchall(), [('{}',), ('{}',)])

    def test_interruption_before_publication(self):
        def interrupted(kind, params):
            if kind == "actions":
                raise TimeoutError()
            return fixture(kind, params)

        with self.assertRaises(TimeoutError):
            run(self.root, "v2", "synthetic", interrupted)
        with duckdb.connect(str(self.root / "catalog.duckdb")) as db:
            self.assertEqual(db.execute("SELECT * FROM samples").fetchall(), [])

        def resume(kind, params):
            self.assertEqual(kind, "actions")
            return fixture(kind, params)

        self.assertEqual(run(self.root, "v2", "synthetic", resume)["status"], "pass")

    def test_bad_volume_blocks_sample(self):
        def changed(kind, params):
            obj = json.loads(fixture(kind, params))
            if kind == "bars" and "page_token" not in params:
                obj["bars"]["AAPL"][0]["v"] = 1.0
            return json.dumps(obj).encode()

        report = run(self.root, "v3", "synthetic", changed)
        self.assertEqual(report["status"], "hold")
        self.assertEqual(report["windows"]["march"]["quarantine"][0]["reason"],
                         "invalid_volume")
