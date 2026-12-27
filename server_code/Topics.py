"""Topics (one question + its approved answer, English and French side by side) and sources (what drafts are built from).

Life of a topic:  draft -> in_review (sent to the expert) -> approved   (or -> changes, with the expert's note)
With a second approver:  in_review -> second_review (the expert said yes) -> approved
An approval is for exact words (Guard.fingerprint) and can carry a "check again by" date. Asking for changes on
approved words withdraws them: the public agent stops saying them at once, in every version.
Editing an approved topic's text puts it back to draft: nothing reaches the public agent without approval.
With no expert invited, the owner approves (shown as "approved by the owner, no expert yet").
"""
import anvil.server
from anvil.tables import app_tables
import anvil.tables as tables

from . import common as C
from . import Agents, Audit, Engine, Guard
from .LiveFace import col

STATUSES = ["draft", "in_review", "second_review", "approved", "changes"]


def topic_dict(t):
    rb = col(t, "review_by", None) if t["status"] == "approved" else None
    return {"id": t.get_id(), "question_en": t["question_en"] or "", "question_fr": t["question_fr"] or "",
            "answer_en": t["answer_en"] or "", "answer_fr": t["answer_fr"] or "", "keywords": t["keywords"] or "",
            "status": t["status"] or "draft", "review_note": t["review_note"] or "",
            "approved_by": t["approved_by"] or "", "approved_at": C.iso(t["approved_at"]),
            "used": list(t["used"] or []), "updated": C.iso(t["updated"]),
            "missing_fr": not (t["question_fr"] and t["answer_fr"]), "fp": Guard.fingerprint(t.get_id(), t),
            "review_by": C.iso(rb), "due": Guard.due(rb), "first_by": col(t, "first_by"),
            "months": int(col(t, "months", 0) or 0)}


def _topic(topic_id, need=("owner", "expert")):
    me = C.require_user()
    t = C.row_by_id(app_tables.topics, topic_id)
    if t is None:
        raise anvil.server.PermissionDenied("That topic no longer exists.")
    role = Agents.role_of(t["agent"], me)
    if role not in need:
        raise anvil.server.PermissionDenied("You don't have access to that topic.")
    return t, me, role


def _touch(agent):
    agent["updated"] = C.now()


def actor(me, role, a):
    """How a person appears in the audit trail: name + role."""
    if role == "expert":
        return "%s (expert)" % (a["expert_name"] or C.name_of(me))
    if role == "second":
        return "%s (second approver)" % (col(a, "second_name") or C.name_of(me))
    if role == "reviewer":
        return "%s (compliance)" % (col(a, "reviewer_name") or C.name_of(me))
    return "%s (%s)" % (C.name_of(me), "owner" if role == "owner" else role or "member")


STALE = "Someone changed this topic while you had it open. Close it and open it again to see the new words."


def _clear_first(t):
    if col(t, "first_by"):
        t.update(first_by="", first_at=None, first_fp="")


@anvil.server.callable(require_user=True)
@C.transaction
def save_topic(agent_id, topic_id, fields):
    """Create (topic_id None) or update a topic. Changing the words of an approved topic sends it back to draft."""
    if topic_id:
        t, me, role = _topic(topic_id)
        a = t["agent"]
    else:
        a, me, role = Agents.load_agent(agent_id, need=("owner", "expert"))
        t = None
    if not isinstance(fields, dict):
        return C.fail("Nothing to save.")
    f = {k: C.text(fields.get(k), 160 if k.startswith("question") else 1600, multiline=k.startswith("answer"))
         for k in ("question_en", "question_fr", "answer_en", "answer_fr")}
    if len(f["question_en"]) < 4 and len(f["question_fr"]) < 4:
        return C.fail("Write the question people will ask (in English or French).")
    kw = C.text(fields.get("keywords"), 200) or Engine.keywords_for(f["question_en"], f["question_fr"])
    used = [C.text(x, 80) for x in (fields.get("used") or []) if isinstance(x, str)][:6]
    if t is None:
        if len(app_tables.topics.search(agent=a)) >= 200:
            return C.fail("An agent can hold 200 topics. Merge or delete some first.")
        n = len(app_tables.topics.search(agent=a))
        t = app_tables.topics.add_row(agent=a, status="draft", review_note="", approved_by="", position=n,
                                      used=used, updated=C.now(), is_demo=False, keywords=kw, **f)
        Audit.log(a, "created", actor(me, role, a), t)
    else:
        base = fields.get("base")  # the words this person started from: never overwrite someone else's edit
        if base and base != Guard.fingerprint(t.get_id(), t):
            return dict(C.fail(STALE), stale=True)
        changed = any((t[k] or "") != f[k] for k in f)
        t.update(keywords=kw, updated=C.now(), **f)
        if used:
            t["used"] = used
        if changed and t["status"] == "approved":
            t.update(status="draft", approved_by="", approved_at=None)
            Audit.log(a, "reopened", actor(me, role, a), t, "The approved wording changed, so it needs approval again.")
        elif changed and t["status"] == "second_review":
            t["status"] = "draft"
            Audit.log(a, "reopened", actor(me, role, a), t, "Edited between the two approvals: both are needed again.")
        elif changed:
            Audit.log(a, "edited", actor(me, role, a), t)
        if changed:
            _clear_first(t)
    _touch(a)
    return C.ok(topic=topic_dict(t))


