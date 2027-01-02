"""Check the M4-C design only. Never authorizes execution or reads market data."""
from datetime import date
from pathlib import Path
import tomllib

PLAN = Path(__file__).parent / "docs/experiments/FAM-019.toml"
KINDS = ("intraday", "swing", "long", "fixed", "regime")
BLOCKERS = {"rights", "universe_and_dataset", "point_in_time_quality",
            "sample_size_and_block_length", "cost_and_risk_review",
            "execution_parity", "independent_signoff"}


def require(condition, label):
    if not condition:
        raise ValueError(label)


def positive(value):
    return type(value) is int and value > 0


def check(plan):
    require(plan["family"] == "FAM-019" and plan["status"] == "draft", "draft only")
    require(set(plan["pending"]) == BLOCKERS and all(plan["pending"].values()), "pending")
    require(positive(plan["initial_usd"]) and positive(plan["symbol_cap_pct"])
            and plan["symbol_cap_pct"] <= 100 and plan["benchmark"] == "SPY", "benchmark or risk")
    windows = plan["windows"]
    require(set(windows) == {"explore", "validation", "holdout"}, "window keys")
    previous = None
    for split in ("explore", "validation", "holdout"):
        start, end = windows[split]
        require(type(start) is date and type(end) is date and start < end
                and (previous is None or previous <= start), "window order")
        for left, right in ((date(2024, 3, 4), date(2024, 3, 16)),
                            (date(2024, 11, 25), date(2024, 11, 30))):
            require(end <= left or start >= right, "D04 overlap")
        previous = end
    cards = plan["hypotheses"]
    require([c["kind"] for c in cards] == list(KINDS), "strategy coverage")
    ids = [c["id"] for c in cards]
    require(ids == [f"EXP-019-{i:02}" for i in range(1, 6)]
            and plan["components"] == ids[:3], "experiment IDs")
    day, swing, trend, fixed, regime = cards
    require([c["signal"] for c in cards[:3]] == [
        "session_vwap_reversion", "wilder_rsi_cross_up", "donchian_excluding_current"
    ], "signals")
    require(all(positive(n) for n in (trend["exit_period"], trend["entry_period"],
                                      regime["trend_fast"], regime["trend_slow"])), "lookbacks")
    require(positive(day["warmup_minutes"]) and positive(day["discount_bps"])
            and day["discount_bps"] < 10000 and day["entries_per_day"] == 1, "day")
    require(positive(swing["period"]) and positive(swing["max_sessions"])
            and 0 < swing["cross"] < swing["exit_at"] <= 100, "RSI")
    require(0 < trend["exit_period"] < trend["entry_period"]
            and 0 < regime["trend_fast"] < regime["trend_slow"], "lookbacks")
    require(fixed["allocation"] == ["fixed"] and regime["allocation"] == ["up", "range", "down"]
            and set(plan["allocations"]) == set(fixed["allocation"] + regime["allocation"]),
            "allocation references")
    for weights in plan["allocations"].values():
        require(len(weights) == 4 and all(type(w) is int and w >= 0 for w in weights)
                and sum(weights) == 100, "capital")
    cases = plan["scenarios"]
    require(set(cases) == {"base", "cost", "delay", "joint"}, "scenarios")
    cost, lag = cases["base"]
    require(positive(cost) and lag == 0 and cases["cost"] == [cost * 2, 0]
            and cases["delay"] == [cost, 1] and cases["joint"] == [cost * 2, 1], "stress")
    test = plan["inference"]
    require(test["adjustment"] == "Holm" and 0 < test["alpha"] < 1
            and 0 < test["power"] < 1 and positive(test["replications"])
            and positive(test["min_daily_excess_bps"]) and 0 < test["max_drawdown_pct"] < 100,
            "inference")
    return len(cards), len(cards) * len(cases)


if __name__ == "__main__":
    plan = tomllib.loads(PLAN.read_text())
    hypotheses, cases = check(plan)
    print(f"FAM-019 draft: {hypotheses} primary hypotheses, {cases} planned cases per split")
    print("M4-D HOLD:", ", ".join(plan["pending"]))
