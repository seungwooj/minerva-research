"""One synthetic symbol, integer cents, ordered session slots in UTC."""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone


@dataclass(frozen=True)
class Bar:
    opening: int
    high: int
    low: int
    close: int

    def __post_init__(self):
        if not all(type(x) is int and x > 0 for x in vars(self).values()):
            raise ValueError("positive integer cents required")
        if not all(self.low <= p <= self.high for p in (self.opening, self.close)):
            raise ValueError("inconsistent OHLC")


@dataclass(frozen=True)
class Session:
    start: datetime
    bars: tuple[Bar | None, ...]  # includes the scheduled final minute
    split: int = 1
    dividend: int = 0
    pay_day: str = ""


@dataclass(frozen=True)
class Rule:
    name: str
    qty: int
    threshold: int  # enter when last completed close >= threshold
    intraday: bool = False
    stop: int = 0  # distance in cents from actual entry
    target: int = 0
    exit_below: int = 0


@dataclass(frozen=True)
class Costs:
    commission: int = 0
    half_spread: int = 0
    slippage: int = 0
    sell_tax: int = 0

    def unit(self, selling=False):
        return self.commission + self.half_spread + self.slippage + self.sell_tax * selling


def allocate(requests, capacity):
    """Largest remainders, ties by strategy ID."""
    total = sum(requests.values())
    if total <= capacity:
        return requests.copy()
    shares = {k: n * capacity // total for k, n in requests.items()}
    order = sorted(requests, key=lambda k: (-(requests[k] * capacity % total), k))
    for k in order[:capacity - sum(shares.values())]:
        shares[k] += 1
    return shares


def simulate(sessions, rules, initial_cash, limit, costs=Costs(), delay=0):
    """Signal after a completed minute, fill at the next scheduled open + delay slots."""
    rules = sorted(rules, key=lambda r: r.name)
    names = [r.name for r in rules]
    if not names or len(set(names)) != len(names) or not all(names):
        raise ValueError("unique strategies required")
    if any(type(v) is not int or v < 0 for v in
           [initial_cash, limit, delay, *vars(costs).values()]) or not initial_cash:
        raise ValueError("invalid cash, cap, cost or delay")
    for r in rules:
        if any(type(v) is not int or v < 0 for v in
               (r.qty, r.threshold, r.stop, r.target, r.exit_below)) or not r.qty:
            raise ValueError("invalid strategy")
    cash = previous = initial_cash
    positions = dict.fromkeys(names, 0)
    due = {}
    basis, stops, targets, pending = {}, {}, {}, {}
    events, days = [], []
    slot = -1
    by_name = {r.name: r for r in rules}

    def record(k, kind, reason, qty=0, price=0, amount=0, signal=None, unfilled=0):
        nonlocal cash
        prior_cash = cash
        fee = 0
        if kind in ("buy", "sell"):
            sign = 1 if kind == "buy" else -1
            fee = costs.unit(sign < 0) * qty
            positions[k] += sign * qty
            cash -= sign * price * qty + fee
            if cash < 0:
                raise ValueError("fees exceed available cash")
        elif kind == "split":
            positions[k] *= qty
        elif kind == "pay":
            cash += amount
        flow[k] += cash - prior_cash
        events.append(dict(day=day, at=now.isoformat(), strategy=k, kind=kind,
                           reason=reason, qty=qty, price=price, amount=amount,
                           fee=fee, cash=cash, signal_at=signal, unfilled=unfilled,
                           eligible_at=now.isoformat() if signal and reason not in (
                               "end_of_sample", "exit_superseded", "split_reset") else None))

    def sell(k, price, reason, signal=None):
        record(k, "sell", reason, positions[k], price, signal=signal)
        basis.pop(k)
        if k in pending:
            record(k, "reject", "exit_superseded", signal=pending.pop(k)[1])

    for session in sessions:
        now = session.start
        day = now.date().isoformat()
        if (now.tzinfo != timezone.utc or now.second or now.microsecond or not session.bars
                or (days and day <= days[-1]["day"])
                or (now + timedelta(minutes=len(session.bars))).date() != now.date()):
            raise ValueError("one ordered UTC session per day required")
        if (type(session.split) is not int or session.split < 1
                or type(session.dividend) is not int or session.dividend < 0):
            raise ValueError("invalid corporate action")
        if session.dividend and datetime.strptime(session.pay_day, "%Y-%m-%d").date() <= now.date():
            raise ValueError("payment must follow entitlement")
        start_index = len(events)
        flow = dict.fromkeys(names, 0)
        before = {k: positions[k] * (days[-1]["close"] if days else 0) for k in names}
        for k in names:
            for date, owner in list(due):
                if owner == k and date <= day:
                    amount = due.pop((date, k))
                    record(k, "pay", "dividend", amount=amount)
                    flow[k] -= amount  # conversion of an existing receivable
            if session.split > 1:
                if k in pending:
                    record(k, "reject", "split_reset", signal=pending.pop(k)[1])
                if positions[k]:
                    for table in (basis, stops, targets):
                        if table[k] % session.split:
                            raise ValueError("fractional cent after split")
                        table[k] //= session.split
                    record(k, "split", "forward", session.split)
            if session.dividend and positions[k]:
                amount = positions[k] * session.dividend
                key = (session.pay_day, k)
                due[key] = due.get(key, 0) + amount
                record(k, "accrue", "dividend", amount=amount)
                flow[k] += amount

        for i, bar in enumerate(session.bars):
            slot += 1
            now = session.start + timedelta(minutes=i)
            final = i == len(session.bars) - 1
            ready = {k: pending.pop(k) for k in list(pending) if pending[k][0] == slot}
            if bar is None:
                if any(positions.values()):
                    raise ValueError(f"unpriced position at {now.isoformat()}")
                for k, (_, signal) in ready.items():
                    record(k, "reject", "missing_bar", signal=signal)
                continue
            # Reserve against opening cash and exposure before any same-slot sale.
            requests = {}
            for r in rules:
                k = r.name
                if k in ready and not positions[k]:
                    if r.intraday and final:
                        record(k, "reject", "cutoff", signal=ready[k][1])
                    else:
                        requests[k] = r.qty
            capacity = min(cash // (bar.opening + costs.unit()),
                           max(0, limit - sum(positions.values())))
            for k, qty in allocate(requests, capacity).items():
                r = by_name[k]
                if qty:
                    record(k, "buy", "entry", qty, bar.opening, signal=ready[k][1])
                    basis[k] = bar.opening
                    stops[k] = basis[k] - r.stop if r.stop else 0
                    targets[k] = basis[k] + r.target if r.target else 0
                if qty < r.qty:
                    record(k, "reject", "capacity", unfilled=r.qty - qty, signal=ready[k][1])
            for r in rules:
                k = r.name
                if not positions[k]:
                    continue
                if k in ready and k not in requests:
                    sell(k, bar.opening, "exit", ready[k][1])
                elif final and r.intraday:
                    sell(k, bar.opening, "cutoff")
                elif stops[k] and bar.low <= stops[k]:
                    sell(k, min(bar.opening, stops[k]), "stop")
                elif targets[k] and bar.high >= targets[k]:
                    sell(k, targets[k], "target")
            # No use of this close in the opening allocation above.
            for r in rules:
                k = r.name
                if k in pending or (r.intraday and i + 1 + delay >= len(session.bars)):
                    continue
                if ((not positions[k] and bar.close >= r.threshold)
                        or (positions[k] and bar.close < r.exit_below)):
                    pending[k] = (slot + 1 + delay, (now + timedelta(minutes=1)).isoformat())

        close = session.bars[-1].close if session.bars[-1] else None
        if close is None:
            raise ValueError("missing valuation close")
        receivable = sum(due.values())
        equity = cash + receivable + sum(positions.values()) * close
        days.append(dict(day=day, close=close, cash=cash, positions=positions.copy(),
                         receivable=receivable, equity=equity, pnl=equity - previous,
                         fees=sum(e["fee"] for e in events[start_index:]),
                         contributions={k: flow[k] + positions[k] * close - before[k] for k in names},
                         basis=basis.copy()))
        previous = equity
    if not days:
        raise ValueError("empty calendar")
    now += timedelta(minutes=1)
    for k, (_, signal) in pending.items():
        record(k, "reject", "end_of_sample", signal=signal)
    return events, days
