"""Offline D04 regular-session checks for a single source/feed/adjustment."""

import math
import re
from collections import defaultdict
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

_NEW_YORK = ZoneInfo("America/New_York")
_WINDOWS = (
    (date(2024, 3, 4), date(2024, 3, 15)),
    (date(2024, 11, 25), date(2024, 11, 29)),
)
_SYMBOLS = ("AAPL", "MSFT")
_MINUTE = timedelta(minutes=1)


def sessions(start: date, end: date) -> dict[date, tuple[datetime, datetime]]:
    """Inclusive local dates, half-open UTC trading hours. D04 only."""
    if not any(first <= start <= end <= last for first, last in _WINDOWS):
        raise ValueError("date range outside a single D04 window")
    result = {}
    for offset in range((end - start).days + 1):
        day = start + timedelta(days=offset)
        if day.weekday() >= 5 or day == date(2024, 11, 28):
            continue
        close = time(13) if day == date(2024, 11, 29) else time(16)
        result[day] = (
            datetime.combine(day, time(9, 30), _NEW_YORK).astimezone(UTC),
            datetime.combine(day, close, _NEW_YORK).astimezone(UTC),
        )
    return result


def _timestamp(value):
    # Check sub-second digits before parsing, which truncates nanoseconds.
    if isinstance(value, str) and re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:00(?:\.0+)?(?:Z|\+00:00)", value
    ):
        return datetime.fromisoformat(value)
    raise ValueError("invalid UTC minute")


def _count(value):
    return type(value) is int and 0 <= value < 2**63


def _price(value):
    return type(value) in (int, float) and 0 < value < math.inf


def _invalid_reason(row):
    if not all(_price(row.get(key)) for key in "ohlc"):
        return "invalid_price"
    if not all(row["l"] <= row[key] <= row["h"] for key in "oc"):
        return "inconsistent_ohlc"
    if not _count(row.get("v")):
        return "invalid_volume"
    if row.get("n") is not None and not _count(row["n"]):
        return "invalid_trade_count"
    if row.get("vw") is not None and not _price(row["vw"]):
        return "invalid_vwap"
    return None


def audit(bars: dict[str, list[dict]], start: date, end: date) -> tuple[list[dict], list[dict], dict]:
    """Return candidate rows, raw row references and a JSON-safe coverage report.

    Pass means complete D04 minute coverage and no quarantines. Never impute
    missing minutes or infer whether a trade took place from a missing bar.
    """
    calendar = sessions(start, end)
    groups = defaultdict(list)
    quarantine = []
    extended = duplicates = input_rows = 0

    def reject(symbol, index, reason):
        quarantine.append({"symbol": symbol, "index": index, "reason": reason})

    for symbol, rows in bars.items():
        for index, row in enumerate(rows):
            input_rows += 1
            if symbol not in _SYMBOLS:
                reject(symbol, index, "unexpected_symbol")
                continue
            try:
                stamp = _timestamp(row.get("t") if isinstance(row, dict) else None)
            except ValueError:
                reject(symbol, index, "invalid_timestamp")
                continue
            day = stamp.astimezone(_NEW_YORK).date()
            if day not in calendar:
                reject(symbol, index, "closed_day" if start <= day <= end else "outside_range")
                continue
            opening, closing = calendar[day]
            if not opening <= stamp < closing:
                extended += 1
                continue
            groups[symbol, stamp].append((index, row))

    accepted = []
    observed = defaultdict(set)
    for (symbol, stamp), entries in sorted(groups.items()):
        valid = []
        for index, row in entries:
            reason = _invalid_reason(row)
            if reason:
                reject(symbol, index, reason)
            else:
                valid.append((index, dict(
                    symbol=symbol, start_utc=stamp, open=row["o"], high=row["h"],
                    low=row["l"], close=row["c"], volume=row["v"],
                    trade_count=row.get("n"), vwap=row.get("vw"),
                )))
        if not valid:
            continue
        first = valid[0][1]
        if len(valid) != len(entries) or any(item != first for _, item in valid):
            for index, _ in valid:
                reject(symbol, index, "conflicting_key")
            continue
        duplicates += len(valid) - 1
        accepted.append(first)
        observed[symbol, stamp.astimezone(_NEW_YORK).date()].add(stamp)

    details = []
    for symbol in _SYMBOLS:
        for day, (opening, closing) in calendar.items():
            minutes = (closing - opening) // _MINUTE
            seen = observed[symbol, day]
            missing = [stamp.isoformat() for i in range(minutes)
                       if (stamp := opening + i * _MINUTE) not in seen]
            details.append(dict(
                symbol=symbol, date=day.isoformat(), open_utc=opening.isoformat(),
                close_utc=closing.isoformat(), expected=minutes, observed=len(seen),
                gaps=len(missing), missing_utc=missing,
            ))
    gaps = sum(item["gaps"] for item in details)
    if input_rows != len(accepted) + len(quarantine) + duplicates + extended:
        raise RuntimeError("raw row reconciliation failed")
    return accepted, quarantine, dict(
        status="hold" if quarantine or gaps or not calendar else "pass",
        input_rows=input_rows, accepted=len(accepted), quarantined=len(quarantine),
        duplicates=duplicates, excluded_extended=extended, sessions=details,
        expected=sum(item["expected"] for item in details), observed=len(accepted),
        gaps=gaps, gap_cause="unknown" if gaps else None,
    )
