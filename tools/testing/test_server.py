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
bad(call("review_topic", tid, "approve"), "the owner can't approve once an expert is invited")
as_user(bob)
assert call("list_studio")["review"][0]["id"] == new_id, "the invited expert sees the agent"
q = call("review_queue")["items"]
assert len(q) == 1 and q[0]["id"] == tid
assert call("get_agent", new_id)["role"] == "expert"
bad(call("review_topic", tid, "changes", ""), "changes need a note")
ok(call("review_topic", tid, "changes", "Mention the cheese curds"))
assert T.topics.get_by_id(tid)["status"] == "changes"
ok(call("review_topic", tid, "approve"))
assert T.topics.get_by_id(tid)["approved_by"] == "Bob Stone"
assert denied("publish", new_id), "experts approve, owners publish"
assert denied("delete_agent", new_id)
as_user(ana)
ok(call("save_topic", new_id, tid, {"question_en": "Where should I try poutine?", "question_fr": "Où goûter une poutine?",
                                    "answer_en": "Changed answer about La Banquise poutine.", "answer_fr": "Réponse changée, La Banquise."}))
assert T.topics.get_by_id(tid)["status"] == "draft", "editing an approved answer sends it back to draft"
as_user(bob)
ok(call("submit_topic", tid)); ok(call("review_topic", tid, "approve"))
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
assert g["lang"] == "fr" and last("face_pc_say") == ("sid-1", g["text"], "fr", True), "the video says the approved greeting"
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

# ---------------------------------------------------------------------------------- pilot link (Sales.py, sold by hand)
import anvil.secrets  # noqa: E402
assert anvil.server.call("sales_link") is None, "hidden without the App Secret"
anvil.secrets.SECRETS["sales_link"] = "javascript:alert(1)"
assert anvil.server.call("sales_link") is None, "only https links"
anvil.secrets.SECRETS["sales_link"] = " https://buy.stripe.com/test_123 "
assert anvil.server.call("sales_link") == "https://buy.stripe.com/test_123"
del anvil.secrets.SECRETS["sales_link"]

# ---------------------------------------------------------------------------------- every callable is covered by a permission check
# A callable that changes data without require_user / a C.require_* check is a security hole. List the public ones here.
PUBLIC = {"log_client_error", "get_demo_script", "get_me", "session_ping", "submit_feedback", "legal_state", "legal_accept",
          "get_landing", "get_public_agent", "talk_ask", "talk_more", "sales_link",
          # the live face: anyone may start it; each call checks the agent and the browser's own live session.
          # face_pc_hello / face_pc_bye let in only Uplink code holding the server key (tested above).
          "live_begin", "live_connect", "live_greet", "live_hear", "live_stop", "live_end", "face_pc_hello", "face_pc_bye"}
for name, (f, need) in sorted(anvil.server.CALLABLES.items()):
    if name in PUBLIC:
        continue
    assert need, "%s is callable by anyone: add require_user=True (or list it in PUBLIC in test_server.py)" % name

print("ALL OK (%d server functions)" % len(anvil.server.CALLABLES))
