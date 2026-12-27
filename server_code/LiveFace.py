"""The live face: a photo-real agent on video, rendered on the studio PC and steered from here.

This app decides WHAT an agent says (approved answers, receipts, gaps). The studio PC (pc/bridge.py, next to the
face server) decides how it looks and sounds: it joins over Anvil Uplink, says hello every 30 s with a secret only
the server keeps, and from then on the server can ask it to

    face_pc_offer     open a seat for one visitor: WebRTC offer in, answer out (video + voice then flow PC <-> browser)
    face_pc_say       speak these approved words on that visitor's video
    face_pc_hear      turn a hold-to-speak clip into text
    face_pc_generate  phrase a gap answer (optional, needs the PC's AI model): from approved material only, or
                      freely ("open"), with the tools the owner switched on (Tools.py runs them, on the PC's request)
    face_pc_stop / face_pc_close / face_pc_status

The browser never talks to the PC except for the media itself: every request passes through the callables below,
which check the agent, the visitor's own live session (kept in anvil.server.session) and the rate limits.
With the PC off, nothing breaks: talk pages keep their drawn face.

App Secrets (optional): cf_turn_key_id + cf_turn_api_token = Cloudflare Realtime TURN, the relay that gets video
through strict networks (phones on mobile data). Without them only direct connections work.
"""
import datetime as dt
import typing

import anvil.http
import anvil.secrets
import anvil.server
from anvil.tables import TransactionConflict, app_tables

from . import common as C

PC_KEY = "face_pc"      # app_settings: what the studio PC last said about itself (server-only)
ONLINE_S = 100          # the PC says hello every 30 s
# Photo faces an agent can wear. The PC must have prepared the same id (agent-face: data/avatars/<id>).
PHOTO_FACES = {
    "mireille": {"label": "Mireille", "about": "Early forties, brown bob, round glasses. An invented face.",
                 "poster": "_/theme/faces/mireille.jpg"},
    "theo": {"label": "Théo", "about": "Early thirties, short cropped hair, trimmed beard. An invented face.",
             "poster": "_/theme/faces/theo.jpg"},
    "margaux": {"label": "Margaux", "about": "Late thirties, long auburn hair, navy silk scarf. An invented face.",
                "poster": "_/theme/faces/margaux.jpg"},
}
STUN = [{"urls": "stun:stun.cloudflare.com:3478"}]
GONE_ERRORS = {"NoServerFunctionError", "UplinkDisconnectedError", "RuntimeUnavailableError"}
OFFLINE = "The live face is offline right now. You can keep chatting with the drawn face."
BUSY = "Every seat at the live face is taken right now. Try again in a minute, or keep chatting with the drawn face."


class Away(Exception):
    """The studio PC can't be reached (off, restarting, or it refused)."""


# ---------------------------------------------------------------- the studio PC
def _trusted():
    caller = getattr(anvil.server.context, "remote_caller", None)
    return bool(caller is not None and getattr(caller, "is_trusted", False))


def pc_state():
    st = C.get_setting(PC_KEY)
    return st if isinstance(st, dict) else {}


def pc_online(st=None):
    st = pc_state() if st is None else st
    try:
        seen = dt.datetime.fromisoformat(st.get("at") or "")
    except ValueError:
        return False
    return (C.now() - seen).total_seconds() < ONLINE_S


def _int(v, default=0):
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


@anvil.server.callable
def face_pc_hello(info=None):
    """The studio PC's heartbeat. Only code holding the app's server Uplink key gets in."""
    if not _trusted():
        raise anvil.server.PermissionDenied("Only the studio PC may call this.")
    info = info if isinstance(info, dict) else {}
    secret = C.text(info.get("secret"), 80)
    if len(secret) < 16:
        return C.fail("No secret.")
    C.set_setting(PC_KEY, {
        "at": C.iso(C.now()), "secret": secret,
        "avatars": [C.text(x, 40) for x in (info.get("avatars") or []) if isinstance(x, str)][:20],
        "busy": _int(info.get("busy")), "max": max(1, _int(info.get("max"), 1)), "llm": bool(info.get("llm")),
        "llm_name": C.text(info.get("llm_name"), 60), "stt": C.text(info.get("stt"), 30), "host": C.text(info.get("host"), 40), "stage": C.text(info.get("stage"), 20),
        "version": C.text(info.get("version"), 12), "idle": _int(info.get("idle"), 150),
        "session": _int(info.get("session"), 600), "served": _int(info.get("served"))})
    return C.ok()


