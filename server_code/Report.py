"""The approval report: one page per published version with every answer in it, who approved those exact words and
when, when they must be checked again, whether they may still be spoken today, and how the test questions did.
Prints to paper or PDF from any browser. (The plain audit trail stays a free CSV download on the Trust tab.)"""
import html

import anvil.server
from anvil.tables import app_tables

from . import common as C
from . import Agents, Compare, Guard, Lifetime, Seal

REASON = {"withdrawn": "Stopped: an approver withdrew these words", "expired": "Silent: past its check date",
          "unapproved": "Silent: no approval on record", "blocked": "Silent: blocked by the compliance reviewer"}
CSS = """body{font:15px/1.5 Georgia,serif;color:#171a2b;max-width:820px;margin:40px auto;padding:0 24px}h1{font-size:30px;line-height:1.15;margin:0 0 6px}
h2{font-size:18px;margin:0 0 6px}section{border-top:1px solid #b9bfd6;padding:18px 0;break-inside:avoid}.meta,dl{font:13.5px/1.5 system-ui,sans-serif;color:#3d466c}
dl{display:grid;grid-template-columns:11em 1fr;gap:3px 14px;margin:10px 0 0}dd{margin:0;color:#171a2b}.fr{color:#3d466c}.off{color:#a3241c;font-weight:600}"""


@anvil.server.callable(require_user=True)
def get_report(agent_id, number):
    a, me, role = Agents.load_agent(agent_id)
    if not Lifetime.unlocked(me):
        return dict(C.fail("The approval report comes with lifetime access. The audit trail stays a free download on the Trust tab."), lifetime=True)
    snap = Compare.stored(a, int(number) if isinstance(number, (int, float)) else 0)
    v = app_tables.versions.get(agent=a, number=int(number)) if snap else None
    if not snap or v is None:
        return C.fail("That version doesn't exist.")
    now = Guard.speakable(a, snap, version=int(number))
    led = Guard.ledger(a)
    quiet = {t.get("id"): t["reason"] for t in now["held"]}
    e = lambda s: html.escape(str(s or "")).replace("\n", "<br>")  # noqa: E731
    day = lambda s: C.iso(s)[:10] if s else ""  # noqa: E731
    out = ["<!doctype html><html lang='en'><meta charset='utf-8'><title>%s, version %d: approval report</title><style>%s</style>" % (
        e(snap.get("name")), int(number), CSS),
        "<h1>%s, version %d</h1><p class='meta'>Approval report made %s (UTC) by %s. Published %s by %s: %s.%s</p>" % (
            e(snap.get("name")), int(number), C.iso(C.now())[:16].replace("T", " "), e(C.name_of(me)), day(v["published_at"]),
            e(v["published_by"]), e(v["note"]), " This version is live." if a["live_version"] == v["number"] else " This version is not live.")]
    if a["is_demo"]:
        out.append("<p class='meta'><b>Example.</b> This agent and its expert are invented.</p>")
    t_ = snap.get("tests") or {}
    if t_.get("total"):
        out.append("<p class='meta'>Test questions when it was published: %d of %d passed.</p>" % (t_["passed"], t_["total"]))
    if snap.get("refuse"):
        out.append("<p class='meta'>Off limits: %s.</p>" % e(", ".join(snap["refuse"])))
    if snap.get("say_as"):
        out.append("<p class='meta'>Pronunciation in this version (the written words don't change): %s.</p>" % e("; ".join(
            "%s, said %s" % (x["w"], " / ".join(y for y in (x.get("en"), x.get("fr")) if y)) for x in snap["say_as"])))
    for t in snap.get("topics") or []:
        entry = led.get(Guard.snap_fp(t)) or {}
        rb = entry.get("review_by")
        out.append("<section><h2>%s</h2><p class='fr' lang='fr'>%s</p><p>%s</p><p class='fr' lang='fr'>%s</p><dl><dt>Approved by</dt><dd>%s</dd>"
                   "<dt>Approved on</dt><dd>%s</dd><dt>Check again by</dt><dd>%s</dd><dt>Sources</dt><dd>%s</dd><dt>Today</dt><dd%s>%s</dd>"
                   "<dt>Fingerprint</dt><dd>%s</dd></dl></section>" % (
                       e(t.get("question_en")), e(t.get("question_fr")), e(t.get("answer_en")), e(t.get("answer_fr")), e(t.get("approved_by")),
                       day(t.get("approved_at")), day(rb) or "No end date", e(", ".join(t.get("used") or [])) or "Written by the team",
                       " class='off'" if t.get("id") in quiet else "", REASON.get(quiet.get(t.get("id")), "May be spoken"), Guard.snap_fp(t)))
    return C.ok(html=Seal.stamp("".join(out) + Seal.foot() + "</html>"), name="%s-v%d-approval-report.html" % (a["slug"], int(number)))
