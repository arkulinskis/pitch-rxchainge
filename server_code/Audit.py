"""Trust: the approval audit trail (who did what to which answer, and when) and the coverage report (how much of
what people ask the agent can answer, and which themes it can't).

    log(agent, action, actor, topic=None, detail="", version=None)   one event; never breaks the action it records
    get_trust(agent_id)       the Trust tab: coverage + the audit trail (owner, expert, demo viewer, admin)
    topic_history(topic_id)   one topic's events, for the topic editor
    resolve_gaps(agent_id, ids)  close every question in a coverage cluster (after writing a topic for it)

The audit table is new (2026-11-20): until the user accepts the Schema Mismatch, log() quietly skips and the Trust tab
says the trail starts once the table exists.
"""
import anvil.server
from anvil.tables import TransactionConflict, app_tables
import anvil.tables as tables

from . import common as C
from . import Agents, Engine, Guard
from .LiveFace import col

ACTIONS = {
    "agent_created": "Agent created", "created": "Topic created", "edited": "Topic edited", "reopened": "Approved topic edited: back to draft",
    "submitted": "Sent to the expert", "approved": "Approved", "changes": "Changes asked", "deleted": "Topic deleted",
    "published": "Version published", "rollback": "Older version made live", "unpublished": "Taken offline",
    "expert": "Expert changed", "source_added": "Source added", "source_removed": "Source removed",
    "escalated": "Passed to the expert by the agent",
    "first_approved": "First approval", "renewed": "Checked again: still true", "withdrawn": "Stopped on the public page",
    "widget": "Website widget changed", "reviewer": "Compliance reviewer changed",
    "blocked": "Blocked by compliance", "unblocked": "Compliance block lifted", "commented": "Compliance comment",
    "no_objection": "Compliance: no objection", "contact": "Contact person changed", "say_as": "Pronunciation changed",
    "results_link": "Results link changed", "redteam": "Trick questions run", "interview": "Interview answer kept as a draft",
    "keep_days": "How long questions are kept",
}
KINDS = {"review": ("submitted", "approved", "changes", "reopened", "escalated", "first_approved", "renewed", "withdrawn",
                    "blocked", "unblocked", "commented", "no_objection"),
         "content": ("agent_created", "created", "edited", "deleted", "source_added", "source_removed", "interview", "say_as"),
         "publish": ("published", "rollback", "unpublished", "expert", "widget", "reviewer", "contact", "results_link",
                     "redteam", "keep_days")}


def _table():
    return getattr(app_tables, "audit", None)


def topic_label(t):
    if t is None:
        return ""
    try:
        return (t["question_en"] or t["question_fr"] or "")[:160]
    except TransactionConflict:
        raise
    except Exception:
        return ""


def log(agent, action, actor, topic=None, detail="", version=None, when=None, demo=None):
    """Record one event. Any problem (table not accepted yet) is swallowed: the trail must never block the work."""
    tb = _table()
    if tb is None or agent is None:
        return
    try:
        tb.add_row(agent=agent, topic_id=topic.get_id() if topic is not None else "", topic=topic_label(topic),
                   action=action, actor=C.text(actor, 80) if isinstance(actor, str) else C.name_of(actor),
                   detail=C.text(detail, 400, multiline=True), version=version, when=when or C.now(),
                   is_demo=bool(agent["is_demo"]) if demo is None else bool(demo))
    except TransactionConflict:
        raise  # inside a transaction: let it run again instead of losing the save
    except Exception as e:  # noqa: BLE001  the audit row is a record, not a gate
        print("audit log skipped: %s" % e)


def event_dict(r):
    a = r["action"] or ""
    return {"id": r.get_id(), "action": a, "label": ACTIONS.get(a, a.replace("_", " ").capitalize()),
            "kind": next((k for k, acts in KINDS.items() if a in acts), "content"), "topic": r["topic"] or "",
            "topic_id": r["topic_id"] or "", "actor": r["actor"] or "", "detail": r["detail"] or "",
            "version": r["version"] or 0, "when": C.iso(r["when"])}


