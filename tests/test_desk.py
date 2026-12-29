"""Run with python3 -m unittest. No network: records are made up here."""
import copy, json, tempfile, unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

from desk import collect as C, email as E, findings as F, measure as M, run as R

CFG = C.config()
DAYS = [f"2027-{m:02d}-{d:02d}" for m in range(1, 5) for d in range(1, 29)]
INDEX = {"2026-12-28": 100.0, **{d: 100 + i * .05 for i, d in enumerate(DAYS)}}


def book(equities, pnls=(), **k):
    days = DAYS[:len(equities)]
    trades = [{"date": days[-1], "side": "SELL", "symbol": f"S{i}", "qty": 10, "price": 100.0, "gross": 1000.0, "cost": 2.0, "reason": "stop" if p < 0 else "target",
               "entry_date": days[0], "pnl": p, "pnl_pct": p / 1000, "closed": True, "sub": "", "late": False} for i, p in enumerate(pnls)]
    return {"id": "X", "label": "X", "why": "", "default": True, "retired": False, "start": "2026-12-28", "capital": 1000.0, "equity": equities[-1], "cash": equities[-1],
            "last_date": days[-1], "cost_rate": .002, "curve": [{"date": d, "equity": e} for d, e in zip(days, equities)], "trades": trades, "positions": [], "skips": [], **k}


def system(i, b):
    return {**CFG["systems"][i], "books": [b], "buys": [], "buy_day": None, "jobs": {}, "alerts": [], "held_back": None, "commit": "abc", "control": {}, "audit": [], "incidents": [], "index": INDEX}


def page(books, history=None, due="2026-12-28"):
    return R.build([system(i, b) for i, b in enumerate(books)], {}, CFG, {} if history is None else history, due)


def titles(p, side, sys=None):
    return [f["title"] for f in p["findings"] if f["side"] == side and (sys is None or f["system"] == sys)]


