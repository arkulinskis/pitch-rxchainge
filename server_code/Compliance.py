"""The compliance reviewer: a separate seat from the expert and the second approver. They read everything, and can object.
They can't approve, edit or publish.

    set_reviewer(agent_id, name, email, title)      owner (paid)
    compliance_block(topic_id, fp, reason, stop)    stop=True: nobody hears these words any more, from this moment, in any
                                                    version. stop=False: the live version may finish, the next can't have them
    compliance_unblock / compliance_note            lift the block; a comment, or "no objection"
    queue(me)                                       what they haven't looked at yet (Review page)
A block is for exact words (Guard.fingerprint). Nobody else can lift it, not even by approving again; the way out is other
words, or the reviewer. When the owner removes the reviewer, blocks stay. Reasons are for the team, never for visitors.
"""
import re

import anvil.server
from anvil.tables import app_tables
import anvil.tables as tables

from . import common as C
from . import Agents, Audit, Guard, Lifetime
from .LiveFace import col


def reviewer_of(a):
    email = (col(a, "reviewer_email") or "").lower()
    return {"name": col(a, "reviewer_name"), "email": email, "title": col(a, "reviewer_title")} if email else None


@anvil.server.callable(require_user=True)
def set_reviewer(agent_id, name, email, title=""):
    a, me, role = Agents.load_agent(agent_id, need=("owner",))
    name, email = C.text(name, 60), C.text(email, 120).lower()
    who = C.name_of(me) + " (owner)"
    if not email:
        a.update(reviewer_name="", reviewer_email="", reviewer_title="", updated=C.now())
        Audit.log(a, "reviewer", who, detail="Compliance reviewer removed. Blocks they set stay until the words change.")
        return C.ok(agent=Agents.agent_full(a, role))
    if not Lifetime.unlocked(me):
        return dict(C.fail("A compliance reviewer comes with lifetime access."), lifetime=True)
    if not Guard.ready():
        return C.fail(Guard.NEEDS_UPDATE)
    if len(name) < 2:
        return C.fail("Add the reviewer's name (at least 2 characters).")
    if not re.match(r"^[^@\s]+@[^@\s]+\.[a-z]{2,}$", email):
        return C.fail("That email doesn't look right. Check it and try again.")
    if email in ((a["owner"]["email"] or "").lower(), (a["expert_email"] or "").lower(), (col(a, "second_email") or "").lower()):
        return C.fail("The reviewer must be somebody else: not you, the expert or the second approver.")
    try:
        a.update(reviewer_name=name, reviewer_email=email, reviewer_title=C.text(title, 80), updated=C.now())
    except Exception as e:  # noqa: BLE001  new columns
        print("set_reviewer: %r" % (e,))
        return C.fail(Guard.NEEDS_UPDATE)
    Audit.log(a, "reviewer", who, detail="%s added as compliance reviewer: can comment and block, can't approve or edit." % name)
    return C.ok(agent=Agents.agent_full(a, role))


def _mine(topic_id, fp):
    """(topic row, agent, name in the trail, the live words' fingerprint). Only this agent's reviewer gets in."""
    me = C.require_user()
    t = C.row_by_id(app_tables.topics, topic_id)
    a = t["agent"] if t is not None else None
    if a is None or Agents.role_of(a, me) != "reviewer":
        raise anvil.server.PermissionDenied("Only this agent's compliance reviewer can do that.")
    live = _live_words(a, topic_id)
    return t, a, "%s (compliance)" % (col(a, "reviewer_name") or C.name_of(me)), Guard.snap_fp(live) if live else ""


def _live_words(a, topic_id):
    v = app_tables.versions.get(agent=a, number=a["live_version"]) if a["live_version"] else None
    return next((x for x in ((v["snapshot"] or {}).get("topics") or []) if x.get("id") == topic_id), None) if v else None


OTHER = "The words changed while you were reading. Look at the new ones before you decide."


