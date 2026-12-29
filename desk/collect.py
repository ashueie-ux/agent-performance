"""Read the trading systems. Each adapter turns one repository's files into the same plain records. Nothing here writes to them."""
import csv, json, subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "cache"


def config():
    return json.loads((ROOT / "config/systems.json").read_text())


def fetch(systems):
    """Fresh shallow copies. Fails loudly: a stale copy must never pass for today's data."""
    CACHE.mkdir(exist_ok=True)
    for s in systems:
        d = CACHE / s["id"]
        run = lambda *a: subprocess.run(["git", *a], check=True, capture_output=True, text=True, timeout=300)
        if (d / ".git").exists():
            run("-C", str(d), "fetch", "-q", "--depth", "1", "origin", "main")
            run("-C", str(d), "reset", "-q", "--hard", "FETCH_HEAD")
        else:
            run("clone", "-q", "--depth", "1", f"https://github.com/{s['repo']}", str(d))


def js(d, name, default=None):
    f = d / name
    return json.loads(f.read_text()) if f.exists() else default


def rows(d, name):
    f = d / name
    if not f.exists():
        return []
    with open(f, newline="") as h:
        return list(csv.DictReader(h))


def num(v):
    return None if v in (None, "") else float(v)


def curve(eq, key, book):
    return [{"date": r["date"], "equity": float(r["equity"])} for r in eq if r[key] == book]


def trades(tr, key, book, cost, sub=None, closed=lambda r: r["side"] == "SELL"):
    out = []
    for r in tr:
        if r[key] != book:
            continue
        gross = float(r["qty"]) * float(r["price"])
        out.append({"date": r["date"], "side": r["side"], "symbol": r["symbol"], "qty": float(r["qty"]), "price": float(r["price"]), "gross": gross, "cost": gross * cost,
                    "reason": r.get("reason") or "", "entry_date": r.get("entry_date") or "", "pnl": num(r.get("pnl")), "pnl_pct": num(r.get("pnl_pct")),
                    "closed": closed(r), "sub": r.get(sub, "") if sub else "", "late": r.get("late") in ("1", "True")})
    return out


def pos(symbol, x, sub="", sector=None, selling=False):
    return {"symbol": symbol, "qty": x["qty"], "entry": x["entry"], "last": x.get("last", x["entry"]), "entry_date": x["entry_date"], "sub": sub, "sector": sector, "selling": bool(selling)}


def book(b, default, start, capital, s, cost, crv, trd, positions, skips, cash):
    return {"id": b["id"], "label": b.get("label", b["id"]), "why": b.get("why", ""), "default": default, "retired": bool(b.get("retired")), "start": start, "capital": capital,
            "equity": s["equity"], "cash": cash, "last_date": s.get("last_date") or start, "cost_rate": cost, "curve": crv, "trades": trd, "positions": positions, "skips": skips}


def d5(d, c):
    cfg, out = js(d, "config/settings.json"), []
    tr, eq, sk = rows(d, "state/trades.csv"), rows(d, "state/equity.csv"), rows(d, "state/skips.csv")
    for b in js(d, "config/books.json")["books"]:
        s = js(d, f"state/book-{b['id']}.json")
        if not s:
            continue
        ps = [pos(k, x, g, selling=x.get("exit")) for g, G in s["groups"].items() for k, x in G["positions"].items()]
        out.append(book(b, b["role"] == "champion", s["start"], cfg["capital"], s, cfg["cost_per_side"], curve(eq, "book", b["id"]),
                        trades(tr, "book", b["id"], cfg["cost_per_side"], "group"), ps, [r for r in sk if r["book"] == b["id"]], sum(G["cash"] for G in s["groups"].values())))
    plan = js(d, "state/plan.json", {})
    lead = next(b["id"] for b in out if b["default"])
    buys = [{"symbol": o["symbol"], "qty": o["qty"]} for o in plan.get("orders", {}).get(lead, []) if o["side"] == "BUY"]
    jobs = js(d, "docs/agents.json", {}).get("jobs", {})
    day = max((r["date"] for r in rows(d, "state/decisions.csv")), default=None)
    today = [r for r in rows(d, "state/decisions.csv") if r["date"] == day and r["book"] == lead]
    names, weak = {r["symbol"] for r in today}, [r for r in today if "breadth" in r["why"]]
    held_back = None
    if names and {r["symbol"] for r in weak} == names:
        up, counted = weak[0]["why"].split("breadth ")[1].split(",")[0].split("/")
        held_back = {"signals": len(names), "up": int(up) / int(counted), "need": .5, "source": "state/decisions.csv"}
    return out, buys, plan.get("for"), jobs, js(d, "docs/data.json", {}).get("alerts", []), held_back


