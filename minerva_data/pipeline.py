"""D04 ingest and offline replay. Only the catalog publishes a completed batch."""

from datetime import timedelta
from hashlib import sha256
import json
from pathlib import Path
import re

import duckdb

from .alpaca import SYMBOLS, WINDOWS, request_params
from .archive import pages
from .periods import summarize_periods
from .quality import audit, sessions


def synthetic(params):
    """Deterministic transport fixture with real request pagination semantics."""
    window = next(k for k in WINDOWS if params["start"].startswith(str(WINDOWS[k][0])))
    rows = []
    for symbol in SYMBOLS:
        for opening, closing in sessions(*WINDOWS[window]).values():
            for i in range((closing - opening) // timedelta(minutes=1)):
                stamp = (opening + timedelta(minutes=i)).isoformat()
                rows.append((symbol, dict(t=stamp, o=100, h=102, l=99, c=101, v=i+1)))
    start = int(params.get("page_token", 0))
    stop = start + params["limit"]
    grouped = {}
    for symbol, bar in rows[start:stop]:
        grouped.setdefault(symbol, []).append(bar)
    return json.dumps({"bars": grouped,
                       "next_page_token": str(stop) if stop < len(rows) else None}).encode()


def fixture(kind, params):
    if kind == "actions":
        return b'{"corporate_actions": {}, "next_page_token": null}'
    return synthetic(params)


def write_bars(db, rows, path):
    # Explicit types even for columns containing only nulls.
    db.execute("""
        CREATE OR REPLACE TEMP TABLE regular (
            symbol VARCHAR, start_utc TIMESTAMPTZ, open DOUBLE, high DOUBLE,
            low DOUBLE, close DOUBLE, volume BIGINT, trade_count BIGINT, vwap DOUBLE
        )
    """)
    if rows:
        db.execute("""
            INSERT INTO regular SELECT symbol, start_utc, open, high, low,
                close, volume, trade_count, vwap
            FROM (SELECT unnest(?::STRUCT(
                symbol VARCHAR, start_utc TIMESTAMPTZ, open DOUBLE, high DOUBLE,
                low DOUBLE, close DOUBLE, volume BIGINT, trade_count BIGINT, vwap DOUBLE
            )[], recursive := true))
        """, [rows])
    tmp = path.with_suffix(".tmp")
    db.table("regular").write_parquet(str(tmp))
    restored = db.execute("SELECT * FROM read_parquet(?) ORDER BY symbol, start_utc",
                          [str(tmp)]).fetchall()
    columns = [field[0] for field in db.description]
    if restored != [tuple(row[col] for col in columns) for row in rows]:
        raise ValueError("Parquet round trip mismatch")
    tmp.replace(path)
    return sha256(path.read_bytes()).hexdigest()


def run(root: Path, version: str, feed: str, fetch):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", version):
        raise ValueError("Invalid version")
    if feed not in ("synthetic", "sip", "iex"):
        raise ValueError("Unknown feed")
    source = "fixture" if feed == "synthetic" else "alpaca"
    directory = root / feed / version
    directory.mkdir(parents=True, exist_ok=True)
    with duckdb.connect(str(root / "catalog.duckdb")) as db:
        db.execute("SET TimeZone = 'UTC'")
        db.execute("""
            CREATE TABLE IF NOT EXISTS samples (
                feed VARCHAR, version VARCHAR, status VARCHAR, report JSON,
                PRIMARY KEY(feed, version)
            )
        """)
        # D04 is permanently excluded from strategy evaluation under decision D04.
        # Keep the original quality reports immutable, including older versions.
        db.execute("""
            CREATE OR REPLACE VIEW d04_usage_v1 AS
            SELECT feed, version, status AS quality_status,
                   'quality_only' AS purpose, false AS strategy_eligible,
                   NULL::TIMESTAMPTZ AS first_received_at,
                   NULL::TIMESTAMPTZ AS last_corrected_at
            FROM samples
        """)
        prior = db.execute("SELECT report FROM samples WHERE feed=? AND version=?",
                           [feed, version]).fetchall()
        if prior:
            fetch = None  # Never refill a published version from a newer response.
        report = dict(source=source, feed=feed, version=version, market="US",
                      adjustment="raw", timeframe="1Min", transform=1, windows={})
        for name, bounds in WINDOWS.items():
            params = request_params("bars", name, "sip" if feed == "synthetic" else feed)
            if feed == "synthetic":
                params["feed"] = feed
            raw, manifest = pages(db, directory / "raw" / name, "bars", params, fetch)
            rows, rejected, quality = audit(raw, *bounds)
            # On every replay check both the original pages and the derived files.
            path = directory / f"{name}.parquet"
            if prior:
                digest = sha256(path.read_bytes()).hexdigest()
            else:
                digest = write_bars(db, rows, path)
            report["windows"][name] = dict(
                pages=manifest, quality=quality, quarantine=rejected,
                periods=summarize_periods(rows, sessions(*bounds)),
                file=path.name, sha256=digest,
            )
        actions, history = pages(db, directory / "raw" / "actions", "actions",
                                 request_params("actions", "march", feed), fetch)
        report["actions"] = dict(pages=history, counts={k: len(v) for k, v in actions.items()},
                                 process_year=2024, verified=False)
        report["status"] = "pass" if all(
            w["quality"]["status"] == "pass" for w in report["windows"].values()
        ) else "hold"
        if prior:
            if json.loads(prior[0][0]) != report:
                raise ValueError("Existing sample differs. Use a new version.")
        else:
            db.execute("INSERT INTO samples VALUES (?, ?, ?, ?)",
                       [feed, version, report["status"], json.dumps(report)])
        tmp = directory / "report.tmp"
        tmp.write_text(json.dumps(report, indent=2) + "\n")
        tmp.replace(directory / "report.json")
        return report
