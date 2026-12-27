"""Offline snapshot adapter. No transport, authentication or submission code."""
import json
import re
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D
from strategy import append, decide, instant, number, require


def fresh(now, t, seconds=15):
    require(timedelta(0) <= now - t <= timedelta(seconds=seconds), "stale or future input")


def reconcile(db, page, agent, position, now, day):
    """Require a complete, terminal SPY order history in the local simulation."""
    require(page["has_more"] is False, "incomplete order history")
    orders = {o["client_order_id"]: o for o in page["items"]}
    saved = db.execute("SELECT end, body, result FROM plans ORDER BY rowid").fetchall()
    require(len(orders) == len(page["items"]) == len(saved), "unknown or missing order")
    held, attempted, exits = D(0), False, 0
    for end, body, previous in saved:
        request = json.loads(body)
        key = request["client_order_id"]
        require(key in orders, "unresolved id")
        order = orders[key]
        require(order["agent_id"] == agent and all(order[k] == v for k,v in request.items()
                if k != "qty") and number(order["qty"]) == number(request["qty"]),
                "order mismatch")
        status, filled = order["status"], number(order["filled_qty"])
        require(status in {"filled","rejected","expired","cancelled"}, "open order")
        require(0 <= filled <= number(request["qty"]) and
                (status == "filled") == (filled == number(request["qty"])) and
                (status != "rejected" or not filled), "invalid fill")
        require(instant(end) <= instant(order["accepted_at"]) <= instant(order["updated_at"]) <= now,
                "inconsistent order time")
        result = json.dumps([order["id"], status, str(filled.normalize())])
        require(previous in (None, result), "terminal order changed")
        db.execute("UPDATE plans SET result=? WHERE end=?", (result,end))
        buying = request["side"] == "buy"
        if instant(end).date() == day:
            attempted |= buying
            exits += int(not buying)
        held += filled if buying else -filled
        require(0 <= held <= 10, "impossible inventory")
    require(held == position, "inventory mismatch")
    return attempted, exits


def preview(path, snapshot, commit, now):
    require(re.fullmatch("[0-9a-f]{8}", commit), "bad commit prefix")
    history = []
    for row in snapshot["bars"]:
        append(history, row)
    require(history and len(history) == len(snapshot["bars"]), "one session required")
    end = history[-1].end
    fresh(now, end, 30)
    a, positions = snapshot["account"], snapshot["positions"]
    for t in (a["as_of"], positions["as_of"], snapshot["orders_received_at"]):
        stamp = instant(t)
        fresh(now, stamp)
        require(stamp >= end, "snapshot precedes bar")
    require(a["currency"] == "USD" and a.get("at_cost", False) is False and a["agent_id"],
            "unsupported account")
    cash, equity = number(a["cash"]), number(a["equity"])
    require(cash >= 0 and equity > 0, "account risk")
    qty, cost = 0, D(0)
    if positions["items"]:
        p, = positions["items"]
        require(p["asset_class"] == "stock" and p["symbol"] == "SPY", "unexpected holding")
        fresh(now, instant(p["marked_at"]), 30)
        size = number(p["qty"])
        require(0 < size <= 10 and size == int(size) and number(p["mark_price"]) > 0,
                "invalid position")
        qty, cost = int(size), number(p["avg_cost"])
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS state (agent TEXT, prefix TEXT, last TEXT)")
        db.execute("CREATE TABLE IF NOT EXISTS plans (end TEXT PRIMARY KEY, body TEXT, result TEXT)")
        identity = (a["agent_id"], commit)
        state = db.execute("SELECT * FROM state").fetchone()
        if state:
            require(state[:2] == identity and end >= instant(state[2]), "identity or clock changed")
        attempted, exits = reconcile(db, snapshot["orders"], identity[0], qty, now, end.date())
        if qty:
            require(attempted, "overnight exposure requires review")
            require(exits < 2, "unresolved exit requires review")
        if state and end == instant(state[2]):
            return None
        db.execute("DELETE FROM state")
        db.execute("INSERT INTO state VALUES (?,?,?)", (*identity, end.isoformat()))
        amount = decide(history, min(cash, number(a["buying_power"])), equity, qty, cost, attempted)
        if not amount:
            return None
        counter = db.execute("SELECT count(*)+1 FROM plans").fetchone()[0]
        body = dict(client_order_id=f"mf1.{commit}.{counter}", symbol="SPY", asset_class="stock",
                    qty=str(abs(amount)), type="market", time_in_force="day",
                    side="buy" if amount > 0 else "sell", extended_hours=False)
        db.execute("INSERT INTO plans VALUES (?,?,NULL)", (end.isoformat(), json.dumps(body)))
        return body


if __name__ == "__main__":
    import sys
    data = json.load(sys.stdin)
    plan = preview("preview.sqlite", data, sys.argv[1], datetime.now(UTC))
    print(json.dumps({"dry_run_only": True, "preview": plan}))
