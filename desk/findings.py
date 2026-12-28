"""What each system does right and wrong. Every finding is a fixed test on recorded numbers, with its evidence.

side: good, bad or watch. area: running, data, risk or trading. Trading findings need closed trades, so they start late on purpose.
"""
from collections import Counter
from datetime import date

from . import measure as M

pct = lambda v, n=1: f"{v * 100:+.{n}f}%"
share = lambda v: f"{v * 100:.0f}%"
rs = lambda v: ("-" if v < 0 else "") + "₹" + indian(abs(round(v)))


def indian(n):
    s = str(int(n))
    if len(s) <= 3:
        return s
    head, tail = s[:-3], s[-3:]
    parts = []
    while head:
        parts.insert(0, head[-2:])
        head = head[:-2]
    return ",".join(parts + [tail])


def nice(d):
    return f"{date.fromisoformat(d):%-d %b %Y}"


def plural(n, word):
    return f"{n} {word}{'' if n == 1 else 's'}"


def ledger_gap(b):
    """Difference between the reported value and one rebuilt from cash and holdings."""
    return b["equity"] - b["cash"] - sum(x["qty"] * x["last"] for x in b["positions"])


def running(s, latest, add):
    main = next(b for b in s["books"] if b["default"])
    behind = [b for b in s["books"] if not b["retired"] and b["last_date"] < latest]
    if behind:
        add("bad", "running", "behind", f"Behind: last booked {nice(main['last_date'])}", f"{nice(latest)} should be booked by now.", "state")
    else:
        add("good", "running", "current", f"Up to date to {nice(latest)}", "Every portfolio booked the latest session.", "state")
    broken = [k for k, j in s["jobs"].items() if isinstance(j, dict) and j.get("state") == "failed"]
    for k in broken:
        when = str(s["jobs"][k].get("finished") or s["jobs"][k].get("started") or "")
        add("bad", "running", f"job-{k}", f"The {k} run failed", f"Its own status page recorded the failure{' on ' + nice(when[:10]) if when else ''}.", "docs/agents.json")
    bad = [a for a in s["audit"] if a.get("result") != "ok" and (a.get("time_utc") or a.get("time") or "")[:10] >= latest]
    for a in bad[-3:]:
        add("bad", "running", f"audit-{a.get('command')}", f"The {a.get('command')} step did not finish cleanly", a.get("detail") or "No detail was recorded.", "state/audit.csv")
    for i, a in enumerate(s["alerts"][:5]):
        add("watch", "running", f"alert-{str(a)[:40]}", "The system raised an alert", str(a), "state")
    if s["control"].get("halt_buys") or s["control"].get("halt_all"):
        add("watch", "running", "halt", "Buying is switched off", s["control"].get("note") or "No reason was recorded.", "config/control.json")
    late = [t for t in main["trades"] if t["late"]]
    if late:
        add("bad", "running", "late", f"{plural(len(late), 'trade')} booked late", "A run was missed, so the orders were worked out after the fact.", "state/trades.csv")
    kinds = Counter(i.get("kind") for i in s["incidents"])
    for k, n in kinds.items():
        if n >= 2:
            add("bad", "running", f"incident-{k}", f"Same fault {n} times: {k}", "Logged by the system itself.", "state/incidents.csv")


def data(s, prices, index, add):
    gaps = [(b, ledger_gap(b)) for b in s["books"]]
    wrong = [(b, g) for b, g in gaps if abs(g) > 1]
    if wrong:
        for b, g in wrong:
            add("bad", "data", f"ledger-{b['id']}", f"{b['label']}: the books don't add up", f"Reported value differs from cash plus holdings by {rs(g)}.", "state")
    else:
        add("good", "data", "ledger", "The books add up", "Cash plus holdings, worked out again here, matches every portfolio's reported value.", "state")
    odd = sorted({(sym, day) for (kind, sym, day), v in prices.items() if len({round(p, 1) for p in v.values()}) > 1 and s["id"] in v and max(v.values()) / min(v.values()) - 1 > 0.002})
    for sym, day in odd[:5]:
        add("bad", "data", f"price-{sym}", f"{sym}: systems disagree on the price", f"Different prices recorded for {day}. One of them may have missed a split.", "state")
    diff = [d for d, v in s["index"].items() if d in index and abs(v / index[d] - 1) > 0.0005]
    if diff:
        add("bad", "data", "index", "Nifty 500 history differs", f"{plural(len(diff), 'day')} differ from Dark Horse's copy, the latest {max(diff)}.", "data/index.csv")