@anvil.server.callable(require_user=True)
def draft_answer(agent_id, question, lang="en"):
    """A first answer from the agent's sources, in the agent's tone (the expert edits and approves it)."""
    a, me, role = Agents.load_agent(agent_id, need=("owner", "expert"))
    question = C.text(question, 160)
    if len(question) < 4:
        return C.fail("Write the question first, then draft its answer.")
    srcs = [{"title": s["title"], "body": s["body"], "lang": s["lang"]} for s in app_tables.sources.search(agent=a)]
    if not srcs:
        return C.fail("Add a source on the Knowledge tab first: drafts are built from your sources.")
    d = Engine.draft(question, srcs, a["tone"] or "warm", "fr" if lang == "fr" else "en")
    return C.ok(text=d["text"], used=d["used"], found=d["found"])


@anvil.server.callable(require_user=True)
def submit_topic(topic_id):
    t, me, role = _topic(topic_id)
    if not (t["answer_en"] or t["answer_fr"]):
        return C.fail("Write or draft an answer before sending it for review.")
    if t["status"] in ("approved", "second_review"):
        return C.fail("These words are already approved. Change them first, or leave them as they are.")
    t.update(status="in_review", review_note="", updated=C.now())
    _touch(t["agent"])
    Audit.log(t["agent"], "submitted", actor(me, role, t["agent"]), t)
    return C.ok(topic=topic_dict(t))


@anvil.server.callable(require_user=True)
@C.transaction
def review_topic(topic_id, decision, note="", seen="", months=None):
    """Approve, or ask for changes with a note. The expert approves; with no expert invited, the owner does; with a
    second approver both must say yes to the same words. seen = topic["fp"] of the words the person read: if they
    changed meanwhile, nothing is approved. months = how long the approval lasts (None = the agent's usual)."""
    t, me, role = _topic(topic_id, need=("owner", "expert", "second"))
    a = t["agent"]
    if a["expert_email"] and role == "owner":
        return C.fail("Only %s (the expert) can approve this agent's answers." % (a["expert_name"] or "the expert"))
    fp = Guard.fingerprint(t.get_id(), t)
    if seen != fp:
        return dict(C.fail("The words changed while you were reading. Look at the new ones before you decide."), stale=True)
    if decision == "approve":
        return _approve(a, t, me, role, fp, months)
    if decision != "changes":
        return C.fail("Pick approve or ask for changes.")
    note = C.text(note, 400, multiline=True)
    if len(note) < 3:
        return C.fail("Say what should change, so the writer knows what to fix.")
    who = actor(me, role, a)
    live = fp in _live_fps(a)
    if not Guard.sign(a, t.get_id(), fp, "withdrawn", who, role, note=note) and live:
        return C.fail("This answer is on the public page and can't be stopped yet. " + Guard.NEEDS_UPDATE +
                      " Until then, the owner can take the agent offline on the Publish tab.")
    t.update(status="changes", review_note=note, approved_by="", approved_at=None, updated=C.now())
    _clear_first(t)
    if col(t, "review_by", None):
        t["review_by"] = None
    Audit.log(a, "changes", who, t, note)
    if live:
        Audit.log(a, "withdrawn", who, t, "The public agent stopped saying this answer.")
    _touch(a)
    return C.ok(topic=topic_dict(t), stopped=live)