class Desk(unittest.TestCase):
    def test_fall_is_from_the_peak(self):
        self.assertAlmostEqual(M.fall([100, 120, 90, 130]), .25)

    def test_equal_costs(self):
        b = M.book(book([1000.0], [5]), INDEX, "2026-12-28", CFG)
        self.assertAlmostEqual(b["ret_equal"], (1000 + 1000 * (.002 - .003)) / 1000 - 1)

    def test_nobody_is_ranked_early(self):
        self.assertEqual(page([book([1000, 1100])] * 4)["rank"], [])

    def test_rank_is_gain_over_worst_fall(self):
        steady = [1000 + i for i in range(80)]
        steady[40] = steady[39] * .99
        wild = [1000 + 2 * i for i in range(80)]
        wild[40] = wild[39] * .7
        p = page([book(wild, [5] * 30), book(steady, [5] * 30), book(steady, [5] * 5), book([1000])])
        self.assertEqual(p["rank"], ["darkhorse", "chartwallah"])  # the third has too few closed trades

    def test_books_that_do_not_add_up(self):
        p = page([book([1000], cash=900.0), *[book([1000])] * 3])
        self.assertIn("X: the books don't add up", titles(p, "bad", "chartwallah"))
        self.assertIn("The books add up", titles(p, "good", "ritu"))

    def test_missed_runs_are_seen_even_when_all_stop(self):
        p = page([book([1000])] * 4, due="2027-01-05")
        self.assertEqual(sum("Behind" in t for t in titles(p, "bad")), 4)

    def test_due_session_skips_weekends_holidays_and_early_hours(self):
        self.assertEqual(R.due(datetime(2027, 1, 4, 19), []), "2027-01-01")
        self.assertEqual(R.due(datetime(2027, 1, 4, 21), []), "2027-01-04")
        self.assertEqual(R.due(datetime(2027, 1, 26, 21), ["2027-01-26"]), "2027-01-25")

    def test_trading_is_judged_only_after_ten_closed_trades(self):
        few, many = page([book([1000], [-5] * 9)] * 4), page([book([1000], [-5] * 10)] * 4)
        self.assertFalse(any("average trade" in t for t in titles(few, "bad")))
        self.assertTrue(any(t.startswith("Loses") for t in titles(many, "bad")))

    def test_same_stock_same_day_two_prices(self):
        hold = lambda px: [{"symbol": "ABC", "qty": 1, "entry": 100.0, "last": px, "entry_date": DAYS[0], "sub": "", "sector": None, "selling": False}]
        a, b = book([1000], cash=900.0, positions=hold(100.0)), book([1000], cash=950.0, positions=hold(50.0))
        p = page([a, b, book([1000]), book([1000])])
        self.assertIn("ABC: systems disagree on the price", titles(p, "bad", "chartwallah"))
        self.assertEqual(p["shared"][0]["symbol"], "ABC")

    def test_repeat_days_are_counted_once_per_session(self):
        h = {}
        for _ in range(3):
            p = page([book([1000])] * 4, h)
        self.assertEqual({f["days"] for f in p["findings"]}, {1})

    def test_a_fault_that_returns_counts_as_new(self):
        h, days = {}, []
        for i, cash in enumerate((900.0, 900.0, 1000.0, 900.0), 1):
            p = page([book([1000] * i, cash=cash), *[book([1000] * i)] * 3], h)
            days += [f["days"] for f in p["findings"] if "add up" in f["title"] and f["side"] == "bad"]
        self.assertEqual(days, [1, 2, 1])

    def test_fault_email_goes_once(self):
        p = {**page([book([1000], cash=900.0), *[book([1000])] * 3]), "proposals": [], "note": None}
        self.assertIn("Chartwallah", E.write(p, "fault")["subject"])
        for f in p["findings"]:
            f["days"] = 2
        self.assertIsNone(E.write(p, "fault"))

    def test_rule_changes_are_refused_before_the_gate_and_need_approval(self):
        with tempfile.TemporaryDirectory() as t, mock.patch.object(R, "STATE", Path(t)), mock.patch.object(R, "DOCS", Path(t)), mock.patch.object(R, "render", lambda *a: None):
            R.write(Path(t) / "data.json", page([book([1000])] * 4))
            idea = {**{k: "x" for k in R.NEED}, "system": "ritu", "kind": "trading rule"}
            (Path(t) / "i.json").write_text(json.dumps(idea))
            with self.assertRaises(SystemExit):
                R.propose(Path(t) / "i.json")
            (Path(t) / "i.json").write_text(json.dumps({**idea, "kind": "maintenance"}))
            R.propose(Path(t) / "i.json")
            with self.assertRaises(SystemExit):
                R.change("P1", "done", "skipped the owner")
            R.change("P1", "approved", "yes")
            R.change("P1", "done", "applied")

    def test_a_longer_gate_of_its_own_is_respected(self):
        long, days = {**CFG["systems"][0], "gate": {"sessions": 90, "closed_trades": 30}}, book([1000 + i for i in range(80)], [5] * 30)
        self.assertEqual(M.book(days, INDEX, "2026-12-28", CFG)["stage"], "ready")
        self.assertEqual(M.book(days, INDEX, "2026-12-28", CFG, long["gate"])["stage"], "early")

    def test_prices_with_slippage_are_not_a_data_fault(self):
        def raw(i, price, **k):
            b = book([1000], [5])
            b["trades"][0]["price"] = price
            return {**system(i, b), **k}
        self.assertEqual(len(F.price_table([raw(0, 100.0), raw(1, 101.0)])[("open", "S0", DAYS[0])]), 2)
        self.assertEqual(len(F.price_table([raw(0, 100.0), raw(1, 101.0, fills_at_open=False)])[("open", "S0", DAYS[0])]), 1)

    def test_partial_sale_is_not_a_closed_trade(self):
        r = {"book": "B", "date": "2027-01-01", "side": "SELL", "symbol": "A", "qty": "2", "price": "10", "reason": "", "entry_date": "", "pnl": "", "pnl_pct": "", "closed": "0"}
        self.assertFalse(C.trades([r], "book", "B", .002, closed=lambda r: r["closed"] == "1")[0]["closed"])

    def test_sneha_half_sale_stays_open_until_the_rest_is_sold(self):
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            for k in ("config", "state", "docs"):
                (d / k).mkdir()
            hold = {"qty": 5, "paid": 1002.0, "got": 520.0, "entry": 100.0, "entry_date": "2027-01-01", "last": 110.0, "missing": 0}
            put = lambda f, x: (d / f).write_text(x if isinstance(x, str) else json.dumps(x))
            put("config/books.json", {"default": "main", "books": [{"id": "main", "label": "Leaders v2", "why": ""}]})
            put("config/sectors.csv", "symbol,sector,source\nAAA,Healthcare,x\n")
            put("state/ledger.json", {"last": "2027-02-01", "books": {"main": {"start_after": "2026-12-28", "capital": 1000000.0, "cash": 999450.0, "equity": 1000000.0, "positions": {"AAA": hold},
                                      "orders": {"decided": "2027-02-01", "exposure": 0.5, "sell": {"AAA": "weak"}, "buy": []}}}})
            head = "date,book,side,symbol,qty,price,value,fee,reason,signal,entry_date,entry,pnl,pnl_pct,late\n"
            put("state/trades.csv", head + "2027-01-01,main,BUY,AAA,10,100,1000,2,x,x,2027-01-01,100,,,0\n2027-01-11,main,SELL,AAA,5,104,520,2,Market brake,x,2027-01-01,100,,,0\n"
                                           "2027-01-11,main,SELL,BBB,5,104,520,2,weak,x,2027-01-01,100,18.0,0.036,0\n")
            put("state/equity.csv", "date,book,equity\n2027-02-01,main,1000000.0\n")
            put("state/plan.json", {"for": "2027-02-02", "books": {"main": {"sell": [], "buy": [{"symbol": "CCC", "qty": 3}]}}})
            books, buys, day, *_ = C.sneha(d, {"cost": .0025})
        b = books[0]
        self.assertEqual([x["closed"] for x in b["trades"]], [False, False, True])
        self.assertAlmostEqual(F.ledger_gap(b), 0)
        self.assertEqual((b["positions"][0]["sector"], b["positions"][0]["selling"], buys[0]["symbol"], day), ("Healthcare", True, "CCC", "2027-02-02"))


if __name__ == "__main__":
    unittest.main()
