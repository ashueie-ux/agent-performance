"""Plain arithmetic on the collected records. No language model has any say in here."""
from collections import defaultdict


def fall(values):
    peak, worst = values[0], 0.0
    for v in values:
        peak = max(peak, v)
        worst = max(worst, 1 - v / peak)
    return worst


def at(series, day, default):
    """Last value on or before `day`."""
    got = [v for d, v in series if d <= day]
    return got[-1] if got else default


def merge(positions):
    """One row per stock: several rules of one portfolio can hold the same stock."""
    out = {}
    for x in positions:
        m = out.setdefault(x["symbol"], {"symbol": x["symbol"], "qty": 0, "cost": 0.0, "value": 0.0, "since": x["entry_date"], "sector": x["sector"], "last": x["last"], "selling": False})
        m["qty"] += x["qty"]
        m["cost"] += x["qty"] * x["entry"]
        m["value"] += x["qty"] * x["last"]
        m["since"] = min(m["since"], x["entry_date"])
        m["selling"] |= x["selling"]
    return sorted(out.values(), key=lambda m: -m["value"])


def book(b, index, window, cfg):
    cap, eq = b["capital"], b["equity"]
    path = [(p["date"], p["equity"]) for p in b["curve"]]
    values = [cap, *(v for _, v in path)]
    base = at(sorted(index.items()), b["start"], None)
    now = at(sorted(index.items()), b["last_date"], None)
    closed = [t for t in b["trades"] if t["closed"] and t["pnl"] is not None]
    wins, losses = [t for t in closed if t["pnl"] > 0], [t for t in closed if t["pnl"] <= 0]
    avg = lambda a, k: sum(t[k] for t in a) / len(a) if a else None
    gross = sum(t["gross"] for t in b["trades"])
    # what the result would be if every system paid the same cost per rupee traded
    equal = eq + gross * (b["cost_rate"] - cfg["common_cost"])
    start_eq = at(path, window, cap)
    shared = [start_eq, *(v for d, v in path if d > window)]
    g, f = shared[-1] / start_eq - 1, fall(shared)
    sessions = len(path)
    gate = cfg["gate"]
    ready = sessions >= gate["sessions"] and len(closed) >= gate["closed_trades"]
    held = merge(b["positions"])
    return {"id": b["id"], "label": b["label"], "why": b["why"], "default": b["default"], "retired": b["retired"], "start": b["start"], "last_date": b["last_date"],
            "equity": round(eq, 2), "capital": cap, "ret": eq / cap - 1, "ret_equal": equal / cap - 1, "cost_rate": b["cost_rate"], "costs": round(sum(t["cost"] for t in b["trades"]), 2),
            "index_ret": now / base - 1 if base and now else None, "fall": fall(values), "invested": 1 - b["cash"] / eq,
            "sessions": sessions, "closed": len(closed), "win_rate": len(wins) / len(closed) if closed else None, "avg_win": avg(wins, "pnl_pct"), "avg_loss": avg(losses, "pnl_pct"),
            "avg_pnl": avg(closed, "pnl"), "realised": sum(t["pnl"] for t in closed), "unrealised": sum(m["value"] - m["cost"] for m in held),
            "window": {"ret": g, "fall": f, "sessions": len(shared) - 1, "score": g / f if f > 0 else None}, "stage": "ready" if ready else "early",
            "curve": [[b["start"], 0.0], *([d, round(v / cap - 1, 6)] for d, v in path)], "held": held}


def rank(mains, cfg):
    """Order by gain per unit of worst fall, over the dates all systems share. Nobody is ranked before the evidence gate."""
    ok = [m for m in mains if m["window"]["sessions"] >= cfg["gate"]["sessions"] and m["closed"] >= cfg["gate"]["closed_trades"] and m["window"]["score"] is not None]
    if len(ok) < 2:
        return []
    return [m["system"] for m in sorted(ok, key=lambda m: -m["window"]["score"])]


def groups(trades, key):
    out = defaultdict(list)
    for t in trades:
        if t["closed"] and t["pnl"] is not None and t[key]:
            out[t[key]].append(t["pnl"])
    return {k: {"n": len(v), "pnl": sum(v), "avg": sum(v) / len(v)} for k, v in out.items()}