def _live_fps(a):
    v = app_tables.versions.get(agent=a, number=a["live_version"]) if a["live_version"] else None
    return set(Guard.snap_fp(x) for x in ((v["snapshot"] or {}).get("topics") or [])) if v else set()


def _approve(a, t, me, role, fp, months):
    if not (t["answer_en"] and t["answer_fr"]):
        return C.fail("Approve needs both the English and the French answer.")
    block = (Guard.ledger(a).get(fp) or {}).get("block")
    if block:
        return C.fail("%s blocked these words: “%s” Change the words, or ask them to lift the block." % (block["by"], block["note"]))
    second = Agents.second_of(a)
    st = t["status"]
    if role == "second" and (st != "second_review" or col(t, "first_fp") != fp):
        return C.fail("%s approves first. It comes to you after that." % (a["expert_name"] or "The expert"))
    if role != "second" and st == "second_review":
        return C.fail("You already approved this. It is waiting for %s." % (second["name"] if second else "the second approver"))
    if months is None:
        months = col(t, "months", 0) if role == "second" else Agents.review_months(a)
    months = int(months) if isinstance(months, (int, float)) and int(months) in Guard.MONTHS else 0
    if (months or second) and not Guard.ready():
        return C.fail(Guard.NEEDS_UPDATE)
    who = (a["expert_name"] or C.name_of(me)) if role == "expert" else C.name_of(me) + " (owner, no expert yet)"
    if second and role != "second":
        Guard.sign(a, t.get_id(), fp, "first", who, role)
        t.update(status="second_review", review_note="", first_by=who, first_at=C.now(), first_fp=fp, months=months,
                 updated=C.now())
        Audit.log(a, "first_approved", who, t, "Now waiting for %s, the second approver." % second["name"])
        _touch(a)
        return C.ok(topic=topic_dict(t), waiting=second["name"])
    if role == "second":
        who = "%s, %s" % (col(t, "first_by"), col(a, "second_name") or C.name_of(me))
    again = t["status"] == "approved"
    rb = Guard.until(months)
    Guard.sign(a, t.get_id(), fp, "approved", who, role, review_by=rb)
    t.update(status="approved", approved_by=who, approved_at=C.now(), review_note="", updated=C.now())
    if months or col(t, "review_by", None) or col(t, "months", 0):
        t.update(review_by=rb, months=months)
    Audit.log(a, "renewed" if again else "approved", who, t, ("Checked again, same words. " if again else
              "English and French answers approved. ") + ("Check again by %s." % rb.date().isoformat() if rb else ""))
    _touch(a)
    return C.ok(topic=topic_dict(t))


@anvil.server.callable(require_user=True)
@C.transaction
def stop_answer(topic_id):
    """Stop the public agent from saying this topic's live words, now, without publishing. (A newer draft of the same
    topic is untouched.) The words can only come back when they are approved again."""
    t, me, role = _topic(topic_id, need=("owner", "expert", "second"))
    a = t["agent"]
    v = app_tables.versions.get(agent=a, number=a["live_version"]) if a["live_version"] else None
    live = [x for x in ((v["snapshot"] or {}).get("topics") or []) if x.get("id") == topic_id] if v else []
    if not live:
        return C.fail("The public agent doesn't say this answer right now.")
    who = actor(me, role, a)
    fp = Guard.snap_fp(live[0])
    if not Guard.sign(a, topic_id, fp, "withdrawn", who, role, note="Stopped by hand."):
        return C.fail(Guard.NEEDS_UPDATE)
    if fp == Guard.fingerprint(topic_id, t) and t["status"] in ("approved", "second_review"):
        t.update(status="draft", approved_by="", approved_at=None, updated=C.now())
        _clear_first(t)
        if col(t, "review_by", None):
            t["review_by"] = None
    Audit.log(a, "withdrawn", who, t, "Stopped by hand: the public agent no longer says this answer.")
    _touch(a)
    return C.ok(topic=topic_dict(t))


@anvil.server.callable(require_user=True)
def delete_topic(topic_id, stop=False):
    """stop=True: the public agent also stops saying it now (otherwise the live version keeps it until you publish)."""
    t, me, role = _topic(topic_id)
    a = t["agent"]
    if stop:
        r = stop_answer(topic_id)
        if not r.get("ok"):
            return r
    Audit.log(a, "deleted", actor(me, role, a), t)
    t.delete()
    _touch(a)
    return C.ok()


