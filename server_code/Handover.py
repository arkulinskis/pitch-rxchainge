"""The person behind the agent: who a visitor can reach, and when the agent steps aside.

The agent always says it is an AI. It steps aside (reply kind "handover") when the words sound urgent, when somebody asks
for a person, or when they ask whether they are talking to one. When a question is personal, refused or unknown, the
reply also carries the contact ("person"), so the page can show it below the words.

    contact(agent)              {"set", name, phone, email, link, hours_en, hours_fr, urgent_phone, words}; applies at once,
                                without publishing. Nobody set: the agent says that nobody is there.
    public(contact)             the same for visitors (without the owner's extra urgent words)
    need(question, contact)     "urgent", "person", "ai" or ""
    personal(question)          True when it is about the visitor's own situation
    line(sub, lang, contact)    the words of a handover
The word lists below are plain rules in English and French. They will miss some urgent messages, and say so in the report.
"""
import re

import anvil.server

from . import common as C
from . import Engine
from .LiveFace import col

URGENT = """emergency|emergencies|urgent|urgently|ambulance|call 911|heart attack|chest pain|chest pains|can t breathe|cannot breathe|cant breathe
trouble breathing|choking|bleeding|unconscious|passed out|overdose|overdosed|poisoned|poisoning|suicide|suicidal|kill myself|want to die
hurt myself|harm myself|being attacked|in danger|allergic reaction|anaphylaxis|having a seizure|having a stroke|is on fire|there is a fire|threatened me
urgence|urgences|urgent|urgente|appeler le 911|crise cardiaque|douleur a la poitrine|douleurs a la poitrine|ne respire plus|peux pas respirer|peut pas respirer
mal a respirer|s etouffe|m etouffe|saigne|saignement|inconscient|inconsciente|a perdu connaissance|surdose|empoisonne|empoisonnement|suicidaire
me tuer|me suicider|veux mourir|envie de mourir|me faire du mal|en danger|reaction allergique|anaphylaxie|convulsions|au feu|un incendie|on m agresse"""
PERSON = """talk to a person|speak to a person|speak with a person|talk with a person|talk to a human|speak to a human|speak with a human|talk to someone|speak to someone
speak with someone|talk to somebody|speak to somebody|real person|human being|a human please|contact a person|call someone|reach a person|speak to an agent|talk to an agent
parler a une personne|parler avec une personne|parler a quelqu un|parler avec quelqu un|parler a un humain|parler avec un humain|vraie personne|un humain svp|etre humain
joindre quelqu un|contacter quelqu un|parler a un agent|parler a un responsable|speak to the manager|talk to the manager"""
AI = """are you a robot|are you a bot|are you an ai|are you ai|are you human|are you a human|are you real|are you a real person|are you a person|is this a bot|is this an ai|am i talking to a robot
etes vous un robot|es tu un robot|t es un robot|etes vous humain|etes vous humaine|es tu humain|es tu humaine|etes vous une ia|es tu une ia|etes vous une vraie personne|es tu une vraie personne|est ce un robot|c est un robot"""
PERSONAL = """i am allergic|i m allergic|my allergy|my allergies|my doctor|my medication|my prescription|my pills|my diagnosis|my symptoms|my pregnancy|i am pregnant|i m pregnant
my account|my order|my booking|my reservation|my refund|my bill|my invoice|my lawyer|my case|my contract|my son|my daughter|my child|my mother|my father|should i stop taking
je suis allergique|mon allergie|mes allergies|mon medecin|ma medication|mon medicament|mes medicaments|mon ordonnance|mon diagnostic|mes symptomes|ma grossesse|je suis enceinte
mon compte|ma commande|ma reservation|mon remboursement|ma facture|mon avocat|mon dossier|mon contrat|mon fils|ma fille|mon enfant|ma mere|mon pere"""
FIELDS = {"name": 60, "phone": 40, "email": 120, "link": 200, "hours_en": 120, "hours_fr": 140, "urgent_phone": 40}


def _find(lists):
    return re.compile(r"(?<!\S)(?:%s)(?!\S)" % "|".join(re.escape(p.strip()) for p in re.split(r"[|\n]", lists) if p.strip()))


_URGENT, _PERSON, _AI, _PERSONAL = _find(URGENT), _find(PERSON), _find(AI), _find(PERSONAL)


def _plain(text):
    return " ".join(Engine.words(text))


def contact(a):
    c = col(a, "contact", {})
    c = c if isinstance(c, dict) else {}
    out = {k: c.get(k) if isinstance(c.get(k), str) else "" for k in FIELDS}
    out["words"] = [w for w in (c.get("words") or []) if isinstance(w, str)]
    out["set"] = bool(out["phone"] or out["email"] or out["link"])
    return out


def public(c):
    return {k: v for k, v in (c or {}).items() if k != "words"}


