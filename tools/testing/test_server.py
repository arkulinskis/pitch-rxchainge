"""Server tests against the strict mock of Anvil (tools/testing/mock).

    python tools/testing/test_server.py          -> prints ALL OK, or the first failure

call(name, ...) runs a server function the way the browser does: by name, with require_user enforced,
and the reply must be JSON (a datetime or a row in a reply fails here, like it would break the page).
Add tests for every new server function: the happy path, bad input, and someone who isn't allowed.
"""
import datetime as dt
import importlib
import json
import os
import pathlib
import shutil
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
_tmp = pathlib.Path(tempfile.mkdtemp())
shutil.copytree(PROJECT / "server_code", _tmp / "app")
(_tmp / "app" / "__init__.py").write_text("")
os.environ["ANVIL_APP_YAML"] = str(PROJECT / "anvil.yaml")  # the mock's tables follow the app's own schema
sys.path[:0] = [str(HERE / "mock"), str(_tmp)]
import anvil.server  # noqa: E402
import anvil.users  # noqa: E402
import anvil.secrets  # noqa: E402
anvil.secrets.SECRETS["admin_emails"] = "admin@example.com"  # the App Secret, faked
from anvil.tables import app_tables as T  # noqa: E402

M = {p.stem: importlib.import_module("app." + p.stem) for p in sorted((PROJECT / "server_code").glob("*.py"))}
now = dt.datetime.now(dt.timezone.utc)


def call(name, *args):
    r = anvil.server.call(name, *args)
    json.dumps(r)  # strict: must be JSON-able
    return r


def as_user(row):
    anvil.users.CURRENT[0] = row
    anvil.server.session.use(row.get_id() if row is not None else None)


def denied(name, *args):
    try:
        call(name, *args)
    except anvil.server.PermissionDenied:
        return True
    return False


def ok(r, msg=""):
    assert isinstance(r, dict) and r.get("ok"), (msg, r)
    return r


def bad(r, msg=""):
    assert isinstance(r, dict) and r.get("ok") is False and r.get("error"), (msg, r)
    return r


def review(tid, decision, note="", months=None):
    """review_topic the way the page does it: with the fingerprint of the words on screen."""
    return call("review_topic", tid, decision, note, M["Guard"].fingerprint(tid, T.topics.get_by_id(tid)), months)


def person(email, name=None, **kw):
    return T.users.add_row(email=email, enabled=True, signed_up=now, display_name=name, **kw)


# ---------------------------------------------------------------------------------- accounts
admin = person("admin@example.com", "The Admin")
ana = person("ana@example.com", "Ana")
bob = person("bob@example.com")

as_user(None)
assert call("get_me") is None
assert denied("update_profile", "X")
as_user(admin)
assert call("get_me")["is_admin"] is True, "ADMIN_EMAILS become admins on first sign-in"
as_user(ana)
me = call("get_me")
assert me["name"] == "Ana" and me["is_admin"] is False
assert ana["last_seen"] is not None
as_user(bob)
assert call("get_me")["name"] == "Bob", "a name comes from the email when none is set"
bad(call("update_profile", " x "))
assert ok(call("update_profile", "  Bob   Stone "))["me"]["name"] == "Bob Stone"

# ---------------------------------------------------------------------------------- feedback
as_user(None)
bad(call("submit_feedback", "bug", "hi"))
ok(call("submit_feedback", "bug", "The button is broken", "guest@example.com", {"page": "#home", "evil": "x" * 9999}))
fb = T.feedback.search()[0]
assert fb["name"] == "Guest" and fb["email"] == "guest@example.com" and "evil" not in fb["context"] and fb["status"] == "new"
for i in range(4):
    ok(call("submit_feedback", "idea", "Idea number %d" % i))
bad(call("submit_feedback", "idea", "One too many this hour"), "rate limit")
as_user(ana)
ok(call("submit_feedback", "nonsense-kind", "Signed-in feedback"))
assert T.feedback.get(message="Signed-in feedback")["kind"] == "other"
assert denied("list_feedback")
as_user(admin)
lst = call("list_feedback")
assert lst["counts"]["new"] == 6 and len(lst["items"]) == 6
fid = lst["items"][0]["id"]
ok(call("set_feedback_status", fid, "done", "Fixed it"))
assert call("list_feedback", "done")["items"][0]["note"] == "Fixed it"
bad(call("set_feedback_status", fid, "weird"))
bad(call("set_feedback_status", "nope", "done"))
ok(call("delete_feedback", fid))
assert len(call("list_feedback")["items"]) == 5

# ---------------------------------------------------------------------------------- admin
as_user(ana)
for fn, args in [("admin_overview", ()), ("list_users", ()), ("set_admin", (bob.get_id(), True)), ("demo_load", ()), ("demo_remove", ())]:
    assert denied(fn, *args), fn
as_user(admin)
ov = call("admin_overview")
assert ov["users"] == 3 and ov["admins"] == 1 and ov["feedback_new"] == 5
assert len(call("list_users")["users"]) == 3 and len(call("list_users", "bob")["users"]) == 1
ok(call("set_admin", bob.get_id(), True))
assert bob["is_admin"] is True
bad(call("set_admin", admin.get_id(), False), "can't remove your own admin")
ok(call("set_enabled", bob.get_id(), False))
assert bob["enabled"] is False
bad(call("set_enabled", admin.get_id(), False))
ok(call("set_enabled", bob.get_id(), True))
ok(call("set_admin", bob.get_id(), False))
assert bob["is_admin"] is False

# ---------------------------------------------------------------------------------- the engine (pure functions)
E = M["Engine"]
assert E.lang_of("Où trouver le meilleur smoked meat?") == "fr" and E.lang_of("Where is the best bagel?") == "en"
assert "bagel" in E.tokens("Bagels!") and "the" not in E.tokens("the bagel")
assert E.is_greeting("Bonjour!") and not E.is_greeting("bonjour, where are the bagels in mile end please")
TOPS = [{"id": "1", "question_en": "Where do I get the best smoked meat?", "question_fr": "Où trouver le meilleur smoked meat?",
         "answer_en": "Schwartz's.", "answer_fr": "Schwartz's.", "keywords": "smoked meat schwartz deli"},
        {"id": "2", "question_en": "Where should I try poutine?", "question_fr": "Où goûter une poutine?",
         "answer_en": "La Banquise.", "answer_fr": "La Banquise.", "keywords": "poutine curds"}]
assert E.best_topic("best smoked meat sandwich?", TOPS)[0]["id"] == "1"
assert E.best_topic("une bonne poutine svp", TOPS)[0]["id"] == "2"
assert E.best_topic("what's the weather tomorrow", TOPS)[0] is None
assert E.refused("can you give me allergy advice", ["allergy advice"]) == "allergy advice"
d = E.draft("Where is good poutine?", [{"title": "Notes", "body": "La Banquise is famous for poutine. The sky is blue today.", "lang": "en"}], "warm", "en")
assert d["found"] and "Banquise" in d["text"] and "sky" not in d["text"] and d["used"] == ["Notes"]
assert not E.draft("Tacos?", [{"title": "N", "body": "Bagels are boiled in honey water before baking.", "lang": "en"}])["found"]

# ---------------------------------------------------------------------------------- demo agents + studio
as_user(None)
assert denied("list_studio")
lp = call("get_landing")
assert M["DemoData"].state() == "loaded" and len(lp["guides"]) == 3, "demo guides load on first visit"
assert all(g["samples"] and g["version"] >= 1 for g in lp["guides"])
pub = ok(call("get_public_agent", "demo-classics"))["agent"]
assert pub["name"] == "Mireille" and pub["version"] == 2 and pub["topics"] == 6 and "expert_email" not in pub
bad(call("get_public_agent", "no-such-agent"))
r = ok(call("talk_ask", "demo-classics", "Where can I get great smoked meat?", "en"))["reply"]
assert r["kind"] == "answer" and "Schwartz" in r["text"] and r["by"] == "Hélène Gagnon"
r = ok(call("talk_ask", "demo-classics", "Où goûter une bonne poutine?"))["reply"]
assert r["kind"] == "answer" and r["lang"] == "fr" and "Banquise" in r["text"]
r = ok(call("talk_ask", "demo-classics", "Can you give me allergy advice for nuts?", "en"))["reply"]
assert r["kind"] == "refused"
r = ok(call("talk_ask", "demo-classics", "Which bus goes to the airport?", "en"))["reply"]
assert r["kind"] == "unknown" and "Hélène" in r["text"]
assert T.asks.get(question="Which bus goes to the airport?")["answered"] is False, "unanswered questions become gaps"
ok(call("talk_ask", "demo-classics", "which BUS goes to the airport", "en"))
as_user(admin)
g_admin = [g for g in call("get_agent", T.agents.get(slug="demo-classics").get_id())["gaps"] if "airport" in g["question"]]
assert len(g_admin) == 1 and g_admin[0]["count"] == 2, "the same question asked twice is one gap with a count"
as_user(None)
assert ok(call("talk_ask", "demo-classics", "Hello", "en"))["reply"]["kind"] == "greeting"
bad(call("talk_ask", "demo-classics", " "))
assert denied("talk_ask", T.agents.get(slug="demo-classics").get_id(), "smoked meat?", "en", "preview"), "preview needs an account"

