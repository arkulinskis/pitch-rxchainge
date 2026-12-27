"""The seal on files this app makes (the record of one answer, the approval report, the trick-question report).

A seal is a keyed hash (HMAC-SHA256) of the whole file. The key never leaves the server, so nobody else can make a seal that
fits, and changing one letter breaks it. What it proves: the file was made by this app and is unchanged since. What it does
NOT prove: that an answer is true, that the people named are who they say they are, or anything about a printed copy or a
file saved again by another program. The files and the checking page say so.

    stamp(text)            the text with its seal put in (foot() must have been used once in it)
    check(text)            True when the seal fits
    page(...)              a plain printable page in the app's report style
"""
import hashlib
import hmac
import html
import re
import secrets as _secrets

import anvil.server
from anvil.tables import app_tables

from . import common as C

EMPTY = "AS1-" + "0" * 40
CODE = re.compile(r"AS1-[0-9a-f]{40}")
LAST = re.compile(r"<!--seal (AS1-[0-9a-f]{40})-->")
CSS = """:root{color-scheme:light}body{font:15px/1.55 Georgia,serif;color:#171a2b;background:#fff;max-width:820px;margin:40px auto;padding:0 24px}h1{font-size:30px;line-height:1.15;margin:0 0 6px}
h2{font-size:19px;margin:0 0 8px}section{border-top:1px solid #b9bfd6;padding:18px 0}.meta,dl,table,li{font:13.5px/1.5 system-ui,sans-serif;color:#3d466c}
dl{display:grid;grid-template-columns:11em 1fr;gap:3px 14px;margin:10px 0 0}dd{margin:0;color:#171a2b;overflow-wrap:anywhere}.fr{color:#3d466c}.off{color:#a3241c;font-weight:600}.good{color:#0d6259;font-weight:600}
table{border-collapse:collapse;width:100%}td,th{text-align:left;vertical-align:top;padding:7px 12px 7px 0;border-top:1px solid #d9dcea;color:#171a2b}th{color:#3d466c;border:0}tr,dl,li{break-inside:avoid}
.seal{overflow-wrap:anywhere}@media(max-width:560px){dl{grid-template-columns:1fr}dt{margin-top:8px}}@media print{body{margin:0;max-width:none}}"""


def esc(s):
    return html.escape(str("" if s is None else s)).replace("\n", "<br>")


def day(v):
    return (C.iso(v) or "")[:10] if v else ""


@C.transaction
def _make_key():
    """One key for the whole app, made the first time it is needed (two people at once get the same one)."""
    if not C.get_setting("seal_key"):
        C.set_setting("seal_key", {"k": _secrets.token_hex(32)})


def _key():
    v = C.get_setting("seal_key")
    if not v:
        _make_key()
        v = C.get_setting("seal_key")
    return bytes.fromhex(v["k"])


def _hash(text):
    return "AS1-" + hmac.new(_key(), text.encode("utf-8"), hashlib.sha256).hexdigest()[:40]


def _norm(text):
    return text.lstrip("\ufeff").replace("\r\n", "\n")


def check_address():
    return (anvil.server.get_app_origin() or "").rstrip("/") + "/#check"


def foot(lang="en"):
    if lang == "fr":
        words = ("Sceau de ce fichier", "Pour vérifier que le fichier n'a pas été modifié, déposez-le sur %s. Le sceau prouve que cette application a produit le fichier et "
                 "qu'il n'a pas changé depuis. Il ne prouve pas que les réponses sont vraies ni l'identité des personnes nommées, et il ne vaut pas pour une copie imprimée ou réenregistrée.")
    else:
        words = ("Seal of this file", "To check that the file was not changed, drop it on %s. The seal proves that this app made the file and that it is unchanged since. "
                 "It doesn't prove that the answers are true or who the people named are, and it doesn't cover a printed copy or a file saved again by another program.")
    return "<section class='meta'><p>%s: <span class='seal'>%s</span></p><p>%s</p></section><!--seal %s-->" % (words[0], EMPTY, words[1] % esc(check_address()), EMPTY)


def stamp(text):
    text = CODE.sub(EMPTY, _norm(text))
    return text.replace(EMPTY, _hash(text))


def check(text):
    text = _norm(text)
    found = LAST.findall(text)
    if len(found) != 1:
        return False
    return hmac.compare_digest(_hash(text.replace(found[0], EMPTY)), found[0])


def page(title, parts, lang="en"):
    """A sealed page. parts = HTML strings (already escaped)."""
    return stamp("<!doctype html><html lang='%s'><meta charset='utf-8'><meta name='viewport' content='width=device-width, initial-scale=1'><meta name='robots' content='noindex'>"
                 "<title>%s</title><style>%s</style><h1>%s</h1>%s%s</html>" % (lang, esc(title), CSS, esc(title), "".join(parts), foot(lang)))


@anvil.server.callable
def check_file(text):
    """Is this one of our files, unchanged? Anyone may ask: a sealed file is meant to be handed on."""
    if not isinstance(text, str) or not text.strip():
        return C.fail("That file is empty.")
    if len(text) > 3000000:
        return C.fail("That file is too big to be one of ours.")
    if C.rate_limited("seal", 30, 600):
        return C.fail("That's a lot of files in a few minutes. Try again soon.")
    if not LAST.search(text):
        return C.ok(state="none", title="")
    if not check(text):
        return C.ok(state="changed", title="")
    t = re.search(r"<title>(.*?)</title>", text, re.S)
    return C.ok(state="same", title=html.unescape(t.group(1)) if t else "")
