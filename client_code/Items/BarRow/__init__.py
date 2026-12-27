from anvil import *

from ._anvil_designer import BarRowTemplate


class BarRow(BarRowTemplate):
    """One count with its bar. item = {label, n (None = hidden), of, min}."""

    def __init__(self, **properties):
        super().__init__(**properties)
        it = self.item
        n = it["n"]
        self.num.text = "%d" % n if n is not None else "Hidden (small number)"
        self.fill.style["width"] = "%d%%" % (round(100 * n / max(1, it["of"])) if n else 0)