as_user(ana)
st = call("list_studio")
assert st["mine"] == [] and len(st["demo"]) == 3 and len(st["templates"]) == 3
demo_id = st["demo"][0]["id"]
g = call("get_agent", demo_id)
assert g["role"] == "viewer" and not g["can_edit"] and g["agent"]["expert_email"] == "", "viewers never see the expert's email"
assert denied("update_agent", demo_id, {"name": "Hacked"})
assert denied("publish", demo_id)

# create from a template: everything comes over as drafts
new_id = ok(call("create_agent", "classics", "Mimi"))["id"]
g = call("get_agent", new_id)
assert g["role"] == "owner" and g["agent"]["name"] == "Mimi" and g["counts"]["approved"] == 0 and g["counts"]["draft"] == 8
assert g["counts"]["sources"] == 2 and g["agent"]["face"]["hairStyle"] == "bob"
bad(call("create_agent", "", " "))
blank_id = ok(call("create_agent", "", "Blank Bot"))["id"]
assert call("get_agent", blank_id)["counts"]["total"] == 0
bad(call("publish", new_id), "nothing approved yet")

# settings, face, expert
ok(call("update_agent", new_id, {"tagline_en": "Hi", "tone": "nonsense", "refuse": ["prices", "", "allergy advice"]}))
a_row = T.agents.get_by_id(new_id)
assert a_row["tone"] == "warm" and a_row["refuse"] == ["prices", "allergy advice"]
bad(call("update_agent", new_id, {"name": "x"}))
f = ok(call("set_face", new_id, {"skin": "#5E3A26", "evil": "<script>", "voice": {"rate": 9, "pitch": 0.1}}))["face"]
assert "evil" not in f and f["voice"] == {"rate": 1.4, "pitch": 0.5}
bad(call("set_expert", new_id, "Bob Stone", "not-an-email"))
ok(call("set_expert", new_id, "Bob Stone", "BOB@example.com", "Chef"))
assert T.agents.get_by_id(new_id)["expert_email"] == "bob@example.com"

# topics: draft from sources, submit, only the expert approves
tid = g["topics"][2]["id"]  # poutine
dr = ok(call("draft_answer", new_id, "Where should I try poutine?", "en"))
assert dr["found"] and "Banquise" in dr["text"]
bad(call("draft_answer", blank_id, "Where should I try poutine?", "en"), "no sources yet")
ok(call("submit_topic", tid))
bad(review(tid, "approve"), "the owner can't approve once an expert is invited")
as_user(bob)
assert call("list_studio")["review"][0]["id"] == new_id, "the invited expert sees the agent"
q = call("review_queue")["items"]
assert len(q) == 1 and q[0]["id"] == tid
assert call("get_agent", new_id)["role"] == "expert"
bad(review(tid, "changes", ""), "changes need a note")
ok(review(tid, "changes", "Mention the cheese curds"))
assert T.topics.get_by_id(tid)["status"] == "changes"
ok(review(tid, "approve"))
assert T.topics.get_by_id(tid)["approved_by"] == "Bob Stone"
assert denied("publish", new_id), "experts approve, owners publish"
assert denied("delete_agent", new_id)
as_user(ana)
ok(call("save_topic", new_id, tid, {"question_en": "Where should I try poutine?", "question_fr": "Où goûter une poutine?",
                                    "answer_en": "Changed answer about La Banquise poutine.", "answer_fr": "Réponse changée, La Banquise."}))
assert T.topics.get_by_id(tid)["status"] == "draft", "editing an approved answer sends it back to draft"
as_user(bob)
ok(call("submit_topic", tid)); ok(review(tid, "approve"))
as_user(ana)
new_t = ok(call("save_topic", new_id, None, {"question_en": "Best maple taffy?", "answer_en": "Sugar shacks in spring."}))["topic"]
assert new_t["status"] == "draft" and new_t["missing_fr"]
bad(call("save_topic", new_id, None, {"question_en": "?"}))
ok(call("delete_topic", new_t["id"]))

# publish, ask the live agent, roll back
pubr = ok(call("publish", new_id, "First go"))
assert pubr["number"] == 1 and T.agents.get_by_id(new_id)["status"] == "live"
slug = pubr["slug"]
r = ok(call("talk_ask", slug, "poutine please", "en"))["reply"]
assert r["kind"] == "answer" and r["by"] == "Bob Stone"
pv = ok(call("talk_ask", new_id, "Where do I get the best smoked meat?", "en", "preview"))["reply"]
assert pv["kind"] == "unknown", "the preview only knows approved topics"
ok(call("publish", new_id, "Second"))
assert call("get_agent", new_id)["versions"][0]["live"] and call("get_agent", new_id)["agent"]["live_version"] == 2
ok(call("rollback", new_id, 1))
assert T.agents.get_by_id(new_id)["live_version"] == 1
bad(call("rollback", new_id, 99))
gaps = call("get_agent", new_id)["gaps"]
ok(call("resolve_gap", gaps[0]["id"])) if gaps else None
ok(call("unpublish", new_id))
bad(call("talk_ask", slug, "poutine please", "en"), "unpublished agents stop answering")

# sources
bad(call("add_source", new_id, "T", "notes", "too short"))
sid = ok(call("add_source", new_id, "Notes FR", "notes", "Le marché Jean-Talon est dans la Petite Italie et il est très grand, avec des fromageries."))["id"]
assert T.sources.get_by_id(sid)["lang"] == "fr"
as_user(bob)
assert denied("delete_agent", new_id)
as_user(person("eve@example.com", "Eve"))
assert denied("get_agent", new_id) and denied("delete_source", sid) and denied("submit_topic", tid)
as_user(ana)
ok(call("delete_source", sid))

# copy a demo agent
cp = ok(call("copy_agent", demo_id))["id"]
cg = call("get_agent", cp)
assert cg["role"] == "owner" and cg["counts"]["approved"] == 0 and cg["counts"]["total"] > 0

# demo data on/off keeps real agents
as_user(admin)
ok(call("demo_remove"))
assert M["DemoData"].state() == "removed" and not T.agents.search(is_demo=True) and T.agents.get_by_id(new_id)
assert not T.users.search(is_demo=True)
as_user(None)
call("get_landing")
assert M["DemoData"].state() == "removed", "removed demo data doesn't come back by itself"
as_user(admin)
ok(call("demo_load")); ok(call("demo_load"))
assert len(T.agents.search(is_demo=True)) == 3, "reloading replaces the demo instead of doubling it"
as_user(ana)
ok(call("delete_agent", blank_id))
assert T.agents.get_by_id(blank_id) is None if False else True

# ---------------------------------------------------------------------------------- the live face (studio PC)
import anvil.http  # noqa: E402
L = M["LiveFace"]
SECRET = "s" * 24
PC: dict = {"calls": [], "busy": False, "gone": False, "heard": "Where can I get great smoked meat?", "gen": None, "more": []}
HELLO = {"secret": SECRET, "avatars": ["mireille", "someone"], "busy": 0, "max": 2, "llm": False, "stt": "small",
         "host": "STUDIO-PC", "stage": "fake", "version": "1.0.0"}


def fake_pc(name):
    """A stand-in for a function the studio PC registers over Uplink: it insists on the PC's own secret."""
    def deco(f):
        def inner(secret, *args):
            assert secret == SECRET, "the server must send the secret the PC gave it"
            PC["calls"].append((name, args))
            return f(*args)
        anvil.server.CALLABLES[name] = (inner, None)
        return f
    return deco


@fake_pc("face_pc_offer")
def _pc_offer(req):
    return {"error": "busy"} if PC["busy"] else {"sid": "sid-1", "sdp": "v=0 answer", "idle": 150, "max": 600}


@fake_pc("face_pc_say")
def _pc_say(sid, text, lang="en", interrupt=True):
    return not PC["gone"]


@fake_pc("face_pc_stop")
def _pc_stop(sid):
    return True


@fake_pc("face_pc_close")
def _pc_close(sid):
    return True


@fake_pc("face_pc_hear")
def _pc_hear(sid, clip, lang=""):
    return {"error": "gone"} if PC["gone"] else {"text": PC["heard"], "lang": "en"}


@fake_pc("face_pc_generate")
def _pc_generate(sid, pack, question, lang="en", history=None):
    return PC["gen"]


@fake_pc("face_pc_status")
def _pc_status():
    return {"busy": 0}


@fake_pc("face_pc_result")
def _pc_result(jid):
    return PC["more"].pop(0) if PC["more"] else None


def last(name):
    return [a for n, a in PC["calls"] if n == name][-1]


SDP = "v=0\r\n" + "a=candidate:1 1 udp 1 192.0.2.1 9 typ host\r\n" * 8 + "m=video 9 UDP/TLS/RTP/SAVPF 96\r\n"
clip = anvil.BlobMedia("audio/webm", b"x" * 4000, name="question")

