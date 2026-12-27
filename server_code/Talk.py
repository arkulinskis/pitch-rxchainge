"""Talking to an agent: the public page (#talk/<slug>, anyone), the editor's Try tab (current approved topics, before
publishing) and the landing page's demo face.

Every answer comes from an approved topic. A question nothing fits is logged as a gap the team sees in the editor;
a question touching a refused subject gets a polite "not my place" instead.
"""
import typing

import anvil.server
from anvil.tables import app_tables
import anvil.tables as tables

from . import common as C
from . import Agents, DemoData, Engine, Guard, Handover, LiveFace, Privacy, Say, Topics, Versions

LINES = {
    "en": {"refuse": "That's outside what I'm allowed to talk about ({s}). Please ask the people who can help with it directly.",
           "unknown": "I don't have an approved answer for that yet. I've passed your question on to {e}, so it may be added soon.",
           "unknown_noexp": "I don't have an approved answer for that yet. I've passed your question on to my team.",
           "held": "My answer to that is being checked again, so I won't repeat it until {e} confirms it. I've noted your question.",
           "held_noexp": "My answer to that is being checked again, so I won't repeat it until it's confirmed. I've noted your question.",
           "hello": "Hello! Ask me anything about {d}."},
    "fr": {"refuse": "Ça dépasse ce dont j'ai le droit de parler ({s}). Adressez-vous directement aux personnes qui peuvent vous aider.",
           "unknown": "Je n'ai pas encore de réponse approuvée pour ça. J'ai transmis votre question à {e}, elle pourrait être ajoutée bientôt.",
           "unknown_noexp": "Je n'ai pas encore de réponse approuvée pour ça. J'ai transmis votre question à mon équipe.",
           "held": "Ma réponse à ça est en cours de révision : je ne la répète pas avant que {e} la confirme. J'ai noté votre question.",
           "held_noexp": "Ma réponse à ça est en cours de révision : je ne la répète pas avant qu'elle soit confirmée. J'ai noté votre question.",
           "hello": "Bonjour! Posez-moi vos questions sur {d}."},
}


def _face(a, snap):
    """The published look, with the agent's current photo-face choice (that one applies without publishing)."""
    face = dict(snap.get("face") or {})
    photo = LiveFace.photo_key(a["face"])
    if photo:
        face["photo"] = photo
    else:
        face.pop("photo", None)
    return face


def public_view(a, snap, st=None):
    tops = snap.get("topics") or []
    return {"slug": a["slug"], "name": snap.get("name") or a["name"], "tagline_en": snap.get("tagline_en") or "",
            "tagline_fr": snap.get("tagline_fr") or "", "greeting_en": snap.get("greeting_en") or "",
            "greeting_fr": snap.get("greeting_fr") or "", "face": _face(a, snap),
            "expert_name": snap.get("expert_name") or "", "expert_title": snap.get("expert_title") or "",
            "version": a["live_version"] or 0, "demo": bool(a["is_demo"]), "domain": a["domain"] or "",
            "suggest_en": [t["question_en"] for t in tops if t.get("question_en")][:6],
            "suggest_fr": [t["question_fr"] for t in tops if t.get("question_fr")][:6], "topics": len(tops),
            "live": LiveFace.view(a["face"], st), "contact": Handover.public(snap.get("contact") or Handover.contact(a)),
            "say_as": Say.clean(snap.get("say_as")), "keep_days": Privacy.keep_days(a)}


def live_snapshot(a):
    """What this agent may say to the public right now: the live version, minus withdrawn and outdated answers."""
    if not a or not a["live_version"]:
        return None
    v = app_tables.versions.get(agent=a, number=a["live_version"])
    return Guard.speakable(a, v["snapshot"] or {}, version=v["number"]) if v else None


@anvil.server.callable
def get_public_agent(slug):
    DemoData.ensure_loaded()
    a = app_tables.agents.get(slug=C.text(slug, 60)) if slug else None
    snap = live_snapshot(a)
    if snap is None:
        return C.fail("This agent isn't published, or the link is wrong.")
    return C.ok(agent=public_view(a, snap))


