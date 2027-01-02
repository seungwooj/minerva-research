"""Causal intraday features for a single symbol and session at a time."""
import argparse
import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from itertools import groupby
from pathlib import Path
from statistics import fmean, pstdev

from .research import VERSION, build, load_rows

MINUTE = timedelta(minutes=1)


@dataclass(frozen=True)
class Candle:
    start: datetime
    opening: int
    high: int
    low: int
    close: int
    volume: int

    def __post_init__(self):
        if self.start.utcoffset() != timedelta(0) or self.start.second or self.start.microsecond:
            raise ValueError("expected UTC minute start")
        if type(self.volume) is not int or self.volume < 0:
            raise ValueError("invalid volume")
        if any(type(v) is not int or v <= 0 for v in
               (self.opening, self.high, self.low, self.close)):
            raise ValueError("positive integer prices required")
        if not all(self.low <= v <= self.high for v in (self.opening, self.close)):
            raise ValueError("inconsistent OHLC")


def _aggregate(candles, minutes):
    """Reject gaps rather than silently changing the rolling window."""
    bucket = []
    weighted = volume = 0
    for i, bar in enumerate(candles):
        if not isinstance(bar, Candle):
            raise ValueError("missing minute")
        if not i:
            start = bar.start
        if bar.start != start + i * MINUTE or bar.start.date() != start.date():
            raise ValueError("expected one continuous UTC session")
        bucket.append(bar)
        weighted += (bar.high + bar.low + bar.close) * bar.volume
        volume += bar.volume
        if len(bucket) == minutes:
            yield Candle(bucket[0].start, bucket[0].opening, max(b.high for b in bucket),
                         min(b.low for b in bucket), bar.close, sum(b.volume for b in bucket)), (
                             weighted / (3 * volume) if volume else None)
            bucket.clear()


def calculate(candles, period=3, minutes=1, *, lag_seconds=0):
    """Use complete buckets only. Lag is a fixed synthetic publication delay."""
    if any(type(n) is not int or n < 1 for n in (period, minutes)) or (
            type(lag_seconds) is not int or lag_seconds < 0):
        raise ValueError("invalid indicator parameters")
    results = []
    window = []
    ema = previous = None
    gain = loss = 0
    for i, (bar, vwap) in enumerate(_aggregate(candles, minutes)):
        high = low = sma = upper = lower = volume_sma = rsi = None
        if len(window) == period:
            high = max(b.high for b in window)
            low = min(b.low for b in window)
            window.pop(0)
        window.append(bar)
        if len(window) == period:
            prices = [b.close for b in window]
            sma = fmean(prices)
            width = 2 * pstdev(prices)
            upper, lower = sma + width, sma - width
            volume_sma = fmean(b.volume for b in window)
            ema = sma if ema is None else ema + 2 * (bar.close - ema) / (period + 1)
        if previous is not None:
            delta = bar.close - previous
            up, down = max(0, delta), max(0, -delta)
            if i <= period:
                gain += up
                loss += down
                if i == period:
                    gain /= period
                    loss /= period
            else:
                gain = (gain * (period - 1) + up) / period
                loss = (loss * (period - 1) + down) / period
            if i >= period:
                rsi = 100 * gain / (gain + loss) if gain + loss else 50.0
        previous = bar.close
        end = bar.start + minutes * MINUTE
        results.append(dict(start=bar.start, end=end,
                            available_at=end + timedelta(seconds=lag_seconds),
                            opening=bar.opening, high=bar.high, low=bar.low,
                            close=bar.close, volume=bar.volume,
                            sma=sma, ema=ema, rsi=rsi, upper=upper, lower=lower,
                            volume_sma=volume_sma, vwap=vwap,
                            donchian_high=high, donchian_low=low))
    return results


def as_of(rows, decision):
    """Most recent published row from one series, never backfilled from the future."""
    return next((row for row in reversed(rows) if row["available_at"] <= decision), None)


def example(root, split, period=3, minutes=1, lag_seconds=0):
    if not (root / VERSION).exists():
        build(root)
    data = load_rows(root, split)
    rows = []
    for (symbol, _), group in groupby(data, key=lambda r: (r[0], r[1].date())):
        candles = [Candle(r[1].astimezone(UTC), *r[2:]) for r in group]
        values = calculate(candles, period, minutes, lag_seconds=lag_seconds)
        rows.extend(dict(symbol=symbol, **row) for row in values)
    return dict(version="indicators-v1", source=VERSION, split=split, period=period,
                minutes=minutes, lag_seconds=lag_seconds, rows=rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=("explore", "validation"), default="explore")
    parser.add_argument("--period", type=int, default=3)
    parser.add_argument("--minutes", type=int, default=1)
    parser.add_argument("--lag-seconds", type=int, default=0)
    args = parser.parse_args()
    try:
        report = example(Path("data/m4a"), **vars(args))
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(report, default=datetime.isoformat, allow_nan=False, indent=2))


if __name__ == "__main__":
    main()