@anvil.server.callable
def face_pc_bye():
    if not _trusted():
        raise anvil.server.PermissionDenied("Only the studio PC may call this.")
    _mark_away()
    return C.ok()


def _mark_away():
    st = pc_state()
    if st:
        st["at"] = ""
        C.set_setting(PC_KEY, st)


def _pc(fn, *args):
    """Call the studio PC, or raise Away."""
    st = pc_state()
    if not pc_online(st):
        raise Away()
    try:
        return anvil.server.call(fn, st["secret"], *args)
    except Exception as e:
        if type(e).__name__ in GONE_ERRORS:
            _mark_away()
        else:
            print("[live] %s failed: %r" % (fn, e))
        raise Away()


# ---------------------------------------------------------------- which face, and is it there
def photo_key(face):
    k = (face or {}).get("photo") if isinstance(face, dict) else ""
    return k if k in PHOTO_FACES else ""


def view(face, st=None):
    """For a talk page: {"photo", "poster", "on"}. on = the PC is here and has this face ready."""
    key = photo_key(face)
    if not key:
        return {"photo": "", "poster": "", "on": False}
    st = pc_state() if st is None else st
    return {"photo": key, "poster": PHOTO_FACES[key]["poster"],
            "on": pc_online(st) and key in (st.get("avatars") or [])}


def studio_view():
    """For the editor's Face & voice tab: the photo faces to choose from and whether the PC is here."""
    st = pc_state()
    online = pc_online(st)
    ready = set(st.get("avatars") or []) if online else set()
    return {"online": online, "llm": bool(online and st.get("llm")),
            "faces": [{"key": k, "label": f["label"], "about": f["about"], "poster": f["poster"], "ready": k in ready}
                      for k, f in PHOTO_FACES.items()]}


def col(row, name, default=""):
    """A column added after launch: empty until the schema change is accepted, never an error."""
    try:
        return row[name] or default
    except TransactionConflict:
        raise  # two saves at once: the transaction must run again
    except Exception:
        return default


GAP_MODES = ("grounded", "open")


def gap_mode(a):
    """What this agent does when no approved topic fits: "" (say so), "grounded" (AI from approved material only)
    or "open" (AI from material, tools and general knowledge). Always marked "not yet reviewed"."""
    if a["is_demo"]:
        return gap_mode_demo()
    m = col(a, "gaps")
    return m if m in GAP_MODES else ""


def fills_gaps(a):
    return bool(gap_mode(a))


def tools_for(a):
    """The tools this agent's gap answers may ask for: switched on by its owner (admin for demo guides) AND runnable."""
    from . import Tools
    on = C.get_setting("demo_tools", []) if a["is_demo"] else col(a, "tools", [])
    ready = set(Tools.available())
    return [n for n in Tools.clean(on if isinstance(on, list) else []) if n in ready]


# ---------------------------------------------------------------- the relay (Cloudflare Realtime TURN)
TURN_TTL_S = 86400
TURN_REUSE_S = 12 * 3600
TURN_RETRY_S = 120


