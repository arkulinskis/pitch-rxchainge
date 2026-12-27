"""The pronunciation list: how the voice should say a name, a place or a short form, per language. The written words never
change. It is part of a version (it goes live with Publish), every change is in the audit trail, and small words that could
turn an answer around (not, never, sans ...) are refused.

    spoken(text, lang, items)     the text for the voice: the studio PC gets it as plain text, the browser does the same
                                  itself (AS.sayAs in theme/assets/as-face.js: keep the two alike)
    items = [{"w": "CLSC", "en": "C L S C", "fr": "cé elle esse cé"}]
"""
import re

import anvil.server

from . import common as C
from . import Engine

LIMIT = 150
INTRO = {"en": "Before we start: I'm an AI agent, not a person.", "fr": "Avant de commencer : je suis un agent d'IA, pas une personne."}
KEEP = set("not no never don t doesn isn aren can cannot won without only except unless ne pas non jamais sans rien aucun aucune sauf seulement plus "
           "yes oui si must should doit faut".split())


def clean(items):
    return [x for x in (items or []) if isinstance(x, dict) and x.get("w")]


def spoken(text, lang, items):
    key = "fr" if lang == "fr" else "en"
    use = {x["w"].lower(): x[key] for x in clean(items) if x.get(key)}
    if not use or not text:
        return text or ""
    alts = "|".join(re.escape(w) for w in sorted(use, key=len, reverse=True))   # the longest name wins; one pass only
    return re.sub(r"(?<!\w)(?:%s)(?!\w)" % alts, lambda m: use.get(m.group(0).lower(), m.group(0)), text, flags=re.IGNORECASE)


@anvil.server.callable(require_user=True)
@C.transaction
def save_word(agent_id, word, en="", fr="", old=""):
    """Add a word, or change the entry `old`. Both ways of saying it empty = remove it."""
    from . import Agents, Audit, Guard, Topics
    a, me, role = Agents.load_agent(agent_id, need=("owner", "expert"))
    from .LiveFace import col
    items = [dict(x) for x in clean(col(a, "say_as", []))]
    word, en, fr = C.text(word, 60), C.text(en, 120), C.text(fr, 120)
    if old:
        items = [x for x in items if x["w"].lower() != C.text(old, 60).lower()]
    if en or fr:
        if len(word) < 2 and not word.isalnum():
            return C.fail("Write the word as it stands in the answers.")
        if not Engine.words(word) or all(w in KEEP for w in Engine.words(word)):
            return C.fail("“%s” can't be on this list: changing how it sounds could turn an answer around." % word)
        if any(x["w"].lower() == word.lower() for x in items):
            return C.fail("“%s” is already on the list." % word)
        if len(items) >= LIMIT:
            return C.fail("The list holds %d words. Remove one first." % LIMIT)
        items.append({"w": word, "en": en, "fr": fr})
    elif not old:
        return C.fail("Write how it should sound, in English or in French.")
    items.sort(key=lambda x: Engine.strip_accents(x["w"].lower()))
    if "say_as" not in {c["name"] for c in _columns()}:
        return C.fail(Guard.NEEDS_UPDATE)
    a.update(say_as=items, updated=C.now())
    Audit.log(a, "say_as", Topics.actor(me, role, a), detail=("%s: %s" % (word, " / ".join(x for x in (en, fr) if x))) if en or fr else "Removed: %s" % C.text(old, 60))
    return C.ok(items=items)


def _columns():
    from anvil.tables import app_tables
    return app_tables.agents.list_columns()
