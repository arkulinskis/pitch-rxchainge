"""Tools a gap answer may use. The studio PC's model only ASKS for a tool; this app decides and runs it.

    pass_to_expert   queue the question for the agent's expert (audit trail), tell the visitor who will follow up
    place_details    address, opening hours, phone and website of a place, from OpenStreetMap (free, no key)
    search_sources   the passages of this agent's own sources that fit a query
    web_search       a web search (Tavily), only when the App Secret tavily_api_key is set

How a call travels: Talk.respond -> LiveFace.generate hands the PC the tools this agent's owner switched on, as
function specs, plus a signed ticket (agent + tools + expiry, signed with the PC's secret). The model on the PC
answers with a tool call; pc/bridge.py calls face_pc_tool(ticket, name, args) back over Uplink; this module checks
the caller (Uplink server key), the ticket and the agent's current switches, runs the tool, and returns
{"result": text for the model, "label": words for the visitor's "Why this answer?"}. Nothing else can be run.
"""
import datetime as dt
import hashlib
import hmac
import json
import time
from typing import Any

import anvil.http
import anvil.secrets
import anvil.server
from anvil.tables import app_tables

from . import common as C
from . import Audit, Engine, LiveFace

TOOLS = {
    "pass_to_expert": {"label": "Pass to the expert", "needs": "",
                       "about": "When the visitor wants a person, or it can't answer: the question goes to the expert."},
    "place_details": {"label": "Place details", "needs": "",
                      "about": "Address, opening hours, phone and website from OpenStreetMap."},
    "search_sources": {"label": "Search the sources", "needs": "",
                       "about": "Finds the passages of this agent's sources that fit the question."},
    "web_search": {"label": "Web search", "needs": "tavily_api_key",
                   "about": "Searches the web and answers from what it finds (App Secret tavily_api_key)."},
}
TICKET_S = 120
UA = "AgentStudio/1.1 (+https://pitch-for-rxchainge.anvil.app)"


def _secret(name):
    try:
        return (anvil.secrets.get_secret(name) or "").strip()
    except Exception:
        return ""


def available():
    """Tool names this app can run right now (web search needs its key)."""
    return [k for k, t in TOOLS.items() if not t["needs"] or _secret(t["needs"])]


def catalog():
    """For the editor and Admin: every tool, its words, and whether it can run here."""
    ok = set(available())
    return [{"key": k, "label": t["label"], "about": t["about"], "ready": k in ok} for k, t in TOOLS.items()]


def clean(names):
    return [n for n in dict.fromkeys(names or []) if n in TOOLS]


def specs(names, expert=""):
    """Ollama / OpenAI-style function specs for the model."""
    who = expert or "the expert"
    s = {
        "pass_to_expert": ("Pass the visitor's question to %s, the human expert behind this agent, when the visitor asks "
                           "for a person or you can't answer well. Then tell the visitor %s will see it." % (who, who),
                           {"reason": {"type": "string", "description": "One short line: why it's passed on"}}, []),
        "place_details": ("Look up a real place (restaurant, shop, clinic) on OpenStreetMap: address, opening hours, "
                          "phone, website, and the local time now. Use it for 'is it open', 'where is it', 'what are "
                          "the hours'.",
                          {"name": {"type": "string", "description": "The place's name"},
                           "city": {"type": "string", "description": "City, default Montréal"}}, ["name"]),
        "search_sources": ("Search this agent's own approved sources for passages about a topic. Use it before "
                           "answering from general knowledge.",
                           {"query": {"type": "string", "description": "What to look for, a few words"}}, ["query"]),
        "web_search": ("Search the web for current information. Use it only when the sources and other tools can't "
                       "answer; say the answer comes from the web.",
                       {"query": {"type": "string", "description": "The search query"}}, ["query"]),
    }
    out = []
    for n in clean(names):
        desc, props, req = s[n]
        out.append({"type": "function", "function": {"name": n, "description": desc,
                                                     "parameters": {"type": "object", "properties": props,
                                                                    "required": req}}})
    return out


# ---------------------------------------------------------------- the ticket the PC carries back
def _sig(body, key):
    return hmac.new(key.encode(), json.dumps(body, sort_keys=True).encode(), hashlib.sha256).hexdigest()


def ticket(a, names, question, lang):
    key = LiveFace.pc_state().get("secret") or ""
    body = {"agent": a.get_id(), "tools": clean(names), "exp": int(time.time()) + TICKET_S,
            "q": C.text(question, 300), "lang": "fr" if lang == "fr" else "en"}
    return dict(body, sig=_sig(body, key)) if key else None


def _check(t):
    if not isinstance(t, dict):
        return None
    key = LiveFace.pc_state().get("secret") or ""
    body = {k: t.get(k) for k in ("agent", "tools", "exp", "q", "lang")}
    if not key or not hmac.compare_digest(str(t.get("sig") or ""), _sig(body, key)):
        return None
    if int(body["exp"] or 0) < time.time():
        return None
    return body