def _fetch_turn():
    try:
        key_id = anvil.secrets.get_secret("cf_turn_key_id")
        token = anvil.secrets.get_secret("cf_turn_api_token")
    except Exception:
        return None, "not set"
    if not key_id or not token:
        return None, "not set"
    try:
        r = anvil.http.request(
            "https://rtc.live.cloudflare.com/v1/turn/keys/%s/credentials/generate-ice-servers" % key_id.strip(),
            method="POST", json=True, data={"ttl": TURN_TTL_S}, timeout=8,
            headers={"Authorization": "Bearer " + token.strip()})
    except Exception as e:
        print("[live] Cloudflare TURN request failed:", repr(e)[:300])
        return None, "failed"
    servers = r.get("iceServers") if isinstance(r, dict) else None
    servers = [servers] if isinstance(servers, dict) else servers if isinstance(servers, list) else []
    out = []
    for s in servers:
        if not isinstance(s, dict):
            continue
        urls = s.get("urls")
        urls = [urls] if isinstance(urls, str) else urls if isinstance(urls, list) else []
        # Browsers balk at port 53 (DNS) relay addresses; leave those out.
        urls = [u for u in urls if isinstance(u, str) and ":53?" not in u and not u.endswith(":53")]
        if urls:
            out.append(dict(s, urls=urls))
    return (out, "ok") if out else (None, "failed")


def turn_servers():
    """(Cloudflare relay ICE servers or [], status: ok | not set | failed). One login is shared for 12 h."""
    stamp = C.now()
    cache = C.get_setting("turn_cache") or {}
    if cache.get("until") and cache["until"] > C.iso(stamp):
        return cache.get("servers") or [], cache.get("status") or "failed"
    servers, status = _fetch_turn()
    wait = TURN_REUSE_S if servers else TURN_RETRY_S
    C.set_setting("turn_cache", {"servers": servers or [], "status": status,
                                 "until": C.iso(stamp + dt.timedelta(seconds=wait))})
    return servers or [], status


def ice_servers():
    return list(STUN) + turn_servers()[0]


# ---------------------------------------------------------------- one visitor's live session
def session_for(a, mode):
    """This browser's live session, if it is with this agent in this mode."""
    s = anvil.server.session.get("live")
    if not isinstance(s, dict) or a is None or s.get("agent") != a.get_id() or s.get("mode") != mode:
        return None
    return s


def _put(key, value):
    typing.cast(dict, anvil.server.session)[key] = value


def _drop():
    _put("live", None)


def say(live, text, lang, interrupt=True):
    """Speak on this visitor's video. False = the session is gone (the caller falls back to the drawn face)."""
    try:
        if _pc("face_pc_say", live["sid"], text, lang, bool(interrupt)):
            return True
    except Away:
        pass
    _drop()
    return False


def _lost(message):
    return dict(C.fail(message), lost=True)


@anvil.server.callable
def live_begin(ref, mode="live"):
    """Step 1 of starting the live face: is it there, and how should the browser connect (STUN + relay)?"""
    from . import Talk
    if C.rate_limited("live", 8, 600):
        return C.fail("That's a lot of live sessions in a few minutes. Give it a moment and try again.")
    got = Talk.resolve(ref, mode)
    if got is None:
        return C.fail("This agent isn't published any more.")
    a = got[0]
    key = photo_key(a["face"])
    if not key:
        return C.fail("This agent has no live face yet.")
    st = pc_state()
    if not pc_online(st) or key not in (st.get("avatars") or []):
        return C.fail(OFFLINE)
    return C.ok(ice=ice_servers())


@anvil.server.callable
def live_connect(ref, mode="live", sdp="", lang=""):
    """Step 2: the browser's WebRTC offer goes to the studio PC, its answer comes back. One round trip, no polling."""
    from . import Talk
    if not isinstance(sdp, str) or not (200 < len(sdp) < 30000) or "m=video" not in sdp:
        return C.fail("The video connection couldn't be set up from this browser.")
    got = Talk.resolve(ref, mode)
    if got is None:
        return C.fail("This agent isn't published any more.")
    a = got[0]
    key = photo_key(a["face"])
    if not key:
        return C.fail("This agent has no live face yet.")
    old = anvil.server.session.get("live")
    if isinstance(old, dict) and old.get("sid"):
        try:
            _pc("face_pc_close", old["sid"])
        except Away:
            pass
        _seat_drop(old["sid"])
        _drop()
    try:
        r = _pc("face_pc_offer", {"sdp": sdp, "avatar": key, "ice": ice_servers()})
    except Away:
        return C.fail(OFFLINE)
    if not isinstance(r, dict) or not r.get("sid") or not r.get("sdp"):
        return C.fail(BUSY if isinstance(r, dict) and r.get("error") == "busy" else OFFLINE)
    _put("live", {"sid": r["sid"], "agent": a.get_id(), "mode": mode, "at": C.iso(C.now())})
    _seat_add(r["sid"], a, mode)
    return C.ok(sdp=r["sdp"], idle=_int(r.get("idle"), 150), max=_int(r.get("max"), 600))


