import anvil.js
import anvil.server
from anvil import *

from ._anvil_designer import ComplianceTemplate
from ... import state


class Compliance(ComplianceTemplate):
    """show(topic, role, heard): topic has id, fp (the words on screen), notes, block. The server checks who may act."""

    def __init__(self, **properties):
        super().__init__(**properties)
        self.t: dict = {}
        self.visible = False

    def show(self, topic, role, heard=False, title="Compliance"):
        anvil.js.get_dom_node(self.heading).textContent = title
        self.t = topic
        notes, block = topic.get("notes") or [], topic.get("block")
        mine = role == "reviewer"
        self.visible = mine or bool(notes) or bool(block)
        self.note_panel.items = [dict(n, here=n["fp"] == topic["fp"]) for n in notes[:12]]
        self.state_line.visible = bool(block)
        if block:
            self.state_line.text = ("%s stopped these words." if block["stop"] else "%s blocked these words for every new version.") % block["by"]
            if not mine:
                self.state_line.text += " Change the words, or ask them to lift the block."
        self.act.visible = mine
        self.stop_row.visible = heard and not block
        setattr(anvil.js.get_dom_node(self.stop_tick), "checked", False)
        self.ok_button.visible = not block and not any(n["kind"] == "seen" and n["fp"] == topic["fp"] for n in notes)
        self.block_button.text = "Lift the block" if block else "Block"
        self.block_button.role = ["btn"] if block else ["btn", "btn-danger", "btn-solid"]

    def _run(self, done, fn, *args):
        r = anvil.server.call(fn, self.t["id"], self.t["fp"], *args)
        if not r.get("ok"):
            self.message.text, self.message.visible = r.get("error"), True
            return
        self.message.visible = False
        self.text_box.text = ""
        state.toast(done if not r.get("stopped") else "Stopped. Nobody hears these words any more.", "ok")
        self.raise_event("done")

    @handle("ok_button", "click")
    def ok_button_click(self, **event_args):
        self._run("Noted: no objection", "compliance_note", self.text_box.text or "", "seen")

    @handle("comment_button", "click")
    def comment_button_click(self, **event_args):
        self._run("Comment sent", "compliance_note", self.text_box.text or "", "comment")

    @handle("block_button", "click")
    def block_button_click(self, **event_args):
        if self.t.get("block"):
            self._run("The block is lifted", "compliance_unblock", self.text_box.text or "")
        else:
            self._run("Blocked for every new version", "compliance_block", self.text_box.text or "", bool(getattr(anvil.js.get_dom_node(self.stop_tick), "checked")))
