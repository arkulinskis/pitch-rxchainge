"""The agent on the customer's own website: one <script> line (theme/assets/as-widget.js) that adds a small button and
opens the chat. This module is what that script talks to.

    save_widget(agent_id, fields)      owner: on/off, the websites that may show it, side, button text
    GET  /_/api/widget/agent?slug=     name, tagline, greeting, suggested questions, face
    POST /_/api/widget/ask             {"slug", "question", "lang"} -> {"text", "by", "kind", "lang"}
    GET  /_/api/widget/preview?slug=   a made-up website with the widget on it

Rules: only the live version, through Talk.live_snapshot (so Guard applies); never a generated reply, never the live
video face; only the websites the owner listed (and our own address) get an answer. A website's name is checked with
the browser's Origin header: it keeps other sites from showing the agent; the public talk page is open to anyone anyway.
"""
import datetime as dt
import html
import json
import re
import urllib.parse

import anvil
import anvil.server
from anvil.tables import app_tables
import anvil.tables.query as q

from . import common as C
from . import Agents, Audit, DemoData, Engine, Guard, Lifetime, LiveFace, Privacy, Talk

HOURLY = 300        # logged questions per agent and hour through the widget
SIDES = ("right", "left")
COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")


def _conf(a):
    w = LiveFace.col(a, "widget", {})
    w = w if isinstance(w, dict) else {}
    return {"on": bool(w.get("on")), "sites": [s for s in (w.get("sites") or []) if isinstance(s, str)],
            "side": w.get("side") if w.get("side") in SIDES else "right", "label": w.get("label") or "",
            "color": w.get("color") if isinstance(w.get("color"), str) and COLOR.match(w["color"]) else "", "text_only": bool(w.get("text_only"))}


def settings_view(a, role):
    c = _conf(a)
    if a["is_demo"]:
        c["on"] = True
    return dict(c, open=c["on"] and bool(a["live_version"]), sites=c["sites"] if role in ("owner", "expert", "admin") else [])


def site_of(text):
    """"https://www.Example.com/page" -> "example.com" ("" when it isn't a website address)."""
    s = C.text(text, 200).lower()
    s = urllib.parse.urlsplit(s if "//" in s else "//" + s).hostname or ""
    s = s[4:] if s.startswith("www.") else s
    return s if s == "localhost" or re.match(r"^([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+[a-z][a-z0-9-]+$", s) else ""


@anvil.server.callable(require_user=True)
def save_widget(agent_id, fields):
    a, me, role = Agents.load_agent(agent_id, need=("owner",))
    f = fields if isinstance(fields, dict) else {}
    on = bool(f.get("on"))
    if on and not Lifetime.unlocked(me):
        return dict(C.fail("The website widget comes with lifetime access."), lifetime=True)
    given = f.get("sites")
    raw = [x for x in given if C.text(x, 200)] if isinstance(given, list) else []
    sites = [site_of(x) for x in raw]
    if "" in sites:
        return C.fail("“%s” isn't a website address. Write it like example.com." % C.text(raw[sites.index("")], 60))
    if len(sites) > 20:
        return C.fail("Up to 20 websites, please.")
    if on and not sites:
        return C.fail("Add the website that will show it, for example example.com.")
    new = {"on": on, "sites": list(dict.fromkeys(sites)), "side": f.get("side") if f.get("side") in SIDES else "right",
           "label": C.text(f.get("label"), 40), "color": C.text(f.get("color"), 9), "text_only": bool(f.get("text_only"))}
    if new["color"] and not COLOR.match(new["color"]):
        return C.fail("Write the colour like #1A6B5C, or leave it empty for ours.")
    old = _conf(a)
    try:
        a["widget"] = new
    except Exception as e:  # noqa: BLE001  a new column
        print("save_widget: %r" % (e,))
        return C.fail(Guard.NEEDS_UPDATE)
    if (old["on"], old["sites"]) != (new["on"], new["sites"]):
        Audit.log(a, "widget", C.name_of(me) + " (owner)", detail=("On: " + ", ".join(new["sites"])) if on else "Off")
    return C.ok(widget=settings_view(a, role))


# ---------------------------------------------------------------- what the script on the website calls
def _host(url):
    return (urllib.parse.urlsplit(url or "").hostname or "").lower()


def _header(name):
    h = anvil.server.request.headers or {}
    return h.get(name) or h.get(name.title()) or ""


def _caller():
    """(the website asking, the Origin to answer to). A same-page request may carry only a Referer."""
    origin = _header("origin")
    return _host(origin or _header("referer")), origin if origin not in ("", "null") else ""


def _allowed(a, host):
    own = _host(anvil.server.get_app_origin())
    if host and host == own:
        return True
    c = _conf(a)
    if not (c["on"] and host):
        return False
    host = host[4:] if host.startswith("www.") else host
    return any(host == s or host.endswith("." + s) for s in c["sites"])


def _find(slug):
    """(agent, snapshot, problem) for one request."""
    DemoData.ensure_loaded()
    a = app_tables.agents.get(slug=C.text(slug, 60)) if slug else None
    if a is None or not a["live_version"]:
        return None, None, (404, "This agent isn't published.")
    if not a["is_demo"] and not (_conf(a)["on"] and Lifetime.unlocked(a["owner"])):
        return None, None, (403, "The website widget is off for this agent.")
    host, origin = _caller()
    if not _allowed(a, host):
        return None, None, (403, "This website isn't on the agent's list. Its owner can add it on the Publish tab.")
    return a, Talk.live_snapshot(a), None


