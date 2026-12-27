"""Interview mode: the expert is asked one question after the other and answers by voice or by typing. Each kept answer
becomes a DRAFT topic (never more: it goes the same way through review as anything else) and is added to the day's interview
source, so the record of an answer can name where its words came from. Only text arrives here: the sound never does.

    get_interview(agent_id)                 the questions, most useful first
    keep_answer(agent_id, item)             one answer -> a draft + a line in the source
"""
import re

import anvil.server
from anvil.tables import app_tables
import anvil.tables as tables

from . import common as C
from . import Agents, Audit, Engine, Guard, Inbox

OPEN = [("What do people ask you most often?", "Qu'est-ce qu'on vous demande le plus souvent?"),
        ("What do people usually get wrong about {d}?", "Quelle idée fausse revient le plus souvent sur {d}?"),
        ("What should somebody new to {d} know first?", "Que devrait savoir en premier une personne qui découvre {d}?"),
        ("When should somebody ask a person instead of this agent?", "Quand vaut-il mieux s'adresser à une personne plutôt qu'à cet agent?")]
UM = re.compile(r"(?<!\w)(?:um+|uh+|uhm+|erm+|euh+|hum+|heu+)(?!\w)[,.…]*\s*", re.IGNORECASE)


def tidy(text):
    """Speech to readable text by plain rules: hesitations and doubled words go, sentences get a capital and a full stop.
    Nothing is reworded."""
    s = UM.sub("", C.text(text, 1600, multiline=True))
    s = re.sub(r"(?<!\w)(\w+)( \1)(?!\w)", lambda m: m.group(1) if m.group(1).lower() not in ("nous", "vous", "had", "that") else m.group(0), s, flags=re.IGNORECASE)
    s = re.sub(r"[ \t]+([,.])", r"\1", re.sub(r"[ \t]{2,}", " ", s)).strip(" ,")
    s = re.sub(r"(^|[.!?]\s+|\n)([^\W\d_])", lambda m: m.group(1) + m.group(2).upper(), s)
    return s + ("" if not s or s[-1] in ".!?…:»”\"" else ".")


@anvil.server.callable(require_user=True)
def get_interview(agent_id):
    a, me, role = Agents.load_agent(agent_id, need=("owner", "expert"))
    out = []
    for g in Inbox.open_groups(a)[:12]:
        out.append({"en": g["example"], "fr": g["example_fr"], "ids": g["ids"], "topic_id": "", "keywords": g["keywords"],
                    "why": "Asked once, not answered yet" if g["count"] == 1 else "Asked %d times, not answered yet" % g["count"]})
    have = list(app_tables.topics.search(tables.order_by("position"), agent=a))
    for t in have:
        if not (t["answer_en"] or t["answer_fr"]) and t["status"] in ("draft", "changes"):
            out.append({"en": t["question_en"] or "", "fr": t["question_fr"] or "", "ids": [], "topic_id": t.get_id(), "keywords": "", "why": "A topic without an answer"})
    asked = set((t["question_en"] or "").lower() for t in have) | set((t["question_fr"] or "").lower() for t in have)
    for en, fr in OPEN:
        en, fr = en.format(d=a["domain"] or "this subject"), fr.format(d=a["domain"] or "ce sujet")
        if en.lower() not in asked and fr.lower() not in asked:
            out.append({"en": en, "fr": fr, "ids": [], "topic_id": "", "keywords": "", "why": "A good opening question"})
    return {"id": a.get_id(), "name": a["name"] or "Agent", "questions": out, "expert": a["expert_name"] or ""}


@anvil.server.callable(require_user=True)
@C.transaction
def keep_answer(agent_id, item):
    from . import Topics
    a, me, role = Agents.load_agent(agent_id, need=("owner", "expert"))
    if not isinstance(item, dict):
        return C.fail("Nothing to keep.")
    lang = "fr" if item.get("lang") == "fr" else "en"
    question, other = C.text(item.get("question"), 160), C.text(item.get("other"), 160)
    text = tidy(item.get("text"))
    if len(question) < 4:
        return C.fail("Write the question first.")
    if len(text.split()) < 3:
        return C.fail("Say or write at least a few words.")
    who = Topics.actor(me, role, a)
    title = "Interview with %s, %s" % ((a["expert_name"] if role == "expert" else "") or C.name_of(me), C.now().date().isoformat())
    title = title[:80]
    t = C.row_by_id(app_tables.topics, item.get("topic_id"))
    if t is not None:
        if t["agent"] != a:
            raise anvil.server.PermissionDenied("You don't have access to that topic.")
        if t["answer_en"] or t["answer_fr"] or t["status"] not in ("draft", "changes"):
            return C.fail("Somebody answered this topic in the meantime. Skip it, or open it on the Topics tab.")
        t.update(used=[title], updated=C.now(), status="draft", **{"answer_" + lang: text})
        if not t["question_" + lang]:
            t["question_" + lang] = question
    else:
        n = len(app_tables.topics.search(agent=a))
        if n >= 200:
            return C.fail("An agent can hold 200 topics. Merge or delete some first.")
        kw = C.text(item.get("keywords"), 200) or Engine.keywords_for(question, other)
        t = app_tables.topics.add_row(agent=a, status="draft", review_note="", approved_by="", position=n, used=[title], updated=C.now(), is_demo=False,
                                      keywords=kw, **{"question_" + lang: question, "question_" + ("en" if lang == "fr" else "fr"): other, "answer_" + lang: text,
                                                      "answer_" + ("en" if lang == "fr" else "fr"): ""})
    Audit.log(a, "interview", who, t, "Kept from an interview (%s), as a draft." % ("French" if lang == "fr" else "English"))
    line = "%s\n%s" % (question, text)
    s = next((x for x in app_tables.sources.search(agent=a, title=title)), None)
    full = False
    if s is not None:
        body = (s["body"] or "") + "\n\n" + line
        s.update(body=body[:40000], words=len(body.split()))
    elif len(app_tables.sources.search(agent=a)) < 40:
        app_tables.sources.add_row(agent=a, title=title, kind="notes", lang=lang, body=line, words=len(line.split()), created=C.now(), is_demo=False)
    else:
        full = True
    a["updated"] = C.now()
    return C.ok(topic_id=t.get_id(), text=text, source="" if full else title)
