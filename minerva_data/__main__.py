"""Explicit transport selection. The default never needs credentials."""

import argparse
from pathlib import Path

from .alpaca import Client, credentials
from .pipeline import fixture, run


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--fetch", choices=("sip", "iex"), help="Fetch historical data only")
    mode.add_argument("--replay", choices=("synthetic", "sip", "iex"), help="Local pages only")
    parser.add_argument("--version", default="d04-v1")
    args = parser.parse_args()
    feed = args.fetch or args.replay or "synthetic"
    root = Path("data/d04")
    try:
        fetch = Client(credentials()) if args.fetch else None if args.replay else fixture
        report = run(root, args.version, feed, fetch)
    except (RuntimeError, ValueError, OSError) as exc:
        parser.exit(1, f"D04: {exc}\n")
    for name, window in report["windows"].items():
        q = window["quality"]
        print(f"{feed} {name}: {q['observed']}/{q['expected']} minutes, "
              f"{q['gaps']} missing, {q['quarantined']} quarantined")
    print("D04 quality only, excluded from strategy evaluation.")
    print(report["status"], root / feed / args.version / "report.json")
    return 0 if report["status"] == "pass" else 2


if __name__ == "__main__":
    raise SystemExit(main())
