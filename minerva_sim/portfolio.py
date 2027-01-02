"""Aligned symbol books sharing one cash account and one execution clock."""
from collections import Counter

from .engine import Costs, _Account, _book


def _fund(requests, cash):
    """Scale each capped quantity by the same fraction, then award residual shares."""
    total = sum(r.quantity * r.unit for r in requests.values())
    if total <= cash:
        return {k: r.quantity for k, r in requests.items()}
    funded = {k: r.quantity * cash // total for k, r in requests.items()}
    left = cash - sum(requests[k].unit * n for k, n in funded.items())
    order = sorted(requests, key=lambda k: (-(requests[k].quantity * cash % total), k))
    for k in order:
        r = requests[k]
        if funded[k] < r.quantity and r.unit <= left:
            funded[k] += 1
            left -= r.unit
    return funded


def simulate_portfolio(series, rules, initial_cash, limits, costs=Costs(), delay=0):
    """Run one long-only portfolio. Each symbol needs its own calendar, rules and cap."""
    if not series or set(series) != set(rules) or set(series) != set(limits):
        raise ValueError("symbol sets must match")
    if any(not isinstance(s, str) or not s for s in series):
        raise ValueError("missing symbol")
    symbols = sorted(series)
    series = {s: tuple(series[s]) for s in symbols}
    calendars = {tuple((d.start, len(d.bars)) for d in rows) for rows in series.values()}
    if len(calendars) != 1 or not series[symbols[0]]:
        raise ValueError("unaligned or empty calendars")
    account = _Account(initial_cash, [])
    books = {s: _book(s, series[s], rules[s], account, limits[s], costs, delay)
             for s in symbols}
    previous = initial_cash
    days = []
    for session in series[symbols[0]]:
        for _ in session.bars:
            # Opening actions for every symbol precede the shared cash snapshot.
            demand = {s: next(book) for s, book in books.items()}
            funded = _fund(demand, account.cash)
            snapshots = {s: book.send(funded[s]) for s, book in books.items()}
        contributions = Counter()
        value = receivable = fees = 0
        for row in snapshots.values():
            value += row["close"] * sum(row["positions"].values())
            receivable += row["receivable"]
            fees += row["fees"]
            contributions.update(row["contributions"])
        equity = account.cash + value + receivable
        days.append(dict(
            day=session.start.date().isoformat(), cash=account.cash, equity=equity,
            pnl=equity - previous, net_return=(equity - previous) / previous if previous else None,
            receivable=receivable, fees=fees, contributions=dict(contributions),
            **{key: {s: row[field] for s, row in snapshots.items()}
               for key, field in (("closes", "close"), ("positions", "positions"),
                                  ("basis", "basis"), ("active", "active"))},
        ))
        previous = equity
    for book in books.values():
        # Flush terminal rejects, which cannot change positions or cash.
        if next(book, None) is not None:
            raise RuntimeError("unexpected session")
    return account.events, days
