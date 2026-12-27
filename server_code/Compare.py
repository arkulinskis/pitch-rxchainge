"""What changed between two versions, word by word.

    compare_versions(agent_id, old, new)   version numbers; 0 = "what Publish would make live right now"
    changes(old_snapshot, new_snapshot)    the same for two snapshots
    words(before, after)                   [{"t": text, "k": "same" | "gone" | "new"}]
"""
import difflib
import re

import anvil.server
from anvil.tables import app_tables

from . import common as C
from . import Agents, Guard

LABELS = {"question_en": "Question", "question_fr": "Question (French)", "answer_en": "Answer", "answer_fr": "Answer (French)",
          "name": "Name", "tagline_en": "Tagline", "tagline_fr": "Tagline (French)", "greeting_en": "Greeting",
          "greeting_fr": "Greeting (French)", "expert_name": "Expert"}
IDENTITY = ("name", "tagline_en", "tagline_fr", "greeting_en", "greeting_fr", "expert_name")


def stored(a, number):
    """The snapshot of a published version ({} if there is none)."""
    v = app_tables.versions.get(agent=a, number=number) if number else None
    return (v["snapshot"] or {}) if v else {}


def words(before, after):
    x, y = re.findall(r"\s+|[^\s]+", before or ""), re.findall(r"\s+|[^\s]+", after or "")
    out = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, x, y, autojunk=False).get_opcodes():
        if op == "equal":
            out.append({"t": "".join(x[i1:i2]), "k": "same"})
            continue
        if i2 > i1:
            out.append({"t": "".join(x[i1:i2]), "k": "gone"})
        if j2 > j1:
            out.append({"t": "".join(y[j1:j2]), "k": "new"})
    return out


def _label(t):
    return t.get("question_en") or t.get("question_fr") or ""


def _fields(old, new, keys):
    return [{"label": LABELS[k], "lang": "fr" if k.endswith("_fr") else "en", "parts": words(old.get(k), new.get(k))}
            for k in keys if (old.get(k) or "") != (new.get(k) or "")]


def changes(old, new):
    """[{kind: "added" | "removed" | "changed" | "about", title, fields}] in reading order."""
    was, now = {t.get("id"): t for t in old.get("topics") or []}, {t.get("id"): t for t in new.get("topics") or []}
    out = []
    for tid, t in now.items():
        if tid not in was:
            out.append({"kind": "added", "title": _label(t), "fields": _fields({}, t, ("answer_en", "answer_fr"))})
            continue
        f = _fields(was[tid], t, Guard.TEXTS)
        if f:
            out.append({"kind": "changed", "title": _label(t), "fields": f})
    for tid, t in was.items():
        if tid not in now:
            out.append({"kind": "removed", "title": _label(t), "fields": _fields(t, {}, ("answer_en", "answer_fr"))})
    about = _fields(old, new, IDENTITY)
    a, b = ", ".join(old.get("refuse") or []), ", ".join(new.get("refuse") or [])
    if a != b:
        about.append({"label": "Off limits", "lang": "en", "parts": words(a, b)})
    say = lambda s: "; ".join("%s: %s" % (x.get("w"), " / ".join(y for y in (x.get("en"), x.get("fr")) if y)) for x in s.get("say_as") or [])  # noqa: E731
    if say(old) != say(new):
        about.append({"label": "Pronunciation", "lang": "en", "parts": words(say(old), say(new))})
    drop = lambda s: {k: v for k, v in (s.get("face") or {}).items() if k != "photo"}  # noqa: E731  (applies without publishing)
    if old and drop(old) != drop(new):
        about.append({"label": "Face or voice", "lang": "en", "parts": [{"t": "A new look or voice", "k": "new"}]})
    if about and old:
        out.append({"kind": "about", "title": "About the agent", "fields": about})
    return out


@anvil.server.callable(require_user=True)
def compare_versions(agent_id, old, new):
    """For the Publish tab: the differences, the answers of `new` that stay silent (withdrawn or past their date) and
    how the test questions do on it. mark = what the person saw; publish() refuses if it has changed since."""
    from . import Checks, Versions
    a, me, role = Agents.load_agent(agent_id)
    nums = [int(n) if isinstance(n, (int, float)) else -1 for n in (old, new)]
    have = set(v["number"] for v in app_tables.versions.search(agent=a))
    if any(n and n not in have for n in nums):
        return C.fail("That version doesn't exist.")
    led = Guard.ledger(a)
    before = stored(a, nums[0])
    after = Guard.speakable(a, stored(a, nums[1]) if nums[1] else Versions.candidate(a, led), led, version=nums[1] or None)
    list_ = changes(before, stored(a, nums[1]) if nums[1] else after)
    return C.ok(changes=list_, silent=[{"title": _label(t), "reason": t["reason"]} for t in after["held"]],
                tests=Checks.brief(Checks.run(a, after)), topics=len(after["topics"]), mark=Versions.mark(after), contact=after["contact"]["set"],
                old=nums[0], new=nums[1])