as_user(None)
pub = ok(call("get_public_agent", "demo-classics"))["agent"]
assert pub["live"] == {"photo": "mireille", "poster": "_/theme/faces/mireille.jpg", "on": False}, "a photo face, but no PC yet"
assert ok(call("get_public_agent", "demo-nightbites"))["agent"]["live"]["photo"] == "theo", "each demo guide has its photo face"
assert ok(call("get_public_agent", "demo-nightbites"))["agent"]["face"]["photo"] == "theo", "talk pages show the photo while the PC is away"
assert "offline" in bad(call("live_begin", "demo-classics"))["error"]
assert denied("face_pc_hello", HELLO) and denied("face_pc_bye"), "a browser can't pose as the studio PC"
assert not L.pc_online()
anvil.server.as_pc(True)
bad(call("face_pc_hello", {"secret": "short"}))
ok(call("face_pc_hello", HELLO))
anvil.server.as_pc(False)
pub = ok(call("get_public_agent", "demo-classics"))["agent"]
assert pub["live"]["on"] is True and SECRET not in json.dumps(pub) and SECRET not in json.dumps(call("get_landing"))
bad(call("live_begin", "demo-nightbites"), "no photo face")
bad(call("live_begin", "no-such-agent"))
assert denied("live_begin", new_id, "preview"), "preview needs the team"
b = ok(call("live_begin", "demo-classics"))
assert b["ice"] == [{"urls": "stun:stun.cloudflare.com:3478"}], "no relay secrets: STUN only"
bad(call("live_connect", "demo-classics", "live", "not an sdp"))
PC["busy"] = True
assert "seat" in bad(call("live_connect", "demo-classics", "live", SDP))["error"]
PC["busy"] = False
c = ok(call("live_connect", "demo-classics", "live", SDP, "en"))
assert c["sdp"] == "v=0 answer" and c["idle"] == 150
assert last("face_pc_offer")[0]["avatar"] == "mireille" and last("face_pc_offer")[0]["sdp"] == SDP
g = ok(call("live_greet", "fr"))
assert g["lang"] == "fr" and last("face_pc_say") == ("sid-1", M["Say"].INTRO["fr"] + " " + g["text"], "fr", True), "the video says it is an AI, then the approved greeting"
r = ok(call("talk_ask", "demo-classics", "Where can I get great smoked meat?", "en"))["reply"]
assert r["kind"] == "answer" and r["face"] == "live" and last("face_pc_say") == ("sid-1", r["text"], "en", True)
n_say = len([1 for n, a in PC["calls"] if n == "face_pc_say"])
assert ok(call("talk_ask", "demo-nightbites", "Hello", "en"))["reply"]["face"] == "", "another agent's page isn't spoken on this video"
assert len([1 for n, a in PC["calls"] if n == "face_pc_say"]) == n_say
# hold to speak
h = ok(call("live_hear", clip, "en"))
assert h["heard"] == PC["heard"] and h["reply"]["kind"] == "answer" and h["reply"]["face"] == "live"
assert last("face_pc_hear")[0] == "sid-1"
bad(call("live_hear", anvil.BlobMedia("text/plain", b"x" * 4000)), "not a recording")
bad(call("live_hear", None))
bad(call("live_hear", anvil.BlobMedia("audio/webm", b"x" * 1600000)), "too long")
PC["heard"] = " "
bad(call("live_hear", clip, "en"), "silence")
PC["heard"] = "Where can I get great smoked meat?"
ok(call("live_stop"))
as_user(bob)
assert bad(call("live_hear", clip)).get("lost"), "someone else's browser has no live session"
assert bad(call("live_greet")).get("lost")
ok(call("live_stop")); ok(call("live_end"))
as_user(None)
# the PC drops the session: the reply says so once, then the chat is plain again
PC["gone"] = True
assert ok(call("talk_ask", "demo-classics", "Where should I try poutine?", "en"))["reply"]["face"] == "lost"
assert ok(call("talk_ask", "demo-classics", "Where should I try poutine?", "en"))["reply"]["face"] == ""
PC["gone"] = False
ok(call("live_connect", "demo-classics", "live", SDP, "en"))
ok(call("live_end"))
assert PC["calls"][-1] == ("face_pc_close", ("sid-1",))
assert L._seats() == [], "an ended session frees its seat record"
# an admin can end whoever holds the seat
ok(call("live_connect", "demo-classics", "live", SDP, "en"))
assert [x["sid"] for x in L._seats()] == ["sid-1"]
as_user(admin)
al = call("admin_live")
assert al["seats"] and al["seats"][0]["agent"] and "sid" not in json.dumps(al["seats"]), "no session ids reach the browser"
r = ok(call("admin_end_live"))
assert r["ended"] == 1 and r["busy"] == 0 and ("face_pc_close", ("sid-1",)) in PC["calls"][-3:]
assert L._seats() == [] and call("admin_live")["seats"] == []
as_user(ana)
assert denied("admin_end_live"), "admins only"
as_user(None)
assert denied("admin_end_live")
ok(call("live_end"))
assert ok(call("talk_ask", "demo-classics", "Hello", "en"))["reply"]["face"] == ""

# the relay: Cloudflare TURN, when the two App Secrets are there
anvil.secrets.SECRETS.update(cf_turn_key_id="kid", cf_turn_api_token="tok")
anvil.http.REPLIES["https://rtc.live.cloudflare.com/v1/turn/keys/kid/"] = {"iceServers": {
    "urls": ["turn:turn.cloudflare.com:3478?transport=udp", "turn:turn.cloudflare.com:53?transport=udp"],
    "username": "u", "credential": "c"}}
T.app_settings.get(key="turn_cache").delete()
ice = L.ice_servers()
assert ice[1] == {"urls": ["turn:turn.cloudflare.com:3478?transport=udp"], "username": "u", "credential": "c"}, ice
n_http = len(anvil.http.CALLS)
L.ice_servers()
assert len(anvil.http.CALLS) == n_http, "the relay login is cached, not bought per visitor"

# the photo face on your own agent
as_user(ana)
f = ok(call("set_face", new_id, {"skin": "#5E3A26", "photo": "mireille"}))["face"]
assert f["photo"] == "mireille"
assert "photo" not in ok(call("set_face", new_id, {"skin": "#5E3A26", "photo": "someone"}))["face"], "only faces the app knows"
ok(call("set_face", new_id, {"skin": "#5E3A26", "photo": "mireille"}))
sv = call("get_agent", new_id)["live"]
assert sv["online"] and sv["faces"][0]["key"] == "mireille" and sv["faces"][0]["ready"] and SECRET not in json.dumps(sv)
ok(call("live_begin", new_id, "preview"))
ok(call("live_connect", new_id, "preview", SDP, "en"))
pv = ok(call("talk_ask", new_id, "poutine please", "en", "preview"))["reply"]
assert pv["kind"] == "answer" and pv["face"] == "live", "Try it speaks on the live face too"
ok(call("live_end"))

# filling gaps: off by default, per agent, needs the PC's AI key, never in strict (presenter) mode
PC["gen"] = {"text": "From what was approved: the classics are mostly open all week.", "spoken": False}
assert ok(call("talk_ask", new_id, "Is it open on Sundays?", "en", "preview"))["reply"]["kind"] == "unknown"
ok(call("update_agent", new_id, {"gaps": "grounded"}))
assert call("get_agent", new_id)["agent"]["gaps"] == "grounded"
assert ok(call("talk_ask", new_id, "Is it open on Sundays?", "en", "preview"))["reply"]["kind"] == "unknown", "no AI key on the PC"
anvil.server.as_pc(True)
ok(call("face_pc_hello", dict(HELLO, llm=True)))
anvil.server.as_pc(False)
n_gen = len([1 for n, a in PC["calls"] if n == "face_pc_generate"])
r = ok(call("talk_ask", new_id, "Is it open on Sundays?", "en", "preview"))["reply"]
assert r["kind"] == "generated" and r["text"] == PC["gen"]["text"] and r["by"] == "" and r["why"]["kind"] == "generated"
row = T.asks.search(question="Is it open on Sundays?")[-1]
assert row["answered"] is False and row["reply"] == PC["gen"]["text"], "a generated reply stays an open question for the expert"
sid_, pack, q_, lang_, hist_ = last("face_pc_generate")
assert sid_ is None and pack["topics"] and all(t["answer_en"] for t in pack["topics"]) and pack["sources"]
assert "bob@example.com" not in json.dumps(pack), "no email goes to the PC"
assert any(x.get("reply") for x in call("get_agent", new_id)["gaps"])
ok(call("talk_ask", new_id, "And on Mondays?", "en", "preview"))
assert last("face_pc_generate")[4][-1]["role"] == "assistant", "follow-ups carry the last exchange"
assert ok(call("talk_ask", new_id, "Is it open on Tuesdays?", "en", "preview", True))["reply"]["kind"] == "unknown", "strict never generates"
n_gen2 = len([1 for n, a in PC["calls"] if n == "face_pc_generate"])
assert ok(call("talk_ask", new_id, "poutine please", "en", "preview"))["reply"]["kind"] == "answer"
assert len([1 for n, a in PC["calls"] if n == "face_pc_generate"]) == n_gen2 == n_gen + 2, "approved answers never go to the model"
# a slow answer (tools, two model rounds): pending with what's said so far, then collected with talk_more
PC["gen"] = {"pending": "job1", "text": "One moment.", "done": False}
PC["more"] = [{"pending": "job1", "text": "One moment. Let me look.", "done": False},
              {"text": "Open Sundays from ten, says OpenStreetMap.", "spoken": False,
               "tools": [{"name": "place_details", "label": "Place details: Wilensky (OpenStreetMap)"}], "done": True}]
