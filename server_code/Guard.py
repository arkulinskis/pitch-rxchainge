"""Which approved answers may be spoken right now. Every public path (talk page, widget, landing, presenter mode, live
face) goes through speakable(), so an answer is heard only while its approval still stands.

An approval is for exact words. fingerprint() = a hash of the topic and its four texts; the table `signoffs` is an
append-only ledger of what happened to those words:
    first       the first of two approvers said yes (nothing may be spoken yet)
    approved    approved, until review_by (None = no end date)
    withdrawn   someone who may approve said these words must change, or stopped them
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


def sign(agent, topic_id, fp, kind, by, role="", review_by=None, note="", when=None, demo=None):
    tb = _table()
    if tb is None:
        return False
    tb.add_row(agent=agent, topic_id=topic_id, fp=fp, kind=kind, by=C.text(by, 120), role=role, review_by=review_by,
               when=when or C.now(), note=C.text(note, 400, multiline=True),
               is_demo=bool(agent["is_demo"]) if demo is None else bool(demo))
    return True


def ledger(agent):
    """{fingerprint: {"kind", "review_by", "by"}}: the newest approved/withdrawn row for each. A read that fails is an
    error, never "everything is fine": the caller must not speak without knowing."""
    tb = _table()
    if tb is None:
        return {}
    out = {}
    for r in tb.search(tables.order_by("when"), agent=agent):
        if r["kind"] in ("approved", "withdrawn"):
            out[r["fp"]] = {"kind": r["kind"], "review_by": aware(r["review_by"]), "by": r["by"] or ""}
    return out


def standing(entry, fallback=None):
    """"" = may be spoken, else "withdrawn" or "expired". entry = the ledger's row for these words, or None."""
    if entry is not None:
        if entry["kind"] == "withdrawn":
            return "withdrawn"
        return "expired" if due(entry["review_by"]) == "expired" else ""
    return "expired" if due(fallback) == "expired" else ""


def speakable(agent, snap, led=None):
    """A copy of the snapshot whose topics may all be spoken now. The rest is listed in "held" (for matching and for
    the team; public views never show it)."""
    led = ledger(agent) if led is None else led
    ok, held = [], []
    for t in snap.get("topics") or []:
        if not t.get("approved_by"):      # never written by publish(); if it ever is, it isn't spoken
            held.append(dict(t, reason="unapproved"))
            continue
        why = standing(led.get(snap_fp(t)))
        if why:
            held.append(dict(t, reason=why))
        else:
            ok.append(t)
    return dict(snap, topics=ok, held=held)