@anvil.server.callable(require_user=True)
def review_queue():
    """What waits for me: as the expert, as the second approver, or as an owner with no expert. why = "new", "second"
    (the first approver said yes), "soon" or "expired" (an approval running out). When other words of the topic are
    live now, was_en / was_fr hold the word-by-word difference."""
    from . import Compare, Compliance
    me = C.require_user()
    email = (me["email"] or "").lower()
    mine = [(a, "expert") for a in app_tables.agents.search(expert_email=email) if a["owner"] != me] if email else []
    mine += [(a, "owner") for a in app_tables.agents.search(owner=me) if not a["expert_email"]]
    try:
        mine += [(a, "second") for a in app_tables.agents.search(second_email=email)] if email else []
    except Exception as e:  # noqa: BLE001  the column is new: nobody is a second approver before the update
        print("second approvers not available yet: %r" % (e,))
    out = Compliance.queue(email)
    for a, role in mine:
        led = Guard.ledger(a)
        live = {x.get("id"): x for x in Compare.stored(a, a["live_version"]).get("topics") or []}
        for t in app_tables.topics.search(tables.order_by("updated", ascending=False), agent=a):
            d = topic_dict(t)
            if d["status"] == ("second_review" if role == "second" else "in_review"):
                why = "second" if role == "second" else "new"
            elif role != "second" and d["status"] == "approved" and d["due"]:
                why = d["due"]
            else:
                continue
            d["block"] = (led.get(d["fp"]) or {}).get("block")
            old = live.get(d["id"])
            if old and Guard.snap_fp(old) != d["fp"]:
                d.update(was_en=Compare.words(old.get("answer_en"), d["answer_en"]),
                         was_fr=Compare.words(old.get("answer_fr"), d["answer_fr"]))
            d.update(agent_id=a.get_id(), agent_name=a["name"], face=a["face"] or {}, why=why,
                     usual=Agents.review_months(a) if why != "second" else d["months"])
            out.append(d)
    out.sort(key=lambda d: ("compliance", "expired", "second", "new", "soon").index(d["why"]))
    return {"items": out}


@anvil.server.callable(require_user=True)
def resolve_gap(ask_id):
    me = C.require_user()
    q = C.row_by_id(app_tables.asks, ask_id)
    if q is None:
        return C.ok()
    if Agents.role_of(q["agent"], me) not in ("owner", "expert"):
        raise anvil.server.PermissionDenied("You don't have access to that question.")
    key = " ".join(Engine.words(q["question"]))
    for other in app_tables.asks.search(agent=q["agent"], answered=False, resolved=False):
        if " ".join(Engine.words(other["question"])) == key:  # every time it was asked
            other["resolved"] = True
    return C.ok()


# ---------------------------------------------------------------- sources
@anvil.server.callable(require_user=True)
def add_source(agent_id, title, kind, body):
    a, me, role = Agents.load_agent(agent_id, need=("owner", "expert"))
    title, body = C.text(title, 80), C.text(body, 40000, multiline=True)
    if len(title) < 2:
        return C.fail("Give the source a title (at least 2 characters).")
    if len(body.split()) < 10:
        return C.fail("Paste or upload at least a few sentences: drafts are built from this text.")
    if len(app_tables.sources.search(agent=a)) >= 40:
        return C.fail("An agent can hold 40 sources. Delete one you no longer need first.")
    kind = kind if kind in Agents.KINDS else "notes"
    s = app_tables.sources.add_row(agent=a, title=title, kind=kind, lang=Engine.lang_of(body), body=body,
                                   words=len(body.split()), created=C.now(), is_demo=False)
    _touch(a)
    Audit.log(a, "source_added", actor(me, role, a), detail=title)
    return C.ok(id=s.get_id(), lang=s["lang"], words=s["words"])


@anvil.server.callable(require_user=True)
def delete_source(source_id):
    me = C.require_user()
    s = C.row_by_id(app_tables.sources, source_id)
    if s is None:
        return C.ok()
    role = Agents.role_of(s["agent"], me)
    if role not in ("owner", "expert"):
        raise anvil.server.PermissionDenied("You don't have access to that source.")
    a = s["agent"]
    Audit.log(a, "source_removed", actor(me, role, a), detail=s["title"] or "")
    s.delete()
    _touch(a)
    return C.ok()
