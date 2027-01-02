import hashlib
import json
import unittest
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import duckdb

from minerva_data.research import build, load
from minerva_sim.engine import Bar


class ResearchDataTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory(dir=".")))
        self.folder = build(self.root)
        self.manifest = self.folder / "manifest.json"

    def test_sessions_and_repeat_build(self):
        before = self.manifest.stat().st_mtime_ns
        self.assertEqual(build(self.root), self.folder)
        self.assertEqual(self.manifest.stat().st_mtime_ns, before)
        for split, day in (("explore", 6), ("validation", 8)):
            data = load(self.root, split)
            self.assertEqual(set(data), {"AAA", "BBB"})
            for sessions in data.values():
                self.assertEqual([s.start for s in sessions],
                                 [datetime(2025, 1, d, 14, 30, tzinfo=UTC) for d in (day, day+1)])
                self.assertEqual([len(s.bars) for s in sessions], [6, 6])
        self.assertEqual(load(self.root, "explore")["AAA"][0].bars[0], Bar(150, 153, 149, 152))

    def test_scope(self):
        for split in ("sealed", "D04", "../validation"):
            with self.assertRaises(ValueError):
                load(self.root, split)
        info = json.loads(self.manifest.read_text())
        info["source"] = "D04"
        self.manifest.write_text(json.dumps(info))
        with self.assertRaises(ValueError):
            load(self.root, "explore")

    def test_corrupt_validation_is_not_read_for_exploration_or_repaired(self):
        path = self.folder / "validation.parquet"
        path.write_bytes(b"corrupt")
        load(self.root, "explore")
        with self.assertRaises(ValueError):
            build(self.root)
        self.assertEqual(path.read_bytes(), b"corrupt")

    def test_changed_volume_even_with_updated_checksum(self):
        path = self.folder / "explore.parquet"
        with duckdb.connect() as db:
            db.execute("CREATE TABLE altered AS SELECT * FROM read_parquet(?)", [str(path)])
            db.execute("UPDATE altered SET volume = 0")
            db.table("altered").to_parquet(str(path))
        info = json.loads(self.manifest.read_text())
        info["splits"]["explore"]["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        self.manifest.write_text(json.dumps(info))
        with self.assertRaisesRegex(ValueError, "rows differ"):
            load(self.root, "explore")

    def test_failed_audit_does_not_publish(self):
        other = self.root / "other"
        with patch("minerva_data.research._read", side_effect=ValueError):
            with self.assertRaises(ValueError):
                build(other)
        self.assertEqual(list(other.iterdir()), [])
