import anvil.server
from anvil import *

from ._anvil_designer import CheckTemplate
from ... import state

SAY = {"same": ("Unchanged", "good", "This app made it, and nothing in it was changed since."),
       "changed": ("Changed, or saved again by another program", "bad", "The seal doesn't fit this file. Ask for the original file, or open the record's own address and compare."),
       "none": ("No seal in this file", "warn", "It isn't a sealed file from Agent Studio, or its last lines were cut off.")}


class Check(CheckTemplate):
    """#check: anybody can check that a sealed file is unchanged."""

    def __init__(self, args=(), **properties):
        super().__init__(**properties)
        state.live(self.result)
        self.result.visible = self.more.visible = False

    @handle("file_loader", "change")
    def file_loader_change(self, file, **event_args):
        if file is None:
            return
        try:
            text = file.get_bytes().decode("utf-8")
        except UnicodeDecodeError:
            text = " no seal "
        r = state.call("check_file", text)
        self.file_loader.clear()
        if r:
            line, role, more = SAY[r["state"]]
            self.result.text, self.result.role = line, ["rq-state", role]
            self.more.text = "%s: %s" % (r["title"], more) if r.get("title") else more
            self.result.visible = self.more.visible = True
