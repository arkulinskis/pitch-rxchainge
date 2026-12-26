from anvil import *

from ._anvil_designer import DiffFieldTemplate


class DiffField(DiffFieldTemplate):
    """One changed text. item = {label, lang, parts}."""

    def __init__(self, **properties):
        super().__init__(**properties)
        self.diff.show(self.item["parts"], self.item.get("lang") or "en")
