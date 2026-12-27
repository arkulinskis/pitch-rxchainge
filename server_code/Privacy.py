"""What is kept of the questions people type, and for how long.

    mask(text, lang)      email addresses, phone numbers and long number codes are replaced BEFORE a question is saved
    keep_days(agent)      how long the words are kept (the owner chooses; 90 days when nothing was chosen)
    prune(agent)          deletes the words of older questions. The row stays without words, so the totals stay right.
                          There is no background job: this runs when a question comes in or somebody opens the agent.
    log(agent, ...)       the one place a visitor's question is written down. Refused subjects and questions handed to a
                          person are only counted: their words, often the most private ones, are never saved.
    visitor_rows(agent)   answered and unanswered questions from the public page and the website
"""
import datetime as dt
import re

import anvil.server
from anvil.tables import app_tables
import anvil.tables.query as q

from . import common as C
from . import Engine
from .LiveFace import col

KEEP = (7, 30, 90, 180, 365)
USUAL = 90
DEMO_DAYS = 7
WORDLESS = ("refused", "handover")
EMAIL = re.compile(r"[^\s@<>\"',;:()]+@[^\s@<>\"',;:()]+\.[^\W\d_]{2,}", re.UNICODE)
PHONE = re.compile(r"(?<![\w.])\+?\(?\d(?:[\s().\-/]{0,2}\d){8,}(?!\w)|(?<![\w.])\d{3}[\s.\-]\d{4}(?![\w])")
CODE = re.compile(r"(?<!\w)[A-Za-z]{4}[\s\-]?\d{4}[\s\-]?\d{4}(?!\w)")       # health card shape: four letters, eight digits
WORD = {"en": ("[email]", "[phone or number]", "[card number]"), "fr": ("[courriel]", "[téléphone ou numéro]", "[numéro de carte]")}


def mask(text, lang="en"):
    e, p, c = WORD["fr" if lang == "fr" else "en"]
    return PHONE.sub(p, CODE.sub(c, EMAIL.sub(e, text or "")))


def keep_days(a):
    if a["is_demo"]:
        return DEMO_DAYS
    d = col(a, "keep_days", 0)
    return int(d) if isinstance(d, (int, float)) and int(d) in KEEP else USUAL


def prune(a):
    """Delete the words of questions older than keep_days. Returns how many. A demo agent's own examples stay."""
    old = C.now() - dt.timedelta(days=keep_days(a))
    n = 0
    for r in app_tables.asks.search(agent=a, created=q.less_than(old), question=q.not_("")):
        if not r["question"] or (a["is_demo"] and not col(r, "kind")):
            continue
        r.update(question="", resolved=True)
        if col(r, "reply"):
            r["reply"] = ""
        n += 1
    return n


def log(a, question, r, version, mode, reply=""):
    """r = the reply (Talk.answer). mode = live, widget or preview. reply = the AI model's words, for the team."""
    kind = r["kind"]
    if kind not in ("answer", "unknown", "generated", "held") + WORDLESS or (mode == "preview" and (a["is_demo"] or kind in WORDLESS)):
        return
    quiet = kind in WORDLESS
    row: dict = dict(agent=a, question="" if quiet else mask(question, r["lang"]), lang=Engine.lang_of(question, unsure=r["lang"]), topic_id=r["topic_id"] or "",
               answered=kind == "answer", version=version, mode=mode, resolved=quiet, created=C.now(), is_demo=bool(a["is_demo"]))
    new = None
    try:
        new = app_tables.asks.add_row(kind=kind, **row)
    except Exception as e:  # noqa: BLE001  the column is new: before the database update a count can't be told from a gap
        print("asks.kind not saved: %r" % (e,))
        if quiet:
            return
        new = app_tables.asks.add_row(**row)
    if reply:
        try:  # its own statement: a missing column must not lose the question
            new["reply"] = mask(reply, r["lang"])
        except Exception as e:  # noqa: BLE001
            print("asks.reply not saved: %r" % (e,))
    prune(a)


def visitor_rows(a):
    rs = list(app_tables.asks.search(agent=a, mode="live")) + list(app_tables.asks.search(agent=a, mode="widget"))
    return [r for r in rs if col(r, "kind") not in WORDLESS]


@anvil.server.callable(require_user=True)
def set_keep_days(agent_id, days):
    from . import Agents, Audit, Guard, Topics
    a, me, role = Agents.load_agent(agent_id, need=("owner",))
    days = int(days) if isinstance(days, (int, float)) and not isinstance(days, bool) else 0
    if days not in KEEP:
        return C.fail("Pick one of the choices.")
    try:
        a["keep_days"] = days
    except Exception as e:  # noqa: BLE001  a new column
        print("set_keep_days: %r" % (e,))
        return C.fail(Guard.NEEDS_UPDATE)
    Audit.log(a, "keep_days", Topics.actor(me, role, a), detail="%d days. Older words were deleted, the counts stay." % days)
    return C.ok(days=days, gone=prune(a))
