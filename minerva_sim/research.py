"""Run an offline M4-A integration example. No live adapters or order endpoints."""
import argparse
import json
from dataclasses import asdict
from pathlib import Path

from minerva_data.research import VERSION, build, load
from .engine import Costs, Rule
from .portfolio import simulate_portfolio
from .portfolio_ledger import reconcile


def example(root, split):
    folder = root / VERSION
    if not folder.exists():
        build(root)
    data = load(root, split)
    metadata = json.loads((folder / "manifest.json").read_text())["splits"][split]
    rules = {s: [Rule("day", 3, 1, intraday=True), Rule("carry", 5, 1)] for s in data}
    limits = dict.fromkeys(data, 7)
    cash = 2000
    costs = Costs(commission=1)
    events, days = simulate_portfolio(data, rules, cash, limits, costs)
    return dict(run_id=f"m4a-v1-{split}", input=metadata, initial_cents=cash,
                limits=limits, costs=asdict(costs),
                rules={s: list(map(asdict, rs)) for s, rs in rules.items()},
                events=events, days=days, difference_cents=reconcile(cash, events, days))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=("explore", "validation"), default="explore")
    args = parser.parse_args()
    print(json.dumps(example(Path("data/m4a"), args.split), indent=2, allow_nan=False))
