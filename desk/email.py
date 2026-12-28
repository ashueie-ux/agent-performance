"""The two emails: a Saturday summary, and a same-evening warning when a run or the numbers fail."""
from html import escape

from .findings import nice, pct

URL = "https://ashueie-ux.github.io/agent-performance/"


def write(d, kind):
    names = {s["id"]: s["name"] for s in d["systems"]}
    line = lambda f: f"<li><b>{escape(names[f['system']])}:</b> {escape(f['title'])}. {escape(f['evidence'])}</li>"
    broken = [f for f in d["findings"] if f["side"] == "bad" and f["area"] in ("running", "data")]
    if kind == "fault":
        fresh = [f for f in broken if f["days"] == 1]  # once per fault, not every evening
        if not fresh:
            return None
        body = f"<p>Something needs a look after the {nice(d['as_of'])} session.</p><ul>{''.join(map(line, fresh))}</ul>"
        subject = f"Agent performance: {names[fresh[0]['system']]} needs a look" if len({f["system"] for f in fresh}) == 1 else "Agent performance: some agents need a look"
    else:
        head = "".join(f"<th align='left' style='padding:6px 14px 6px 0'>{h}</th>" for h in ("Agent", "Gain", "Nifty 500", "Worst fall", "Closed trades"))
        rows = ""
        for s in d["systems"]:
            b = next(b for b in s["books"] if b["default"])
            cells = (escape(s["name"]), pct(b["ret"], 2), pct(b["index_ret"] or 0, 2), f"{b['fall'] * 100:.1f}%", b["closed"])
            rows += "<tr>" + "".join(f"<td style='padding:6px 14px 6px 0;border-top:1px solid #ccc'>{c}</td>" for c in cells) + "</tr>"
        part = lambda title, side: (lambda fs: f"<h3>{title}</h3><ul>{''.join(map(line, fs))}</ul>" if fs else "")([f for f in d["findings"] if f["side"] == side])
        wait = [p for p in d["proposals"] if p["status"] == "waiting"]
        ask = "".join(f"<li><b>{p['id']}. {escape(p['title'])}</b><br>{escape(p['change'])}</li>" for p in wait)
        note = f"<p>{escape(d['note']['text'])}</p>" if d.get("note") else ""
        body = (f"{note}<table style='border-collapse:collapse'><tr>{head}</tr>{rows}</table>" + part("Going wrong", "bad") + part("Worth watching", "watch")
                + (f"<h3>Waiting for your yes or no</h3><ul>{ask}</ul><p>Answer in the Agentic Performance project, for example “approve {wait[0]['id']}”.</p>" if wait else ""))
        subject = f"Agent performance: week to {nice(d['as_of'])}" + (f", {len(wait)} to approve" if wait else "")
    return {"subject": subject, "htmlBody": f"<div style='font:15px/1.5 sans-serif;color:#16191c'>{body}<p><a href='{URL}'>Open the dashboard</a></p><p style='color:#666'>Paper trading only. Not investment advice.</p></div>"}
