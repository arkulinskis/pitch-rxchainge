from anvil import *

from ._anvil_designer import NoteRowTemplate
from ... import state

WHAT = {"blocked": "Blocked", "unblocked": "Block lifted", "comment": "Comment", "seen": "No objection"}


class NoteRow(NoteRowTemplate):
    """One remark of the compliance reviewer. item = {kind, by, when, note, stop, fp, here}."""

    def __init__(self, **properties):
        super().__init__(**properties)
        n = self.item
        self.what.text = "Stopped at once" if n["kind"] == "blocked" and n["stop"] else WHAT.get(n["kind"], n["kind"])
        self.who.text = "%s, %s%s" % (n["by"], state.ago(n["when"]), "" if n.get("here", True) else ", about earlier words")
