from anvil import *
import anvil.js
import anvil.server

from ._anvil_designer import KnowledgeTemplate
from ... import state

TOOL_KEYS = ("pass_to_expert", "place_details", "search_sources", "web_search")


class Knowledge(KnowledgeTemplate):
    """Knowledge tab: the sources drafts are built from, the scope (EN | FR) and the subjects it refuses."""

    def __init__(self, page, **properties):
        super().__init__(**properties)
        self.page = page
        d = page.data
        a = d["agent"]
        self.can_edit = d["can_edit"]
        self.refuse: list = list(a["refuse"])
        self.scope_en.text, self.scope_fr.text = a["scope_en"], a["scope_fr"]
        state.set_control_attr(self.refuse_box, "aria-label", "New refused subject")
        self.src_panel.items = [dict(s, can_edit=self.can_edit) for s in d["sources"]]
        self.no_sources.visible = not d["sources"]
        self.src_panel.add_event_handler("x-deleted", self._deleted)
        self.refuse_panel.add_event_handler("x-remove", self._remove)
        mode = a.get("gaps") or "approved"
        for el, val in ((self.gaps_approved, "approved"), (self.gaps_grounded, "grounded"), (self.gaps_open, "open")):
            node = anvil.js.get_dom_node(el)
            setattr(node, "checked", mode == val)
            setattr(node, "disabled", not self.can_edit)
        ready = {t["key"]: t["ready"] for t in d.get("tools") or []}
        on = set(a.get("tools") or [])
        for key in TOOL_KEYS:
            node = anvil.js.get_dom_node(getattr(self, "tool_" + key))
            setattr(node, "checked", key in on)
            setattr(node, "disabled", not self.can_edit or not ready.get(key, True))
        if not ready.get("web_search", True):
            anvil.js.get_dom_node(self.web_note).textContent = ("Searches the web and answers from what it finds. Needs "
                                                                "the App Secret tavily_api_key (an admin adds it in Anvil).")
        self._show_tools()
        live = d.get("live") or {}
        self.gaps_note.text = ("The studio PC is online with an AI key: gap answers work right now." if live.get("llm")
                               else "Gap answers need the studio PC online with its own AI key. Until then the agent "
                                    "says it has no approved answer yet, as usual.")
        for c in (self.scope_en, self.scope_fr):
            c.enabled = self.can_edit
        for c in (self.add_button, self.save_button, self.refuse_add):
            c.visible = self.can_edit
        self._draw_refuse()

    def _mode(self):
        for el, val in ((self.gaps_grounded, "grounded"), (self.gaps_open, "open")):
            if getattr(anvil.js.get_dom_node(el), "checked"):
                return val
        return "approved"

    def _show_tools(self):
        self.tools_box.visible = self._mode() != "approved"

    def gaps_change(self, event):
        self._show_tools()

    def _draw_refuse(self):
        self.refuse_panel.items = [{"text": t, "can_edit": self.can_edit} for t in self.refuse]

    def _remove(self, text, **event_args):
        self.refuse = [t for t in self.refuse if t != text]
        self._draw_refuse()

    @handle("refuse_box", "pressed_enter")
    def refuse_box_pressed_enter(self, **event_args):
        self.refuse_button_click()

    @handle("refuse_button", "click")
    def refuse_button_click(self, **event_args):
        t = (self.refuse_box.text or "").strip()
        if t and t not in self.refuse:
            self.refuse.append(t)
            self._draw_refuse()
        self.refuse_box.text = ""
        state.focus(self.refuse_box)

    @handle("save_button", "click")
    def save_button_click(self, **event_args):
        r = state.call("update_agent", self.page.agent_id,
                       {"scope_en": self.scope_en.text, "scope_fr": self.scope_fr.text, "refuse": self.refuse,
                        "gaps": self._mode(),
                        "tools": [k for k in TOOL_KEYS if getattr(anvil.js.get_dom_node(getattr(self, "tool_" + k)), "checked")]})
        if r:
            state.toast("Saved", "ok")
            self.page.reload()

    @handle("add_button", "click")
    def add_button_click(self, **event_args):
        from ...Dialogs.AddSource import AddSource
        if alert(AddSource(agent_id=self.page.agent_id), buttons=[], role="app-dialog", large=True):
            state.toast("Source added", "ok")
            self.page.reload()

    def _deleted(self, **event_args):
        self.page.reload()