def _mine():
    """(live session, agent, snapshot, version) of this browser's live session, or None."""
    from . import Talk
    s = anvil.server.session.get("live")
    if not isinstance(s, dict) or not s.get("sid"):
        return None
    a = C.row_by_id(app_tables.agents, s.get("agent"))
    if a is None:
        return None
    try:
        got = Talk.resolve(a.get_id() if s.get("mode") == "preview" else a["slug"], s.get("mode") or "live")
    except anvil.server.PermissionDenied:
        got = None
    if got is None:
        return None
    return s, got[0], got[1], got[2]


@anvil.server.callable
def live_greet(lang=""):
    """Once the video plays: the agent says that it is an AI, then its approved greeting."""
    from . import Say, Talk
    mine = _mine()
    if mine is None:
        return _lost("The live session has ended.")
    live, a, snap, version = mine
    lang = "fr" if lang == "fr" else "en"
    text = snap.get("greeting_" + lang) or snap.get("greeting_en") or Talk.LINES[lang]["hello"].format(d=a["domain"] or "this")
    if not say(live, Say.INTRO[lang] + " " + Say.spoken(text, lang, snap.get("say_as")), lang):
        return _lost("The live session has ended.")
    return C.ok(text=text, lang=lang)


@anvil.server.callable
def live_hear(clip=None, lang=""):
    """Hold-to-speak: the clip is turned into text on the studio PC, then answered like a typed question."""
    from . import Talk
    mine = _mine()
    if mine is None:
        return _lost("The live session has ended. Start it again to speak.")
    live, a, snap, version = mine
    if C.rate_limited("talk", 40, 600):
        return C.fail("That's a lot of questions in a few minutes. Take a breather and try again soon.")
    size = getattr(clip, "length", None)
    ctype = str(getattr(clip, "content_type", "") or "")
    if not size or size > 1500000 or not (ctype.startswith("audio/") or ctype.startswith("video/")):
        return C.fail("That recording didn't come through. Hold the button while you speak, then let go.")
    try:
        r = _pc("face_pc_hear", live["sid"], clip, "fr" if lang == "fr" else "en")
    except Away:
        _drop()
        return _lost("The live face went offline. You can keep chatting by typing.")
    err = r.get("error") if isinstance(r, dict) else "clip"
    if err == "gone":
        _drop()
        return _lost("The live session has ended. Start it again to speak.")
    if err == "stt":
        return C.fail("Speech isn't set up on the studio PC yet. Type your question instead.")
    heard = C.text(r.get("text") if isinstance(r, dict) else "", 300)
    if err or len(heard) < 2:
        return C.fail("I didn't catch any words. Hold the button while you speak, then let go.")
    reply = Talk.respond(a, snap, version, live["mode"], heard, r.get("lang") if r.get("lang") in ("en", "fr") else "")
    return C.ok(heard=heard, reply=reply)


@anvil.server.callable
def live_stop():
    """Stop talking (the visitor pressed the face's stop button)."""
    s = anvil.server.session.get("live")
    if isinstance(s, dict) and s.get("sid"):
        try:
            _pc("face_pc_stop", s["sid"])
        except Away:
            pass
    return C.ok()


