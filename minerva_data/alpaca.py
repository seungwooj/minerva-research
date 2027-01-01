"""Alpaca historical market data only. Never follow redirects with credentials."""

import json
import os
import time
from datetime import date, datetime, time as clock, timedelta
from http.client import HTTPException, HTTPSConnection
from pathlib import Path
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

WINDOWS = {
    "march": (date(2024, 3, 4), date(2024, 3, 15)),
    "november": (date(2024, 11, 25), date(2024, 11, 29)),
}
ENDPOINTS = {"bars": "/v2/stocks/bars", "actions": "/v1/corporate-actions"}
SYMBOLS = ("AAPL", "MSFT")


def request_params(kind, window, feed):
    start, end = WINDOWS[window]
    common = {"symbols": ",".join(SYMBOLS), "limit": 1000}
    if kind == "actions":
        # Full process-year, not just the two short price windows.
        return dict(common, types="forward_split,reverse_split,cash_dividend,stock_dividend",
                    start="2024-01-01", end="2024-12-31", data_quality="complete")
    if kind != "bars" or feed not in ("sip", "iex"):
        raise ValueError("Unsupported D04 request")
    local = ZoneInfo("America/New_York")
    first = datetime.combine(start, clock.min, local)
    stop = datetime.combine(end + timedelta(days=1), clock.min, local)
    return dict(common, feed=feed, timeframe="1Min", adjustment="raw", sort="asc",
                start=first.isoformat(), end=(stop - timedelta(seconds=1)).isoformat())


def credentials():
    keys = {"APCA_API_KEY_ID": "APCA-API-KEY-ID", "APCA_API_SECRET_KEY": "APCA-API-SECRET-KEY"}
    env = Path(".env")
    values = {}
    if env.is_file() and not env.is_symlink():
        for line in env.read_text().splitlines():
            key, sep, value = line.partition("=")
            if sep and key.strip() in keys:
                values[key.strip()] = value.strip().strip("\"'")
    else:
        values = {k: os.getenv(k, "") for k in keys}
    if not all(values.get(k) for k in keys):
        raise RuntimeError("Missing project credentials. See .env.example")
    return {header: values[k] for k, header in keys.items()}


class Client:
    def __init__(self, headers, *, connect=HTTPSConnection, sleep=time.sleep):
        self.headers = headers
        self.connect = connect
        self.sleep = sleep

    def __call__(self, kind, params):
        target = ENDPOINTS[kind] + "?" + urlencode(params)
        for attempt in range(4):
            self.sleep(0.35)
            conn = self.connect("data.alpaca.markets", timeout=30)
            delay = 2 ** attempt
            try:
                conn.request("GET", target, headers=self.headers)
                response = conn.getresponse()
                status = response.status
                if status == 200:
                    return response.read()
                if status != 429 and not 500 <= status < 600:
                    raise RuntimeError(f"{kind}: HTTP {status}. No feed fallback.")
                retry = response.getheader("Retry-After", "")
                if retry.isdecimal():
                    delay = max(delay, int(retry))
            except (OSError, HTTPException):
                status = "network failure"
            finally:
                conn.close()
            if attempt == 3 or delay > 120:
                raise RuntimeError(f"{kind}: {status}. Resume later.")
            self.sleep(delay)


def decode(kind, raw):
    obj = json.loads(raw)
    field = "bars" if kind == "bars" else "corporate_actions"
    if not isinstance(obj, dict) or field not in obj or "next_page_token" not in obj:
        raise ValueError("Incomplete page envelope")
    token = obj["next_page_token"]
    if token is not None and (not isinstance(token, str) or not token.strip()):
        raise ValueError("Invalid page token")
    groups = obj[field]
    if groups is None:
        groups = {}
    if not isinstance(groups, dict) or any(
        not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows)
        for rows in groups.values()
    ):
        raise ValueError("Invalid page rows")
    if kind == "bars" and not groups.keys() <= set(SYMBOLS):
        raise ValueError("Unexpected symbol")
    return groups, token
