"""The record of ONE answer: the words, the sources, who approved them, the version, the dates, and whether it still stands.

    get_proof(slug, version, fp)     what anybody may see who got the answer (#proof/<slug>/<version>/<fingerprint>, linked
                                     under "Why this answer?" on the talk page and in the widget). The fingerprint is made
                                     from the words, so the address can't be guessed without them. Words that were withdrawn,
                                     blocked or ran out are not repeated: the page says that they no longer stand.
    get_trail(agent_id, version, topic_id)   the team's full record: every signature on these exact words with its note, every
                                     step of the topic, the versions that held these words, the test questions. version 0 =
                                     the words as they are now.
    proof_file / trail_file          the same as a sealed file (Seal.py)
"""
import anvil.server
from anvil.tables import app_tables
import anvil.tables as tables

from . import common as C
from . import Agents, Audit, Guard, Seal

STATE = {
    "en": {"valid": "Still valid: the agent says these words today", "older": "Approved, but the agent now uses a newer version",
           "withdrawn": "No longer valid: an approver withdrew these words", "expired": "No longer valid: past its check date",
           "blocked": "No longer valid: stopped by the compliance reviewer", "unapproved": "No approval on record", "offline": "The agent is offline today"},
    "fr": {"valid": "Toujours valide : l'agent dit ces mots aujourd'hui", "older": "Approuvé, mais l'agent utilise maintenant une version plus récente",
           "withdrawn": "Plus valide : l'approbation a été retirée", "expired": "Plus valide : la date de révision est passée",
           "blocked": "Plus valide : arrêté par la conformité", "unapproved": "Aucune approbation inscrite", "offline": "L'agent est hors ligne aujourd'hui"},
}
SHOWN = ("valid", "older")
SIGNED = {"first": "First approval", "approved": "Approved", "withdrawn": "Approval withdrawn", "blocked": "Blocked by compliance",
          "unblocked": "Compliance block lifted", "comment": "Compliance comment", "seen": "Compliance: no objection"}


def _version(a, number):
    n = int(number) if isinstance(number, (int, float)) or (isinstance(number, str) and number.isdigit()) else 0
    return app_tables.versions.get(agent=a, number=n) if a is not None and n else None


def state_of(a, fp, number, led):
    """Where these exact words of version `number` stand today."""
    live = _version(a, a["live_version"])
    if live is None:
        return Guard.standing(led.get(fp), version=number) or "offline"
    on = any(Guard.snap_fp(t) == fp for t in (live["snapshot"] or {}).get("topics") or [])
    why = Guard.standing(led.get(fp), version=a["live_version"] if on else number)
    return why or ("valid" if on else "older")


def _proof(slug, version, fp):
    a = app_tables.agents.get(slug=C.text(slug, 60)) if slug else None
    v = _version(a, version)
    snap = (v["snapshot"] or {}) if v else {}
    t = next((x for x in snap.get("topics") or [] if Guard.snap_fp(x) == fp), None) if isinstance(fp, str) and len(fp) == 24 else None
    if a is None or v is None or t is None or not t.get("approved_by"):
        return None
    led = Guard.ledger(a)
    st = state_of(a, fp, v["number"], led)
    e = led.get(fp) or {}
    d = {"slug": a["slug"], "name": snap.get("name") or a["name"], "demo": bool(a["is_demo"]), "state": st, "fp": fp,
         "version": v["number"], "published": Seal.day(v["published_at"]), "approved_by": t["approved_by"],
         "approved_at": Seal.day(t.get("approved_at")), "review_by": Seal.day(e.get("review_by")), "expert_title": snap.get("expert_title") or "",
         "used": list(t.get("used") or []), "live": bool(a["live_version"]), "checked": C.iso(C.now()), "shown": st in SHOWN}
    for k in Guard.TEXTS:
        d[k] = (t.get(k) or "") if d["shown"] else ""
    return d


NOT_FOUND = "No answer fits this address. It was cut short, or something in it was changed."


@anvil.server.callable
def get_proof(slug, version, fp):
    d = _proof(slug, version, fp)
    return C.ok(proof=d) if d else C.fail(NOT_FOUND)


