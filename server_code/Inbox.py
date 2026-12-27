"""Asked, not answered: the open questions, grouped so that one answer can settle several.

Grouping is by plain rules, no AI: questions that share enough words belong together. A small list of everyday words has
the same meaning in English and French (parking = stationnement), so both languages meet in one group. The person can untick
a question that doesn't belong, and after writing the answer the app checks which of them the new topic really catches.

    groups(rows)                          [{theme, count, langs, example, example_fr, keywords, questions: [...], ids}]
    settle(agent_id, topic_id, ids)       after a draft: closes the questions this topic will answer, names the others
"""
import re

import anvil.server
from anvil.tables import app_tables

from . import common as C
from . import Agents, Engine
from .LiveFace import col

SAME = """parking park stationnement stationner garer|price prix cost cout tarif tarifs expensive cher chere combien|hour hours horaire horaires heure heures
open ouvert ouverte ouvre opening ouverture|close closed closing ferme fermee fermeture|child children kid kids enfant enfants famille family|vegetarian vegetarien vegetarienne vegan vegane vegetalien
gluten celiac coeliaque|patio terrace terrasse terrasses|reservation reservations reserve reserver booking book|dog dogs pet pets chien chiens animal animaux|wheelchair accessible accessibility fauteuil roulant accessibilite
wifi internet|breakfast brunch dejeuner|lunch diner midi|dinner supper souper soir evening|dessert desserts sucre sweet|coffee cafe cafes|beer biere bieres|wine vin vins|bread pain|cheese fromage|fish poisson seafood fruits mer
meat viande|kosher casher|halal|birthday anniversaire fete|group groups groupe groupes|delivery deliver livraison livrer|cash comptant argent|card carte|tip pourboire|bathroom toilet toilette toilettes|metro subway|bus autobus|airport aeroport
student etudiant etudiants|sunday dimanche|monday lundi|night nuit late tard|view vue|music musique|gift cadeau|weather meteo|smoking fumer
bird birds parrot parrots oiseau oiseaux perroquet perroquets|bicycle bicycles bike bikes velo velos bicyclette|taxi cab|train gare|snow neige|rain pluie|winter hiver
baby stroller bebe poussette|nut nuts peanut peanuts noix arachide arachides|chicken poulet|egg eggs oeuf oeufs|ice glace glacee|bakery boulangerie|street rue
refund remboursement rembourser|cancel annuler annulation|receipt invoice recu facture|language langue|quiet calme tranquille|cheap inexpensive abordable|romantic romantique|charging borne recharge"""
CANON: dict = {}
for _i, _line in enumerate(re.split(r"[|\n]", SAME)):
    for _w in _line.split():
        CANON.setdefault(Engine.stem(_w), "=%d" % _i)


def concepts(question):
    """The words a question is grouped by: stems without small words, with the bilingual ones made equal."""
    return set(CANON.get(t, t) for t in Engine.tokens(_bare(question)))


def _bare(text):
    """Without the marks Privacy.mask left ([email])."""
    return re.sub(r"\[[^\]]*\]", " ", text)


def _weight(cs):
    return sum(2 if c[0] == "=" else 1 for c in cs)      # a known everyday word says more about the subject than any other


def groups(rows):
    out: list = []
    for r in rows:
        text = r["question"] or ""
        if not text:
            continue
        key, cs = " ".join(Engine.words(text)), concepts(text)
        best, best_s = None, 0.0
        for g in out:
            if key in g["q"]:
                best, best_s = g, 9.0
                break
            inter = _weight(cs & g["core"])
            s = inter / max(1, min(_weight(cs), _weight(g["core"])))
            if inter and s >= 0.5 and s > best_s:
                best, best_s = g, s
        if best is None:
            best = {"core": set(cs), "q": {}, "words": {}}
            out.append(best)
        qs: dict = best["q"]  # type: ignore
        words: dict = best["words"]  # type: ignore
        item: dict = qs.get(key) or {}
        if not item:
            item = qs[key] = {"text": text, "lang": r["lang"] or "en", "count": 0, "ids": [], "when": C.iso(r["created"]) or "", "modes": [], "reply": ""}
            for w in dict.fromkeys(re.findall(r"\w+", _bare(text).lower())):
                if Engine.strip_accents(w) not in Engine.STOP and len(w) > 2:
                    words[w] = words.get(w, 0) + 1
        item["count"] += 1
        item["ids"].append(r.get_id())
        item["when"] = max(item["when"], C.iso(r["created"]) or "")
        if (r["mode"] or "live") not in item["modes"]:
            item["modes"].append(r["mode"] or "live")
        item["reply"] = item["reply"] or col(r, "reply")
    done = []
    for g in out:
        asked = sorted(g["q"].values(), key=lambda x: (-x["count"], x["when"]))
        by_count = sorted(g["words"].items(), key=lambda kv: (-kv[1], kv[0]))
        first = lambda lang: next((x["text"] for x in sorted(asked, key=lambda x: "[" in x["text"]) if x["lang"] == lang), "")  # noqa: E731
        kw: list = []
        for x in asked:
            kw += [t for t in Engine.tokens(_bare(x["text"])) if t not in kw]
        ids = [i for x in asked for i in x["ids"]]
        done.append({"theme": ", ".join(w for w, n in by_count[:3]) or "other", "count": len(ids), "questions": asked[:20], "ids": ids[:200],
                     "example": first("en"), "example_fr": first("fr"), "keywords": " ".join(kw)[:190].rsplit(" ", 1)[0] if len(" ".join(kw)) > 190 else " ".join(kw),
                     "langs": sorted(set(x["lang"] for x in asked)), "when": max(x["when"] for x in asked)})
    done.sort(key=lambda c: (-c["count"], c["theme"]))
    return done


def open_groups(a):
    from . import Privacy
    Privacy.prune(a)
    rows = sorted(app_tables.asks.search(agent=a, answered=False, resolved=False), key=lambda r: C.iso(r["created"]) or "", reverse=True)
    return groups(rows)[:60]


@anvil.server.callable(require_user=True)
def settle(agent_id, topic_id, ids):
    """The topic was just written for these questions: which of them would it answer once it is approved?"""
    a, me, role = Agents.load_agent(agent_id, need=("owner", "expert"))
    t = C.row_by_id(app_tables.topics, topic_id)
    if t is None or t["agent"] != a:
        return C.fail("That topic no longer exists.")
    mine = {k: t[k] or "" for k in ("question_en", "question_fr", "answer_en", "answer_fr", "keywords")}
    mine["id"] = topic_id
    others = [{k: x[k] or "" for k in ("question_en", "question_fr", "answer_en", "answer_fr", "keywords")}
              for x in app_tables.topics.search(agent=a, status="approved") if x != t]
    closed, missed = 0, []
    for i in (ids if isinstance(ids, list) else [])[:200]:
        r = C.row_by_id(app_tables.asks, i)
        if r is None or r["agent"] != a or r["resolved"] or not r["question"]:
            continue
        hit, s = Engine.best_topic(r["question"], [mine])
        other, s2 = Engine.best_topic(r["question"], others)
        if hit is not None and s >= s2:
            r.update(resolved=True, topic_id=topic_id)
            closed += 1
        elif r["question"] not in missed:
            missed.append(r["question"])
    return C.ok(closed=closed, missed=missed[:10])
