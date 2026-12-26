from anvil import *
import anvil.js

from ._anvil_designer import StationTemplate


class Station(StationTemplate):
    """A station of the approval line. item = {key, label, hint, count, on}. Pressing it raises x-station(key)."""

    def __init__(self, **properties):
        super().__init__(**properties)
        it = self.item
        node = anvil.js.get_dom_node(self.btn)
        node.setAttribute("data-key", it["key"])
        node.setAttribute("aria-pressed", "true" if it["on"] else "false")
        self.btn.classes["on"] = it["on"]
        self.dot.classes["at-" + it["key"]] = True
        anvil.js.get_dom_node(self.label).textContent = it["label"]
        anvil.js.get_dom_node(self.num).textContent = str(it["count"])
        anvil.js.get_dom_node(self.hint).textContent = it["hint"]

    def btn_click(self, event):
        self.parent.raise_event("x-station", key=self.item["key"])
