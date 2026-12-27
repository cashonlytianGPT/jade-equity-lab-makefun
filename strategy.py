"""SPY pullback recovery. All timestamps denote completed bars in UTC."""
from dataclasses import dataclass
from datetime import datetime, timedelta, UTC
from decimal import Decimal as D
import re

STEP = timedelta(minutes=5)
BPS = D("0.0001")
DATES = {23, 24, 28, 29, 30}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def number(value):
    require(isinstance(value, str) and re.fullmatch(r"-?[0-9]{1,12}(\.[0-9]{1,15})?", value),
            "expected bounded decimal string")
    return D(value)


def instant(value):
    t = datetime.fromisoformat(value)
    require(t.utcoffset() == timedelta(0), "UTC required")
    return t.astimezone(UTC)


def minutes(t):
    require(t.tzinfo == UTC and (t.year, t.month) == (2026, 12) and t.day in DATES
            and t.minute % 5 == t.second == t.microsecond == 0, "outside calendar/grid")
    elapsed = t.hour * 60 + t.minute - 870
    length = 210 if t.day == 24 else 390
    require(0 < elapsed <= length, "outside regular hours")
    return elapsed, length - elapsed


@dataclass(frozen=True)
class Bar:
    end: datetime
    open: D
    high: D
    low: D
    close: D
    volume: int

    @classmethod
    def parse(cls, row):
        require(row["symbol"] == "SPY" and row["final"] is True, "wrong or incomplete bar")
        b = cls(instant(row["end"]), *(number(row[k]) for k in ("open","high","low","close")),
                row["volume"])
        minutes(b.end)
        require(0 < b.low <= min(b.open, b.close) <= max(b.open, b.close) <= b.high
                and type(b.volume) is int and b.volume > 0, "invalid OHLCV")
        return b


def append(history, row):
    b = Bar.parse(row)
    elapsed, left = minutes(b.end)
    if history:
        last = history[-1].end
        require(b.end > last, "duplicate or reversed bar")
        if last.date() != b.end.date():
            history.clear()
    require(b.end == history[-1].end + STEP if history else elapsed == 5, "missing bars")
    history.append(b)
    return b


def decide(history, cash, equity, qty, cost, attempted):
    """Signed whole shares. Only validated session prefixes enter this function."""
    b = history[-1]
    elapsed, left = minutes(b.end)
    p = b.close
    if qty:
        require(qty > 0 and cost > 0, "invalid holding")
        exit_now = (left <= 20 or p <= cost * D(".995") or p >= cost * D("1.007")
                    or qty * p > min(5000, equity * D(".05")))
        return -qty if exit_now and left else 0
    if attempted or not (60 <= elapsed <= 120) or equity <= 0:
        return 0
    # Reclaim part of an orderly dip below the opening 30-minute mean.
    anchor = sum(x.close for x in history[:6]) / 6
    trough = min(x.close for x in history[-5:-1])
    if not (anchor * D(".993") <= trough <= anchor * D(".997")
            and history[-3].close < history[-2].close < p < anchor
            and p >= trough * D("1.0015")
            and max(x.high for x in history) <= min(x.low for x in history) * D("1.012")):
        return 0
    budget = min(D(4900), equity * D(".049"), cash * D(".95"))
    return max(0, min(10, b.volume // 1000, int(budget / (p * D("1.01")))))


def replay(rows, initial=D("100000"), slip=3, fee=1):
    """Process one bar at a time. No synthetic closing trade."""
    require(initial > 0 and 0 <= slip <= 100 and 0 <= fee <= 100, "bad inputs")
    cash, qty, cost, pending = initial, 0, D(0), 0
    history, fills, attempted = [], [], False
    for row in rows:
        b = append(history, row)
        if len(history) == 1:
            require(not qty and not pending, "unresolved overnight exposure")
            attempted = False
        if pending:
            price = b.open * (1 + (slip if pending > 0 else -slip) * BPS)
            charge = abs(pending) * price * fee * BPS
            require(abs(pending) <= b.volume // 100 and pending * price + charge <= cash,
                    "liquidity or cash shortfall")
            cash -= pending * price + charge
            qty += pending
            cost = price if qty else D(0)
            fills.append((b.end - STEP, pending, price, charge))
        pending = decide(history, cash, cash + qty * b.close, qty, cost, attempted)
        attempted |= pending > 0
    require(history, "no data")
    return dict(fills=fills, cash=cash, shares=qty, pending=pending,
                equity=cash + qty * history[-1].close)
