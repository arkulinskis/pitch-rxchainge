from anvil import *

from ._anvil_designer import AgentCardTemplate
from ... import router, state


class AgentCard(AgentCardTemplate):
    """An agent in the studio list. item = agent_card() from the server. The whole card links to its editor."""

    def __init__(self, **properties):
        super().__init__(**properties)
        a = self.item
        state.set_attr(self.link, "href", router.href("agent", a["id"]))
        state.set_attr(self.link, "aria-label", "Open %s" % a["name"])
        self.face.face = a["face"]
        live = a["status"] == "live"
        self.status.text = ("Live · v%d" % a["live_version"]) if live else "Draft"
        self.status.role = ["badge", "badge-good" if live else "badge-warn"]
        n = a["counts"]
        bits = ["%d of %d approved" % (n["approved"], n["total"])]
        if n["in_review"]:
            bits.append("%d waiting for the expert" % n["in_review"])
        if n["second_review"]:
            bits.append("%d waiting for the second approver" % n["second_review"])
        if n["due"]:
            bits.append("%d to check again" % n["due"])
        if n["gaps"]:
            bits.append(state.plural(n["gaps"], "unanswered question"))
        if a["role"] in ("expert", "second"):
            bits.insert(0, "You review")
        if a["role"] == "reviewer":
            bits.insert(0, "You review for compliance")
        self.meta.text = " · ".join(bits)
