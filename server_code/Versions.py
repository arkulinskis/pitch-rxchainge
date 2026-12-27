"""Versions: publishing freezes the approved topics into a numbered snapshot; the public agent always answers from
the live snapshot, minus the answers whose approval was withdrawn or ran out since (Guard.speakable). Rolling back =
making an older snapshot live again (nothing is deleted), under the same rule.

    candidate(agent)   everything that is approved right now (what Publish would freeze), before the Guard
    publish(...)       runs the test questions first: when one breaks, nothing is published until the owner says so
"""
import hashlib
import json

import anvil.server
from anvil.tables import app_tables
import anvil.tables as tables

from . import common as C
from . import Agents, Audit, Guard
from .LiveFace import col


def _topic(t, by=None, at=None):
    return {"id": t.get_id(), "question_en": t["question_en"] or "", "question_fr": t["question_fr"] or "",
            "answer_en": t["answer_en"] or "", "answer_fr": t["answer_fr"] or "", "keywords": t["keywords"] or "",
            "approved_by": by or t["approved_by"] or "", "approved_at": at or C.iso(t["approved_at"]),
            "review_by": C.iso(col(t, "review_by", None)), "fp": Guard.fingerprint(t.get_id(), t),
            "used": list(t["used"] or [])}


def candidate(a, led=None):
    """The approved topics and the agent's identity. A topic whose approval is being renewed (the first of two
    approvers signed again) keeps the approval it already had, as long as that one still stands."""
    led = Guard.ledger(a) if led is None else led
    live = None
    tops = []
    for t in app_tables.topics.search(tables.order_by("position"), agent=a):
        if t["status"] == "approved":
            tops.append(_topic(t))
        elif t["status"] == "second_review":
            fp = Guard.fingerprint(t.get_id(), t)
            if live is None:
                v = app_tables.versions.get(agent=a, number=a["live_version"]) if a["live_version"] else None
                live = {Guard.snap_fp(x): x for x in ((v["snapshot"] or {}).get("topics") or [])} if v else {}
            if led.get(fp, {}).get("kind") == "approved":
                tops.append(_topic(t, by=led[fp]["by"], at=(live.get(fp) or {}).get("approved_at")))
            elif fp in live and not led.get(fp, {}).get("kind"):
                tops.append(live[fp])
    return {"name": a["name"] or "", "tagline_en": a["tagline_en"] or "", "tagline_fr": a["tagline_fr"] or "",
            "greeting_en": a["greeting_en"] or "", "greeting_fr": a["greeting_fr"] or "", "face": a["face"] or {},
            "tone": a["tone"] or "warm", "refuse": list(a["refuse"] or []), "expert_name": a["expert_name"] or "",
            "expert_title": a["expert_title"] or "", "say_as": list(col(a, "say_as", []) or []), "topics": tops}


def snapshot(a):
    """What Publish freezes: approved topics whose approval stands today."""
    s = Guard.speakable(a, candidate(a))
    s.pop("held", None)
    s.pop("contact", None)
    return s


def mark(snap):
    """A short fingerprint of a whole snapshot, to notice that something changed while a dialog was open."""
    body = {k: v for k, v in snap.items() if k not in ("held", "tests", "contact")}
    return hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:20]


def version_list(a):
    live = a["live_version"] or 0
    return [{"number": v["number"], "note": v["note"] or "", "by": v["published_by"] or "",
             "when": C.iso(v["published_at"]), "topics": len((v["snapshot"] or {}).get("topics") or []),
             "tests": (v["snapshot"] or {}).get("tests"), "live": v["number"] == live}
            for v in app_tables.versions.search(tables.order_by("number", ascending=False), agent=a)]


@anvil.server.callable(require_user=True)
@C.transaction
def publish(agent_id, note="", seen="", accept=False):
    """seen = compare_versions()["mark"]: publish exactly what the owner looked at. accept=True: publish although test
    questions break (recorded in the audit trail)."""
    from . import Checks
    a, me, role = Agents.load_agent(agent_id, need=("owner",))
    snap = snapshot(a)
    if len(snap["topics"]) < 1:
        return C.fail("Approve at least one topic before publishing: the public agent only says approved answers.")
    if not (a["greeting_en"] and a["name"]):
        return C.fail("Add a name and an English greeting on the Overview tab first.")
    if seen and seen != mark(snap):
        return dict(C.fail("Something changed since you opened this. Look at the new list of changes, then publish."), stale=True)
    tests = Checks.brief(Checks.run(a, snap))
    if tests["broken"] and not accept:
        return dict(C.fail("%d of %d test questions would break, so nothing was published." % (
            len(tests["broken"]), tests["total"])), tests=tests)
    snap["tests"] = {"total": tests["total"], "passed": tests["passed"]}
    n = max([v["number"] for v in app_tables.versions.search(agent=a)] or [0]) + 1
    note = C.text(note, 140) or "Version %d" % n
    app_tables.versions.add_row(agent=a, number=n, note=note, snapshot=snap,
                                published_by=C.name_of(me), published_at=C.now(), is_demo=False)
    a.update(live_version=n, status="live", updated=C.now())
    extra = ""
    if tests["total"]:
        extra = ", %d of %d test questions passed" % (tests["passed"], tests["total"])
        if tests["broken"]:
            extra += ". Published anyway, broken: " + "; ".join(b["question"] for b in tests["broken"][:5])
    Audit.log(a, "published", C.name_of(me) + " (owner)",
              detail="%s: %d approved topics%s" % (note, len(snap["topics"]), extra), version=n)
    return C.ok(number=n, versions=version_list(a), slug=a["slug"])


@anvil.server.callable(require_user=True)
@C.transaction
def rollback(agent_id, number):
    a, me, role = Agents.load_agent(agent_id, need=("owner",))
    v = app_tables.versions.get(agent=a, number=number) if isinstance(number, (int, float)) else None
    if v is None:
        return C.fail("That version doesn't exist.")
    now = Guard.speakable(a, v["snapshot"] or {}, version=v["number"])
    a.update(live_version=v["number"], status="live", updated=C.now())
    quiet = len(now["held"])
    Audit.log(a, "rollback", C.name_of(me) + " (owner)", version=v["number"],
              detail="Version %d is live again.%s" % (v["number"], " Silent in it: %d withdrawn, blocked or outdated." % quiet if quiet else ""))
    return C.ok(versions=version_list(a), silent=quiet)


@anvil.server.callable(require_user=True)
def unpublish(agent_id):
    a, me, role = Agents.load_agent(agent_id, need=("owner",))
    a.update(live_version=0, status="draft", updated=C.now())
    Audit.log(a, "unpublished", C.name_of(me) + " (owner)", detail="The public page stopped answering.")
    return C.ok(versions=version_list(a))
