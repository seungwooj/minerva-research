"""Replay a shared-cash portfolio independently of the allocation engine."""

from datetime import date, datetime

from .ledger import _compare, _integer, _require


def _names(mapping, where):
    _require(isinstance(mapping, dict) and mapping
             and all(isinstance(k, str) and k for k in mapping), where, "positions")
    return mapping.keys()


def _time(event, where, previous):
    try:
        at = datetime.fromisoformat(event["at"])
        _require(at.date().isoformat() == event["day"]
                 and (previous is None or previous <= at), where, "at")
        signal = event.get("signal_at")
        eligible = event.get("eligible_at")
        if signal is not None:
            signal = datetime.fromisoformat(signal)
            _require(signal <= at, where, "signal_at")
        if eligible is not None:
            eligible = datetime.fromisoformat(eligible)
            _require(signal is not None and signal <= eligible <= at, where, "eligible_at")
        if event.get("kind") == "buy" or (
            event.get("kind") == "sell" and (signal is not None or event.get("reason") == "exit")
        ):
            _require(eligible is not None, where, "eligible_at")
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"{where}: invalid at or signal timing") from exc
    return at


def reconcile(initial_cash, events, days):
    """Return zero cents on agreement, otherwise identify the first failing row."""
    _require(type(initial_cash) is int and initial_cash >= 0, "opening", "initial_cash")
    _require(isinstance(days, (list, tuple)) and days and isinstance(days[0], dict),
             "opening", "days")
    _require(isinstance(events, (list, tuple)), "opening", "events")
    schema = days[0].get("positions")
    shares = {symbol: dict.fromkeys(_names(schema[symbol], f"days[0] {symbol}"), 0)
              for symbol in _names(schema, "days[0]")}
    due = {(symbol, s): 0 for symbol, book in shares.items() for s in book}
    marks = dict.fromkeys((s for _, s in due), 0)
    cash = equity = available = initial_cash
    index = 0
    last_day = ""
    last_at = None

    for number, row in enumerate(days):
        location = f"days[{number}]"
        _require(isinstance(row, dict), location, "row")
        day = row.get("day")
        try:
            parsed = date.fromisoformat(day)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{location}: invalid day {day!r}") from exc
        _require(day == parsed.isoformat() and day > last_day, location, "day")
        last_day = day
        fees = 0
        pnl = {s: -value for s, value in marks.items()}
        while index < len(events):
            event = events[index]
            where = f"events[{index}]"
            _require(isinstance(event, dict), where, "event")
            where += f" {event.get('day')} {event.get('at')}"
            event_day = event.get("day")
            _require(isinstance(event_day, str) and event_day >= day, where, "day")
            if event_day != day:
                break
            at = _time(event, where, last_at)
            if at != last_at:
                available = cash
            last_at = at
            symbol, s = event.get("symbol"), event.get("strategy")
            _require(isinstance(symbol, str) and symbol in shares, where, "symbol")
            book = shares[symbol]
            _require(isinstance(s, str) and s in book, where, "strategy")
            qty, price, fee, amount = (
                _integer(event, k, where) for k in ("qty", "price", "fee", "amount")
            )
            if "unfilled" in event:
                _integer(event, "unfilled", where)
            kind = event.get("kind")
            flow = 0
            if kind in ("buy", "sell"):
                _require(qty and price and not amount, where, "trade")
                delta = qty if kind == "buy" else -qty
                book[s] += delta
                flow = -delta * price - fee
                fees += fee
                # Only positive sale proceeds are locked until the next timestamp.
                available += min(flow, 0)
            else:
                _require(not price and not fee, where, "price/fee")
                if kind == "split":
                    _require(qty > 1 and not amount and book[s], where, "split")
                    book[s] *= qty
                elif kind == "accrue":
                    _require(not qty and amount and book[s], where, "accrue")
                    due[symbol, s] += amount
                elif kind == "pay":
                    _require(not qty and 0 < amount <= due[symbol, s], where, "pay")
                    due[symbol, s] -= amount
                    flow = amount
                    available += amount
                else:
                    _require(kind == "reject" and not qty and not amount, where, "reject")
            cash += flow
            pnl[s] += flow
            _require(available >= 0 and cash >= 0, where, "available cash")
            _require(book[s] >= 0, where, "position")
            _compare(event, "position", book[s], where)
            _compare(event, "cash", cash, where)
            index += 1

        closes = row.get("closes")
        _require(isinstance(closes, dict) and closes.keys() == shares.keys(), day, "closes")
        marks = dict.fromkeys(pnl, 0)
        for symbol, book in shares.items():
            close = _integer(closes, symbol, f"{day} closes", 1)
            for s, qty in book.items():
                marks[s] += qty * close + due[symbol, s]
        for s in pnl:
            pnl[s] += marks[s]
        ending = cash + sum(marks.values())
        expected = dict(cash=cash, positions=shares, receivable=sum(due.values()),
                        equity=ending, pnl=ending - equity, fees=fees, contributions=pnl)
        for field, value in expected.items():
            _compare(row, field, value, day)
        _compare(row, "pnl", sum(pnl.values()), day)
        rate = (ending - equity) / equity if equity else None
        _require("net_return" in row and type(row["net_return"]) is type(rate)
                 and row["net_return"] == rate, day, "net_return")
        equity = ending

    if index != len(events):
        raise ValueError(f"events[{index}] outside daily ledger")
    return 0
