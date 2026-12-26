from anvil import *
import anvil.js

from ._anvil_designer import TopicsTemplate
from ... import state

NAMES = {"": "All topics", "sources": "All topics", "gaps": "All topics", "draft": "Drafts", "review": "Waiting for approval",
         "ready": "Approved, not live yet", "live": "Live now", "held": "Paused"}


class Topics(TopicsTemplate):
    """Topics tab: the approval line with this agent's own topics (Components/Path), the list of the chosen station, New
    topic, and the questions people asked that nothing answered."""

    def __init__(self, page, **properties):
        super().__init__(**properties)
        self.page = page
        d = page.data
        self.topics = d["topics"]
        self.filter = getattr(page, "station", "")
        if self.filter not in ("sources", "gaps") and not [t for t in self.topics if t["at"] == self.filter]:
            self.filter = ""
        self.new_button.visible = d["can_edit"]
        self.topic_panel.add_event_handler("x-open", self._open)
        self.gap_panel.add_event_handler("x-make", self._make)
        self.gap_panel.add_event_handler("x-dismiss", self._dismiss)
        self.gap_panel.items = [dict(g, can_edit=d["can_edit"]) for g in d["gaps"]]
        self.gaps_sec.visible = bool(d["gaps"])
        a = d["agent"]
        self.path.setup({"key": a["id"], "sources": len(d["sources"]), "gaps": len(d["gaps"]), "second": a["has_second"],
                         "face": a["face"], "cards": [{"id": t["id"], "at": t["at"]} for t in self.topics]},
                        agent_id=page.agent_id, on=self.filter)
        self._draw()

    def _draw(self):
        every = self.filter in ("", "sources", "gaps")
        shown = [t for t in self.topics if every or t["at"] == self.filter]
        anvil.js.get_dom_node(self.list_h).textContent = "%s (%d)" % (NAMES[self.filter], len(shown)) if self.topics else "Topics"
        self.all_button.visible = not every
        self.topic_panel.items = shown
        self.empty.visible = not shown
        anvil.js.get_dom_node(self.empty_h).textContent = "No topics yet" if not self.topics else "Nothing here right now"
        self.empty_p.visible = not self.topics

    @handle("path", "station")
    def path_station(self, key, **event_args):
        self.filter = self.page.station = key
        self._draw()
        target = self.gaps_sec if key == "gaps" else None
        if key == "sources":
            self.page.show_tab("knowledge")
        elif target is not None and target.visible:
            anvil.js.get_dom_node(target).scrollIntoView({"block": "nearest"})

    @handle("path", "card")
    def path_card(self, topic_id, **event_args):
        for t in self.topics:
            if t["id"] == topic_id:
                self._edit(t)

    @handle("all_button", "click")
    def all_button_click(self, **event_args):
        self.path.choose("")
        self.path_station("")

    def _edit(self, topic=None, prefill="", gap_id=None):
        from ...Dialogs.TopicEditor import TopicEditor
        changed = alert(TopicEditor(page=self.page, topic=topic, prefill=prefill), buttons=[], role="app-dialog", large=True)
        if changed:
            if gap_id:
                state.call("resolve_gap", gap_id)
            self.page.reload()

    @handle("new_button", "click")
    def new_button_click(self, **event_args):
        self._edit()

    def _open(self, topic, **event_args):
        self._edit(topic)

    def _make(self, gap, **event_args):
        self._edit(None, gap["question"], gap["id"])

    def _dismiss(self, gap, **event_args):
        if state.call("resolve_gap", gap["id"]):
            self.page.reload()
