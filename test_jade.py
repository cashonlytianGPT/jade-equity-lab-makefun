"""Invented unit-test values only. No venue, account, or receipt access."""
import unittest
from datetime import datetime, UTC, timedelta
from decimal import Decimal as D
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from dry import preview
from strategy import STEP, replay, instant
import main


def bars(day=28):
    start = datetime(2026, 12, day, 14, 30, tzinfo=UTC)
    prices = ["500"] * 8 + ["498", "498", "498.5", "499"]
    return [dict(end=(start + STEP*i).isoformat(), symbol="SPY", final=True,
                 open=p, high=p, low=p, close=p, volume=20000)
            for i,p in enumerate(prices, 1)]


def extend(rows, price="499", count=1):
    for _ in range(count):
        rows.append(dict(rows[-1], end=(instant(rows[-1]["end"])+STEP).isoformat(),
                         open=price, high=price, low=price, close=price))


class Simulation(unittest.TestCase):
    def test_prefix_cost_and_stop(self):
        rows = bars()
        self.assertEqual(replay(rows)["fills"], [])
        self.assertEqual(replay(rows)["pending"], 9)
        extend(rows, "500")
        first = replay(rows)["fills"][0]
        self.assertEqual(first, (instant(rows[11]["end"]), 9, D("500.15"), D(".450135")))
        extend(rows, "496")
        self.assertEqual(replay(rows)["pending"], -9)
        extend(rows, "495")
        result = replay(rows)
        self.assertEqual(result["fills"][0], first)
        self.assertEqual(result["fills"][1][2], D("494.8515"))
        self.assertLess(result["equity"], replay(rows, slip=0, fee=0)["equity"])
        self.assertEqual(result["shares"], 0)

    def test_early_close_and_cash(self):
        rows = bars(24)
        extend(rows, count=30)
        self.assertEqual(len(replay(rows)["fills"]), 2)
        self.assertEqual(replay(rows)["fills"][-1][0].hour, 17)
        self.assertFalse(replay(rows, D(5000))["fills"])
        with self.assertRaises(ValueError):
            extend(rows)
            replay(rows)

    def test_bad_data(self):
        for change in [dict(close="NaN"), dict(volume=0), dict(final=False), dict(low="700"),
                       dict(symbol="QQQ"), dict(end="2026-12-25T15:30:00Z")]:
            rows = bars()
            rows[-1].update(change)
            with self.assertRaises(ValueError):
                replay(rows)
        for rows in [bars()[:-2]+bars()[-1:], bars()+bars()[-1:], bars()[::-1]]:
            with self.assertRaises(ValueError):
                replay(rows)

    def test_flat_and_illiquid(self):
        rows = bars()[:6]
        extend(rows, "500", 50)
        self.assertEqual(replay(rows)["fills"], [])
        rows = bars()
        extend(rows)
        rows[-1]["volume"] = 10
        with self.assertRaises(ValueError):
            replay(rows)


class Journal(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(dir=".")
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "test.sqlite"
        self.s = dict(bars=bars(), account=dict(agent_id="unit", currency="USD",
                      cash="100000", equity="100000", buying_power="100000"),
                      positions=dict(items=[]), orders=dict(items=[], has_more=False))
        self.sync()

    def sync(self):
        t = self.s["bars"][-1]["end"]
        self.now = instant(t)
        self.s["positions"]["as_of"] = self.s["account"]["as_of"] = self.s["orders_received_at"] = t

    def run_preview(self):
        return preview(self.db, self.s, "abcd1234", self.now)

    def test_restart_partial_and_exit(self):
        buy = self.run_preview()
        self.assertEqual(buy["client_order_id"], "mf1.abcd1234.1")
        with self.assertRaises(ValueError):
            self.run_preview()
        t = self.now.isoformat()
        o = dict(buy, status="partially_filled", filled_qty="3", accepted_at=t,
                 updated_at=t, agent_id="unit", id="unit-order")
        self.s["orders"]["items"].append(o)
        with self.assertRaises(ValueError):
            self.run_preview()
        o["status"] = "cancelled"
        with self.assertRaises(ValueError):
            self.run_preview()
        p = dict(symbol="SPY", asset_class="stock", qty="3", avg_cost="499",
                 mark_price="499", marked_at=t)
        self.s["positions"]["items"].append(p)
        self.assertIsNone(self.run_preview())
        extend(self.s["bars"], "490")
        self.sync()
        p.update(marked_at=self.now.isoformat(), mark_price="490")
        exit_plan = self.run_preview()
        self.assertEqual((exit_plan["side"],exit_plan["qty"],exit_plan["client_order_id"]),
                         ("sell","3","mf1.abcd1234.2"))

        for i in range(2):
            t = self.now.isoformat()
            self.s["orders"]["items"].append(dict(exit_plan, status="expired", filled_qty="0",
                accepted_at=t, updated_at=t, agent_id="unit", id=f"exit-{i}"))
            extend(self.s["bars"], "489")
            self.sync()
            p.update(marked_at=self.now.isoformat(), mark_price="489")
            if not i:
                exit_plan = self.run_preview()
        with self.assertRaisesRegex(ValueError, "unresolved exit"):
            self.run_preview()
        self.s["bars"] = bars(29)
        self.sync()
        p.update(marked_at=self.now.isoformat(), mark_price="499")
        with self.assertRaisesRegex(ValueError, "overnight"):
            self.run_preview()

    def test_no_retry_after_rejection(self):
        t = self.now.isoformat()
        o = dict(self.run_preview(), status="rejected", filled_qty="0", accepted_at=t,
                 updated_at=t, agent_id="unit", id="unit-order")
        self.s["orders"]["items"].append(o)
        extend(self.s["bars"], "499.2")
        self.sync()
        self.assertIsNone(self.run_preview())
        o["status"] = "expired"
        with self.assertRaises(ValueError):
            self.run_preview()

    def test_invalid_snapshot(self):
        for offset in [-1, 31]:
            with self.assertRaises(ValueError):
                preview(self.db, self.s, "abcd1234", self.now + timedelta(seconds=offset))
        for field, key, value in [("orders","has_more",True), ("account","at_cost",True),
                                  ("positions","as_of","2026-12-28T14:35:00Z")]:
            with patch.dict(self.s[field], {key:value}), self.assertRaises(ValueError):
                self.run_preview()
        with self.assertRaises(SystemExit), patch.dict("os.environ", {"MAKEFUN_BOT_DIR":str(self.db.parent)}):
            main.main()


if __name__ == "__main__":
    unittest.main()