def risk(s, m, sectors, cfg, add):
    lim, eq = cfg["limits"], m["equity"]
    big = [h for h in m["held"] if h["value"] / eq > lim["stock"]]
    for h in big:
        add("bad", "risk", f"stock-{h['symbol']}", f"{h['symbol']} is {share(h['value'] / eq)} of the money", f"The warning level used here is {share(lim['stock'])}.", "state")
    by = Counter()
    for h in m["held"]:
        by[h["sector"] or sectors.get(h["symbol"]) or "Unknown sector"] += h["value"]
    n = len(m["held"])
    if by:
        k, v = by.most_common(1)[0]
        if n >= lim["sector_min_stocks"] and v / eq > lim["sector"] and k != "Unknown sector":
            add("bad", "risk", "sector", f"{k} is {share(v / eq)} of the money", f"The warning level used here is {share(lim['sector'])}.", "state")
        elif n >= 3 and len(by) == 1 and k != "Unknown sector":
            add("watch", "risk", "sector", f"All {n} stocks are in one sector", f"{k}, {share(v / eq)} of the money so far. They are likely to fall together.", "state")
    if m["fall"] >= lim["fall"]:
        add("bad", "risk", "fall", f"Worst fall so far is {share(m['fall'])}", f"Its published backtest had a worst fall of {share(s['backtest']['fall'])}.", "state/equity.csv")
    elif m["sessions"] >= 21:
        add("good", "risk", "fall", f"Falls kept small: {m['fall'] * 100:.1f}% at worst", f"Over {m['sessions']} sessions.", "state/equity.csv")