def _rows(pairs):
    return "<dl>%s</dl>" % "".join("<dt>%s</dt><dd%s>%s</dd>" % (Seal.esc(k), " class='%s'" % c if c else "", Seal.esc(v)) for k, v, c in pairs if v)


WORDS = {
    "en": {"title": "Record of one answer: %s", "made": "Made %s (UTC). ", "ex": "Example: this agent and its expert are invented.", "state": "Today", "by": "Approved by", "on": "Approved on",
           "until": "Check again by", "none": "No end date", "ver": "Version", "pub": "%d, published %s", "src": "Sources", "team": "Written by the team, then approved", "fp": "Fingerprint of the words",
           "gone": "These words aren't repeated here, because their approval no longer stands."},
    "fr": {"title": "Dossier d'une réponse : %s", "made": "Produit le %s (UTC). ", "ex": "Exemple : cet agent et son expert sont inventés.", "state": "Aujourd'hui", "by": "Approuvé par", "on": "Approuvé le",
           "until": "À revoir avant le", "none": "Sans date de fin", "ver": "Version", "pub": "%d, publiée le %s", "src": "Sources", "team": "Rédigé par l'équipe, puis approuvé", "fp": "Empreinte des mots",
           "gone": "Ces mots ne sont pas répétés ici, parce que leur approbation ne tient plus."},
}


def _head(d, lang):
    L = WORDS[lang]
    return ["<p class='meta'>%s%s</p>" % (L["made"] % C.iso(C.now())[:16].replace("T", " "), L["ex"] if d["demo"] else "")]


def _words(d, lang):
    L = WORDS[lang]
    if not d.get("shown", True):
        return "<section><p>%s</p></section>" % Seal.esc(L["gone"])
    return "<section><h2>%s</h2><p>%s</p></section><section lang='fr'><h2>%s</h2><p>%s</p></section>" % tuple(Seal.esc(d[k]) for k in ("question_en", "answer_en", "question_fr", "answer_fr"))


def _facts(d, lang):
    L = WORDS[lang]
    return "<section>%s</section>" % _rows([
        (L["state"], STATE[lang][d["state"]], "good" if d["state"] == "valid" else "" if d["state"] == "older" else "off"), (L["by"], d["approved_by"], ""), (L["on"], d["approved_at"], ""),
        (L["until"], d["review_by"] or L["none"], ""), (L["ver"], L["pub"] % (d["version"], d["published"]) if d["version"] else "", ""), (L["src"], ", ".join(d["used"]) or L["team"], ""), (L["fp"], d["fp"], "")])


@anvil.server.callable
def proof_file(slug, version, fp, lang="en"):
    if C.rate_limited("proof", 30, 600):
        return C.fail("That's a lot of files in a few minutes. Try again soon.")
    d = _proof(slug, version, fp)
    if not d:
        return C.fail(NOT_FOUND)
    lang = "fr" if lang == "fr" else "en"
    return C.ok(html=Seal.page(WORDS[lang]["title"] % d["name"], _head(d, lang) + [_words(d, lang), _facts(d, lang)], lang),
                name="%s-v%d-%s.html" % (d["slug"], d["version"], d["fp"][:8]))


