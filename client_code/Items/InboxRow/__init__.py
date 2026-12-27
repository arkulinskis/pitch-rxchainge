from anvil import *

from ._anvil_designer import InboxRowTemplate
from ... import state


class InboxRow(InboxRowTemplate):
    """Questions about the same thing (Inbox.groups), for one answer. item = the group + can_edit. Raises x-make(group, ids)
    and x-dismiss(ids) with the ticked questions only."""

    def __init__(self, **properties):
        super().__init__(**properties)
        g = self.item
        for q in g["questions"]:
            q["on"] = True
        self.theme.text = g["theme"].capitalize()
        langs = " and ".join({"en": "English", "fr": "French"}.get(x, x) for x in g["langs"])
        self.meta.text = "%s, %s" % (state.plural(g["count"], "question"), langs)
        self.ask_panel.items = g["questions"]
        self.actions.visible = bool(g.get("can_edit"))
        state.set_control_attr(self.make_button, "aria-label", "Write one answer about %s" % g["theme"])
        state.set_control_attr(self.dismiss_button, "aria-label", "Dismiss the questions about %s" % g["theme"])

    def _ids(self):
        return [i for q in self.item["questions"] if q["on"] for i in q["ids"]]

    @handle("make_button", "click")
    def make_button_click(self, **event_args):
        if self._ids():
            self.parent.raise_event("x-make", group=self.item, ids=self._ids())
        else:
            state.toast("Tick at least one question.")

    @handle("dismiss_button", "click")
    def dismiss_button_click(self, **event_args):
        if self._ids():
            self.parent.raise_event("x-dismiss", ids=self._ids())