@anvil.server.callable
def get_landing():
    """The landing page's guides: the live demo agents, with a few questions each for the hero face to answer."""
    DemoData.ensure_loaded()
    out = []
    st = LiveFace.pc_state()
    for a in app_tables.agents.search(tables.order_by("created"), is_demo=True):
        snap = live_snapshot(a)
        if not snap:
            continue
        view = public_view(a, snap, st)
        view["samples"] = [{"q_en": t["question_en"], "a_en": t["answer_en"], "q_fr": t["question_fr"],
                            "a_fr": t["answer_fr"], "by": t.get("approved_by") or "",
                            "proof": [a["slug"], a["live_version"], Guard.snap_fp(t)]}
                           for t in (snap.get("topics") or [])[:3]]
        out.append(view)
    return {"guides": out, "example": example(app_tables.agents.get(slug=out[0]["slug"])) if out else None}


def example(a):
    """The landing page's labelled example: where the topics of one demo agent stand (positions only, never the words of a
    draft) and three questions with what a visitor would hear."""
    topics = [Topics.topic_dict(t) for t in app_tables.topics.search(tables.order_by("position"), agent=a)]
    Agents.mark_live(a, topics)
    snap = live_snapshot(a) or {}
    ids = {t["id"]: str(i) for i, t in enumerate(topics)}
    tries = [(t["question_en"], "answer") for t in (snap.get("topics") or [])[:1]]
    tries += [("Can you help me with %s?" % s, "refused") for s in (snap.get("refuse") or [])[:1]] + [("What is the wifi password?", "unknown")]
    rides = []
    for question, want in tries:
        r = answer(question, "en", snap, snap.get("expert_name") or "", a["domain"] or "", a["live_version"])
        if r["kind"] == want:
            rides.append({"q": question, "kind": want, "topic_id": ids.get(r["topic_id"], ""), "question": r.get("question") or "",
                          "text": r["text"], "by": r["by"]})
    return {"key": a["slug"], "name": snap.get("name") or a["name"], "sources": len(app_tables.sources.search(agent=a)),
            "gaps": len(app_tables.asks.search(agent=a, answered=False, resolved=False)), "second": False, "face": _face(a, snap),
            "cards": [{"id": ids[t["id"]], "at": t["at"]} for t in topics], "rides": rides}


def strength(score):
    return "strong" if score >= 0.9 else "good" if score >= 0.6 else "close"


def why(kind, version, expert="", t=None, score=0.0, subject="", words=None):
    """The "Why this answer?" receipt: plain facts the chat shows under a reply (the client words them)."""
    w = {"kind": kind, "version": version, "expert": expert}
    if kind == "answer" and t is not None:
        w.update(question_en=t.get("question_en") or "", question_fr=t.get("question_fr") or "",
                 approved_by=t.get("approved_by") or "", approved_at=t.get("approved_at") or "",
                 used=list(t.get("used") or [])[:6], strength=strength(score), score=round(score, 2),
                 words=list(words or [])[:6])
    elif kind == "refused":
        w["subject"] = subject
    return w


def resolve(ref, mode="live"):
    """(agent, snapshot, version) for ref = slug (live) or agent id (preview: the editor's Try tab, team only, the
    topics approved right now), or None when a live agent isn't published. Preview raises PermissionDenied."""
    if mode == "preview":
        a, me, role = Agents.load_agent(ref, need=("owner", "expert", "second", "reviewer", "viewer", "admin"))
        return a, Guard.speakable(a, Versions.candidate(a)), 0
    a = app_tables.agents.get(slug=C.text(ref, 60)) if ref else None
    snap = live_snapshot(a)
    if a is None or snap is None:
        return None
    return a, snap, a["live_version"] or 0


