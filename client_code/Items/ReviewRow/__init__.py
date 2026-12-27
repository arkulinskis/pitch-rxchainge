import anvil.server
from anvil import *

from ._anvil_designer import ReviewRowTemplate
from ... import router, state


MONTHS = [("No end date", 0), ("1 month", 1), ("3 months", 3), ("6 months", 6), ("12 months", 12)]
WHY = {"new": "", "second": "Second approval", "soon": "Check soon", "expired": "Check overdue", "compliance": "Compliance"}


class ReviewRow(ReviewRowTemplate):
    """A topic waiting for approval on the Review page. item = topic_dict() + agent_id, agent_name, face."""

    def __init__(self, **properties):
        super().__init__(**properties)
        it = self.item
        self.face.face = it["face"]
        self.agent_name.text = it["agent_name"]
        state.set_attr(self.agent_link, "href", router.href("agent", it["agent_id"], "topics"))
        why = it.get("why") or "new"
        self.why.text, self.why.visible = WHY[why], bool(WHY[why])
        if why == "expired":
            self.why.role = ["badge", "badge-bad"]
            self.when.text = "Nobody hears this answer since %s. Still true?" % state.short_date(it["review_by"])
        elif why == "soon":
            self.why.role = ["badge", "badge-warn"]
            self.when.text = "Approved %s, to be checked by %s. Still true?" % (state.short_date(it["approved_at"]), state.short_date(it["review_by"]))
        elif why == "second":
            self.when.text = "%s said yes %s" % (it["first_by"], state.ago(it["updated"]))
        else:
            self.when.text = "sent " + state.ago(it["updated"])
        if why == "compliance":
            self.when.text = "Visitors hear these words now" if it["heard"] else "On its way to visitors"
        self.go_box.visible = why != "compliance"
        self.comp.show(it, "reviewer" if why == "compliance" else "", heard=bool(it.get("heard")))
        self.comp.add_event_handler("done", lambda **e: self.parent.raise_event("x-done"))
        self.approve_button.text = "Still true, approve again" if why in ("soon", "expired") else "Approve"
        self.months_dd.items = MONTHS
        self.months_dd.selected_value = it.get("usual") or 0
        state.set_control_attr(self.months_dd, "aria-label", "How long this approval lasts")
        self.was_box.visible = bool(it.get("was_en"))
        if it.get("was_en"):
            self.was_en.show(it["was_en"])
            self.was_fr.show(it["was_fr"], "fr")
        self.note_box.visible = False

    def _decide(self, decision, note=""):
        r = anvil.server.call("review_topic", self.item["id"], decision, note, self.item["fp"],
                              self.months_dd.selected_value)
        if not r.get("ok"):
            self.message.text, self.message.visible = r.get("error"), True
            return
        if r.get("waiting"):
            state.toast("Your yes is recorded. Now it waits for %s." % r["waiting"], "ok")
        else:
            state.toast("Approved" if decision == "approve" else
                        "Note sent, and the public agent stopped saying it" if r.get("stopped") else "Note sent", "ok")
        self.parent.raise_event("x-done")

    @handle("approve_button", "click")
    def approve_button_click(self, **event_args):
        self._decide("approve")

    @handle("changes_button", "click")
    def changes_button_click(self, **event_args):
        if not self.note_box.visible:
            self.note_box.visible = True
            self.changes_button.text = "Send the note"
            state.focus(self.note)
            return
        self._decide("changes", self.note.text or "")
