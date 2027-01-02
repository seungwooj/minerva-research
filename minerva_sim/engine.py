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
    prior_close_min: int = 0  # zero disables the entry filter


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
    account = _Account(initial_cash, [])
    book = _book("SYN", sessions, rules, account, limit, costs, delay)
    days = []
    previous = initial_cash
    try:
        request = next(book)
        while True:
            qty = min(request.quantity, account.cash // request.unit)
            summary = book.send(qty)
            if summary is not None:
                equity = account.cash + summary["receivable"] + sum(
                    summary["positions"].values()) * summary["close"]
                days.append(dict(day=summary["day"], close=summary["close"], cash=account.cash,
                                 positions=summary["positions"], receivable=summary["receivable"],
                                 equity=equity, pnl=equity - previous, fees=summary["fees"],
                                 contributions=summary["contributions"], basis=summary["basis"],
                                 active=summary["active"],
                                 net_return=(equity - previous) / previous if previous else None))
                previous = equity
            request = next(book)
    except StopIteration:
        return account.events, days


@dataclass
class _Account:
    cash: int
    events: list


@dataclass(frozen=True)
class _Request:
    quantity: int
    unit: int


def _book(symbol, sessions, rules, account, limit, costs, delay):
    """Yield demand before each open, then a closing snapshot or None after fills."""
    rules = sorted(rules, key=lambda r: r.name)
    names = [r.name for r in rules]
    if not names or len(set(names)) != len(names) or not all(isinstance(k, str) and k for k in names):
        raise ValueError("unique strategies required")
    if any(type(v) is not int or v < 0 for v in
           [account.cash, limit, delay, *vars(costs).values()]) or not account.cash:
        raise ValueError("invalid cash, cap, cost or delay")
    for r in rules:
        if any(type(v) is not int or v < 0 for v in
               (r.qty, r.threshold, r.stop, r.target, r.exit_below, r.prior_close_min)) or not r.qty:
            raise ValueError("invalid strategy")
    events = account.events
    positions = dict.fromkeys(names, 0)
    due = {}
    basis, stops, targets, pending = {}, {}, {}, {}
    last = None
    slot = -1
    by_name = {r.name: r for r in rules}

    def record(k, kind, reason, qty=0, price=0, amount=0, signal=None, unfilled=0):
        nonlocal fees
        prior_cash = account.cash
        fee = 0
        if kind in ("buy", "sell"):
            sign = 1 if kind == "buy" else -1
            fee = costs.unit(sign < 0) * qty
            positions[k] += sign * qty
            account.cash -= sign * price * qty + fee
            if account.cash < 0:
                raise ValueError("fees exceed available cash")
        elif kind == "split":
            positions[k] *= qty
        elif kind == "pay":
            account.cash += amount
        fees += fee
        flow[k] += account.cash - prior_cash
        events.append(dict(day=day, at=now.isoformat(), strategy=k, kind=kind,
                           symbol=symbol, position=positions[k],
                           reason=reason, qty=qty, price=price, amount=amount,
                           fee=fee, cash=account.cash, signal_at=signal, unfilled=unfilled,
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
                or (last and day <= last["day"])
                or (now + timedelta(minutes=len(session.bars))).date() != now.date()):
            raise ValueError("one ordered UTC session per day required")
        if (type(session.split) is not int or session.split < 1
                or type(session.dividend) is not int or session.dividend < 0):
            raise ValueError("invalid corporate action")
        if session.dividend and (datetime.fromisoformat(session.pay_day).date().isoformat()
                                 != session.pay_day or session.pay_day <= day):
            raise ValueError("payment must follow entitlement")
        active = {r.name: not r.prior_close_min or bool(
            last and last["close"] >= r.prior_close_min * session.split
        ) for r in rules}
        fees = 0
        flow = dict.fromkeys(names, 0)
        before = {k: positions[k] * (last["close"] if last else 0) for k in names}
        for k in names:
            for date, owner in list(due):
                if owner == k and date <= day:
                    amount = due.pop((date, k))
                    record(k, "pay", "dividend", amount=amount)
                    flow[k] -= amount  # conversion of an existing receivable
            if session.split > 1:
                if k in pending:
                    record(k, "reject", "split_reset", signal=pending.pop(k)[1],
                           unfilled=positions[k] or by_name[k].qty)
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
                    record(k, "reject", "missing_bar", signal=signal, unfilled=by_name[k].qty)
                if final:
                    raise ValueError("missing valuation close")
                yield _Request(0, 1)
                yield None
                continue
            # Reserve against opening cash and exposure before any same-slot sale.
            requests = {}
            for r in rules:
                k = r.name
                if k in ready and not positions[k]:
                    if not active[k]:
                        record(k, "reject", "regime", signal=ready[k][1], unfilled=r.qty)
                    elif r.intraday and final:
                        record(k, "reject", "cutoff", signal=ready[k][1], unfilled=r.qty)
                    else:
                        requests[k] = r.qty
            quantity = min(sum(requests.values()), max(0, limit - sum(positions.values())))
            capacity = yield _Request(quantity, bar.opening + costs.unit())
            for k, qty in allocate(requests, capacity).items():
                r = by_name[k]
                if qty:
                    record(k, "buy", "entry", qty, bar.opening, signal=ready[k][1])
                    basis[k] = bar.opening
                    stops[k] = max(0, basis[k] - r.stop) if r.stop else 0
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
                if ((not positions[k] and active[k] and bar.close >= r.threshold)
                        or (positions[k] and bar.close < r.exit_below)):
                    pending[k] = (slot + 1 + delay, (now + timedelta(minutes=1)).isoformat())

            if not final:
                yield None

        close = session.bars[-1].close
        last = dict(day=day, close=close, positions=positions.copy(),
                    receivable=sum(due.values()), fees=fees, basis=basis.copy(), active=active,
                    contributions={k: flow[k] + positions[k] * close - before[k] for k in names})
        yield last
    if not last:
        raise ValueError("empty calendar")
    now += timedelta(minutes=1)
    for k, (_, signal) in pending.items():
        record(k, "reject", "end_of_sample", signal=signal,
               unfilled=positions[k] or by_name[k].qty)