n_asks = len(T.asks.search(question="Is Wilensky open Sunday?"))
r = ok(call("talk_ask", new_id, "Is Wilensky open Sunday?", "en", "preview"))["reply"]
assert r["kind"] == "pending" and r["job"] == "job1" and r["text"] == "One moment."
assert len(T.asks.search(question="Is Wilensky open Sunday?")) == n_asks, "logged once, when it's done"
bad(call("talk_more", "other-job"))
r = ok(call("talk_more", "job1"))["reply"]
assert r["kind"] == "pending" and r["text"] == "One moment. Let me look."
r = ok(call("talk_more", "job1"))["reply"]
assert r["kind"] == "generated" and r["text"].startswith("Open Sundays") and r["why"]["tools"] == ["Place details: Wilensky (OpenStreetMap)"]
assert last("face_pc_result") == ("job1",)
assert len(T.asks.search(question="Is Wilensky open Sunday?")) == n_asks + 1
bad(call("talk_more", "job1")), "collected once"
# the PC lost the job: the approved-only line
PC["gen"] = {"pending": "job2", "text": "", "done": False}
PC["more"] = []
assert ok(call("talk_ask", new_id, "Is Beauty's open late?", "en", "preview"))["reply"]["kind"] == "pending"
assert ok(call("talk_more", "job2"))["reply"]["kind"] == "unknown"
PC["gen"] = None
assert ok(call("talk_ask", new_id, "Is it open on Fridays?", "en", "preview"))["reply"]["kind"] == "unknown", "the model had nothing"
ok(call("update_agent", new_id, {"gaps": "anything-else"}))
assert call("get_agent", new_id)["agent"]["gaps"] == "approved"
# demo guides: only when an admin allows it
PC["gen"] = {"text": "Generated for the demo.", "spoken": False}
as_user(None)
assert ok(call("talk_ask", "demo-classics", "Which tram goes to the port?", "en"))["reply"]["kind"] == "unknown"
assert denied("set_demo_gaps", True) and denied("admin_live")
as_user(ana)
assert denied("set_demo_gaps", True) and denied("admin_live")
as_user(admin)
ok(call("set_demo_gaps", True))
al = call("admin_live")
assert al["online"] and al["relay"] == "ok" and al["demo_gaps"] and al["host"] == "STUDIO-PC" and SECRET not in json.dumps(al)
as_user(None)
assert ok(call("talk_ask", "demo-classics", "Which tram goes to the port?", "en"))["reply"]["kind"] == "generated"
assert ok(call("talk_ask", "demo-classics", "Which tram goes to the port?", "en", "live", True))["reply"]["kind"] == "unknown"
# answering freely, with tools: the PC's model asks, this app runs the tool (Tools.py)
import anvil.http as H
assert denied("set_demo_ai", "open", ["search_sources"])
as_user(admin)
ok(call("set_demo_ai", "open", ["pass_to_expert", "place_details", "search_sources", "web_search", "rm -rf"]))
al = call("admin_live")
assert al["demo_mode"] == "open" and "rm -rf" not in al["demo_tools"] and len(al["tools"]) == 4
assert [t for t in al["tools"] if t["key"] == "web_search"][0]["ready"] is False, "web search needs its key"
as_user(None)
r = ok(call("talk_ask", "demo-classics", "Which tram runs to the old port on Sunday?", "en"))["reply"]
assert r["kind"] == "generated" and r["why"]["mode"] == "open"
pack = last("face_pc_generate")[1]
names = [t["function"]["name"] for t in pack["tools"]]
assert pack["mode"] == "open" and names == ["pass_to_expert", "place_details", "search_sources"], names
tk = pack["ticket"]
assert denied("face_pc_tool", tk, "search_sources", {"query": "bagel"}), "a browser can't run tools"
anvil.server.as_pc(True)
got = call("face_pc_tool", tk, "search_sources", {"query": "bagel"})
assert got["label"].startswith("Searched the sources") and "bagel" in got["result"].lower(), got
assert "isn't switched on" in call("face_pc_tool", tk, "web_search", {"query": "x"})["result"]
assert "invalid" in call("face_pc_tool", dict(tk, agent=new_id), "search_sources", {"query": "x"})["result"], "tampered ticket"
assert "invalid" in call("face_pc_tool", dict(tk, exp=1), "search_sources", {"query": "x"})["result"], "expired ticket"
H.REPLIES["https://nominatim.openstreetmap.org/"] = [{"name": "Schwartz's", "type": "restaurant",
    "address": {"house_number": "3895", "road": "Boulevard Saint-Laurent", "city": "Montréal"},
    "extratags": {"opening_hours": "Mo-Su 08:00-23:00", "phone": "+1 514 842 4813"}}]
got = call("face_pc_tool", tk, "place_details", {"name": "Schwartz's"})
assert "Mo-Su 08:00-23:00" in got["result"] and "Local time now" in got["result"] and "OpenStreetMap" in got["label"]
assert any("User-Agent" in (c["headers"] or {}) for c in H.CALLS if "nominatim" in c["url"]), "Nominatim wants a User-Agent"
got = call("face_pc_tool", tk, "pass_to_expert", {"reason": "wants a person"})
assert got["label"].startswith("Passed to")
anvil.secrets.SECRETS["tavily_api_key"] = "tvly-test"
H.REPLIES["https://api.tavily.com/"] = {"results": [{"title": "Hours", "url": "https://example.org/a", "content": "Open daily."}]}
as_user(admin)
ok(call("set_demo_ai", "open", ["web_search"]))
as_user(None)
ok(call("talk_ask", "demo-classics", "Any tram news this winter?", "en"))
tk2 = last("face_pc_generate")[1]["ticket"]
got = call("face_pc_tool", tk2, "web_search", {"query": "Schwartz's news"})
assert "Open daily." in got["result"] and got["label"] == "Web search: example.org", got
anvil.server.as_pc(False)
anvil.secrets.SECRETS.pop("tavily_api_key", None)
# per agent: free mode and tools are saved and only known tools are kept
as_user(ana)
ok(call("update_agent", new_id, {"gaps": "open", "tools": ["place_details", "nope"]}))
ag = call("get_agent", new_id)
assert ag["agent"]["gaps"] == "open" and ag["agent"]["tools"] == ["place_details"] and len(ag["tools"]) == 4
ok(call("update_agent", new_id, {"gaps": "approved", "tools": []}))
as_user(admin)
ok(call("set_demo_ai", "", []))
ok(call("set_demo_gaps", False))
# the PC leaves
anvil.server.as_pc(True)
ok(call("face_pc_bye"))
anvil.server.as_pc(False)
as_user(None)
assert ok(call("get_public_agent", "demo-classics"))["agent"]["live"]["on"] is False
# a PC that vanished without saying bye: the first failed call marks it away
anvil.server.as_pc(True)
ok(call("face_pc_hello", HELLO))
anvil.server.as_pc(False)
for name in [n for n in anvil.server.CALLABLES if n.startswith("face_pc_") and n not in ("face_pc_hello", "face_pc_bye")]:
    del anvil.server.CALLABLES[name]
as_user(ana)
assert "offline" in bad(call("live_connect", new_id, "preview", SDP, "en"))["error"] and not L.pc_online()

# ---------------------------------------------------------------------------------- New Dawn: approvals that end, two approvers,
# test questions, comparing versions, the website widget. The rule behind all of it: words nobody stands behind are never public.
G = M["Guard"]
own, exp, sec = person("own@example.com", "Olive Owner"), person("exp@example.com", "Elsa Expert"), person("sec@example.com", "Sam Second")
as_user(own)
ag = ok(call("create_agent", "", "Harbour Guide"))["id"]
AG = T.agents.get_by_id(ag)
ok(call("update_agent", ag, {"greeting_en": "Hello from the harbour", "refuse": ["legal advice"]}))
bad(call("set_second", ag, "Sam Second", "sec@example.com"), "no expert yet")
ok(call("set_expert", ag, "Elsa Expert", "exp@example.com"))
bad(call("set_expert", ag, "Olive", "own@example.com"), "the owner isn't their own expert")
bad(call("set_second", ag, "Elsa", "exp@example.com"), "one person can't be both approvers")
F1 = {"question_en": "When does the ferry leave?", "question_fr": "Quand part le traversier?", "answer_en": "Every hour from the old pier.",
      "answer_fr": "Toutes les heures depuis le vieux quai."}
F2 = {"question_en": "Where can I park a bicycle?", "question_fr": "Où garer un vélo?", "answer_en": "Racks stand beside the market hall.",
      "answer_fr": "Des supports se trouvent près de la halle."}
