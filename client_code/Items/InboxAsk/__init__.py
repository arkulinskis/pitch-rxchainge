from anvil import *
import anvil.js

from ._anvil_designer import InboxAskTemplate
from ... import state


class InboxAsk(InboxAskTemplate):
    """One question in a group of the inbox. item = {text, lang, count, ids, when, modes, reply, on}. Unticked = it doesn't belong."""

    def __init__(self, **properties):
        super().__init__(**properties)
        it = self.item
        node = anvil.js.get_dom_node(self.words)
        node.textContent = it["text"]
        node.setAttribute("lang", it["lang"])
        where = {"live": "public page", "widget": "website", "preview": "Try it"}
        anvil.js.get_dom_node(self.meta).textContent = "%s, %s, last %s" % (
            "asked %d times" % it["count"] if it["count"] > 1 else "asked once", " and ".join(where.get(m, m) for m in it["modes"]), state.ago(it["when"]))
        self.said.text, self.said.visible = "Answered, not yet reviewed: " + (it.get("reply") or ""), bool(it.get("reply"))

    def tick_change(self, event):
        self.item["on"] = bool(event.currentTarget.checked)