@anvil.server.callable(require_user=True)
@C.transaction
def compliance_block(topic_id, fp, reason, stop=False):
    t, a, who, live = _mine(topic_id, fp)
    reason = C.text(reason, 400, multiline=True)
    if fp not in (live, Guard.fingerprint(topic_id, t)):
        return dict(C.fail(OTHER), stale=True)
    if len(reason) < 5:
        return C.fail("Give the reason, so the writer knows what to change.")
    heard = fp == live
    Guard.sign(a, topic_id, fp, "blocked", who, "reviewer", note=reason, stop=bool(stop), version=int(a["live_version"] or 0) if heard else 0)
    Audit.log(a, "blocked", who, t, reason + ("\nStopped at once: nobody hears these words any more." if stop and heard else
              "\nThe live version may still say them, no new version can." if heard else "\nThese words can't be published."))
    a["updated"] = C.now()
    return C.ok(stopped=bool(stop and heard), live=heard)


@anvil.server.callable(require_user=True)
@C.transaction
def compliance_unblock(topic_id, fp, note=""):
    t, a, who, live = _mine(topic_id, fp)
    e = Guard.ledger(a).get(fp) if isinstance(fp, str) else None
    if not e or not e["block"]:
        return C.fail("There is no block on these words.")
    note = C.text(note, 400, multiline=True)
    Guard.sign(a, topic_id, fp, "unblocked", who, "reviewer", note=note)
    Audit.log(a, "unblocked", who, t, note or "The block is lifted. Any approval these words had counts again.")
    a["updated"] = C.now()
    return C.ok()


@anvil.server.callable(require_user=True)
@C.transaction
def compliance_note(topic_id, fp, text="", kind="comment"):
    """kind = "comment" (needs words) or "seen" (no objection)."""
    t, a, who, live = _mine(topic_id, fp)
    if fp not in (live, Guard.fingerprint(topic_id, t)):
        return dict(C.fail(OTHER), stale=True)
    text = C.text(text, 400, multiline=True)
    seen = kind == "seen"
    if not seen and len(text) < 3:
        return C.fail("Write the comment first.")
    Guard.sign(a, topic_id, fp, "seen" if seen else "comment", who, "reviewer", note=text)
    Audit.log(a, "no_objection" if seen else "commented", who, t, text)
    return C.ok()


NOTES = ("blocked", "unblocked", "comment", "seen")


def notes(rs):
    """{topic_id: [{kind, by, when, note, stop, fp}]}, newest first, from the ledger's rows."""
    out: dict = {}
    for r in reversed(rs):
        if r["kind"] in NOTES:
            out.setdefault(r["topic_id"], []).append({"kind": r["kind"], "by": r["by"] or "", "when": C.iso(r["when"]), "note": r["note"] or "",
                                                      "stop": bool(r["stop"]), "fp": r["fp"]})
    return out


def queue(email):
    """The words this person hasn't reacted to yet, as the reviewer: what visitors hear now, and what is on its way."""
    try:
        agents = list(app_tables.agents.search(reviewer_email=email)) if email else []
    except Exception as e:  # noqa: BLE001  the column is new: nobody is a reviewer before the update
        print("reviewers not available yet: %r" % (e,))
        return []
    from . import Compare, Topics
    out = []
    for a in agents:
        rs = Guard.rows(a)
        led = Guard.ledger(a, rs)
        done = set(r["fp"] for r in rs if r["kind"] in NOTES)
        live = {x.get("id"): x for x in Compare.stored(a, a["live_version"]).get("topics") or []}
        for t in app_tables.topics.search(tables.order_by("position"), agent=a):
            d = Topics.topic_dict(t)
            was = live.get(d["id"])
            here: list = []
            if was and not Guard.standing(led.get(Guard.snap_fp(was)), version=a["live_version"]):
                here.append(dict(d, fp=Guard.snap_fp(was), heard=True, **{k: was.get(k) or "" for k in Guard.TEXTS}))
            if d["status"] in ("in_review", "second_review", "approved") and not (was and Guard.snap_fp(was) == d["fp"]):
                x: dict = dict(d, heard=False)
                if was:
                    x.update(was_en=Compare.words(was.get("answer_en"), d["answer_en"]), was_fr=Compare.words(was.get("answer_fr"), d["answer_fr"]))
                here.append(x)
            for row in here:
                if row["fp"] not in done:
                    row.update(agent_id=a.get_id(), agent_name=a["name"], face=a["face"] or {}, why="compliance", usual=0)
                    out.append(row)
    return out