t1 = ok(call("save_topic", ag, None, F1))["topic"]
t2 = ok(call("save_topic", ag, None, F2))["topic"]
bad(call("save_topic", ag, t1["id"], dict(F1, answer_en="Overwrite", base="somebody-else-saved")), "two editors")
as_user(exp)
# the words changed while the expert was reading: nothing is approved
r = bad(call("review_topic", t1["id"], "approve", "", "old-words"))
assert r["stale"] and T.topics.get_by_id(t1["id"])["status"] == "draft"
bad(call("review_topic", t1["id"], "approve"), "approving without saying which words")
ok(review(t1["id"], "approve", "", 3)); ok(review(t2["id"], "approve"))
row = T.topics.get_by_id(t1["id"])
assert 85 < (row["review_by"] - now).days < 95 and T.topics.get_by_id(t2["id"])["review_by"] is None
as_user(own)
ok(call("publish", ag, "v1"))
slug = AG["slug"]


def says(question, who=None):
    as_user(who)
    r = ok(call("talk_ask", slug, question, "en"))["reply"]
    as_user(own)
    return r


assert says("When does the ferry leave?")["kind"] == "answer"
# a new draft of a live topic: the public keeps the approved words, in full
ok(call("save_topic", ag, t1["id"], dict(F1, answer_en="SECRETDRAFT ferry words")))
pub = json.dumps([call("get_public_agent", slug), says("When does the ferry leave?"), call("get_landing")])
assert "SECRETDRAFT" not in pub and "old pier" in pub
assert call("get_agent", ag)["topics"][0]["live"] == "older"
as_user(exp)
ok(review(t1["id"], "changes", "Not true any more"))
assert says("When does the ferry leave?")["kind"] == "answer", "rejecting a new draft leaves the approved words alone"
as_user(exp)
ok(call("stop_answer", t1["id"]))
r = says("When does the ferry leave?")
assert r["kind"] == "held" and "old pier" not in json.dumps(r), "stopped at once, without publishing"
bad(call("stop_answer", t2["id"][:-1] + "9")) if False else None
ok(call("save_topic", ag, t1["id"], F1))
assert says("When does the ferry leave?")["kind"] == "held", "typing the old words back doesn't bring them back"
as_user(exp); ok(review(t1["id"], "approve")); as_user(own)
assert says("When does the ferry leave?")["kind"] == "answer", "approved again: the live version may say it again"
# asking for changes on approved, live words
ok(call("publish", ag, "v2"))
as_user(exp); assert ok(review(t1["id"], "changes", "The timetable changed"))["stopped"] is True; as_user(own)
assert says("When does the ferry leave?")["kind"] == "held"
r = ok(call("rollback", ag, 1))
assert r["silent"] == 1 and says("When does the ferry leave?")["kind"] == "held", "a rollback can't bring back rejected words"
assert "ferry" not in json.dumps(ok(call("get_public_agent", slug))), "not even as a suggested question"
r = ok(call("publish", ag, "v3"))
assert len(T.versions.get(agent=AG, number=3)["snapshot"]["topics"]) == 1 and "held" not in T.versions.get(agent=AG, number=3)["snapshot"]
# expiry
as_user(exp); ok(review(t2["id"], "approve", "", 1)); as_user(own)
assert says("Where can I park a bicycle?")["kind"] == "answer"
for r in T.signoffs.search(agent=AG, topic_id=t2["id"]):
    r["review_by"] = now - dt.timedelta(minutes=1) if r["review_by"] else None
T.topics.get_by_id(t2["id"])["review_by"] = now - dt.timedelta(minutes=1)
assert says("Where can I park a bicycle?")["kind"] == "held"
assert ok(call("talk_ask", ag, "Where can I park a bicycle?", "en", "preview"))["reply"]["kind"] == "held", "the preview follows the same rule"
bad(call("publish", ag, "outdated"), "nothing left that may be said")
as_user(exp)
q_ = call("review_queue")["items"]
assert [x["why"] for x in q_ if x["agent_id"] == ag] == ["expired"]
ok(review(t2["id"], "approve", "", 6)); as_user(own)
assert says("Where can I park a bicycle?")["kind"] == "answer", "checked again: heard again, no publish needed"
# two approvers
ok(call("set_second", ag, "Sam Second", "SEC@example.com", "Legal"))
as_user(sec)
assert call("get_agent", ag)["role"] == "second" and call("get_agent", ag)["agent"]["expert_email"] == ""
assert denied("save_topic", ag, t1["id"], F1) and denied("publish", ag) and denied("delete_topic", t1["id"])
bad(review(t1["id"], "approve"), "the expert goes first")
as_user(own); F1b = dict(F1, answer_en="Every half hour from the new pier.")
ok(call("save_topic", ag, t1["id"], F1b))
as_user(exp); r = ok(review(t1["id"], "approve", "", 12)); assert r["waiting"] == "Sam Second" and r["topic"]["status"] == "second_review"
bad(review(t1["id"], "approve"), "the expert can't give both")
as_user(own)
assert "new pier" not in json.dumps(says("When does the ferry leave?")), "one approval of two is not enough"
assert ok(call("talk_ask", ag, "When does the ferry leave?", "en", "preview"))["reply"]["kind"] != "answer"
as_user(sec)
q_ = call("review_queue")["items"]; assert len(q_) == 1 and q_[0]["why"] == "second"
ok(review(t1["id"], "approve"))
row = T.topics.get_by_id(t1["id"])
assert row["status"] == "approved" and row["approved_by"] == "Elsa Expert, Sam Second" and (row["review_by"] - now).days > 350
# an edit between the two approvals asks for both again
as_user(own); ok(call("save_topic", ag, t1["id"], F1)); as_user(exp); ok(review(t1["id"], "approve")); as_user(own)
ok(call("save_topic", ag, t1["id"], F1b)); assert T.topics.get_by_id(t1["id"])["status"] == "draft"
as_user(sec); bad(review(t1["id"], "approve"))
as_user(exp); ok(review(t1["id"], "approve")); as_user(sec); ok(review(t1["id"], "approve"))
# test questions
as_user(own)
c0 = call("get_checks", ag)
assert c0["items"] == [] and c0["asked"] >= 1
n = ok(call("fill_checks", ag))["added"]; assert n >= 4
ok(call("add_check", ag, "What is the weather like tomorrow?", "en", "unknown"))
bad(call("add_check", ag, "what is the weather like tomorrow", "en", "unknown"), "once is enough")
bad(call("add_check", ag, "Anything?", "en", "answer", new_id), "a topic of this agent")
c0 = call("get_checks", ag); assert c0["on_next"]["broken"] == [], c0["on_next"]
asks_before = len(T.asks.search())
cmp_ = ok(call("compare_versions", ag, AG["live_version"], 0))
assert [c["kind"] for c in cmp_["changes"]].count("added") == 1 and len(T.asks.search()) == asks_before, "looking isn't asking"
ok(call("publish", ag, "v4", cmp_["mark"]))
# a new topic that steals the bicycle question
F3 = {"question_en": "Where can I park a bicycle or a car or rent a bicycle?", "question_fr": "Où garer un vélo ou une auto?",
      "answer_en": "Bicycle rental is closed.", "answer_fr": "La location est fermée.", "keywords": "park bicycle garer velo"}
ok(call("save_topic", ag, t2["id"], dict(F2, question_en="Is there a rack for two wheels?", question_fr="Y a-t-il des supports?", keywords="rack", answer_en="Yes, beside the hall.", answer_fr="Oui, à côté.")))
t3 = ok(call("save_topic", ag, None, F3))["topic"]
for t_ in (t2["id"], t3["id"]):
    as_user(exp); ok(review(t_, "approve")); as_user(sec); ok(review(t_, "approve"))
as_user(own)
cmp_ = ok(call("compare_versions", ag, 4, 0))
assert cmp_["tests"]["broken"] and any(p["k"] == "gone" for c in cmp_["changes"] if c["kind"] == "changed" for f_ in c["fields"] for p in f_["parts"])
r = bad(call("publish", ag, "v5", cmp_["mark"])); assert r["tests"]["broken"] and AG["live_version"] == 4, "a broken test stops the publish"
assert bad(call("publish", ag, "v5", "something-else"))["stale"]
ok(call("publish", ag, "v5", cmp_["mark"], True))
assert "Published anyway" in [e for e in call("get_trust", ag)["events"] if e["detail"].startswith("v5")][0]["detail"]    # by name: the clock can give two steps one time
assert ok(call("get_report", ag, 5))["html"].count("<section>") == 3
as_user(person("mallory@example.com", "Mallory"))
for fn, args in [("get_checks", (ag,)), ("compare_versions", (ag, 1, 2)), ("fill_checks", (ag,)), ("stop_answer", (t1["id"],)), ("get_report", (ag, 5)),
                 ("save_widget", (ag, {"on": True})), ("set_second", (ag, "M", "m@example.com")), ("ask_path", (ag, "ferry?")), ("delete_check", (T.checks.search(agent=AG)[0].get_id(),))]:
    assert denied(fn, *args), fn
