from anvil import *

from ._anvil_designer import SayRowTemplate
from ... import state


class SayRow(SayRowTemplate):
    """A word on the pronunciation list. item = {w, en, fr, can_edit, speech}. Raises x-hear(text, lang) and x-remove(word)."""

    def __init__(self, **properties):
        super().__init__(**properties)
        it = self.item
        self.remove_button.visible = it["can_edit"]
        self.hear_en.visible = self.hear_fr.visible = it["speech"]
        state.set_control_attr(self.hear_en, "aria-label", "Hear %s in English" % it["w"])
        state.set_control_attr(self.hear_fr, "aria-label", "Écouter %s en français" % it["w"])
        state.set_control_attr(self.remove_button, "aria-label", "Remove %s from the list" % it["w"])

    @handle("hear_en", "click")
    def hear_en_click(self, **event_args):
        self.parent.raise_event("x-hear", text=self.item["en"] or self.item["w"], lang="en")

    @handle("hear_fr", "click")
    def hear_fr_click(self, **event_args):
        self.parent.raise_event("x-hear", text=self.item["fr"] or self.item["w"], lang="fr")

    @handle("remove_button", "click")
    def remove_button_click(self, **event_args):
        self.parent.raise_event("x-remove", word=self.item["w"])
