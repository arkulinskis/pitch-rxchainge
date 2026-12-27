from anvil import *

from ._anvil_designer import CheckRowTemplate
from ... import state

SHORT = {"pass": "Right", "other": "Wrong answer", "silent": "No answer", "spoke": "Answers it", "refused": "Declines", "person": "Sends to a person"}


def _show(label, r):
    v = r["verdict"] if r else ""
    label.text = SHORT.get(v, "Not live")
    label.role = ["ck-v", "good" if v == "pass" else "bad" if v else "none"]


class CheckRow(CheckRowTemplate):
    """One test question. item = get_checks() item + can_edit. Remove raises x-delete(check_id)."""

    def __init__(self, **properties):
        super().__init__(**properties)
        it = self.item
        _show(self.live, it["live"])
        _show(self.next, it["next"])
        if it["expect"] == "answer":
            self.want.text = "Should be answered by “%s”%s" % (it["topic"], " (deleted since)" if it["deleted"] else "")
        else:
            self.want.text = "Should be declined as off limits" if it["expect"] == "refused" else "Should get an honest “I don't know”"
        if it["reworded"]:
            self.want.text += ". Same topic, new words."
        n = it["next"]
        self.problem.visible = n["verdict"] != "pass"
        if n["verdict"] == "other":
            self.problem.text = "“%s” would answer it instead. Make its keywords narrower, or this topic's wider." % n["topic"]
        elif n["verdict"] == "silent":
            self.problem.text = ("The answer is paused: approve it again." if n["kind"] == "held" else
                                 "Nothing approved fits. Approve the topic, or add these words to its keywords.")
        elif n["verdict"] == "person":
            self.problem.text = "The words sound urgent or ask for a person, so the agent steps aside. Write the question another way, or accept it."
        elif n["verdict"] == "refused":
            self.problem.text = "An off-limits subject on the Knowledge tab catches this question."
        else:
            self.problem.text = "It would say: “%s”" % n["said"]
        self.delete_button.visible = it["can_edit"]
        state.set_control_attr(self.delete_button, "aria-label", "Remove the test question %s" % it["question"])

    @handle("delete_button", "click")
    def delete_button_click(self, **event_args):
        self.parent.raise_event("x-delete", check_id=self.item["id"])