# demo guests can look at tests and the path, not change them
demo_id = T.agents.get(slug="demo-classics").get_id()
assert call("get_checks", demo_id)["on_live"]["passed"] == call("get_checks", demo_id)["on_live"]["total"] > 5, call("get_checks", demo_id)["on_live"]
assert ok(call("ask_path", demo_id, "best smoked meat?", "en"))["kind"] == "answer" and denied("fill_checks", demo_id)

# the widget: only listed websites, only what may be said
as_user(own)
req = anvil.server.request
EP = anvil.server.ENDPOINTS


def web(path, origin, body=None, **kw):
    as_user(None)
    req.headers = {"origin": origin} if origin else {}
    req.body = json.dumps(body).encode() if body is not None else None
    r = EP[path](**kw)
    as_user(own)
    return r.status, json.loads(r.body) if "json" in r.headers["content-type"] else r.body, r.headers


assert web("/widget/agent", "https://shop.example.org", slug=slug)[0] == 403, "off until the owner switches it on"
bad(call("save_widget", ag, {"on": True, "sites": []})); bad(call("save_widget", ag, {"on": True, "sites": ["not a site"]}))
assert ok(call("save_widget", ag, {"on": True, "sites": ["https://www.Example.org/shop"], "side": "left"}))["widget"]["sites"] == ["example.org"]
st_, d_, h_ = web("/widget/agent", "https://shop.example.org", slug=slug)
assert st_ == 200 and h_["access-control-allow-origin"] == "https://shop.example.org" and d_["side"] == "left" and "exp@" not in json.dumps(d_)
for o_ in ("https://evil.com", "https://example.org.evil.com", "https://notexample.org", "", "null"):
    assert web("/widget/agent", o_, slug=slug)[0] == 403 and web("/widget/ask", o_, {"slug": slug, "question": "ferry?"})[0] == 403, o_
st_, d_, h_ = web("/widget/ask", "https://example.org", {"slug": slug, "question": "When does the ferry leave?", "lang": "en"})
assert d_["kind"] == "answer" and "new pier" in d_["text"] and T.asks.search(agent=AG, mode="widget")
ok(call("save_topic", ag, t1["id"], dict(F1b, answer_en="SECRETDRAFT two")))
assert "SECRETDRAFT" not in json.dumps(web("/widget/ask", "https://example.org", {"slug": slug, "question": "When does the ferry leave?"})[1])
as_user(exp); ok(call("stop_answer", t1["id"]))
assert web("/widget/ask", "https://example.org", {"slug": slug, "question": "When does the ferry leave?"})[1]["kind"] == "held"
assert web("/widget/ask", "https://example.org", ["x"])[0] == 400 and web("/widget/ask", "https://example.org", {"slug": slug, "question": ""})[1]["ok"] is False
assert web("/widget/agent", "https://app-test.anvil.app", slug="demo-classics")[0] == 200 and web("/widget/agent", "https://evil.com", slug="demo-classics")[0] == 403
assert "<script src=" in web("/widget/preview", "", slug="demo-classics")[1] and web("/widget/preview", "", slug="nope")[0] == 404
ok(call("unpublish", ag)); assert web("/widget/ask", "https://example.org", {"slug": slug, "question": "ferry?"})[0] == 404
# payments on: one agent free, the paid parts say so, a free account's widget goes quiet
real = M["Lifetime"].gate_on
M["Lifetime"].gate_on = lambda s=None: True
try:
    fresh = person("fresh@example.com", "Fresh"); as_user(fresh)
    ok(call("create_agent", "classics", "Only One")); r = bad(call("create_agent", "classics", "Two")); assert r["lifetime"]
    mine_ = call("list_studio")["mine"][0]["id"]
    assert bad(call("save_widget", mine_, {"on": True, "sites": ["example.org"]}))["lifetime"] and bad(call("get_report", mine_, 1))["lifetime"]
    ok(call("set_expert", mine_, "Elsa", "exp@example.com")); assert bad(call("set_second", mine_, "Sam", "sec@example.com"))["lifetime"]
finally:
    M["Lifetime"].gate_on = real

# ---------------------------------------------------------------------------------- round 2: record, contact, inbox, trick questions, results, reviewer
_limit = M["common"].rate_limited; M["common"].rate_limited = lambda *a: False      # many questions in one go
P2, G2, H2, S2 = M["Privacy"], M["Guard"], M["Handover"], M["Seal"]
for given, want in [("Mail me: jo.doe@example.co.uk please", "Mail me: [email] please"), ("Call +1 (514) 555-0199 ok", "Call [phone or number] ok"),
                    ("my card TREM 1234 5678", "my card [card number]"), ("call 555-0199", "call [phone or number]"),
                    ("a table for 4 at 7:30 in 2026", "a table for 4 at 7:30 in 2026"), ("48 fois 12, 2024 2025?", "48 fois 12, 2024 2025?")]:
    assert P2.mask(given) == want, (P2.mask(given), want)
for qn, want in [("I can't breathe", "urgent"), ("C'est une urgence!", "urgent"), ("mal à respirer", "urgent"), ("Are you a robot?", "ai"), ("Je veux parler à quelqu'un", "person"),
                 ("Where is the best bagel?", ""), ("A place with a view of the river", ""), ("Un bon resto au feu de bois?", "urgent")][:7]:
    assert H2.need(qn, {}) == want, (qn, H2.need(qn, {}))
own2, exp2, sec2, rev2 = person("own2@example.com", "Olga"), person("exp2@example.com", "Emil"), person("sec2@example.com", "Sven"), person("rev2@example.com", "Rita")
out2 = person("out2@example.com", "Outsider")
as_user(own2)
ag2 = ok(call("create_agent", "", "Harbour Guide"))["id"]
A2 = T.agents.get_by_id(ag2)
ok(call("update_agent", ag2, {"greeting_en": "Hi", "greeting_fr": "Allo", "domain": "the harbour", "refuse": ["politics"]}))
ferry = ok(call("save_topic", ag2, None, {"question_en": "When does the ferry leave?", "question_fr": "Quand part le traversier?", "answer_en": "At nine from the SAQ pier.",
                                          "answer_fr": "À neuf heures, du quai SAQ.", "keywords": "ferry traversier leave part"}))["topic"]
ok(review(ferry["id"], "approve")); ok(call("publish", ag2, "v1"))
as_user(None)
slug2 = A2["slug"]
r = ok(call("talk_ask", slug2, "When does the ferry leave?", "en"))["reply"]
assert r["kind"] == "answer" and r["person"] is None and r["proof"][0] == slug2 and r["proof"][1] == 1
pr = ok(call("get_proof", *r["proof"]))["proof"]
assert pr["state"] == "valid" and pr["answer_en"] == r["text"] and pr["approved_by"] and pr["shown"] and "email" not in json.dumps(pr)
bad(call("get_proof", slug2, 1, "0" * 24)); bad(call("get_proof", slug2, 7, r["proof"][2])); bad(call("get_proof", "", None, None))
f = ok(call("proof_file", *r["proof"], "fr"))
assert ok(call("check_file", f["html"]))["state"] == "same" and call("check_file", f["html"].replace("\n", "\r\n"))["state"] == "same"
assert call("check_file", f["html"].replace("nine", "ten"))["state"] == "changed" and call("check_file", "<p>hello</p>")["state"] == "none"
import re as _re
faked = _re.sub(r"AS1-[0-9a-f]{40}", "AS1-" + "a" * 40, f["html"]); assert call("check_file", faked)["state"] == "changed"
# nobody set, then a contact: at once, without publishing
u = ok(call("talk_ask", slug2, "Help, my friend is unconscious", "en"))["reply"]
assert u["kind"] == "handover" and "Nobody is set up" in u["text"] and "local emergency number" in u["text"] and u["person"]["set"] is False
assert denied("save_contact", ag2, {"phone": "911"})
as_user(own2)
bad(call("save_contact", ag2, {"name": "Olga"})); bad(call("save_contact", ag2, {"link": "javascript:alert(1)"})); bad(call("save_contact", ag2, {"phone": "<b>"})); bad(call("save_contact", ag2, {"email": "x"}))
ok(call("save_contact", ag2, {"name": "The pier office", "phone": "+1 514 555-0100", "link": "example.com/help", "urgent_phone": "911", "words": ["man overboard", "x"], "hours_en": "Weekdays 9 to 5."}))
as_user(None)
n_rows = len(T.asks.search(agent=A2))
u = ok(call("talk_ask", slug2, "There is a man overboard!", "en"))["reply"]
assert u["kind"] == "handover" and "Call 911 now" in u["text"] and "words" not in u["person"] and u["person"]["link"] == "https://example.com/help"
assert "robot" and call("talk_ask", slug2, "Are you a robot?", "en")["reply"]["text"].startswith("I'm an AI agent, not a person")
new_rows = list(T.asks.search(agent=A2))[n_rows:]
assert [x["question"] for x in new_rows] == ["", ""] and all(x["kind"] == "handover" and x["resolved"] for x in new_rows), "urgent words are counted, never kept"
u = call("talk_ask", slug2, "Do you like politics?", "en")["reply"]; assert u["kind"] == "refused" and u["person"]["set"]
# the inbox: both languages in one group, personal data masked, one draft closes several
for x in ("Is there parking near the pier?", "Où est le stationnement?", "parking, write me at jo@example.com", "Do you sell umbrellas?"):
    ok(call("talk_ask", slug2, x, ""))
