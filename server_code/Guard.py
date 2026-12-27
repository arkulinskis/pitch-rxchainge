"""Which approved answers may be spoken right now. Every public path (talk page, widget, landing, presenter mode, live
face) goes through speakable(), so an answer is heard only while its approval still stands.

An approval is for exact words. fingerprint() = a hash of the topic and its four texts; the table `signoffs` is an
append-only ledger of what happened to those words:
    first       the first of two approvers said yes (nothing may be spoken yet)
    approved    approved, until review_by (None = no end date)
    withdrawn   someone who may approve said these words must change, or stopped them
    blocked     the compliance reviewer objects (stop=True: silent now, everywhere; stop=False: the version that was live
                at that moment may keep saying it, no other version may). Only unblocked ends it: an approval doesn't.
    unblocked   the reviewer lifted the block
    comment, seen   the reviewer's remark, or "no objection". They change nothing about what may be said
The newest approved/withdrawn row for a fingerprint decides. It counts for every version that holds those words, so a
rollback can't bring back a withdrawn or outdated answer. Words approved before the ledger existed have no row: they
stay valid and have no end date (as they always were).

    fingerprint(topic_id, row_or_dict)   the hash of the words
    speakable(agent, snap)               the snapshot with only the answers that may be spoken; the others in "held"
    sign(...)                            add a ledger row
    ready()                              False until the database update (table signoffs) is accepted
"""
import datetime as dt
import hashlib
import json

from anvil.tables import app_tables
import anvil.tables as tables

from . import common as C

SOON_DAYS = 14          # "check soon" starts this long before the date
MONTHS = (0, 1, 3, 6, 12)
TEXTS = ("question_en", "question_fr", "answer_en", "answer_fr")
NEEDS_UPDATE = "The app's database needs its latest update before this works. Ask the app's owner to accept it."


def fingerprint(topic_id, d):
    words = json.dumps([topic_id or ""] + [(d[k] or "") for k in TEXTS], ensure_ascii=False)
    return hashlib.sha256(words.encode("utf-8")).hexdigest()[:24]


def snap_fp(t):
    """The fingerprint of a topic stored in a version (older versions don't carry it: worked out from the words)."""
    return t.get("fp") or fingerprint(t.get("id"), {k: t.get(k) for k in TEXTS})


def _table():
    return getattr(app_tables, "signoffs", None)


def ready():
    return _table() is not None


def aware(v):
    if v is None:
        return None
    return v if v.tzinfo else v.replace(tzinfo=dt.timezone.utc)


def until(months, start=None):
    """The date an approval given now runs out (None = never)."""
    m = int(months or 0)
    return (start or C.now()) + dt.timedelta(days=round(m * 30.44)) if m > 0 else None


def due(review_by):
    """"" (fine), "soon" (within two weeks) or "expired"."""
    d = aware(review_by)
    if d is None:
        return ""
    left = d - C.now()
    return "expired" if left.total_seconds() <= 0 else "soon" if left.days < SOON_DAYS else ""


def sign(agent, topic_id, fp, kind, by, role="", review_by=None, note="", when=None, demo=None, **more):
    tb = _table()
    if tb is None:
        return False
    tb.add_row(agent=agent, topic_id=topic_id, fp=fp, kind=kind, by=C.text(by, 120), role=role, review_by=review_by,
               when=when or C.now(), note=C.text(note, 400, multiline=True),
               is_demo=bool(agent["is_demo"]) if demo is None else bool(demo), **more)
    return True


def rows(agent):
    """The whole ledger of an agent, oldest first."""
    tb = _table()
    return [] if tb is None else list(tb.search(tables.order_by("when"), agent=agent))


def ledger(agent, rs=None):
    """{fingerprint: {"kind", "review_by", "by", "block"}}: the newest approved/withdrawn row for each ("" when these
    words only have a block), and the block that stands. A read that fails is an error, never "everything is fine": the
    caller must not speak without knowing."""
    out: dict = {}
    for r in (rows(agent) if rs is None else rs):
        e = out.setdefault(r["fp"], {"kind": "", "review_by": None, "by": "", "block": None})
        if r["kind"] in ("approved", "withdrawn"):
            e.update(kind=r["kind"], review_by=aware(r["review_by"]), by=r["by"] or "")
        elif r["kind"] == "blocked":
            e["block"] = {"stop": bool(r["stop"]), "version": int(r["version"] or 0), "by": r["by"] or "",
                          "note": r["note"] or "", "when": C.iso(r["when"])}
        elif r["kind"] == "unblocked":
            e["block"] = None
    return out


def blocked(entry, version=None):
    """Does compliance's block silence these words in this version (None = one that isn't published yet)?"""
    b = (entry or {}).get("block")
    return bool(b) and (b["stop"] or not version or int(version) != b["version"])


def standing(entry, fallback=None, version=None):
    """"" = may be spoken, else "blocked", "withdrawn" or "expired". entry = the ledger's row for these words, or None."""
    if blocked(entry, version):
        return "blocked"
    if entry is not None and entry["kind"]:
        if entry["kind"] == "withdrawn":
            return "withdrawn"
        return "expired" if due(entry["review_by"]) == "expired" else ""
    return "expired" if due(fallback) == "expired" else ""


def speakable(agent, snap, led=None, version=None):
    """A copy of the snapshot whose topics may all be spoken now. The rest is listed in "held" (for matching and for
    the team; public views never show it). version = the published version it is (None = not published yet).
    "contact" = the person to send people to: read now, so a wrong phone number is gone the moment it is changed."""
    from . import Handover
    led = ledger(agent) if led is None else led
    ok, held = [], []
    for t in snap.get("topics") or []:
        if not t.get("approved_by"):      # never written by publish(); if it ever is, it isn't spoken
            held.append(dict(t, reason="unapproved"))
            continue
        why = standing(led.get(snap_fp(t)), version=version)
        if why:
            held.append(dict(t, reason=why))
        else:
            ok.append(t)
    return dict(snap, topics=ok, held=held, contact=Handover.contact(agent))