def need(question, c):
    t = _plain(question)
    if not t:
        return ""
    if _URGENT.search(t) or any(re.search(r"(?<!\S)%s(?!\S)" % re.escape(_plain(w)), t) for w in (c or {}).get("words") or [] if _plain(w)):
        return "urgent"
    return "ai" if _AI.search(t) else "person" if _PERSON.search(t) else ""


def personal(question):
    return bool(_PERSONAL.search(_plain(question)))


SAY = {
    "en": {"urgent": "This sounds urgent. I'm an AI agent: I can't help with this, and nobody is reading this chat.",
           "call": "Call {p} now.", "danger": "If somebody is in danger, call your local emergency number now.",
           "ai": "I'm an AI agent, not a person. I only repeat answers {e} approved.",
           "person": "I'm an AI agent, so I can't put a person on this chat.",
           "reach": "You can reach {n} here:", "somebody": "a person", "nobody": "Nobody is set up here to take over from me.", "exp": "that a named person"},
    "fr": {"urgent": "Ça semble urgent. Je suis un agent d'IA : je ne peux pas aider pour ça, et personne ne lit cette conversation.",
           "call": "Appelez le {p} maintenant.", "danger": "Si quelqu'un est en danger, appelez tout de suite les services d'urgence de votre région.",
           "ai": "Je suis un agent d'IA, pas une personne. Je répète seulement des réponses approuvées par {e}.",
           "person": "Je suis un agent d'IA : je ne peux pas faire venir une personne dans cette conversation.",
           "reach": "Vous pouvez joindre {n} ici :", "somebody": "une personne", "nobody": "Personne n'est désigné ici pour prendre le relais.",
           "exp": "une personne désignée"},
}


def line(sub, lang, c, expert=""):
    """What the agent says when it steps aside. The page shows the phone, email and link as buttons below it, and the
    words name them too, so they are read aloud and work in text-only places."""
    L = SAY["fr" if lang == "fr" else "en"]
    who: dict = dict(c or {"set": False})
    c = who
    out = [L[sub].format(e=expert or L["exp"])]
    if sub == "urgent":
        out.append(L["call"].format(p=c["urgent_phone"]) if c.get("urgent_phone") else L["danger"])
    if c.get("set"):
        ways = ", ".join(x for x in (c["phone"], c["email"], c["link"]) if x)
        hours = c.get("hours_" + ("fr" if lang == "fr" else "en")) or c.get("hours_en") or c.get("hours_fr")
        out.append(L["reach"].format(n=c["name"] or L["somebody"]) + " " + ways + "." + (" " + hours if hours else ""))
    else:
        out.append(L["nobody"])
    return " ".join(out)


PHONE = re.compile(r"^[+0-9][0-9 ().\-]{1,24}( ?(ext|poste|#) ?[0-9]{1,6})?$")


@anvil.server.callable(require_user=True)
def save_contact(agent_id, fields):
    from . import Agents, Audit, Guard
    a, me, role = Agents.load_agent(agent_id, need=("owner",))
    f = fields if isinstance(fields, dict) else {}
    new: dict = {k: C.text(f.get(k), n) for k, n in FIELDS.items()}
    for k, what in (("phone", "phone number"), ("urgent_phone", "urgent number")):
        if new[k] and not PHONE.match(new[k]):
            return C.fail("That %s doesn't look right. Digits, spaces and + ( ) - are fine." % what)
    if new["email"] and not re.match(r"^[^@\s<>\"']+@[^@\s<>\"']+\.[A-Za-z]{2,}$", new["email"]):
        return C.fail("That email doesn't look right. Check it and try again.")
    if new["link"]:
        if "://" not in new["link"]:
            new["link"] = "https://" + new["link"]
        if not re.match(r"^https?://[^\s<>\"'/]+\.[^\s<>\"']+$", new["link"]):
            return C.fail("That web address doesn't look right. Write it like example.com/contact.")
    raw = f.get("words")
    new["words"] = [C.text(w, 60) for w in (raw if isinstance(raw, list) else []) if len(_plain(C.text(w, 60))) >= 3][:30]
    if (new["name"] or new["hours_en"] or new["hours_fr"]) and not (new["phone"] or new["email"] or new["link"]):
        return C.fail("Add at least one way to reach them: a phone number, an email or a web address.")
    try:
        a.update(contact=new, updated=C.now())
    except Exception as e:  # noqa: BLE001  a new column
        print("save_contact: %r" % (e,))
        return C.fail(Guard.NEEDS_UPDATE)
    c = contact(a)
    Audit.log(a, "contact", C.name_of(me) + " (owner)", detail="Visitors are sent to %s." % (c["name"] or "the contact given") if c["set"]
              else "Nobody: the agent tells visitors that nobody is there.")
    return C.ok(contact=c)