def events_for(agent, limit=300):
    tb = _table()
    if tb is None:
        return None
    try:
        rows = tb.search(tables.order_by("when", ascending=False), agent=agent)
        return [event_dict(r) for r in rows[:limit]]
    except Exception as e:  # noqa: BLE001  shown as "trail not ready", so make the real cause findable
        print("audit events_for failed: %r" % (e,))
        return None


# ---------------------------------------------------------------- coverage
def coverage(a):
    from . import Inbox, Privacy
    live = Privacy.visitor_rows(a)   # refusals and questions handed to a person are counted on the results page
    asked = len(live)
    unanswered = [q for q in live if not q["answered"]]
    rate = round(100 * (asked - len(unanswered)) / asked) if asked else 0
    miss = 100 - rate if asked else 0
    verdict = ("none" if not asked else "good" if miss < 10 else "ok" if miss <= 20 else "gaps")
    by_lang = {"en": {"asked": 0, "missed": 0}, "fr": {"asked": 0, "missed": 0}}
    for q in live:
        L = by_lang.get(q["lang"] or "en", by_lang["en"])
        L["asked"] += 1
        L["missed"] += 0 if q["answered"] else 1
    open_gaps = sorted([q for q in app_tables.asks.search(agent=a, answered=False, resolved=False) if q["question"]],
                       key=lambda q: q["created"] or C.now(), reverse=True)
    topics = list(app_tables.topics.search(agent=a))
    approved = [t for t in topics if t["status"] == "approved"]
    live_ids: set = set()
    if a["live_version"]:
        v = app_tables.versions.get(agent=a, number=a["live_version"])
        live_ids = set(x.get("id") for x in ((v["snapshot"] or {}).get("topics") or [])) if v else set()
    return {"asked": asked, "answered": asked - len(unanswered), "rate": rate, "missed": miss, "verdict": verdict,
            "by_lang": by_lang, "open": len(open_gaps), "clusters": Inbox.groups(open_gaps)[:12],
            "topics": len(topics), "approved": len(approved),
            "missing_fr": len([t for t in topics if not (t["question_fr"] and t["answer_fr"])]),
            "unpublished": len([t for t in approved if t.get_id() not in live_ids]),
            "waiting": len([t for t in topics if t["status"] in ("in_review", "second_review")]),
            "due": len([t for t in approved if Guard.due(col(t, "review_by", None))])}


@anvil.server.callable(require_user=True)
def get_trust(agent_id):
    a, me, role = Agents.load_agent(agent_id)
    ev = events_for(a)
    return {"coverage": coverage(a), "events": ev or [], "trail_ready": ev is not None,
            "can_edit": Agents.can_edit(role), "name": a["name"] or "Agent"}


@anvil.server.callable(require_user=True)
def topic_history(topic_id):
    me = C.require_user()
    t = C.row_by_id(app_tables.topics, topic_id)
    if t is None:
        return {"events": []}
    if Agents.role_of(t["agent"], me) not in ("owner", "expert", "second", "reviewer", "viewer", "admin"):
        raise anvil.server.PermissionDenied("You don't have access to that topic.")
    tb = _table()
    if tb is None:
        return {"events": []}
    try:
        rows = tb.search(tables.order_by("when", ascending=False), agent=t["agent"], topic_id=topic_id)
        return {"events": [event_dict(r) for r in rows[:40]]}
    except Exception as e:  # noqa: BLE001
        print("audit topic_history failed: %r" % (e,))
        return {"events": [], "error": "The history could not be loaded just now."}


@anvil.server.callable(require_user=True)
def resolve_gaps(agent_id, ids):
    a, me, role = Agents.load_agent(agent_id, need=("owner", "expert"))
    n = 0
    for i in (ids if isinstance(ids, list) else [])[:100]:
        q = C.row_by_id(app_tables.asks, i) if isinstance(i, str) else None
        if q is not None and q["agent"] == a and not q["resolved"]:
            q["resolved"] = True
            n += 1
    return C.ok(resolved=n)
