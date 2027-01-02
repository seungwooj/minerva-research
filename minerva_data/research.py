"""Offline, shortened synthetic sessions for M4-A pipeline tests only."""
import hashlib
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb

from minerva_sim.engine import Bar, Session

VERSION = "synthetic-v1"
SYMBOLS = ("AAA", "BBB")
DAYS = {"explore": (6, 7), "validation": (8, 9)}
MINUTES = 6
SCHEMA = {"symbol": "VARCHAR", "start_utc": "TIMESTAMP WITH TIME ZONE",
          "opening": "INTEGER", "high": "INTEGER", "low": "INTEGER",
          "closing": "INTEGER", "volume": "INTEGER"}


def _rows(split):
    for symbol in SYMBOLS:
        for day in DAYS[split]:
            start = datetime(2025, 1, day, 14, 30, tzinfo=UTC)
            direction = 1 if (day % 2 == 0) == (symbol == "AAA") else -1
            base = (150 if symbol == "AAA" else 230) + (day - 6) * 3
            for i in range(MINUTES):
                opening = base + direction * i * 2
                close = opening + direction * 2
                yield (symbol, start + timedelta(minutes=i), opening,
                       max(opening, close) + 1, min(opening, close) - 1, close, 10 + i)


def _metadata(split, digest):
    rows = list(_rows(split))
    return {"version": f"{VERSION}-{split}", "file": f"{split}.parquet",
            "first_utc": rows[0][1].isoformat(), "last_utc": rows[-1][1].isoformat(),
            "rows": len(rows), "sha256": digest}


def _manifest(splits):
    return {"version": VERSION, "source": "local-generator", "feed": "synthetic",
            "market": "synthetic-US", "symbols": list(SYMBOLS), "interval": "1Min",
            "adjustment": "raw", "price_unit": "cent", "splits": splits}


def _digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _read(folder, split):
    path = folder / f"{split}.parquet"
    manifest = folder / "manifest.json"
    if folder.is_symlink() or manifest.is_symlink() or path.is_symlink():
        raise ValueError("unexpected synthetic dataset link")
    info = json.loads(manifest.read_text())
    splits = info.get("splits") if isinstance(info, dict) else None
    if not isinstance(splits, dict) or splits.keys() != DAYS.keys() or info != _manifest(splits):
        raise ValueError("invalid synthetic provenance")
    if splits[split] != _metadata(split, _digest(path)):
        raise ValueError("invalid split or checksum")
    with duckdb.connect() as db:
        db.execute("SET TimeZone='UTC'")
        table = db.read_parquet(str(path))
        if table.columns != list(SCHEMA) or list(map(str, table.types)) != list(SCHEMA.values()):
            raise ValueError("unexpected schema")
        rows = table.fetchall()
    if rows != list(_rows(split)):
        raise ValueError("synthetic rows differ from registered fixture")
    return rows


def build(root: Path) -> Path:
    """Stage and audit both splits before publishing. Never repair existing versions."""
    root.mkdir(parents=True, exist_ok=True)
    folder = root / VERSION
    if folder.exists() or folder.is_symlink():
        for split in DAYS:
            _read(folder, split)
        return folder
    with TemporaryDirectory(dir=root) as tmp:
        stage = Path(tmp) / VERSION
        stage.mkdir()
        splits = {}
        with duckdb.connect() as db:
            columns = ", ".join(f"{k} {v}" for k, v in SCHEMA.items())
            db.execute(f"CREATE TABLE bars ({columns})")
            for split in DAYS:
                path = stage / f"{split}.parquet"
                db.execute("DELETE FROM bars")
                db.executemany("INSERT INTO bars VALUES (?, ?, ?, ?, ?, ?, ?)", list(_rows(split)))
                db.table("bars").order("symbol, start_utc").to_parquet(str(path))
                splits[split] = _metadata(split, _digest(path))
        (stage / "manifest.json").write_text(json.dumps(_manifest(splits), sort_keys=True, indent=2))
        for split in DAYS:
            _read(stage, split)
        stage.rename(folder)
    return folder


def load_rows(root: Path, split: str):
    """Validated OHLCV tuples in symbol and UTC order, retaining volume."""

    if split not in DAYS:
        raise ValueError("only explore and validation synthetic splits are available")
    return _read(root / VERSION, split)


def load(root: Path, split: str) -> dict[str, tuple[Session, ...]]:
    rows = load_rows(root, split)
    sessions = {symbol: [] for symbol in SYMBOLS}
    for i in range(0, len(rows), MINUTES):
        symbol, start = rows[i][:2]
        bars = tuple(Bar(*row[2:6]) for row in rows[i:i + MINUTES])
        sessions[symbol].append(Session(start.astimezone(UTC), bars))
    return {symbol: tuple(days) for symbol, days in sessions.items()}
