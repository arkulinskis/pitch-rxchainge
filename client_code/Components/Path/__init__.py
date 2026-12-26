from anvil import *
import anvil.js
import anvil.server
from anvil.js import window

from ._anvil_designer import PathTemplate
from ... import face as engine
from ... import state

STATIONS = [("sources", "Sources", "What the expert wrote down"), ("draft", "Drafts", "Written, not approved: nobody hears them"),
            ("review", "At the gate", "Waiting for an approver"), ("ready", "Approved", "Goes live with the next version"),
            ("live", "Live", "What visitors hear, word for word"), ("held", "Paused", "Withdrawn or past the check date"),
            ("gaps", "No answer yet", "Asked, and answered with an honest no")]


def told(r):
    """What happened to a question, in words."""
    k = r.get("kind")
    if k == "answer":
        return "Answered with “%s”%s. “%s”" % (r.get("question") or "", (", approved by " + r["by"]) if r.get("by") else "", r["text"])
    if k == "held":
        return "The answer exists, but it is paused until somebody checks it again. The visitor hears: “%s”" % r["text"]
    if k == "refused":
        return "Off limits, so it stops at the barrier. The visitor hears: “%s”" % r["text"]
    if k == "greeting":
        return "That's a hello, so it gets the greeting: “%s”" % r["text"]
    return "No approved answer fits, so nothing is guessed. The visitor hears: “%s”" % r["text"]


class Path(PathTemplate):
    """setup(data, agent_id=...) for the team (follows questions through ask_path), or setup(data, rides=[...]) for the
    landing page's labelled example. data = {key, sources, gaps, second, face, cards: [{id, at}]}."""

    def __init__(self, **properties):
        self._data: dict = {}
        self._scene = engine.NULL
        self._agent, self._rides, self._sel = "", [], ""
        super().__init__(**properties)
        state.live(self.caption)
        self.caption.visible = False
        self.station_panel.add_event_handler("x-station", self._station)
        self.ride_panel.add_event_handler("x-ask", self._ride_example)

    def setup(self, data, agent_id="", rides=None, on=""):
        self._data, self._agent, self._rides, self._sel = data, agent_id, list(rides or []), on
        self.follow_box.visible = bool(agent_id)
        self.ride_panel.visible = bool(rides)
        self.ride_panel.items = [{"text": r["q"]} for r in self._rides]
        self._stations()
        self._mount()

    def _count(self, key):
        if key in ("sources", "gaps"):
            return int(self._data.get(key) or 0)
        return len([c for c in self._data.get("cards") or [] if c["at"] == key])

    def _stations(self):
        rows = [{"key": k, "label": label, "hint": hint, "count": self._count(k), "on": k == self._sel} for k, label, hint in STATIONS]
        self.station_panel.items = [r for r in rows if r["count"] or r["key"] not in ("held", "ready")]

    @handle("", "show")
    def form_show(self, **event_args):
        self._mount()

    @handle("", "hide")
    def form_hide(self, **event_args):
        if self._scene:
            self._scene.dispose()
            self._scene = engine.NULL

    def _mount(self):
        node = anvil.js.get_dom_node(self.stage)
        if not self._data or not node.isConnected:
            return
        if self._scene:
            self._scene.set(self._data)
        elif window.AS and window.AS.path:
            self._scene = window.AS.path(node, self._data, self._card)
        self._light()

    def _light(self):
        if self._scene:
            self._scene.focus(self._sel if self._sel not in ("sources", "gaps") else "")

    def _card(self, topic_id):
        self.raise_event("card", topic_id=topic_id)

    def _station(self, key, **event_args):
        k = state.focus_key()
        self._sel = "" if key == self._sel else key
        self._stations()
        self._light()
        state.refocus(self.station_panel, k)
        self.raise_event("station", key=self._sel)

    def choose(self, key):
        """Light a station from outside (the page's "Show all")."""
        self._sel = key
        self._stations()
        self._light()

    # ---- one question on its way
    def follow(self, r):
        self.caption.text, self.caption.visible = told(r), True
        if self._scene:
            kind = r["kind"] if r["kind"] in ("answer", "held", "refused") else "unknown"
            if r["kind"] != "greeting":
                self._scene.ride(kind, r.get("topic_id") or "")

    def _ride_example(self, text, **event_args):
        for r in self._rides:
            if r["q"] == text:
                self.follow(r)

    @handle("follow_text", "pressed_enter")
    def follow_text_pressed_enter(self, **event_args):
        self.follow_button_click()

    @handle("follow_button", "click")
    def follow_button_click(self, **event_args):
        q = (self.follow_text.text or "").strip()
        if len(q) < 2:
            state.focus(self.follow_text)
            return
        r = state.call("ask_path", self._agent, q)
        if r:
            self.follow(r)
