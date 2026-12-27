"""The results page for a sponsor: #results/<token>. Totals only, never a question somebody typed.

Small numbers are hidden: a count under MIN shows as "fewer than 5", and when that would leave exactly one hidden number in
a list, the next smallest is hidden too (otherwise it could be worked out from the total). The link is a long random token;
the owner can end it at any moment, and it can end by itself on a date. #results/example shows invented numbers.

    save_results(agent_id, on, days, title)     owner (paid): make the link, change it, end it
    get_results(token, period)                  the page: "month", "last" or "all"
"""
import datetime as dt
import secrets as _secrets

import anvil.server
from anvil.tables import app_tables

from . import common as C
from . import Agents, Audit, Guard, Lifetime, Privacy
from .LiveFace import col

MIN = 5
PERIODS = ("month", "last", "all")
DAYS = (0, 30, 90, 365)


def view(a):
    r = col(a, "results", {})
    r = r if isinstance(r, dict) else {}
    ends = r.get("ends") or ""
    on = bool(col(a, "results_token")) and not (ends and ends < C.iso(C.now()))
    return {"on": on, "token": col(a, "results_token") if on else "", "ends": ends if on else "", "title": r.get("title") or "", "min": MIN}


@anvil.server.callable(require_user=True)
def save_results(agent_id, on, days=0, title=""):
    a, me, role = Agents.load_agent(agent_id, need=("owner",))
    if on and not Lifetime.unlocked(me):
        return dict(C.fail("The results page comes with lifetime access."), lifetime=True)
    old = view(a)
    days = int(days) if isinstance(days, (int, float)) and int(days) in DAYS else 0
    conf = {"title": C.text(title, 80), "ends": C.iso(C.now() + dt.timedelta(days=days)) if on and days else "", "made": C.iso(C.now())}
    try:
        a.update(results=conf, results_token=(old["token"] or _secrets.token_urlsafe(24)) if on else "")
    except Exception as e:  # noqa: BLE001  new columns
        print("save_results: %r" % (e,))
        return C.fail(Guard.NEEDS_UPDATE)
    if bool(on) != old["on"]:
        Audit.log(a, "results_link", C.name_of(me) + " (owner)", detail="A private results link was made." if on else "The results link was ended.")
    return C.ok(results=view(a))


def hide(cells):
    """[{"n": 12}] -> the same with "hidden" set where the number is small, plus one more if only one would be hidden."""
    small = [c for c in cells if c["n"] < MIN]
    if len(small) == 1 and len(cells) > 1:
        small.append(min((c for c in cells if c is not small[0]), key=lambda c: c["n"]))
    return [dict(c, n=None if any(c is s for s in small) else c["n"]) for c in cells]


def _bounds(period):
    now = C.now()
    first = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    if period == "month":
        return first, None
    if period == "last":
        return (first - dt.timedelta(days=1)).replace(day=1), first
    return None, None


def totals(rows, names, period):
    """The page's numbers from plain dicts {kind, answered, lang, topic, mode, when}."""
    lo, hi = _bounds(period)
    rs = [r for r in rows if (lo is None or r["when"] >= lo) and (hi is None or r["when"] < hi)]
    n = len(rs)
    out: dict = {"n": n if n >= MIN else None, "period": period, "min": MIN}
    if n < MIN:
        return out
    kinds = {"answered": 0, "person": 0, "declined": 0, "open": 0}
    for r in rs:
        kinds["answered" if r["answered"] else {"handover": "person", "refused": "declined"}.get(r["kind"], "open")] += 1
    out["how"] = hide([{"key": k, "n": v} for k, v in kinds.items()])
    ans = out["how"][0]["n"]
    out["rate"] = round(100 * ans / n) if ans is not None else None
    out["langs"] = hide([{"key": g, "n": len([r for r in rs if r["lang"] == g])} for g in ("en", "fr")])
    out["where"] = hide([{"key": k, "n": len([r for r in rs if (r["mode"] == "widget") == (k == "widget")])} for k in ("page", "widget")])
    by: dict = {}
    for r in rs:
        if r["answered"]:
            by[r["topic"]] = by.get(r["topic"], 0) + 1
    known = sorted(((names[t], c) for t, c in by.items() if t in names), key=lambda x: (-x[1], x[0]))
    cells = hide([{"label": label, "n": c} for label, c in known]) if known else []
    out["topics"] = [c for c in cells if c["n"] is not None][:15]
    out["small_topics"] = len([c for c in cells if c["n"] is None])
    return out


EXAMPLE_TOPICS = ["Where do I get the best smoked meat?", "Which bagel is better, St-Viateur or Fairmount?", "What is a good place for a first poutine?",
                  "Where can I eat after midnight?", "Do I need to book on a Saturday?"]


def _example():
    now, rows = C.now(), []
    plan = [(0, 61), (1, 44), (2, 31), (3, 22), (4, 9)]
    for t, n in plan:
        for i in range(n):
            rows.append({"kind": "answer", "answered": True, "lang": "fr" if i % 5 < 2 else "en", "topic": str(t), "mode": "widget" if i % 3 == 0 else "live", "when": now - dt.timedelta(minutes=i)})
    for kind, n in (("handover", 14), ("refused", 8), ("unknown", 19)):
        for i in range(n):
            rows.append({"kind": kind, "answered": False, "lang": "fr" if i % 3 == 0 else "en", "topic": "", "mode": "live", "when": now - dt.timedelta(minutes=i)})
    return rows


@anvil.server.callable
def get_results(token, period="month"):
    period = period if period in PERIODS else "month"
    if token == "example":
        d = totals(_example(), {str(i): t for i, t in enumerate(EXAMPLE_TOPICS)}, "all")
        return C.ok(results=dict(d, period=period, name="Mireille", title="Example numbers", example=True, made=C.iso(C.now()), keep=Privacy.USUAL))
    ended = C.fail("This results link has ended, or it was copied incompletely. Ask the person who sent it for a new one.")
    token = C.text(token, 80)
    if len(token) < 20:
        return ended
    try:
        a = app_tables.agents.get(results_token=token)
    except Exception as e:  # noqa: BLE001  the column is new: no link exists before the update
        print("get_results: %r" % (e,))
        return ended
    if a is None or not view(a)["on"] or not Lifetime.unlocked(a["owner"]):
        return ended
    Privacy.prune(a)
    from . import Compare
    names = {t.get_id(): t["question_en"] or t["question_fr"] or "" for t in app_tables.topics.search(agent=a, status="approved")}
    names.update({x.get("id"): x.get("question_en") or x.get("question_fr") or "" for x in Compare.stored(a, a["live_version"]).get("topics") or []})
    rows = [{"kind": col(r, "kind") or ("answer" if r["answered"] else "unknown"), "answered": bool(r["answered"]), "lang": r["lang"] or "en", "topic": r["topic_id"] or "",
             "mode": r["mode"], "when": Guard.aware(r["created"])} for m in ("live", "widget") for r in app_tables.asks.search(agent=a, mode=m)]
    return C.ok(results=dict(totals(rows, names, period), name=a["name"] or "Agent", title=view(a)["title"], example=False, made=C.iso(C.now()), keep=Privacy.keep_days(a)))