@anvil.server.callable
def live_end():
    s = anvil.server.session.get("live")
    if isinstance(s, dict) and s.get("sid"):
        try:
            _pc("face_pc_close", s["sid"])
        except Away:
            pass
        _seat_drop(s["sid"])
    _drop()
    return C.ok()


# ---------------------------------------------------------------- who holds a seat (so an admin can free it)
SEATS_KEY = "live_seats"
SEAT_KEEP_S = 2 * 3600        # longer than any session lasts (the PC ends them after 10 min)


def _seats():
    v = C.get_setting(SEATS_KEY, [])
    now = C.now()
    out = []
    for x in v if isinstance(v, list) else []:
        try:
            if isinstance(x, dict) and x.get("sid") and                     (now - dt.datetime.fromisoformat(x.get("at") or "")).total_seconds() < SEAT_KEEP_S:
                out.append(x)
        except ValueError:
            pass
    return out


def _seat_add(sid, a, mode):
    seats = [x for x in _seats() if x["sid"] != sid] + [
        {"sid": C.text(sid, 80), "agent": C.text(a["name"] or "", 80), "mode": mode, "at": C.iso(C.now())}]
    C.set_setting(SEATS_KEY, seats[-12:])


def _seat_drop(sid):
    seats = _seats()
    if any(x["sid"] == sid for x in seats):
        C.set_setting(SEATS_KEY, [x for x in seats if x["sid"] != sid])


def seats_view():
    """For Admin: the live sessions this app opened and hasn't seen end (no session ids leave the server)."""
    return [{"agent": x.get("agent") or "", "mode": x.get("mode") or "live", "at": x.get("at") or ""} for x in _seats()]


@anvil.server.callable(require_user=True)
def admin_end_live():
    """Admin: end every live face session (frees the seat when a visitor, or a forgotten tab, holds it)."""
    C.require_admin()
    seats = _seats()
    ended = 0
    for x in seats:
        try:
            _pc("face_pc_close", x["sid"])
            ended += 1
        except Away:
            break
    C.set_setting(SEATS_KEY, [])
    try:  # the seat count Admin shows, fresh from the PC instead of its next heartbeat
        st_now = _pc("face_pc_status")
        st = pc_state()
        if isinstance(st_now, dict) and st:
            st["busy"] = _int(st_now.get("busy"))
            C.set_setting(PC_KEY, st)
    except Away:
        pass
    return C.ok(ended=ended, busy=_int(pc_state().get("busy")))


# ---------------------------------------------------------------- filling a gap (optional, off by default)
def generate(a, snap, question, lang, live):
    """Ask the studio PC's AI model to phrase an answer from this agent's approved answers and sources only.
    None = the PC is away, has no AI key, is over its daily budget, or had nothing to say."""
    st = pc_state()
    if not pc_online(st) or not st.get("llm"):
        return None
    mem = anvil.server.session.get("live_hist")
    mem = mem if isinstance(mem, dict) and mem.get("agent") == a.get_id() else {"agent": a.get_id(), "msgs": []}
    pack = {"name": snap.get("name") or a["name"] or "", "domain": a["domain"] or "", "tone": snap.get("tone") or "warm",
            "expert_name": snap.get("expert_name") or "", "refuse": list(snap.get("refuse") or []),
            "topics": [{"id": t.get("id"), "question_en": t.get("question_en") or "", "question_fr": t.get("question_fr") or "",
                        "answer_en": t.get("answer_en") or "", "answer_fr": t.get("answer_fr") or ""}
                       for t in (snap.get("topics") or [])][:80],
            "sources": [{"title": s["title"] or "", "body": (s["body"] or "")[:6000]}
                        for s in app_tables.sources.search(agent=a)][:12],
            "mode": gap_mode(a) or "grounded"}
    from . import Tools
    names = tools_for(a)
    tk = Tools.ticket(a, names, question, lang) if names else None
    if tk:
        pack["tools"] = Tools.specs(names, snap.get("expert_name") or "")
        pack["ticket"] = tk
    try:
        g = _pc("face_pc_generate", live["sid"] if live else None, pack, question, lang, mem["msgs"][-6:])
    except Away:
        return None
    return _gen_done(a, g, mem, question, pack["mode"])


