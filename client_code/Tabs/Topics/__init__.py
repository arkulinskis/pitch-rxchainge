from anvil import *
import anvil.js

from ._anvil_designer import TopicsTemplate
from ... import router, state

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
        self.gap_panel.items = [dict(g, can_edit=d["can_edit"]) for g in d["inbox"]]
        self.no_gaps.visible = not d["inbox"]
        a = d["agent"]
        self.interview_link.visible = d["role"] in ("owner", "expert")
        state.set_attr(self.interview_link, "href", router.href("interview", page.agent_id))
        self.keep_dd.visible = d["is_owner"]
        self.keep_dd.items = [("Keep 1 year" if n == 365 else "Keep %d days" % n, n) for n in d["keep"]]
        self.keep_dd.selected_value = a["keep_days"]
        state.set_control_attr(self.keep_dd, "aria-label", "How long visitors' questions are kept")
        self.keep_line.text = ("What people typed is deleted after this time. Emails and phone numbers are hidden before anything is saved. Names can still slip through." if d["is_owner"] else
                               "What people typed is deleted after %d days. Emails and phone numbers are hidden before anything is saved." % a["keep_days"])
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

    def _edit(self, topic=None, prefill="", ids=None):
        from ...Dialogs.TopicEditor import TopicEditor
        editor = TopicEditor(page=self.page, topic=topic, prefill=prefill)
        changed = alert(editor, buttons=[], role="app-dialog", large=True)
        if changed:
            r = state.call("settle", self.page.agent_id, editor.topic["id"], ids) if ids and editor.topic.get("id") else None
            if r:
                left = len(r["missed"])
                state.toast("%s covered by this topic.%s" % (state.plural(r["closed"], "question"), "" if not left else
                            " %s stayed in the inbox: the words are too different. Add keywords, or write another answer." % state.plural(left, "question")), "ok")
            self.page.reload()

    @handle("new_button", "click")
    def new_button_click(self, **event_args):
        self._edit()

    def _open(self, topic, **event_args):
        self._edit(topic)

    def _make(self, group, ids, **event_args):
        self._edit(None, group, ids)

    def _dismiss(self, ids, **event_args):
        if state.call("resolve_gaps", self.page.agent_id, ids):
            self.page.reload()

    @handle("keep_dd", "change")
    def keep_dd_change(self, **event_args):
        r = state.call("set_keep_days", self.page.agent_id, self.keep_dd.selected_value)
        if r:
            self.page.data["agent"]["keep_days"] = r["days"]
            state.toast("Saved." + (" %s deleted." % state.plural(r["gone"], "older question") if r["gone"] else ""), "ok")
            if r["gone"]:
                self.page.reload()
