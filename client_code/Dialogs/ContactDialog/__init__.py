import anvil.server
from anvil import *

from ._anvil_designer import ContactDialogTemplate
from ... import state

KEYS = {"name": "name_box", "phone": "phone_box", "email": "email_box", "link": "link_box", "hours_en": "hours_en_box", "hours_fr": "hours_fr_box", "urgent_phone": "urgent_box"}


class ContactDialog(ContactDialogTemplate):
    """Who visitors can reach (Handover.save_contact). Everything empty = nobody, and the agent says so. True when saved."""

    def __init__(self, agent_id, contact, **properties):
        super().__init__(**properties)
        self.agent_id = agent_id
        for k, box in KEYS.items():
            getattr(self, box).text = contact.get(k) or ""
            state.set_control_attr(getattr(self, box), "autocomplete", "off")
        self.words_box.text = "\n".join(contact.get("words") or [])

    @handle("save_button", "click")
    def save_button_click(self, **event_args):
        fields: dict = {k: getattr(self, box).text or "" for k, box in KEYS.items()}
        fields["words"] = (self.words_box.text or "").replace(",", "\n").split("\n")
        r = anvil.server.call("save_contact", self.agent_id, fields)
        if not r.get("ok"):
            self.message.text, self.message.visible = r.get("error"), True
            return
        self.raise_event("x-close-alert", value=True)

    @handle("cancel_button", "click")
    def cancel_button_click(self, **event_args):
        self.raise_event("x-close-alert", value=False)
