import anvil.js
import anvil.server
from anvil import *

from ._anvil_designer import ExpertDialogTemplate
from ... import state


class ExpertDialog(ExpertDialogTemplate):
    """Invite, change or remove the agent's expert. Closes with True when something changed.
    seat="second" or "reviewer": the same for the second approver and the compliance reviewer."""

    def __init__(self, agent_id, agent, seat="expert", **properties):
        super().__init__(**properties)
        self.agent_id = agent_id
        self.fn, key = "set_" + seat, seat
        self.name_box.text = agent.get(key + "_name") or ""
        self.email_box.text = agent.get(key + "_email") or ""
        self.title_box.text = agent.get(key + "_title") or ""
        self.remove_button.visible = bool(agent.get("has_" + key))
        if seat == "reviewer":
            anvil.js.get_dom_node(self.heading).textContent = "The compliance reviewer"
            anvil.js.get_dom_node(self.about).textContent = (
                "Someone who may object, and nothing else. They sign in with this email, read every answer, comment, and can block one with a reason, "
                "at once if it can't wait. Only they can lift their block. They can't approve, edit or publish.")
            self.title_box.placeholder = "Compliance"
            self.remove_button.text = "Remove the reviewer"
        if seat == "second":
            anvil.js.get_dom_node(self.heading).textContent = "The second approver"
            anvil.js.get_dom_node(self.about).textContent = (
                "Someone from legal, quality or the brand team. After the expert says yes, the same words come to them. Nobody hears an "
                "answer until both approved it. They sign in with this email, read everything, and can't edit or publish.")
            self.title_box.placeholder = "Legal"
            self.remove_button.text = "Remove the second approver"
        state.set_control_attr(self.name_box, "autocomplete", "off")
        state.set_control_attr(self.email_box, "autocomplete", "off")

    def _save(self, name, email, title):
        r = anvil.server.call(self.fn, self.agent_id, name, email, title)
        if not r.get("ok"):
            self.message.text, self.message.visible = r.get("error"), True
            return
        self.raise_event("x-close-alert", value=True)

    @handle("save_button", "click")
    def save_button_click(self, **event_args):
        if not (self.email_box.text or "").strip():
            self.message.text, self.message.visible = "Add their email.", True
            return
        self._save(self.name_box.text, self.email_box.text, self.title_box.text)

    @handle("remove_button", "click")
    def remove_button_click(self, **event_args):
        self._save("", "", "")

    @handle("cancel_button", "click")
    def cancel_button_click(self, **event_args):
        self.raise_event("x-close-alert", value=False)
