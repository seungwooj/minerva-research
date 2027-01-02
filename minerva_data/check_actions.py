"""Offline D04 reconciliation against independent public records in docs/m2.md."""

from collections import Counter
from pathlib import Path

import duckdb

from .alpaca import request_params
from .archive import pages

# Issuer records, supplemented by independent ex-dates. USD per share.
FIELDS = ("symbol", "ex_date", "record_date", "payable_date", "rate")
EXPECTED = (
    ("AAPL", "2024-02-09", "2024-02-12", "2024-02-15", 0.24),
    ("AAPL", "2024-05-10", "2024-05-13", "2024-05-16", 0.25),
    ("AAPL", "2024-08-12", "2024-08-12", "2024-08-15", 0.25),
    ("AAPL", "2024-11-08", "2024-11-11", "2024-11-14", 0.25),
    ("MSFT", "2024-02-14", "2024-02-15", "2024-03-14", 0.75),
    ("MSFT", "2024-05-15", "2024-05-16", "2024-06-13", 0.75),
    ("MSFT", "2024-08-15", "2024-08-15", "2024-09-12", 0.75),
    ("MSFT", "2024-11-21", "2024-11-21", "2024-12-12", 0.83),
)


def reconcile(groups):
    if any(rows for kind, rows in groups.items() if kind != "cash_dividends"):
        raise ValueError("Unexpected non-cash event in D04")
    observed = Counter(tuple(row.get(k) for k in FIELDS)
                       for row in groups.get("cash_dividends", []))
    if observed != Counter(EXPECTED):
        raise ValueError("D04 cash dividend mismatch")


def main():
    folder = Path("data/d04/sip/d04-v1/raw/actions")
    if not folder.is_dir():
        raise SystemExit("D04 SIP archive required")
    with duckdb.connect() as db:
        groups, _ = pages(db, folder, "actions", request_params("actions", "march", "sip"), None)
    reconcile(groups)
    print("D04 SIP: 8 cash dividends matched, no splits. Publication timing unverified.")


if __name__ == "__main__":
    main()