def _gen_done(a, g, mem, question, mode):
    """The PC's answer, or {"pending": job, "text": said so far} while it is still working (tools and two model
    rounds can take longer than one server call may last): the chat then collects it with gen_collect."""
    if isinstance(g, dict) and g.get("pending"):
        _put("gen_job", {"job": C.text(g["pending"], 40), "agent": a.get_id(), "mem": mem, "q": question, "mode": mode})
        return {"pending": C.text(g["pending"], 40), "text": C.text(g.get("text"), 900)}
    _put("gen_job", None)
    text = C.text(g.get("text"), 900) if isinstance(g, dict) else ""
    if len(text) < 2:
        return None
    mem["msgs"] = (mem["msgs"] + [{"role": "user", "content": question}, {"role": "assistant", "content": text}])[-6:]
    _put("live_hist", mem)
    used = [C.text(t.get("label"), 120) for t in (g.get("tools") or []) if isinstance(t, dict) and t.get("label")][:4]
    return {"text": text, "spoken": bool(g.get("spoken")), "tools": used, "mode": mode}


def gen_job(job):
    """This visitor's unfinished gap answer with this id, or None."""
    j = anvil.server.session.get("gen_job")
    return j if isinstance(j, dict) and job and j.get("job") == job else None


def gen_collect(a, j):
    """Wait (up to ~18 s, on the PC) for the rest of a pending gap answer. None = the PC lost it or said nothing."""
    try:
        g = _pc("face_pc_result", j["job"])
    except Away:
        g = None
    return _gen_done(a, g, j["mem"], j["q"], j["mode"])


# ---------------------------------------------------------------- admin
@anvil.server.callable(require_user=True)
def admin_live():
    C.require_admin()
    st = pc_state()
    online = pc_online(st)
    relay = turn_servers()[1]
    return {"online": online, "seen": st.get("at") or "", "host": st.get("host") or "", "stage": st.get("stage") or "",
            "version": st.get("version") or "", "avatars": list(st.get("avatars") or []), "busy": _int(st.get("busy")),
            "max": _int(st.get("max"), 1), "llm": bool(st.get("llm")), "llm_name": st.get("llm_name") or "", "stt": st.get("stt") or "",
            "idle": _int(st.get("idle"), 150), "session": _int(st.get("session"), 600), "served": _int(st.get("served")),
            "relay": relay, "faces": studio_view()["faces"], "demo_gaps": bool(C.get_setting("demo_gaps", False)),
            "demo_mode": gap_mode_demo(), "demo_tools": list(C.get_setting("demo_tools", []) or []),
            "tools": _tools_catalog(), "seats": seats_view() if online else []}


def gap_mode_demo():
    """The demo guides' gap mode (Admin > Live face); before modes existed it was an on/off switch."""
    m = C.get_setting("demo_gaps_mode", None)
    if m is None:
        m = "grounded" if C.get_setting("demo_gaps", False) else ""
    return m if m in GAP_MODES else ""


def _tools_catalog():
    from . import Tools
    return Tools.catalog()


@anvil.server.callable(require_user=True)
def set_demo_ai(mode, tools):
    """Admin: what the demo guides do when no approved answer fits, and which tools they may use."""
    C.require_admin()
    from . import Tools
    mode = mode if mode in GAP_MODES else ""
    C.set_setting("demo_gaps_mode", mode)
    C.set_setting("demo_gaps", bool(mode))
    C.set_setting("demo_tools", Tools.clean(tools if isinstance(tools, list) else []))
    return C.ok(demo_mode=mode, demo_tools=C.get_setting("demo_tools", []))


@anvil.server.callable(require_user=True)
def set_demo_gaps(flag):
    C.require_admin()
    C.set_setting("demo_gaps", bool(flag))
    C.set_setting("demo_gaps_mode", "grounded" if flag else "")
    return C.ok(demo_gaps=bool(flag))
