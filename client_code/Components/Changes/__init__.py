from anvil import *

from ._anvil_designer import ChangesTemplate
from ... import state


def broken_text(b):
    """A failed test question in words."""
    q = "“%s”" % b["question"]
    return {"other": "%s would get the answer of “%s” instead" % (q, b.get("topic") or "another topic"),
            "silent": "%s would get no answer" % q, "refused": "%s would be declined as off limits" % q,
            "person": "%s would be sent to a person" % q,
            "spoke": "%s would be answered, although it shouldn't be" % q}.get(b["verdict"], q)


class Changes(ChangesTemplate):
    """The list of differences (Compare.changes), the answers that stay silent, and how the test questions do."""

    def __init__(self, **properties):
        super().__init__(**properties)

    def show(self, r):
        t = r["tests"]
        self.tests_box.visible = bool(t["total"])
        bad = len(t["broken"])
        self.tests_line.text = ("All %d test questions get the right reply" % t["total"]) if not bad else (
            "%d of %s would break" % (bad, state.plural(t["total"], "test question")))
        self.tests_line.role = ["cgs-line", "bad" if bad else "good"]
        self.broken_panel.items = [{"text": broken_text(b)} for b in t["broken"]]
        rows = r["changes"] + r["silent"]
        self.summary.text = "Nothing changes for visitors." if not rows else ""
        self.summary.visible = not rows
        self.change_panel.items = rows
