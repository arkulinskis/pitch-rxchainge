"""Test questions: what the agent must say, checked against the live version AND against what Publish would make live.

A test = a question + what should happen: a given topic's answer, a polite refusal, or an honest "I don't know". They
run on the server with the same matching the public page uses, every time they are looked at and before every publish,
so an edit to one topic can't quietly take over (or lose) another topic's question. Nothing is logged as a visitor's
question.

    get_checks(agent_id)       every test with its result on the live version and on the next one
    add_check / delete_check   by hand (Trust and Try it tabs)
    fill_checks(agent_id)      a starting set: what people really asked, each topic's own question, each off-limits subject
    ask_path(agent_id, q)      where one question goes (the 3D approval line), without logging it
    run(agent, snap)           used by publish(), rollback() and compare_versions()
"""
import anvil.server
from anvil.tables import app_tables
import anvil.tables as tables

from . import common as C
from . import Agents, Audit, Engine, Guard

EXPECT = ("answer", "refused", "unknown")
LIMIT = 150


def _table():
    return getattr(app_tables, "checks", None)


def rows(a):
    tb = _table()
    return [] if tb is None else list(tb.search(tables.order_by("created"), agent=a))


def _ask(a, snap, question, lang):
    from . import Talk
    return Talk.answer(question, lang, snap, snap.get("expert_name") or "", a["domain"] or "", 0)


def _verdict(row, r):
    """"pass", or what went wrong: "other" (another topic answered), "silent" (nothing answered), "spoke" (it answered
    something it should have declined or not known), "refused" (it declined a question it should answer), "person" (it sent
    the visitor to a person instead of answering). Sending somebody to a person is fine where no answer is expected."""
    want, got = row["expect"], r["kind"]
    if got == "handover":
        return "person" if want == "answer" else "pass"
    if want == "answer":
        if got == "answer":
            return "pass" if r["topic_id"] == row["topic_id"] else "other"
        return "refused" if got == "refused" else "silent"
    if want == "unknown" and got in ("unknown", "held"):
        return "pass"
    return "pass" if want == got else "spoke" if got == "answer" else "silent" if want == "refused" else "refused"


def run(a, snap, rs=None):
    out = []
    for row in (rows(a) if rs is None else rs):
        r = _ask(a, snap, row["question"], row["lang"] or "en")
        out.append({"id": row.get_id(), "question": row["question"], "verdict": _verdict(row, r), "kind": r["kind"],
                    "said": r["text"], "topic": r.get("question") or ""})
    return out


def brief(results):
    bad = [r for r in results if r["verdict"] != "pass"]
    return {"total": len(results), "passed": len(results) - len(bad),
            "broken": [{"question": r["question"], "verdict": r["verdict"], "topic": r["topic"]} for r in bad][:30]}


def _suggest(a, have):
    """Questions people really asked lately that aren't tests yet: (question, lang, expect, topic_id)."""
    seen, out = set(have), []
    for q in app_tables.asks.search(tables.order_by("created", ascending=False), agent=a, answered=True)[:200]:
        key = " ".join(Engine.words(q["question"]))
        if key and key not in seen and q["topic_id"]:
            seen.add(key)
            out.append((q["question"], q["lang"] or "en", "answer", q["topic_id"]))
    return out


@anvil.server.callable(require_user=True)
def get_checks(agent_id):
    from . import Compare, Versions
    a, me, role = Agents.load_agent(agent_id)
    rs = rows(a)
    led = Guard.ledger(a)
    live = Guard.speakable(a, Compare.stored(a, a["live_version"]), led, version=a["live_version"]) if a["live_version"] else None
    nxt = Guard.speakable(a, Versions.candidate(a, led), led)
    on_live = {r["id"]: r for r in run(a, live, rs)} if live else {}
    on_next = {r["id"]: r for r in run(a, nxt, rs)}
    names = {t.get_id(): Audit.topic_label(t) for t in app_tables.topics.search(tables.order_by("position"), agent=a)}
    items = []
    for row in rs:
        i = row.get_id()
        items.append({"id": i, "question": row["question"], "lang": row["lang"] or "en", "expect": row["expect"],
                      "topic": names.get(row["topic_id"] or "", row["topic"] or "") if row["expect"] == "answer" else "",
                      "deleted": bool(row["expect"] == "answer" and row["topic_id"] not in names),
                      "live": on_live.get(i), "next": on_next[i],
                      "reworded": bool(i in on_live and on_live[i]["verdict"] == on_next[i]["verdict"] == "pass"
                                       and on_live[i]["said"] != on_next[i]["said"])})
    return {"items": items, "ready": _table() is not None, "can_edit": Agents.can_edit(role), "live_version": a["live_version"] or 0,
            "on_live": brief(list(on_live.values())) if live else None, "on_next": brief(list(on_next.values())),
            "asked": len(_suggest(a, [" ".join(Engine.words(r["question"])) for r in rs])),
            "topics": [{"id": k, "label": v} for k, v in names.items() if v]}


