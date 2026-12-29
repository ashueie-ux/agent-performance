"""Commands for the scheduled jobs.

  python3 -m desk.run daily                 read the trading systems, update the findings and the page
  python3 -m desk.run note "TEXT"           the reviewer's short comment for the page
  python3 -m desk.run propose FILE          add a suggested change from a JSON file
  python3 -m desk.run decide ID approved|declined "THE OWNER'S WORDS"
  python3 -m desk.run done ID "WHAT CHANGED"
  python3 -m desk.run email weekly|fault    write out/email.json
"""
import json, os, sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from . import collect as C, email as E, findings as F, measure as M

STATE, DOCS, OUT = C.ROOT / "state", C.ROOT / "docs", C.ROOT / "out"
NEED = ("system", "kind", "title", "problem", "evidence", "change", "disproof", "rollback")


def read(path, default):
    return json.loads(path.read_text()) if path.exists() else default


def write(path, obj):
    path.parent.mkdir(exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, indent=1, ensure_ascii=False) + "\n")
    os.replace(tmp, path)


def now():
    return datetime.now(ZoneInfo("Asia/Kolkata"))


def due(at, holidays):
    """The latest session every system should have booked. Today counts from 9 PM, after all evening runs."""
    d = at.date() - timedelta(at.hour < 21)
    while d.weekday() > 4 or str(d) in holidays:
        d -= timedelta(1)
    return str(d)


def build(raw, sectors, cfg, history, expected):
    """Pure: records in, page data out. `history` maps a finding id to its first and last day and the number of sessions in a row."""
    index = next(s["index"] for s in raw if s["adapter"] == "darkhorse")
    window = max(next(b for b in s["books"] if b["default"])["start"] for s in raw)
    measured = {s["id"]: [M.book(b, index, window, cfg, s.get("gate")) for b in s["books"]] for s in raw}
    mains = [{**next(b for b in measured[s["id"]] if b["default"]), "system": s["id"]} for s in raw]
    latest = max(b["last_date"] for b in mains)
    found = F.find(raw, measured, index, sectors, cfg, expected)
    before = max((h["last"] for h in history.values()), default=None)  # the session of the previous run
    for f in found:
        h = history.get(f["id"])
        if h is None or h["last"] < before:  # new, or back after it had gone away
            h = history[f["id"]] = {"first": latest, "last": latest, "days": 1}
        elif h["last"] != latest:
            h.update(last=latest, days=h["days"] + 1)
        f.update(first=h["first"], days=h["days"])
    trades = sorted(({"system": s["id"], **{k: t[k] for k in ("date", "side", "symbol", "qty", "price", "reason", "pnl", "pnl_pct", "sub")}} for s in raw
                     for t in next(b for b in s["books"] if b["default"])["trades"]), key=lambda t: t["date"], reverse=True)[:60]
    first = min(m["start"] for m in mains)
    base = M.at(sorted(index.items()), first, None)
    return {"as_of": latest, "window": window, "gate": cfg["gate"], "common_cost": cfg["common_cost"], "rank": M.rank(mains, cfg),
            "index": [[d, round(v / base - 1, 6)] for d, v in sorted(index.items()) if first <= d <= latest],
            "systems": [{"id": s["id"], "name": s["name"], "style": s["style"], "repo": s["repo"], "commit": s["commit"], "gate": s.get("gate", cfg["gate"]), "backtest": s["backtest"], "books": measured[s["id"]],
                         "buys": len({o["symbol"] for o in s["buys"] if o["qty"]}), "buy_day": s["buy_day"]} for s in raw],
            "findings": found, "shared": F.overlap(raw), "trades": trades}