@anvil.server.callable
def face_pc_tool(tkt=None, name="", args=None):
    """The studio PC asks for one tool while it writes a gap answer. Only the PC (Uplink server key) gets in."""
    if not LiveFace._trusted():
        raise anvil.server.PermissionDenied("Only the studio PC may call this.")
    body = _check(tkt)
    if body is None:
        return {"result": "Tool not available (expired or invalid request).", "label": ""}
    a = app_tables.agents.get_by_id(body["agent"]) if body.get("agent") else None
    name = str(name or "")
    if a is None or name not in body["tools"] or name not in LiveFace.tools_for(a):
        return {"result": "That tool isn't switched on for this agent.", "label": ""}
    args = args if isinstance(args, dict) else {}
    try:
        return run(a, name, args, body["q"], body["lang"])
    except Exception as e:
        print("[tools] %s failed: %r" % (name, e))
        return {"result": "The tool didn't answer just now.", "label": TOOLS[name]["label"] + " (no answer)"}


def run(a, name, args, question, lang):
    return {"pass_to_expert": _expert, "place_details": _place, "search_sources": _sources,
            "web_search": _web}[name](a, args, question, lang)


# ---------------------------------------------------------------- the tools
def _expert(a, args, question, lang):
    who = a["expert_name"] or "the team"
    Audit.log(a, "escalated", "Agent", detail=C.text("%s · %s" % (question, args.get("reason") or ""), 300))
    return {"result": "Done: the question is now in %s's queue in Agent Studio. Tell the visitor %s will see it and the "
                      "answer will be added to this guide." % (who, who),
            "label": "Passed to %s" % who}


def _now_local():
    try:
        from zoneinfo import ZoneInfo
        return dt.datetime.now(ZoneInfo("America/Toronto"))
    except Exception:
        return dt.datetime.utcnow() - dt.timedelta(hours=5)


def _place(a, args, question, lang):
    q = C.text(args.get("name"), 100)
    city = C.text(args.get("city"), 60) or "Montréal"
    if not q:
        return {"result": "No place name given.", "label": ""}
    hits: Any = anvil.http.request(
        "https://nominatim.openstreetmap.org/search?q=" +
        anvil.http.url_encode("%s, %s" % (q, city)) + "&format=jsonv2&extratags=1&addressdetails=1&limit=3",
        json=True, headers={"User-Agent": UA, "Accept-Language": lang}, timeout=8)
    now = _now_local()
    lines = ["Local time now: %s." % now.strftime("%A %H:%M")]
    for h in (hits or [])[:3]:
        tags = h.get("extratags") or {}
        ad = h.get("address") or {}
        addr = ", ".join(x for x in [" ".join(x for x in [ad.get("house_number"), ad.get("road")] if x),
                                     ad.get("city") or ad.get("town") or ""] if x)
        parts = ["%s (%s)" % (h.get("name") or h.get("display_name", "").split(",")[0], h.get("type") or "place"),
                 "address: " + (addr or h.get("display_name", "")[:120])]
        for k, label in (("opening_hours", "opening hours (OpenStreetMap format)"), ("phone", "phone"),
                         ("contact:phone", "phone"), ("website", "website"), ("contact:website", "website")):
            if tags.get(k):
                parts.append("%s: %s" % (label, tags[k]))
        lines.append("; ".join(parts))
    if len(lines) == 1:
        lines.append("No place found on OpenStreetMap for '%s' in %s." % (q, city))
    lines.append("Hours on OpenStreetMap can be out of date: suggest calling ahead.")
    return {"result": "\n".join(lines), "label": "Place details: %s (OpenStreetMap)" % q}


def _sources(a, args, question, lang):
    query = C.text(args.get("query"), 200) or question
    want = set(Engine.tokens(query))
    scored = []
    for s in app_tables.sources.search(agent=a):
        for para in [p.strip() for p in (s["body"] or "").split("\n") if p.strip()]:
            hit = len(want & set(Engine.tokens(para)))
            if hit:
                scored.append((hit, s["title"] or "Source", para[:500]))
    scored.sort(key=lambda x: -x[0])
    if not scored:
        return {"result": "Nothing in the sources mentions that.", "label": "Searched the sources (nothing found)"}
    top = scored[:4]
    return {"result": "\n".join("[%s] %s" % (t, p) for _, t, p in top),
            "label": "Searched the sources: " + ", ".join(dict.fromkeys(t for _, t, _ in top))}


def _web(a, args, question, lang):
    key = _secret("tavily_api_key")
    query = C.text(args.get("query"), 200) or question
    if not key:
        return {"result": "Web search isn't set up.", "label": ""}
    r: Any = anvil.http.request("https://api.tavily.com/search", method="POST", json=True, timeout=10,
                           headers={"Authorization": "Bearer " + key},
                           data={"query": query, "max_results": 4, "search_depth": "basic"})
    res = (r or {}).get("results") or []
    if not res:
        return {"result": "The web search found nothing useful.", "label": "Web search (nothing found)"}
    sites = [x.get("url", "").split("/")[2] if x.get("url", "").count("/") >= 2 else "" for x in res[:4]]
    return {"result": "\n".join("[%s] %s: %s" % (s, x.get("title", ""), (x.get("content") or "")[:400])
                                for s, x in zip(sites, res[:4])),
            "label": "Web search: " + ", ".join(dict.fromkeys(s for s in sites if s))}
