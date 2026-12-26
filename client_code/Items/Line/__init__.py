from anvil import *

from ._anvil_designer import LineTemplate


class Line(LineTemplate):
    """One line of a short list of problems. item = {text}."""

    def __init__(self, **properties):
        super().__init__(**properties)
