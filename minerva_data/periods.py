"""Conservative OHLCV coverage for the D04 historical sample."""

from collections import defaultdict
from datetime import UTC, date, datetime, timedelta

_MINUTE = timedelta(minutes=1)
# Require the full D04 week even when a caller passes a truncated calendar.
_WEEK_DAYS = {
    date(2024, 3, 4): (0, 1, 2, 3, 4),
    date(2024, 3, 11): (0, 1, 2, 3, 4),
    date(2024, 11, 25): (0, 1, 2, 4),
}


def _aggregate(symbol, day, bars, available):
    return {
        "symbol": symbol,
        "period_start": day.isoformat(),
        "available_at_utc": available.isoformat(),
        "open": bars[0]["open"],
        "high": max(bar["high"] for bar in bars),
        "low": min(bar["low"] for bar in bars),
        "close": bars[-1]["close"],
        "volume": sum(bar["volume"] for bar in bars),
    }


def summarize_periods(
    rows: list[dict], sessions: dict[date, tuple[datetime, datetime]]
) -> dict:
    """Aggregate accepted UTC regular bars using the verified D04 calendar.

    Close is the earliest theoretical availability, before any vendor delay.
    A missing minute precludes aggregation even if there may have been no trade.
    """
    groups = defaultdict(list)
    for row in rows:
        start = row["start_utc"]
        if start.utcoffset() != timedelta(0):
            raise ValueError("expected UTC minute starts")
        groups[row["symbol"], start.date()].append(row)

    daily = {}
    for (symbol, day), bars in sorted(groups.items()):
        if day not in sessions:
            continue
        opening, closing = sessions[day]
        bars.sort(key=lambda bar: bar["start_utc"])
        if opening + len(bars) * _MINUTE != closing:
            continue
        if any(bar["start_utc"] != opening + i * _MINUTE for i, bar in enumerate(bars)):
            continue
        daily[symbol, day] = _aggregate(symbol, day, bars, closing.astimezone(UTC))

    weekly = []
    for symbol in sorted({symbol for symbol, _ in daily}):
        for monday, offsets in _WEEK_DAYS.items():
            days = [monday + timedelta(days=i) for i in offsets]
            if all((symbol, day) in daily for day in days):
                bars = [daily[symbol, day] for day in days]
                close = sessions[days[-1]][1].astimezone(UTC)
                weekly.append(_aggregate(symbol, monday, bars, close))

    return {
        "daily": list(daily.values()),
        "weekly": weekly,
        "availability_basis": "Scheduled close, excluding publication latency.",
        "corporate_actions": {
            "splits": "unverified",
            "dividends": "unverified",
            "limitation": "Minute bars alone cannot verify event history or adjustments.",
        },
    }