def _reply(status, data):
    host, origin = _caller()
    h = {"content-type": "application/json; charset=utf-8", "cache-control": "no-store", "vary": "Origin"}
    if origin:
        h["access-control-allow-origin"] = origin
    return anvil.server.HttpResponse(status, json.dumps(data, ensure_ascii=False), h)


@anvil.server.http_endpoint("/widget/agent", methods=["GET"])
def widget_agent(slug="", **kw):
    a, snap, problem = _find(slug)
    if problem:
        return _reply(problem[0], {"ok": False, "error": problem[1]})
    v = Talk.public_view(a, snap)
    c = _conf(a)
    keep = ("name", "tagline_en", "tagline_fr", "greeting_en", "greeting_fr", "suggest_en", "suggest_fr", "face", "expert_name", "contact", "keep_days")
    return _reply(200, dict({k: v[k] for k in keep}, ok=True, side=c["side"], label=c["label"], demo=bool(a["is_demo"]), color=c["color"], text_only=c["text_only"],
                            poster=v["live"]["poster"], talk="#talk/" + a["slug"]))


@anvil.server.http_endpoint("/widget/ask", methods=["POST"])
def widget_ask(**kw):
    try:
        raw = anvil.server.request.body
        raw = raw.get_bytes() if isinstance(raw, anvil.Media) else raw
        body = json.loads(raw or b"{}")
        assert isinstance(body, dict)
    except Exception:
        return _reply(400, {"ok": False, "error": "That didn't come through."})
    a, snap, problem = _find(body.get("slug"))
    if problem:
        return _reply(problem[0], {"ok": False, "error": problem[1]})
    question = C.text(body.get("question"), 300)
    if len(question) < 2:
        return _reply(200, {"ok": False, "error": "Type a question first."})
    hour = C.now() - dt.timedelta(hours=1)
    if len(app_tables.asks.search(agent=a, mode="widget", created=q.greater_than(hour))) >= HOURLY:
        return _reply(429, {"ok": False, "error": "A lot of people are asking right now. Please try again a little later."})
    lang = Engine.lang_of(question, unsure="fr" if body.get("lang") == "fr" else "en")   # answer in the language they typed
    r = Talk.answer(question, lang, snap, snap.get("expert_name") or "", a["domain"] or "", a["live_version"] or 0)
    Privacy.log(a, question, r, a["live_version"], "widget")
    return _reply(200, {"ok": True, "text": r["text"], "by": r["by"], "kind": r["kind"], "lang": r["lang"], "person": r["person"], "urgent": r.get("sub") == "urgent" or bool(r.get("urgent")),
                        "proof": "#proof/%s/%d/%s" % (a["slug"], a["live_version"], r["fp"]) if r["kind"] == "answer" else ""})


PREVIEW = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex"><title>Example website with %(name)s</title><style>
body{margin:0;font:17px/1.6 Georgia,serif;color:#2b2620;background:#fbf7ef}
.note{font:600 14px/1.4 system-ui,sans-serif;background:#2b2620;color:#fff;padding:10px 20px}
header{display:flex;gap:28px;align-items:center;padding:22px 6vw;font-family:system-ui,sans-serif;font-size:15px;color:#574c3f}
header b{font:700 22px Georgia,serif;color:#2b2620;margin-right:auto}
main{max-width:720px;padding:7vh 6vw 160px}h1{font-size:clamp(32px,6vw,54px);line-height:1.1;margin:0 0 18px;text-wrap:balance}
.pic{height:210px;margin:32px 0;border-radius:4px;background:linear-gradient(170deg,#e9d3ad 0 55%%,#a56a43 55%% 62%%,#6d8a6a 62%%)}
@media(max-width:560px){header span{display:none}}</style></head><body>
<div class="note">A made-up website, to show the widget. %(name)s is in the corner.</div>
<header><b>Rue des Arts</b><span>Visit</span><span>Stories</span><span>Contact</span></header>
<main><h1>A small site that needed someone at the door</h1><p>Visitors have questions at ten in the evening. The person who knows the answers
is at dinner. So their approved answers stay here, in the corner of the page.</p><div class="pic"></div>
<p>Open the button at the bottom and ask something in English or in French. The answers are word for word what the expert approved;
anything else gets an honest "I don't know".</p></main>
<script src="%(js)s" data-agent="%(slug)s" async></script></body></html>"""


@anvil.server.http_endpoint("/widget/preview", methods=["GET"])
def widget_preview(slug="", **kw):
    a = app_tables.agents.get(slug=C.text(slug, 60)) if slug else None
    open_ = a is not None and a["live_version"] and (a["is_demo"] or (_conf(a)["on"] and Lifetime.unlocked(a["owner"])))
    h = {"content-type": "text/html; charset=utf-8", "cache-control": "no-store"}
    if not open_:
        return anvil.server.HttpResponse(404, "<!doctype html><title>Not available</title><p>This agent isn't published, or its widget is off.</p>", h)
    name = (Talk.live_snapshot(a) or {}).get("name") or "the agent"
    return anvil.server.HttpResponse(200, PREVIEW % {
        "name": html.escape(name), "slug": html.escape(a["slug"], quote=True),
        "js": html.escape(anvil.server.get_app_origin().rstrip("/") + "/_/theme/as-widget.js", quote=True)}, h)