def darkhorse(d, c):
    cfg, led, out = js(d, "config/books.json"), js(d, "state/ledger.json"), []
    tr, eq, sk = rows(d, "state/trades.csv"), rows(d, "state/equity.csv"), rows(d, "state/skips.csv")
    for b in cfg["books"]:
        s = led["books"].get(b["id"])
        if not s:
            continue
        ps = [pos(k, x, r, selling=x.get("reason")) for r, S in s["sleeves"].items() for k, x in S["positions"].items()]
        out.append(book(b, b["id"] == cfg["default"], b.get("start_after") or cfg["start_after"], cfg["capital"], {**s, "last_date": led["last"]}, b["fee"], curve(eq, "book", b["id"]),
                        trades(tr, "book", b["id"], b["fee"], "rule"), ps, [r for r in sk if r["book"] == b["id"]], s["cash"]))
    plan = js(d, "state/plan.json", {})
    a = js(d, "state/alerts.json", {})
    return out, plan.get("books", {}).get(cfg["default"], {}).get("buy", []), plan.get("for"), js(d, "docs/agents.json", {}).get("agents", {}), a.get("alerts", []) + a.get("warnings", []), None


def sudhir(d, c):
    cfg, out = js(d, "config/portfolios.json"), []
    tr, eq, sk = rows(d, "state/trades.csv"), rows(d, "state/equity.csv"), rows(d, "state/skips.csv")
    for b in cfg["portfolios"]:
        s = js(d, f"state/{b['id']}.json")
        if not s:
            continue
        ps = [pos(k, x, sector=x.get("sector"), selling=x.get("stop") or x.get("sector_due")) for k, x in s["positions"].items()]
        out.append(book({**b, "label": b["label"].replace(" (default)", "")}, b["id"] == cfg["default"], s["start"], cfg["capital"], s, c["cost"], curve(eq, "portfolio", b["id"]),
                        trades(tr, "portfolio", b["id"], c["cost"]), ps, [r for r in sk if r["portfolio"] == b["id"]], s["cash"]))
    plan = js(d, "state/plan.json", {})
    return out, plan.get("portfolios", {}).get(cfg["default"], {}).get("buy", []), plan.get("for"), js(d, "docs/agents.json", {}), js(d, "state/alerts.json", {}).get("alerts", []), None


def ritu(d, c):
    cfg, led, out = js(d, "config/books.json"), js(d, "state/ledger.json"), []
    tr, eq, sk = rows(d, "state/trades.csv"), rows(d, "state/equity.csv"), rows(d, "state/skips.csv")
    for b in cfg["books"]:
        s = led["books"].get(b["id"])
        if not s:
            continue
        ps = [pos(k, x, selling=x.get("queue")) for k, x in s["positions"].items()]
        out.append(book(b, b["id"] == cfg["default"], b.get("created", cfg["start_after"]), cfg["capital"], s, c["cost"], curve(eq, "book", b["id"]),
                        trades(tr, "book", b["id"], c["cost"], closed=lambda r: r["closed"] == "1"), ps, [r for r in sk if r["book"] == b["id"]], s["cash"]))
    plan = js(d, "state/plan.json", {})
    buys = plan.get("books", {}).get(cfg["default"], {})
    buys = buys.get("buy", []) if isinstance(buys, dict) else []
    return out, buys, plan.get("for"), js(d, "docs/agents.json", {}), js(d, "state/alerts.json", {}).get("alerts", []), None


