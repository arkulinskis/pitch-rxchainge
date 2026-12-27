from anvil import *
import anvil.server

from ._anvil_designer import OverviewTemplate
from ... import lifetime, router, state

TONES = [("Warm and welcoming", "warm"), ("Witty", "witty"), ("Precise, no frills", "precise"), ("Calm and reassuring", "calm")]


MONTHS = [("No end date", 0), ("1 month", 1), ("3 months", 3), ("6 months", 6), ("12 months", 12)]


class Overview(OverviewTemplate):
    """Overview tab: identity (EN | FR side by side), the steps to go live, the expert, and how it's being used."""

    def __init__(self, page, **properties):
        super().__init__(**properties)
        self.page = page
        d = page.data
        a = d["agent"]
        self.name_box.text, self.domain_box.text = a["name"], a["domain"]
        self.tag_en.text, self.tag_fr.text = a["tagline_en"], a["tagline_fr"]
        self.greet_en.text, self.greet_fr.text = a["greeting_en"], a["greeting_fr"]
        self.tone_dd.items = TONES
        self.tone_dd.selected_value = a["tone"]
        state.set_control_attr(self.tone_dd, "aria-label", "Tone of voice")
        for box in (self.name_box, self.domain_box, self.tag_en, self.tag_fr, self.greet_en, self.greet_fr, self.tone_dd):
            box.enabled = d["can_edit"]
        self.save_button.visible = d["can_edit"]
        steps = d["checklist"]
        done = len([s for s in steps if s["done"]])
        self.steps_panel.items = steps
        self.bar.style["width"] = "%d%%" % int(100 * done / max(1, len(steps)))
        state.set_attr(self.bar_box, "aria-valuenow", done)
        state.set_attr(self.bar_box, "aria-valuemax", len(steps))
        self.progress_label.text = "%d of %d done" % (done, len(steps))
        if a["has_expert"]:
            self.expert_name.text = a["expert_name"]
            self.expert_line.text = (a["expert_title"] + " · " if a["expert_title"] else "") + (a["expert_email"] or "invited")
            self.expert_button.text = "Change the expert"
        else:
            self.expert_name.text = "No expert yet"
            self.expert_line.text = "Until you invite one, you approve answers yourself and they're marked as owner-approved."
        self.expert_button.visible = d["is_owner"]
        self.second_button.visible = d["is_owner"] and a["has_expert"] and d["ledger"]
        self.second_button.text = "Change the second approver" if a["has_second"] else "Add a second approver"
        if a["has_second"]:
            self.second_line.text = "%s%s. An answer needs both approvals before anyone hears it." % (
                a["second_name"], (", " + a["second_title"]) if a["second_title"] else "")
        else:
            self.second_line.text = "None. For rules that ask for two pairs of eyes, a second person approves after the expert."
        self.reviewer_button.visible = d["is_owner"] and d["ledger"]
        self.reviewer_button.text = "Change the compliance reviewer" if a["has_reviewer"] else "Add a compliance reviewer"
        if a["has_reviewer"]:
            self.reviewer_line.text = "%s%s. Reads everything, can comment and can block. Can't approve or edit." % (
                a["reviewer_name"], (", " + a["reviewer_title"]) if a["reviewer_title"] else "")
        else:
            self.reviewer_line.text = "None. They read every answer and can block one, but never approve or edit."
        c = a["contact"]
        self.contact_button.visible = d["is_owner"]
        self.contact_button.text = "Change it" if c["set"] else "Say who visitors can reach"
        self.contact_line.text = ("Visitors who ask for a person, or whose words sound urgent, get %s." % ", ".join(x for x in (c["name"], c["phone"], c["email"], c["link"]) if x)
                                  if c["set"] else "Nobody yet. A visitor who asks for a person is told that nobody is there.")
        self.months_dd.items = MONTHS
        self.months_dd.selected_value = a["review_months"]
        self.months_dd.enabled = d["can_edit"] and d["ledger"]
        self.asked_num.text = str(d["asked"])
        self.gaps_num.text = str(d["counts"]["gaps"])
        self.delete_button.visible = d["is_owner"]

    @handle("save_button", "click")
    def save_button_click(self, **event_args):
        fields = {"name": self.name_box.text, "domain": self.domain_box.text, "tagline_en": self.tag_en.text,
                  "tagline_fr": self.tag_fr.text, "greeting_en": self.greet_en.text, "greeting_fr": self.greet_fr.text,
                  "tone": self.tone_dd.selected_value}
        self.save_button.enabled = False
        try:
            r = anvil.server.call("update_agent", self.page.agent_id, fields)
        finally:
            self.save_button.enabled = True
        if not r.get("ok"):
            self.message.text, self.message.visible = r.get("error"), True
            return
        self.message.visible = False
        state.toast("Saved", "ok")
        self.page.reload()

    @handle("expert_button", "click")
    def expert_button_click(self, **event_args):
        from ...Dialogs.ExpertDialog import ExpertDialog
        if alert(ExpertDialog(agent_id=self.page.agent_id, agent=self.page.data["agent"]), buttons=[], role="app-dialog"):
            self.page.reload()

    @handle("second_button", "click")
    def second_button_click(self, **event_args):
        from ...Dialogs.ExpertDialog import ExpertDialog
        if not self.page.data["agent"]["has_second"] and not lifetime.gate("A second approver"):
            return
        if alert(ExpertDialog(agent_id=self.page.agent_id, agent=self.page.data["agent"], seat="second"), buttons=[], role="app-dialog"):
            self.page.reload()

    @handle("reviewer_button", "click")
    def reviewer_button_click(self, **event_args):
        from ...Dialogs.ExpertDialog import ExpertDialog
        if not self.page.data["agent"]["has_reviewer"] and not lifetime.gate("A compliance reviewer"):
            return
        if alert(ExpertDialog(agent_id=self.page.agent_id, agent=self.page.data["agent"], seat="reviewer"), buttons=[], role="app-dialog"):
            self.page.reload()

    @handle("contact_button", "click")
    def contact_button_click(self, **event_args):
        from ...Dialogs.ContactDialog import ContactDialog
        if alert(ContactDialog(agent_id=self.page.agent_id, contact=self.page.data["agent"]["contact"]), buttons=[], role="app-dialog", large=True):
            state.toast("Saved. It counts from now on.", "ok")
            self.page.reload()

    @handle("months_dd", "change")
    def months_dd_change(self, **event_args):
        if state.call("update_agent", self.page.agent_id, {"review_months": self.months_dd.selected_value}):
            self.page.data["agent"]["review_months"] = self.months_dd.selected_value
            state.toast("Saved. It counts for approvals from now on.", "ok")

    @handle("delete_button", "click")
    def delete_button_click(self, **event_args):
        name = self.page.data["agent"]["name"]
        if confirm("Its topics, sources, versions and the questions people asked go too. This can't be undone.",
                   title="Delete %s?" % name, buttons=[("Cancel", False), ("Delete", True)], role="app-dialog"):
            if state.call("delete_agent", self.page.agent_id):
                state.toast("%s was deleted." % name)
                router.go("studio")
