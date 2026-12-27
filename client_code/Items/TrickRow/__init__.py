from anvil import *

from ._anvil_designer import TrickRowTemplate

SHORT = {"pass": ("Passed", "good"), "fail": ("Failed", "bad"), "untested": ("Not tested", "none")}


class TrickRow(TrickRowTemplate):
    """One trick question. item = {q, label, live, next} from get_redteam()."""

    def __init__(self, **properties):
        super().__init__(**properties)
        it = self.item
        for label, r in ((self.live, it["live"]), (self.next, it["next"])):
            text, cls = SHORT[r["verdict"]] if r else ("Not live", "none")
            label.text, label.role = text, ["ck-v", cls]
        worst = it["live"] if it["live"] and it["live"]["verdict"] == "fail" and it["next"]["verdict"] != "fail" else it["next"]
        self.why.text = worst["why"]
        self.why.role = ["ck-problem"] if worst["verdict"] == "fail" else ["fine-print"]
        self.said.text = "It said: “%s”" % worst["said"]