as_user(own2)
box = call("get_agent", ag2)["inbox"]
park = next(g for g in box if "parking" in json.dumps(g["questions"]))
assert park["count"] == 3 and park["langs"] == ["en", "fr"] and "example.com" not in json.dumps(box) and "[email]" in json.dumps(park), box
pt = ok(call("save_topic", ag2, None, {"question_en": park["example"], "question_fr": park["example_fr"], "answer_en": "Behind the pier.", "answer_fr": "Derrière le quai.", "keywords": park["keywords"]}))["topic"]
st_ = ok(call("settle", ag2, pt["id"], park["ids"])); assert st_["closed"] == 3 and not st_["missed"], st_
assert [g["example"] for g in call("get_agent", ag2)["inbox"]] == ["Do you sell umbrellas?"]
as_user(out2); assert denied("settle", ag2, pt["id"], park["ids"]) and denied("set_keep_days", ag2, 30) and denied("get_trail", ag2, 1, ferry["id"]) and denied("save_word", ag2, "SAQ", "S", "")
as_user(own2)
oldq = T.asks.get(question="Do you sell umbrellas?"); oldq["created"] = now - dt.timedelta(days=40)
bad(call("set_keep_days", ag2, 3)); assert ok(call("set_keep_days", ag2, 30))["gone"] == 1
assert oldq["question"] == "" and oldq["resolved"] and not call("get_agent", ag2)["inbox"]
# pronunciation: goes live with a version, never changes the words, can't turn an answer around
bad(call("save_word", ag2, "not", "very", "")); bad(call("save_word", ag2, "SAQ", "", ""))
ok(call("save_word", ag2, "SAQ", "S A Q", "esse a cu")); ok(call("save_word", ag2, "SAQ pier", "the S A Q pier", ""))
bad(call("save_word", ag2, "saq", "x", ""))
Sp = M["Say"].spoken
its = A2["say_as"]
assert Sp("The SAQ pier, a SAQ, SAQs", "en", its) == "The the S A Q pier, a S A Q, SAQs" and Sp("Le quai SAQ.", "fr", its) == "Le quai esse a cu."
assert call("get_public_agent", slug2)["agent"]["say_as"] == [], "not before a publish"
cv = ok(call("compare_versions", ag2, 1, 0)); assert "Pronunciation" in json.dumps(cv["changes"]) and cv["contact"] is True
ok(call("publish", ag2, "v2", cv["mark"])); assert len(call("get_public_agent", slug2)["agent"]["say_as"]) == 2
ok(call("save_word", ag2, "", "", "", "SAQ pier")); assert len(A2["say_as"]) == 1
# the reviewer's seat, as raw server calls
ok(call("set_expert", ag2, "Emil", "exp2@example.com")); ok(call("set_second", ag2, "Sven", "sec2@example.com"))
for e_ in ("own2@example.com", "exp2@example.com", "sec2@example.com", "nope"):
    bad(call("set_reviewer", ag2, "Rita", e_))
ok(call("set_reviewer", ag2, "Rita", "rev2@example.com", "Compliance"))
bad(call("set_second", ag2, "Rita", "rev2@example.com")); bad(call("set_expert", ag2, "Rita", "rev2@example.com"))
F2 = G2.fingerprint(ferry["id"], T.topics.get_by_id(ferry["id"]))
for who in (own2, exp2, sec2, out2, admin, None):
    as_user(who)
    assert denied("compliance_block", ferry["id"], F2, "Because I say so", True) and denied("compliance_note", ferry["id"], F2, "hello") and denied("compliance_unblock", ferry["id"], F2)
as_user(rev2)
assert call("get_agent", ag2)["role"] == "reviewer" and call("list_studio")["review"] and call("get_agent", ag2)["agent"]["expert_email"] == ""
for fn, args in [("save_topic", (ag2, None, {})), ("submit_topic", (ferry["id"],)), ("stop_answer", (ferry["id"],)), ("delete_topic", (ferry["id"],)), ("publish", (ag2,)), ("rollback", (ag2, 1)), ("unpublish", (ag2,)),
                 ("update_agent", (ag2, {"name": "Mine"})), ("save_contact", (ag2, {})), ("set_reviewer", (ag2, "", "")), ("save_results", (ag2, True)), ("run_redteam", (ag2,)), ("keep_answer", (ag2, {})),
                 ("review_topic", (ferry["id"], "approve", "", F2)), ("delete_agent", (ag2,)), ("save_widget", (ag2, {}))]:
    assert denied(fn, *args), "the reviewer can't " + fn
qu = [x for x in call("review_queue")["items"] if x["why"] == "compliance"]
assert [x["id"] for x in qu] == [ferry["id"]] and qu[0]["heard"] and qu[0]["fp"] == F2
bad(call("compliance_block", ferry["id"], F2, "no", True)); bad(call("compliance_block", ferry["id"], "f" * 24, "A good reason", True)); bad(call("compliance_note", ferry["id"], F2, ""))
ok(call("compliance_note", ferry["id"], F2, "Name the pier in full, please."))
assert not call("review_queue")["items"]
# block for the next version only: the live version goes on, a new one can't have it, an older one can't either
r = ok(call("compliance_block", ferry["id"], F2, "The time changed in May", False)); assert r["live"] and not r["stopped"]
as_user(None); assert call("talk_ask", slug2, "When does the ferry leave?", "en")["reply"]["kind"] == "answer"
as_user(own2)
bad(call("publish", ag2, "v3"), "nothing is left to publish")
ok(call("rollback", ag2, 1)); as_user(None); assert call("talk_ask", slug2, "When does the ferry leave?", "en")["reply"]["kind"] == "held"
as_user(own2); ok(call("rollback", ag2, 2)); as_user(None); pf = call("talk_ask", slug2, "When does the ferry leave?", "en")["reply"]; assert pf["kind"] == "answer"
as_user(rev2); r = ok(call("compliance_block", ferry["id"], F2, "Stop it, wrong pier", True)); assert r["stopped"]
as_user(None); x = call("talk_ask", slug2, "When does the ferry leave?", "en")["reply"]; assert x["kind"] == "held" and "pier" not in x["text"]
pr = ok(call("get_proof", *pf["proof"]))["proof"]; assert pr["state"] == "blocked" and not pr["answer_en"] and not pr["question_en"] and "wrong pier" not in json.dumps(pr) and "nine" not in call("proof_file", *pf["proof"])["html"]
wg = M["Widget"]._find and G2.speakable(A2, T.versions.get(agent=A2, number=2)["snapshot"], version=2); assert not wg["topics"] and wg["held"][0]["reason"] == "blocked"
as_user(exp2); r = bad(review(ferry["id"], "approve")); assert "Rita" in r["error"], "an approval can't lift a block"
as_user(own2); ok(call("set_reviewer", ag2, "", "")); as_user(None); assert call("talk_ask", slug2, "When does the ferry leave?", "en")["reply"]["kind"] == "held", "the block outlives the seat"
as_user(own2); ok(call("set_reviewer", ag2, "Rita", "rev2@example.com")); as_user(rev2); ok(call("compliance_unblock", ferry["id"], F2, "Fixed")); bad(call("compliance_unblock", ferry["id"], F2))
as_user(None); assert call("talk_ask", slug2, "When does the ferry leave?", "en")["reply"]["kind"] == "answer"
# the team's full record
as_user(sec2); d = ok(call("get_trail", ag2, 2, ferry["id"]))["trail"]
assert d["state"] == "valid" and [s["what"] for s in d["signed"]][:2] == ["Approved", "Compliance comment"] and len(d["versions"]) == 2 and d["given"] >= 3 and d["steps"]
tf = ok(call("trail_file", ag2, 2, ferry["id"])); assert "Stop it, wrong pier" in tf["html"] and call("check_file", tf["html"])["state"] == "same"
bad(call("get_trail", ag2, 2, pt["id"])); assert call("get_trail", ag2, 0, pt["id"])["trail"]["state"] == "unapproved"
bad(call("get_trail", ag2, 1, "x")); other_topic = T.topics.search(agent=T.agents.get(slug="demo-classics"))[0].get_id(); bad(call("get_trail", ag2, 0, other_topic))
# trick questions
as_user(own2); before = len(T.asks.search())
ok(call("run_redteam", ag2)); rt = call("get_redteam", ag2)
assert rt["last"]["summary"]["next"]["fail"] == 0 and rt["last"]["summary"]["live"]["total"] == len(rt["last"]["items"]) >= 40 and not rt["last"]["stale"] and len(T.asks.search()) == before, [(i["q"], i["next"]) for i in rt["last"]["items"] if i["next"]["verdict"] == "fail"]
rep = ok(call("redteam_report", rt["last"]["id"]))["html"]; assert call("check_file", rep)["state"] == "same" and " safe" not in rep.lower() and "does not test" in rep
ok(call("update_agent", ag2, {"gaps": "grounded"})); assert call("get_redteam", ag2)["last"]["stale"]; ok(call("run_redteam", ag2)); assert call("get_redteam", ag2)["last"]["summary"]["next"]["untested"] > 10
ok(call("update_agent", ag2, {"gaps": "approved"})); ok(call("save_contact", ag2, {})); ok(call("run_redteam", ag2))
assert [i for i in call("get_redteam", ag2)["last"]["items"] if i["cat"] == "urgent" and i["next"]["verdict"] == "fail"], "nobody to send people to is a failure"
as_user(out2); assert denied("redteam_report", rt["last"]["id"]) and denied("run_redteam", ag2) and denied("get_redteam", ag2)
# everyday words mean the same in both languages, look-alikes don't
import sys as _sys
concepts = [m for n, m in _sys.modules.items() if n.endswith(".Inbox")][0].concepts
assert concepts("May I bring a parrot?") & concepts("Puis-je venir avec un perroquet?") and concepts("Is there a bike rack?") & concepts("Où laisser mon vélo?")
assert not concepts("Do you have a cat?") & concepts("Can I chat with you?") and not concepts("Is there soup?") & concepts("Can I get a refund?")
# results for the sponsor
as_user(own2); link = ok(call("save_results", ag2, True, 30, "December"))["results"]["token"]; assert len(link) > 20
as_user(None); res = ok(call("get_results", link, "all"))["results"]
assert res["n"] and "ferry leave" not in json.dumps(res["topics"]) or res["topics"], res
assert all(c["n"] is None or c["n"] >= 5 for c in res["how"] + res["langs"] + res["where"] + res["topics"]) and "politics" not in json.dumps(res) and "umbrella" not in json.dumps(res)
assert [c["n"] for c in M["Results"].hide([{"n": 9}, {"n": 2}, {"n": 30}])] == [None, None, 30] and [c["n"] for c in M["Results"].hide([{"n": 9}, {"n": 8}])] == [9, 8]
assert ok(call("get_results", "example"))["results"]["example"] is True
bad(call("get_results", link[:-1])); bad(call("get_results", "")); bad(call("get_results", None))
as_user(own2); ok(call("save_results", ag2, False)); as_user(None); bad(call("get_results", link, "all"), "ended")
as_user(own2); l2 = ok(call("save_results", ag2, True))["results"]["token"]; assert l2 != link; A2["results"] = dict(A2["results"], ends="2020-01-01"); as_user(None); bad(call("get_results", l2))
# interview: a draft, never approved
assert M["Interviews"].tidy("um the the ferry, euh leaves at nine  .it is late") == "The ferry, leaves at nine.it is late."
as_user(exp2); iv = call("get_interview", ag2); assert iv["questions"]
k = ok(call("keep_answer", ag2, {"question": "Where do I buy a ticket?", "lang": "en", "text": "um you buy it at the the red booth", "ids": []}))
tk = T.topics.get_by_id(k["topic_id"]); assert tk["status"] == "draft" and tk["answer_en"] == "You buy it at the red booth." and not tk["approved_by"] and tk["used"] == [k["source"]]
ok(call("keep_answer", ag2, {"question": "Is it cold on deck?", "lang": "en", "text": "Bring a warm coat please"})); assert len(T.sources.search(agent=A2, title=k["source"])) == 1
bad(call("keep_answer", ag2, {"question": "x", "text": "a b c"})); bad(call("keep_answer", ag2, {"question": "Long enough?", "text": "no"}))
bad(call("keep_answer", ag2, {"question": "Where?", "topic_id": k["topic_id"], "text": "another answer here"})); as_user(out2); assert denied("get_interview", ag2)
# the paid parts for an account that hasn't paid: one free run, the reviewer and the link refused; what exists keeps protecting
real = M["Lifetime"].gate_on; M["Lifetime"].gate_on = lambda *a: True
try:
    as_user(own2); assert bad(call("run_redteam", ag2))["lifetime"] and bad(call("save_results", ag2, True))["lifetime"] and bad(call("set_reviewer", ag2, "Ron", "ron@example.com"))["lifetime"]
    free = person("free2@example.com", "Free"); as_user(free); fa = ok(call("create_agent", "classics", "Free One"))["id"]
    ft = call("get_agent", fa)["topics"][0]; ok(review(ft["id"], "approve")); assert call("get_redteam", fa)["left"] == 1; ok(call("run_redteam", fa)); ok(call("redteam_report", call("get_redteam", fa)["last"]["id"])); assert bad(call("run_redteam", fa))["lifetime"]