def answer(question, lang, snap, expert, domain, version=0):
    """The reply to one question: {text, lang, kind, topic_id, by, why, person}. person = the contact to show under it
    (always on a handover, else when the question is personal or stays without an answer and somebody is set)."""
    r = _answer(question, lang, snap, expert, domain, version)
    c = Handover.public(snap.get("contact") or {})
    offer = r["kind"] == "handover" or (c.get("set") and (r.get("urgent") or r["kind"] in ("refused", "unknown", "held") or Handover.personal(question)))
    r["person"] = c if offer else None
    return r


def _answer(question, lang, snap, expert, domain, version):
    lang = lang if lang in ("en", "fr") else Engine.lang_of(question)
    L = LINES[lang]
    contact = snap.get("contact") or {}
    need = Handover.need(question, contact)
    t, score = Engine.best_topic(question, snap.get("topics") or [])
    # an approved answer that fits an urgent question closely is better than any fixed line: it is said, with the contact
    if need and not (need == "urgent" and t is not None and score >= 0.8):
        return {"text": Handover.line(need, lang, contact, expert), "lang": lang, "kind": "handover", "topic_id": None, "by": "",
                "sub": need, "why": None}
    if Engine.is_greeting(question):
        g = snap.get("greeting_" + lang) or L["hello"].format(d=domain or "this")
        return {"text": g, "lang": lang, "kind": "greeting", "topic_id": None, "by": "", "why": None}
    subject = Engine.refused(question, snap.get("refuse"))
    if subject:
        return {"text": L["refuse"].format(s=subject), "lang": lang, "kind": "refused", "topic_id": None, "by": "",
                "why": why("refused", version, expert, subject=subject)}
    h, h_score = Engine.best_topic(question, snap.get("held") or [])
    if h is not None and (t is None or h_score > score):
        # the best fit is an answer that may not be said now: say so, never fall back on a worse fit
        return {"text": L["held"].format(e=expert) if expert else L["held_noexp"], "lang": lang, "kind": "held",
                "topic_id": h.get("id"), "by": "", "why": why("held", version, expert)}
    if t is None:
        text = L["unknown"].format(e=expert) if expert else L["unknown_noexp"]
        return {"text": text, "lang": lang, "kind": "unknown", "topic_id": None, "by": "",
                "why": why("unknown", version, expert)}
    text = t.get("answer_" + lang) or t.get("answer_en") or t.get("answer_fr")
    topic_words = set(Engine.tokens(" ".join([t.get("question_en", ""), t.get("question_fr", ""),
                                              t.get("keywords", "")])))
    shared = [w for w in dict.fromkeys(Engine.tokens(question)) if w in topic_words]
    return {"text": text, "lang": lang, "kind": "answer", "topic_id": t.get("id"), "by": t.get("approved_by") or "",
            "question": t.get("question_" + lang) or t.get("question_en"), "score": round(score, 2), "fp": Guard.snap_fp(t),
            "urgent": need == "urgent",
            "why": why("answer", version, expert, t, score, words=shared)}


def respond(a, snap, version, mode, question, lang="", strict=False):
    """One question in, one reply out: pick the approved answer, log the question, and when this visitor has the
    live face open, have it speak the reply. reply["face"] = "live" (spoken on the video), "lost" (the live session
    ended: the page goes back to the drawn face) or "" (no live face).

    Agents whose owner switched "fill gaps" on get a second chance when nothing approved fits: the studio PC's AI
    model phrases an answer from the approved answers and sources only. That reply is marked "generated", says so in
    the chat, and is still logged as an open question for the expert. strict=True (presenter mode) never does this."""
    r = answer(question, lang, snap, snap.get("expert_name") or "", a["domain"] or "", version)
    if r["kind"] == "answer" and mode == "live":
        r["proof"] = [a["slug"], version, r["fp"]]      # the record of this answer: #proof/...
    live = LiveFace.session_for(a, mode)
    spoken = False
    if r["kind"] == "unknown" and not strict and LiveFace.fills_gaps(a):
        g = LiveFace.generate(a, snap, question, r["lang"], live)
        if g and g.get("pending"):
            # still writing (a tool, a slow model): the chat shows what's said so far and calls talk_more
            _put_pending(g["pending"], a, version, mode, question, r, snap.get("expert_name") or "", snap.get("say_as"))
            r.update(kind="pending", text=g["text"], job=g["pending"], why=None,
                     face="live" if live is not None else "")
            return r
        if g:
            spoken = g["spoken"]
            _generated(r, g, version, snap.get("expert_name") or "")
    return _settle(a, r, question, version, mode, live, spoken, snap.get("say_as"))


