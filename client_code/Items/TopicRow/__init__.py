from anvil import *
import anvil.js

from ._anvil_designer import TopicRowTemplate
from ... import state

STATUS = {"draft": ("Draft", "badge-warn"), "in_review": ("In review", "badge-brand"),
          "changes": ("Changes asked", "badge-bad"), "approved": ("Approved", "badge-good"), "second_review": ("Second approval", "badge-brand")}


class TopicRow(TopicRowTemplate):
    """A topic in the Topics tab. item = topic_dict(). Pressing it opens the editor (x-open on the panel)."""

    def __init__(self, **properties):
        super().__init__(**properties)
        t = self.item
        self.q_en.text = t["question_en"] or "(no English question yet)"
        self.q_fr.text = t["question_fr"] or ""
        self.q_fr.visible = bool(t["question_fr"])
        label, role = STATUS.get(t["status"], STATUS["draft"])
        self.status.text, self.status.role = label, ["badge", role]
        self.fr_badge.visible = t["missing_fr"]
        silent = t.get("live") == "silent"
        if t["status"] == "approved":
            if t.get("due") == "expired":
                self.status.text, self.status.role = "Check overdue", ["badge", "badge-bad"]
            elif t.get("due") == "soon":
                self.status.text, self.status.role = "Check soon", ["badge", "badge-warn"]
            self.meta.text = "Approved by %s · %s%s" % (t["approved_by"], state.short_date(t["approved_at"]),
                                                        (" · check again by " + state.short_date(t["review_by"])) if t.get("review_by") else "")
            if t.get("due") == "expired":
                self.meta.text += ". Nobody hears it until it is approved again."
        elif t["status"] == "second_review":
            self.meta.text = "%s said yes. Waiting for the second approver." % t["first_by"]
        elif t["status"] == "changes":
            self.meta.text = "Note: " + t["review_note"]
        elif not (t["answer_en"] or t["answer_fr"]):
            self.meta.text = "No answer yet"
        else:
            self.meta.text = "Updated " + state.ago(t["updated"])
        if t.get("live") == "older":
            self.meta.text += " · Visitors still hear the earlier approved words"
        elif silent and t["status"] != "approved":
            self.meta.text += " · Stopped on the public page"
        block = t.get("block") or t.get("live_block")
        if block:
            self.status.text, self.status.role = "Blocked", ["badge", "badge-bad"]
            self.meta.text = "%s: %s" % (block["by"], block["note"])
        anvil.js.get_dom_node(self.btn).setAttribute("data-key", t["id"])

    def btn_click(self, event):
        self.parent.raise_event("x-open", topic=self.item)