# ---------------------------------------------------------------- the team's full record
def _trail(a, number, topic_id):
    from . import Checks
    rs = Guard.rows(a)
    led = Guard.ledger(a, rs)
    v = _version(a, number)
    if number and v is None:
        return None
    row = C.row_by_id(app_tables.topics, topic_id)
    if row is not None and row["agent"] != a:
        return None
    if v is not None:
        t = next((x for x in (v["snapshot"] or {}).get("topics") or [] if x.get("id") == topic_id), None)
        if t is None:
            return None
        fp = Guard.snap_fp(t)
        st = state_of(a, fp, v["number"], led)
        d = {k: t.get(k) or "" for k in Guard.TEXTS}
        d.update(approved_by=t.get("approved_by") or "", approved_at=Seal.day(t.get("approved_at")), used=list(t.get("used") or []))
    else:
        if row is None:
            return None
        fp = Guard.fingerprint(topic_id, row)
        ok = row["status"] == "approved"
        st = Guard.standing(led.get(fp)) or (state_of(a, fp, 0, led) if ok else "unapproved")
        d = {k: row[k] or "" for k in Guard.TEXTS}
        d.update(approved_by=(row["approved_by"] or "") if ok else "", approved_at=Seal.day(row["approved_at"]) if ok else "", used=list(row["used"] or []))
    e = led.get(fp) or {}
    d.update(slug=a["slug"], name=a["name"] or "Agent", demo=bool(a["is_demo"]), state=st, fp=fp, version=v["number"] if v else 0, shown=True,
             published=Seal.day(v["published_at"]) if v else "", review_by=Seal.day(e.get("review_by")))
    d["signed"] = [{"what": SIGNED.get(r["kind"], r["kind"]), "by": r["by"] or "", "when": C.iso(r["when"]), "note": r["note"] or "",
                    "until": Seal.day(r["review_by"])} for r in rs if r["fp"] == fp]
    d["versions"] = [{"number": x["number"], "when": Seal.day(x["published_at"]), "live": x["number"] == a["live_version"]}
                     for x in app_tables.versions.search(tables.order_by("number"), agent=a)
                     if any(Guard.snap_fp(t) == fp for t in (x["snapshot"] or {}).get("topics") or [])]
    tb = Audit._table()
    d["steps"] = [Audit.event_dict(r) for r in tb.search(tables.order_by("when"), agent=a, topic_id=topic_id)] if tb is not None else []
    d["tests"] = [r["question"] for r in Checks.rows(a) if r["topic_id"] == topic_id and r["expect"] == "answer"]
    d["given"] = len([1 for m in ("live", "widget") for r in app_tables.asks.search(agent=a, topic_id=topic_id, mode=m, answered=True)
                      if r["version"] in {x["number"] for x in d["versions"]}])
    return d


def _load(agent_id, version, topic_id):
    a, me, role = Agents.load_agent(agent_id)
    n = int(version) if isinstance(version, (int, float)) and not isinstance(version, bool) else 0
    return a, me, _trail(a, n, topic_id if isinstance(topic_id, str) else "")


GONE = "That topic isn't in this version. Pick another version or another question."


@anvil.server.callable(require_user=True)
def get_trail(agent_id, version, topic_id):
    a, me, d = _load(agent_id, version, topic_id)
    if d is None:
        return C.fail(GONE)
    return C.ok(trail=dict(d, state_text=STATE["en"][d["state"]]))


@anvil.server.callable(require_user=True)
def trail_file(agent_id, version, topic_id):
    a, me, d = _load(agent_id, version, topic_id)
    if d is None:
        return C.fail(GONE)
    e = Seal.esc
    when = lambda s: (s or "")[:16].replace("T", " ")  # noqa: E731
    parts = _head(d, "en") + [_words(d, "en"), _facts(d, "en")]
    parts.append("<section><h2>Signatures on these exact words</h2>%s</section>" % (
        "<table><tr><th>When (UTC)</th><th>What</th><th>Who</th><th>Note</th></tr>%s</table>" % "".join(
            "<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>" % (e(when(s["when"])), e(s["what"]), e(s["by"]), e(s["note"] or ("Check again by " + s["until"] if s["until"] else "")))
            for s in d["signed"]) if d["signed"] else "<p class='meta'>None in the ledger. These words were approved before it existed, or not yet: see the steps below.</p>"))
    parts.append("<section><h2>Versions that held these exact words</h2><p class='meta'>%s</p><p class='meta'>Given to visitors %d times in those versions.</p></section>" % (
        e(", ".join("%d (%s%s)" % (x["number"], x["when"], ", live now" if x["live"] else "") for x in d["versions"]) or "None so far"), d["given"]))
    parts.append("<section><h2>Every step of this topic</h2><p class='meta'>These cover the topic, also when it had other words.</p><table><tr><th>When (UTC)</th><th>Step</th><th>Who</th><th>Details</th></tr>%s</table></section>" % "".join(
        "<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>" % (e(when(s["when"])), e(s["label"]), e(s["actor"]), e(s["detail"])) for s in d["steps"]))
    if d["tests"]:
        parts.append("<section><h2>Test questions that must get this answer</h2><ul>%s</ul></section>" % "".join("<li>%s</li>" % e(x) for x in d["tests"]))
    return C.ok(html=Seal.page("Full record of one answer: %s" % d["name"], parts), name="%s-%s-full-record.html" % (d["slug"], d["fp"][:8]))