def trading(s, books, cfg, add):
    main, m = next(b for b in s["books"] if b["default"]), next(b for b in books if b["default"])
    if s["refused"]:
        names = {r["symbol"] for r in s["refused"]}
        gate = [r for r in s["refused"] if "breadth" in r["why"]]
        if gate and len({r["symbol"] for r in gate}) == len(names):
            a, b = gate[0]["why"].split("breadth ")[1].split(",")[0].split("/")
            up = share(int(a) / int(b))
            add("watch", "trading", "gate", f"Passed on {plural(len(names), 'signal')} in a weak market", f"Only {up} of its stocks are in an uptrend and its rule needs more than half. It keeps to its rules, but earns nothing while it waits.", "state/decisions.csv")
    if m["sessions"] >= 21 and m["invested"] < 0.2:
        add("watch", "trading", "idle", f"Only {share(m['invested'])} of the money is working", f"After {m['sessions']} sessions. Idle cash earns nothing in these tests.", "state/equity.csv")
    skips = Counter(k["reason"].split(":")[0] for k in main["skips"])
    for why, n in skips.most_common(1):
        if n >= 5:
            add("watch", "trading", f"skip-{why[:30]}", f"{n} planned trades dropped for one reason", why, "state/skips.csv")
    peers = [b for b in books if not b["default"] and not b["retired"]]
    twins = [b for b in peers if b["held"] and [(h["symbol"], h["qty"]) for h in b["held"]] == [(h["symbol"], h["qty"]) for h in m["held"]] and b["sessions"] == m["sessions"]]
    if peers and len(twins) == len(peers):
        add("watch", "trading", "twins", f"All {len(peers) + 1} portfolios hold the same stocks", "So comparing them says nothing yet about which rule is better.", "state")
    for b in peers:
        if min(b["sessions"], m["sessions"]) >= cfg["gate"]["sessions"] and b["start"] == m["start"]:
            better = b["ret"] > m["ret"] and b["fall"] <= m["fall"]
            if better:
                add("watch", "trading", f"peer-{b['id']}", f"{b['label']} is ahead of the main portfolio", f"{pct(b['ret'])} against {pct(m['ret'])}, and its worst fall is no larger. {b['why']}", "state/equity.csv")
    if m["closed"] < cfg["min_closed_for_strategy"]:
        return
    n = m["closed"]
    seen = f"{n} closed trades, {share(m['win_rate'])} won. " + (f"Average win {pct(m['avg_win'])}, " if m["avg_win"] is not None else "No wins, ") + (f"average loss {pct(m['avg_loss'])}." if m["avg_loss"] is not None else "no losses.")
    add("good" if m["avg_pnl"] > 0 else "bad", "trading", "expectancy", f"{'Makes' if m['avg_pnl'] > 0 else 'Loses'} {rs(abs(m['avg_pnl']))} on an average trade", seen, "state/trades.csv")
    earned = m["ret"] - (m["index_ret"] or 0)
    if m["sessions"] >= 21:
        add("good" if earned > 0 else "bad", "trading", "index", f"{'Ahead of' if earned > 0 else 'Behind'} the Nifty 500 by {abs(earned) * 100:.1f} points", f"{pct(m['ret'])} against {pct(m['index_ret'] or 0)} since {nice(m['start'])}.", "state/equity.csv")
    for key, word in (("reason", "Sales for"), ("sub", "Rule group")):
        g = {k: v for k, v in M.groups(main["trades"], key).items() if v["n"] >= 5}
        if len(g) < 2:
            continue
        lo, hi = min(g, key=lambda k: g[k]["pnl"]), max(g, key=lambda k: g[k]["pnl"])
        if g[lo]["pnl"] < 0:
            add("bad", "trading", f"{key}-worst", f"{word} “{lo}” cost {rs(-g[lo]['pnl'])}", f"Over {g[lo]['n']} trades, the weakest group.", "state/trades.csv")
        if g[hi]["pnl"] > 0:
            add("good", "trading", f"{key}-best", f"{word} “{hi}” earned {rs(g[hi]['pnl'])}", f"Over {g[hi]['n']} trades, the strongest group.", "state/trades.csv")
    before = m["realised"] + m["costs"]
    if before > 0 and m["costs"] / before > 1 / 3:
        add("bad", "trading", "costs", f"Costs eat {share(m['costs'] / before)} of the gains", f"{rs(m['costs'])} in assumed fees and slippage. Fewer, longer trades would help.", "state/trades.csv")


def price_table(raw):
    """(kind, symbol, date) -> {system: price}. The same stock on the same day must have one price everywhere."""
    out = {}
    for s in raw:
        for b in s["books"]:
            for t in b["trades"]:
                out.setdefault(("open", t["symbol"], t["date"]), {})[s["id"]] = t["price"]
            for x in b["positions"]:
                out.setdefault(("close", x["symbol"], b["last_date"]), {})[s["id"]] = x["last"]
    return out


def overlap(raw):
    """Stocks that two or more main portfolios hold or plan to buy next."""
    out = {}
    for s in raw:
        b = next(b for b in s["books"] if b["default"])
        for x in M.merge(b["positions"]):
            out.setdefault(x["symbol"], {})[s["id"]] = {"how": "holds", "value": round(x["value"])}
        for o in s["buys"]:
            if o["qty"] and s["id"] not in out.get(o["symbol"], {}):
                out.setdefault(o["symbol"], {})[s["id"]] = {"how": "plans to buy", "value": None}
    return [{"symbol": k, "in": v} for k, v in sorted(out.items(), key=lambda i: (-len(i[1]), i[0])) if len(v) > 1]


def find(raw, measured, index, sectors, cfg, due):
    latest = max(due, *(b["last_date"] for s in raw for b in s["books"]))
    prices, out = price_table(raw), []
    for s in raw:
        def add(side, area, key, title, evidence, path):
            out.append({"id": f"{s['id']}:{area}:{key}", "system": s["id"], "side": side, "area": area, "title": title, "evidence": evidence,
                        "source": f"https://github.com/{s['repo']}/tree/main/{path}"})
        books = measured[s["id"]]
        running(s, latest, add)
        data(s, prices, index, add)
        risk(s, next(b for b in books if b["default"]), sectors, cfg, add)
        trading(s, books, cfg, add)
    return out