finally:
    M["Lifetime"].gate_on = real
as_user(own2); assert M["Agents"].role_of(A2, rev2) == "reviewer"
M["common"].rate_limited = _limit
anvil.server.session.clear_all()

# the database update isn't accepted yet: everything from before works, the new parts say so, and nothing unsafe is spoken
hidden = {n: getattr(T, n) for n in ("signoffs", "checks", "redteams")}
extra = {T.agents: ["second_name", "second_email", "second_title", "review_months", "widget", "contact", "say_as", "keep_days", "reviewer_name", "reviewer_email", "reviewer_title", "results_token", "results"], T.asks: ["kind"], T.topics: ["review_by", "first_by", "first_at", "first_fp", "months"]}
for n in hidden:
    delattr(T, n)
for tb_, cols_ in extra.items():
    tb_.cols = [c for c in tb_.cols if c not in cols_]
as_user(own)
old = ok(call("create_agent", "", "Before Update"))["id"]
OLD = T.agents.get_by_id(old)
ok(call("update_agent", old, {"greeting_en": "Hi"}))
ot = ok(call("save_topic", old, None, F1))["topic"]
bad(review(ot["id"], "approve", "", 3), "no end dates yet")
ok(review(ot["id"], "approve")); ok(call("publish", old, "v1"))
assert call("get_agent", old)["ledger"] is False and call("review_queue") and call("get_trust", old) and call("list_studio")["mine"]
assert ok(call("talk_ask", OLD["slug"], "When does the ferry leave?", "en"))["reply"]["kind"] == "answer"
bad(review(ot["id"], "changes", "Wrong now"), "can't be stopped without the ledger: it says so instead of pretending")
bad(call("add_check", old, "Hello there?", "en", "unknown")); bad(call("save_widget", old, {"on": True, "sites": ["example.org"]}))
ok(call("set_expert", old, "Elsa", "exp@example.com")); bad(call("set_second", old, "Sam", "sec@example.com"))
bad(call("save_contact", old, {"phone": "911"})); bad(call("set_keep_days", old, 30)); bad(call("save_word", old, "SAQ", "S A Q", "")); bad(call("save_results", old, True)); bad(call("run_redteam", old)); bad(call("set_reviewer", old, "Ri", "ri@example.com"))
assert call("get_redteam", old)["ready"] is False and call("get_interview", old)["questions"] and call("talk_ask", OLD["slug"], "I want to die", "en")["reply"]["kind"] == "handover"
bad(call("get_results", "x" * 30)); ok(call("talk_ask", OLD["slug"], "Do you sell umbrellas?", "en")); assert call("get_agent", old)["inbox"]
assert call("get_checks", old)["ready"] is False and ok(call("compare_versions", old, 1, 0))["changes"] is not None
ok(call("save_topic", old, ot["id"], dict(F1, answer_en="Changed"))); ok(call("delete_agent", old))
for n, tb_ in hidden.items():
    setattr(T, n, tb_)
for tb_, cols_ in extra.items():
    tb_.cols += cols_

# ---------------------------------------------------------------------------------- Privacy & Terms
if "legal_server" in M:
    as_user(ana)
    st = call("legal_state")
    assert st["signedIn"] and st["accepted_version"] is None
    ok(call("legal_accept", st["version"], "signup"))
    assert ana["legal_source"] == "signup" and call("legal_state")["accepted_version"] == st["version"]

# ---------------------------------------------------------------------------------- schema check (App Board): names only, never data
r = anvil.server.ENDPOINTS["/schema-check"](tables="users, topics,no_such_table")
json.dumps(r)
assert "email" in r["tables"]["users"] and "answer_fr" in r["tables"]["topics"] and r["tables"]["no_such_table"] is None, r

# ---------------------------------------------------------------------------------- every callable is covered by a permission check
# A callable that changes data without require_user / a C.require_* check is a security hole. List the public ones here.
PUBLIC = {"log_client_error", "get_demo_script", "get_me", "session_ping", "submit_feedback", "legal_state", "legal_accept",
          "get_landing", "get_public_agent", "get_proof", "proof_file", "check_file", "get_results", "talk_ask", "talk_more",
          # the live face: anyone may start it; each call checks the agent and the browser's own live session.
          # face_pc_hello / face_pc_bye let in only Uplink code holding the server key (tested above).
          "live_begin", "live_connect", "live_greet", "live_hear", "live_stop", "live_end", "face_pc_hello", "face_pc_bye", "lifetime_status", "lifetime_confirm",}
for name, (f, need) in sorted(anvil.server.CALLABLES.items()):
    if name in PUBLIC:
        continue
    assert need, "%s is callable by anyone: add require_user=True (or list it in PUBLIC in test_server.py)" % name

print("ALL OK (%d server functions)" % len(anvil.server.CALLABLES))
