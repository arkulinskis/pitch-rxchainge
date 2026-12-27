import anvil.js
import anvil.server
from anvil import *

from ._anvil_designer import PublishDialogTemplate
from ... import state


class PublishDialog(PublishDialogTemplate):
    """What visitors will hear differently, how the test questions do, then publish (or, with back_to, make an older
    version live again). Closes with the version number, or None. The server publishes exactly what was shown here."""

    def __init__(self, agent_id, live=0, back_to=None, **properties):
        super().__init__(**properties)
        self.agent_id, self.live, self.back_to = agent_id, live, back_to
        self.accept = False
        self.note_field.visible = not back_to
        if back_to:
            anvil.js.get_dom_node(self.heading).textContent = "Make version %d live again?" % back_to
        self._load()

    def _load(self):
        r = anvil.server.call("compare_versions", self.agent_id, self.live or 0, self.back_to or 0)
        if not r.get("ok"):
            self._error(r.get("error"))
            self.publish_button.enabled = False
            return
        self.mark = r["mark"]
        self.changes.show(r)
        self.nobody.visible = not r["contact"]
        n = state.plural(r["topics"], "answer")
        if self.live:
            self.lead.text = "%s will be heard, in English and French. Compared with version %d, live now:" % (n, self.live)
        else:
            self.lead.text = "%s will be heard, in English and French." % n
        self.broken = bool(r["tests"]["broken"])
        self.accept = self.broken
        self.publish_button.text = ("Make it live" if self.back_to else "Publish now") if not self.broken else (
            "Make it live anyway" if self.back_to else "Publish anyway")
        self.publish_button.role = ["btn", "btn-danger", "btn-solid"] if self.broken else ["btn", "btn-primary", "ic-globe"]
        self.publish_button.enabled = r["topics"] > 0 or bool(self.back_to)

    def _error(self, text):
        self.message.text, self.message.visible = text or "", bool(text)

    @handle("note_box", "pressed_enter")
    def note_box_pressed_enter(self, **event_args):
        if not self.accept:   # publishing with a broken test takes a deliberate press on the button
            self.publish_button_click()

    @handle("cancel_button", "click")
    def cancel_button_click(self, **event_args):
        self.raise_event("x-close-alert", value=None)

    @handle("publish_button", "click")
    def publish_button_click(self, **event_args):
        self.publish_button.enabled = False
        try:
            if self.back_to:
                r = anvil.server.call("rollback", self.agent_id, self.back_to)
            else:
                r = anvil.server.call("publish", self.agent_id, self.note_box.text or "", self.mark, self.accept)
        except Exception:
            self.publish_button.enabled = True
            raise
        if not r.get("ok"):   # on success the button stays off while the dialog fades out
            self.publish_button.enabled = True
            if r.get("stale") or r.get("tests"):
                self._load()
            self._error(r.get("error"))
            return
        self.raise_event("x-close-alert", value=self.back_to or r["number"])
