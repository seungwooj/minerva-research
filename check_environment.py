"""Offline smoke test for synthetic US minute bars."""

from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from zoneinfo import ZoneInfo

import duckdb


def sample_bars():
    market = ZoneInfo("America/New_York")
    return [
        (symbol, datetime(2024, 3, day, 9, minute, tzinfo=market).astimezone(UTC),
         Decimal("100.01"), Decimal("101.03"), Decimal("99.90"),
         Decimal("100.25"), 1000 + minute)
        for symbol in ("AAPL", "MSFT")
        for day in (8, 11)
        for minute in (30, 31)
    ]


def write_sample(path: Path):
    with duckdb.connect() as db:
        db.execute("SET TimeZone = 'UTC'")
        db.execute("""
            CREATE TABLE bars (
                symbol VARCHAR, start_utc TIMESTAMPTZ,
                open DECIMAL(18,6), high DECIMAL(18,6),
                low DECIMAL(18,6), close DECIMAL(18,6), volume BIGINT
            )
        """)
        db.executemany("INSERT INTO bars VALUES (?, ?, ?, ?, ?, ?, ?)", sample_bars())
        db.table("bars").write_parquet(str(path))


def verify_sample(path: Path):
    with duckdb.connect() as db:
        db.execute("SET TimeZone = 'UTC'")
        rows = db.execute("""
            SELECT symbol, start_utc, open, high, low, close, volume
            FROM read_parquet(?) ORDER BY symbol, start_utc
        """, [str(path)]).fetchall()
        if str(db.description[-1][1]) != "BIGINT":
            raise ValueError("Parquet volume type differs from BIGINT")
    if rows != sample_bars() or any(row[1].utcoffset().total_seconds() for row in rows):
        raise ValueError("Parquet sample differs from expected UTC bars")
    return len(rows)


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        path = Path(directory) / "sample.parquet"
        write_sample(path)
        print(f"OK: {verify_sample(path)} synthetic 1-minute bars (UTC, OHLCV)")