def _generated(r, g, version, expert):
    w = why("generated", version, expert)
    w.update(tools=g.get("tools") or [], mode=g.get("mode") or "grounded")
    r.update(text=g["text"], kind="generated", why=w)


def _put_pending(job, a, version, mode, question, r, expert, say_as=None):
    typing.cast(dict, anvil.server.session)["talk_pending"] = {
        "job": job, "agent": a.get_id(), "version": version, "mode": mode, "question": question, "reply": dict(r),
        "expert": expert, "say_as": Say.clean(say_as)}


def _settle(a, r, question, version, mode, live, spoken, say_as=None):
    """Log the question and, when the live face hasn't spoken the reply yet, have it say it."""
    Privacy.log(a, question, r, version, mode, r["text"] if r["kind"] == "generated" else "")
    if live is not None and not spoken:
        spoken = LiveFace.say(live, Say.spoken(r["text"], r["lang"], say_as), r["lang"])
    r["face"] = "live" if spoken else ("lost" if live is not None else "")
    return r


@anvil.server.callable
def talk_more(job):
    """The rest of a gap answer the studio PC was still writing. Call again while reply["kind"] is "pending"."""
    p = anvil.server.session.get("talk_pending")
    j = LiveFace.gen_job(job)
    if not isinstance(p, dict) or p.get("job") != job or j is None:
        return C.fail("That answer is no longer coming. Ask again.")
    a = app_tables.agents.get_by_id(p["agent"])
    if a is None:
        return C.fail("This agent isn't published any more.")
    live = LiveFace.session_for(a, p["mode"])
    g = LiveFace.gen_collect(a, j)
    r = dict(p["reply"])
    if g and g.get("pending"):
        return C.ok(reply=dict(r, kind="pending", text=g["text"], job=job, why=None,
                               face="live" if live is not None else ""))
    typing.cast(dict, anvil.server.session)["talk_pending"] = None
    spoken = False
    if g:
        spoken = g["spoken"]
        _generated(r, g, p["version"], p["expert"])
    return C.ok(reply=_settle(a, r, p["question"], p["version"], p["mode"], live, spoken, p.get("say_as")))


@anvil.server.callable
def talk_ask(ref, question, lang="", mode="live", strict=False):
    """ref = slug (live) or agent id (preview: the editor's Try tab, current approved topics, team only)."""
    question = C.text(question, 300)
    if len(question) < 2:
        return C.fail("Type a question first.")
    if C.rate_limited("talk", 40, 600):
        return C.fail("That's a lot of questions in a few minutes. Take a breather and try again soon.")
    mode = "preview" if mode == "preview" else "live"
    got = resolve(ref, mode)
    if got is None:
        return C.fail("This agent isn't published any more.")
    a, snap, version = got
    return C.ok(reply=respond(a, snap, version, mode, question, lang, bool(strict)))


# ---------------------------------------------------------------- presenter mode (#demo)
GAP_FALLBACKS = ["Where can I get my bicycle repaired?", "Can you recommend a dentist?",
                 "What's the weather like tomorrow?"]


def _pick(cands, snap, kind, lang):
    for q in cands:
        if q and answer(q, lang, snap, "", "")["kind"] == kind:
            return q
    return ""