def gurjar(d, c):
    """Fees are on each trade. Slippage is already inside its prices, so they differ a little from NSE's opening price."""
    cfg, led, out = js(d, "config/books.json"), js(d, "state/ledger.json"), []
    tr, eq, sk = rows(d, "state/trades.csv"), rows(d, "state/equity.csv"), rows(d, "state/skips.csv")
    for b in cfg["books"]:
        s = led["books"].get(b["id"])
        if not s:
            continue
        ps = [pos(k, x, selling=x.get("reason")) for k, x in s["positions"].items()]
        out.append(book(b, b["id"] == cfg["default"], b.get("start_after") or cfg["start_after"], cfg["capital"], {**s, "last_date": led["last"]}, c["cost"], curve(eq, "book", b["id"]),
                        trades(tr, "book", b["id"], c["cost"], closed=lambda r: r["closed"] == "1"), ps, [r for r in sk if r["book"] == b["id"]], s["cash"]))
    plan, a, sig = js(d, "state/plan.json", {}), js(d, "state/alerts.json", {}), js(d, "state/signals.json", {})
    main = next(b for b in cfg["books"] if b["id"] == cfg["default"])
    need = {**js(d, "config/rules.json")[main["rules"]], **main["overrides"]}["breadth"]
    held_back = {"signals": sig["signals"], "up": sig["breadth"], "need": need, "source": "state/signals.json"} if sig and sig["breadth"] < need else None
    return out, plan.get("books", {}).get(cfg["default"], {}).get("buy", []), plan.get("for"), js(d, "docs/agents.json", {}).get("agents", {}), a.get("alerts", []) + a.get("warnings", []), held_back


def sneha(d, c):
    """One sale can be split by the market brake. Only the sale that empties the holding carries a result, so only that one closes a trade."""
    cfg, led, out = js(d, "config/books.json"), js(d, "state/ledger.json"), []
    tr, eq, sk = rows(d, "state/trades.csv"), rows(d, "state/equity.csv"), rows(d, "state/skips.csv")
    sector = {r["symbol"]: r["sector"] for r in rows(d, "config/sectors.csv")}
    for b in cfg["books"]:
        s = led["books"].get(b["id"])
        if not s:
            continue
        leaving = (s["orders"] or {}).get("sell", {})
        ps = [pos(k, x, sector=sector.get(k), selling=k in leaving) for k, x in s["positions"].items()]
        out.append(book(b, b["id"] == cfg["default"], s["start_after"], s["capital"], {**s, "last_date": led["last"]}, c["cost"], curve(eq, "book", b["id"]),
                        trades(tr, "book", b["id"], c["cost"], closed=lambda r: r["side"] == "SELL" and r["pnl"] != ""), ps, [r for r in sk if r["book"] == b["id"]], s["cash"]))
    plan, a = js(d, "state/plan.json", {}), js(d, "state/alerts.json", {})
    return out, plan.get("books", {}).get(cfg["default"], {}).get("buy", []), plan.get("for"), js(d, "docs/agents.json", {}).get("agents", {}), a.get("alerts", []) + a.get("warnings", []), None


ADAPTERS = {"d5": d5, "darkhorse": darkhorse, "sudhir": sudhir, "ritu": ritu, "gurjar": gurjar, "sneha": sneha}


def read(c, base=CACHE):
    d = Path(base) / c["id"]
    books, buys, buy_day, jobs, alerts, held_back = ADAPTERS[c["adapter"]](d, c)
    if sum(b["default"] for b in books) != 1:
        raise SystemExit(f"{c['name']}: expected one main portfolio, found {sum(b['default'] for b in books)}")
    git = subprocess.run(["git", "-C", str(d), "log", "-1", "--format=%h %cI"], capture_output=True, text=True).stdout.split()
    return {**c, "books": books, "buys": buys, "buy_day": buy_day, "jobs": jobs, "alerts": alerts, "held_back": held_back, "commit": git[0] if git else "",
            "control": js(d, "config/control.json", {}), "audit": rows(d, "state/audit.csv"), "incidents": rows(d, "state/incidents.csv"),
            "index": {r["date"]: float(r["nifty500"]) for r in rows(d, "data/index.csv") if r["nifty500"]}}


def sectors(base=CACHE):
    return {r["symbol"]: r["sector"] for r in rows(Path(base) / "darkhorse", "config/sectors.csv")}
