"""Emit a reproducible, local-only synthetic scenario as JSON."""
from datetime import UTC, datetime
import json

from .engine import Bar, Costs, Rule, Session, simulate
from .ledger import reconcile


def example():
    rules = [Rule("day", 2, 100, intraday=True), Rule("swing", 3, 100),
             Rule("long", 5, 100)]
    sessions = [
        Session(datetime(2024, 11, 29, 14, 30, tzinfo=UTC), (Bar(100, 100, 100, 100),) * 210),
        Session(datetime(2024, 12, 2, 14, 30, tzinfo=UTC), (Bar(95, 95, 95, 95),) * 390),
    ]
    runs = []
    for scale in (0, 1, 2):
        costs = Costs(commission=scale, half_spread=scale, slippage=scale, sell_tax=scale)
        events, days = simulate(sessions, rules, 2000, 10, costs)
        difference = reconcile(2000, events, days)
        runs.append(dict(run_id=f"m3-synthetic-v1-cost-{scale}", costs=vars(costs),
                         events=events, days=days, difference_cents=difference))
    return dict(symbol="SYN", initial_cents=2000, limit=10, runs=runs)


if __name__ == "__main__":
    print(json.dumps(example(), indent=2, allow_nan=False))