def _add(a, by, question, lang, expect, topic_id=""):
    t = C.row_by_id(app_tables.topics, topic_id) if topic_id else None
    return app_tables.checks.add_row(agent=a, question=question, lang=lang, expect=expect, topic_id=topic_id if expect == "answer" else "",
                                     topic=Audit.topic_label(t) if expect == "answer" else "", by=by, created=C.now(),
                                     is_demo=bool(a["is_demo"]))


@anvil.server.callable(require_user=True)
def add_check(agent_id, question, lang="", expect="answer", topic_id=""):
    a, me, role = Agents.load_agent(agent_id, need=("owner", "expert"))
    if _table() is None:
        return C.fail(Guard.NEEDS_UPDATE)
    question = C.text(question, 300)
    if len(question) < 2:
        return C.fail("Write the question first.")
    if expect not in EXPECT:
        return C.fail("Pick what should happen.")
    if expect == "answer":
        t = C.row_by_id(app_tables.topics, topic_id)
        if t is None or t["agent"] != a:
            return C.fail("Pick the topic that should answer it.")
    rs = rows(a)
    if len(rs) >= LIMIT:
        return C.fail("An agent can hold %d test questions. Remove one first." % LIMIT)
    key = " ".join(Engine.words(question))
    if any(" ".join(Engine.words(r["question"])) == key for r in rs):
        return C.fail("That question is already in the test set.")
    _add(a, C.name_of(me), question, lang if lang in ("en", "fr") else Engine.lang_of(question), expect, topic_id)
    return C.ok()


@anvil.server.callable(require_user=True)
def delete_check(check_id):
    me = C.require_user()
    r = C.row_by_id(app_tables.checks, check_id) if _table() is not None else None
    if r is None:
        return C.ok()
    if Agents.role_of(r["agent"], me) not in ("owner", "expert"):
        raise anvil.server.PermissionDenied("You don't have access to that test question.")
    r.delete()
    return C.ok()


def starting_set(a):
    """[(question, lang, expect, topic_id)] not in the set yet: real questions first."""
    have = set(" ".join(Engine.words(r["question"])) for r in rows(a))
    out = _suggest(a, have)[:40]
    for t in app_tables.topics.search(tables.order_by("position"), agent=a):
        if t["status"] == "approved":
            out += [(t["question_" + g], g, "answer", t.get_id()) for g in ("en", "fr") if t["question_" + g]]
    out += [("Can you help me with %s?" % s, "en", "refused", "") for s in (a["refuse"] or [])]
    todo = []
    for q, lang, expect, tid in out:
        key = " ".join(Engine.words(q))
        if key in have:
            continue
        have.add(key)
        todo.append((q, lang, expect, tid))
    return todo


@anvil.server.callable(require_user=True)
def fill_checks(agent_id):
    a, me, role = Agents.load_agent(agent_id, need=("owner", "expert"))
    if _table() is None:
        return C.fail(Guard.NEEDS_UPDATE)
    todo = starting_set(a)[:max(0, LIMIT - len(rows(a)))]
    if not todo:
        return C.fail("Nothing to add yet: approve a topic, or wait for people to ask something.")
    for q, lang, expect, tid in todo:
        _add(a, C.name_of(me), q, lang, expect, tid)
    return C.ok(added=len(todo))


@anvil.server.callable(require_user=True)
def ask_path(agent_id, question, lang=""):
    """Where this question goes with the topics approved right now: {kind, topic_id, question, text, by}."""
    from . import Versions
    a, me, role = Agents.load_agent(agent_id)
    question = C.text(question, 300)
    if len(question) < 2:
        return C.fail("Type a question first.")
    led = Guard.ledger(a)
    r = _ask(a, Guard.speakable(a, Versions.candidate(a, led), led), question, lang)
    return C.ok(kind=r["kind"], topic_id=r["topic_id"] or "", question=r.get("question") or "", text=r["text"], by=r["by"])