def daily():
    cfg = C.config()
    C.fetch(cfg["systems"])
    raw = [C.read(s) for s in cfg["systems"]]
    history = read(STATE / "history.json", {})
    page = build(raw, C.sectors(), cfg, history, due(now(), C.js(C.CACHE / "darkhorse", "config/holidays.json")["holidays"]))
    write(STATE / "history.json", history)
    page["built"] = now().strftime("%Y-%m-%dT%H:%M")
    page["note"] = read(STATE / "note.json", None)
    page["proposals"] = read(STATE / "proposals.json", [])
    log = read(STATE / "daily.json", [])
    row = {"date": page["as_of"], **{s["id"]: next(b["equity"] for b in s["books"] if b["default"]) for s in page["systems"]}}
    write(STATE / "daily.json", [r for r in log if r["date"] != row["date"]] + [row])
    render(page)
    bad = [f for f in page["findings"] if f["side"] == "bad" and f["area"] in ("running", "data")]
    print(f"BUILT to {page['as_of']}: {len(page['findings'])} findings, {len(bad)} faults")
    for f in bad:
        print(f"FAULT {f['system']} (session {f['days']} in a row): {f['title']}. {f['evidence']}")


def render(page=None):
    if page is None:
        page = read(DOCS / "data.json", None)
        page["note"], page["proposals"] = read(STATE / "note.json", None), read(STATE / "proposals.json", [])
    write(DOCS / "data.json", page)
    blob = json.dumps(page, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    (DOCS / "index.html").write_text((C.ROOT / "desk/dashboard.html").read_text().replace("/*DATA*/null", blob))


def propose(path):
    new, all_ = json.loads(Path(path).read_text()), read(STATE / "proposals.json", [])
    missing = [k for k in NEED if not str(new.get(k, "")).strip()]
    if missing:
        raise SystemExit(f"Missing: {', '.join(missing)}")
    ids = {s["id"]: s for s in C.config()["systems"]}
    who = new["system"] if isinstance(new["system"], list) else [new["system"]]
    if any(w not in ids for w in who) or new["kind"] not in ("trading rule", "maintenance"):
        raise SystemExit("Unknown system, or kind is not 'trading rule' or 'maintenance'")
    if new["kind"] == "trading rule":
        page = read(DOCS / "data.json", {"systems": []})
        for w in who:
            m = next((b for s in page["systems"] if s["id"] == w for b in s["books"] if b["default"]), None)
            if m is None or m["stage"] != "ready":
                g = ids[w].get("gate", C.config()["gate"])
                raise SystemExit(f"Refused: {ids[w]['name']} has not reached {g['sessions']} sessions and {g['closed_trades']} closed trades. No trading rule may be proposed yet.")
    pid = f"P{len(all_) + 1}"
    write(STATE / "proposals.json", all_ + [{"id": pid, "date": str(now().date()), "status": "waiting", **{k: new[k] for k in NEED}, "system": who}])
    render()
    print(f"{pid} added. It does nothing until the owner approves it.")


def change(pid, status, words):
    all_ = read(STATE / "proposals.json", [])
    p = next((p for p in all_ if p["id"] == pid), None)
    allowed = {"approved": ("waiting",), "declined": ("waiting", "approved"), "done": ("approved",)}
    if p is None or p["status"] not in allowed[status] or not words.strip():
        raise SystemExit(f"{pid}: cannot be marked {status}")
    p.update(status=status, **{f"{status}_on": str(now().date()), f"{status}_note": words})
    write(STATE / "proposals.json", all_)
    render()


def main(a):
    if a[:1] == ["daily"]:
        daily()
    elif a[:1] == ["note"] and len(a) == 2:
        write(STATE / "note.json", {"date": str(now().date()), "text": a[1]})
        render()
    elif a[:1] == ["propose"] and len(a) == 2:
        propose(a[1])
    elif a[:1] == ["decide"] and len(a) == 4 and a[2] in ("approved", "declined"):
        change(a[1], a[2], a[3])
    elif a[:1] == ["done"] and len(a) == 3:
        change(a[1], "done", a[2])
    elif a[:1] == ["email"] and a[1:] in (["weekly"], ["fault"]):
        mail = E.write(read(DOCS / "data.json", None), a[1])
        if mail is None:
            print("NO EMAIL NEEDED")
        else:
            write(OUT / "email.json", mail)
            print("EMAIL READY")
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
