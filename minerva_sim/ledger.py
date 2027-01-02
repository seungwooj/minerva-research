"""Independent single-symbol reconciliation in whole shares and cents."""

from datetime import date, datetime


def _require(condition, where, field):
    if not condition:
        raise ValueError(f"{where}: invalid {field}")


def _integer(row, key, where, minimum=0):
    value = row.get(key)
    _require(type(value) is int and value >= minimum, where, key)
    return value


def _compare(row, key, expected, where):
    actual = row.get(key)
    if isinstance(expected, dict):
        _require(isinstance(actual, dict) and actual.keys() == expected.keys(), where, key)
        for strategy, value in expected.items():
            _compare(actual, strategy, value, f"{where} {key}")
    elif type(actual) is not int or actual != expected:
        raise ValueError(f"{where}: {key} expected {expected}, got {actual!r}")


def reconcile(initial_cash, events, days):
    """Return zero cents on exact agreement, raising at the first discrepancy."""
    _require(type(initial_cash) is int and initial_cash >= 0, "opening", "initial_cash")
    _require(bool(days) and isinstance(days[0], dict), "opening", "days")
    keys = days[0].get("positions")
    _require(isinstance(keys, dict) and all(isinstance(k, str) and k for k in keys),
             "opening", "positions")
    shares = dict.fromkeys(keys, 0)
    due = dict.fromkeys(keys, 0)
    cash = equity = initial_cash
    previous_close = index = 0
    last_day = ""
    last_at = None

    for number, row in enumerate(days):
        location = f"days[{number}]"
        _require(isinstance(row, dict), location, "row")
        day = row.get("day")
        try:
            parsed = date.fromisoformat(day)
        except (TypeError, ValueError) as error:
            raise ValueError(f"{location}: invalid day {day!r}") from error
        _require(day == parsed.isoformat() and day > last_day, location, day)
        last_day = day
        fees = 0
        # Remove opening marks, then add cash flows and ending marks.
        pnl = {s: -shares[s] * previous_close - due[s] for s in keys}
        while index < len(events):
            event = events[index]
            where = f"events[{index}]"
            _require(isinstance(event, dict), where, "event")
            where += f" {event.get('day')} {event.get('at')}"
            event_day = event.get("day")
            _require(isinstance(event_day, str) and event_day >= day, where, "day")
            if event_day != day:
                break
            try:
                at = datetime.fromisoformat(event.get("at"))
                ordered = last_at is None or at >= last_at
            except (TypeError, ValueError) as error:
                raise ValueError(f"{where}: invalid at") from error
            _require(ordered and at.date() == parsed, where, "at")
            last_at = at
            s = event.get("strategy")
            _require(isinstance(s, str) and s in shares, where, "strategy")
            kind = event.get("kind")
            qty, price, fee, amount = (
                _integer(event, k, where) for k in ("qty", "price", "fee", "amount")
            )
            flow = 0
            if kind in ("buy", "sell"):
                _require(qty > 0 and price > 0 and amount == 0, where, "trade")
                delta = qty if kind == "buy" else -qty
                shares[s] += delta
                flow = -delta * price - fee
                fees += fee
            else:
                _require(price == fee == 0, where, "price/fee")
                if kind == "split":
                    _require(qty > 1 and amount == 0, where, "split")
                    shares[s] *= qty
                elif kind in ("accrue", "pay"):
                    _require(qty == 0 and amount > 0, where, "dividend")
                    if kind == "pay":
                        flow = amount
                        due[s] -= amount
                    else:
                        due[s] += amount
                else:
                    _require(kind == "reject" and qty == amount == 0, where, "kind/qty/amount")
            cash += flow
            pnl[s] += flow
            _require(shares[s] >= 0, where, "positions")
            _require(due[s] >= 0, where, "receivable")
            _require(cash >= 0, where, "cash")
            if "position" in event:
                _compare(event, "position", shares[s], where)
            if event.get("signal_at") and kind in ("buy", "sell"):
                signal = datetime.fromisoformat(event["signal_at"])
                eligible = datetime.fromisoformat(event["eligible_at"])
                _require(signal <= eligible <= at, where, "signal timing")
            _compare(event, "cash", cash, where)
            index += 1

        close = _integer(row, "close", day, 1)
        for s in keys:
            pnl[s] += shares[s] * close + due[s]
        ending = cash + sum(shares.values()) * close + sum(due.values())
        expected = dict(cash=cash, positions=shares, receivable=sum(due.values()),
                        equity=ending, pnl=ending - equity, fees=fees, contributions=pnl)
        for field, value in expected.items():
            _compare(row, field, value, day)
        _compare(row, "pnl", sum(pnl.values()), day)
        if "net_return" in row:
            expected_return = (ending - equity) / equity if equity else None
            _require(row["net_return"] == expected_return, day, "net_return")
        equity, previous_close = ending, close

    if index != len(events):
        raise ValueError(f"events[{index}] outside daily ledger: {events[index]!r}")
    return 0