def demo_script(a, snap):
    """The presenter steps for one live demo guide. Each question is checked against the guide's live version, so
    every step gets the reply it promises (a step whose question can't be found is left out)."""
    tops = snap.get("topics") or []
    expert = snap.get("expert_name") or "the expert"
    name = snap.get("name") or a["name"] or "the guide"
    ok_q = _pick([t.get("question_en") for t in tops], snap, "answer", "en")
    ok_t = next((t for t in tops if t.get("question_en") == ok_q), {})
    fr_q = _pick([t.get("question_fr") for t in tops if t is not ok_t] + [ok_t.get("question_fr")], snap, "answer", "fr")
    refuse = list(snap.get("refuse") or [])
    no_q = _pick(["Can you give me %s?" % r for r in refuse] + ["Can you help with %s?" % r for r in refuse],
                 snap, "refused", "en")
    gaps = [q["question"] for q in app_tables.asks.search(agent=a, answered=False) if (q["lang"] or "en") == "en"]
    gap_q = _pick(gaps[:8] + GAP_FALLBACKS, snap, "unknown", "en")
    steps = [
        {"key": "meet", "title": "Meet %s" % name, "ask": "", "lang": "en", "expect": "greeting",
         "say": "This is %s, a talking guide built in Agent Studio. Everything %s says comes from %s, the expert who "
                "approved every answer. Nothing is improvised." % (name, name, expert),
         "do": "Turn Voice on so the room hears the guide. Point at the face: it blinks, glances and lip-syncs."},
        {"key": "answer", "title": "An approved answer", "ask": ok_q, "lang": "en", "expect": "answer",
         "say": "A real visitor question. The answer is word for word what %s approved, and it says so under the "
                "reply." % expert,
         "do": "Run the step, then press “Why this answer?” under the reply: the matched topic, who approved it "
               "and when, the live version and the sources it was drafted from."},
        {"key": "french", "title": "Same rules in French", "ask": fr_q, "lang": "fr", "expect": "answer",
         "say": "Montréal is bilingual, so every topic has an English and a French answer, and both are approved "
                "before anything goes live.",
         "do": "Run the step: the chat switches to Français and answers from the French side of an approved topic."},
        {"key": "refuse", "title": "It knows where to stop", "ask": no_q, "lang": "en", "expect": "refused",
         "say": "Some subjects are off limits by design (%s). The agent declines politely instead of guessing."
                % (", ".join(refuse) or "none set"),
         "do": "Run the step. In a clinical agent, this is where dosage or diagnosis questions go to people."},
        {"key": "gap", "title": "It admits what it doesn't know", "ask": gap_q, "lang": "en", "expect": "unknown",
         "say": "No approved topic covers this, so the guide says so and passes it to %s. No invented answer." % expert,
         "do": "Run the step. The question lands in the studio's coverage report, grouped with similar ones."},
        {"key": "behind", "title": "Behind the scenes", "ask": "", "lang": "en", "expect": "",
         "say": "Producers build the agent, the expert approves each answer, and the owner publishes numbered "
                "versions with one-click rollback. Every step is in the audit trail.",
         "do": "Sign in, open this guide in the Studio and show the Trust tab (coverage, audit trail, CSV), then "
               "Publish (versions and rollback)."},
    ]
    return [st for st in steps if st["ask"] or st["expect"] in ("", "greeting")]


@anvil.server.callable
def get_demo_script(slug=""):
    """Presenter mode: the live demo guides to choose from, and the chosen one's view + steps. Anyone may call it."""
    DemoData.ensure_loaded()
    guides = []
    for g in app_tables.agents.search(tables.order_by("created"), is_demo=True):
        snap = live_snapshot(g)
        if snap:
            guides.append((g, snap))
    if not guides:
        return C.fail("The demo guides aren't loaded. An admin can load them from Admin, Demo data.")
    slug = C.text(slug, 60)
    a, snap = next(((g, sn) for g, sn in guides if g["slug"] == slug), guides[0])
    return C.ok(slug=a["slug"], agent=public_view(a, snap), steps=demo_script(a, snap),
                guides=[{"slug": g["slug"], "name": sn.get("name") or g["name"], "face": sn.get("face") or {},
                         "on": g["slug"] == a["slug"]} for g, sn in guides])
