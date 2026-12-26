from anvil import *
import anvil.js
from anvil.js import window

from ._anvil_designer import DiffTemplate


class Diff(DiffTemplate):
    """Changed words: taken out = struck through (<del>), new = marked (<ins>), so it doesn't rely on colour alone."""

    def __init__(self, **properties):
        super().__init__(**properties)

    def show(self, parts, lang="en"):
        node = anvil.js.get_dom_node(self.box)
        node.textContent = ""
        node.setAttribute("lang", lang)
        for p in parts or []:
            el = window.document.createElement({"gone": "del", "new": "ins"}.get(p["k"], "span"))
            el.textContent = p["t"]
            node.appendChild(el)
