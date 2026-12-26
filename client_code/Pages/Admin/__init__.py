from anvil import *
import anvil.js

from ._anvil_designer import AdminTemplate
from ... import state

TABS = ["overview", "feedback", "users", "demo", "live"]
DEMO_TOOLS = ("pass_to_expert", "place_details", "search_sources", "web_search")


class Admin(AdminTemplate):
    """#admin/<tab>: overview numbers, the old feedback inbox, users (admin / active switches) and the demo data.
    Each tab is its own address, so the browser's back button works."""

    def __init__(self, args=(), **properties):
        super().__init__(**properties)
        self.tab = args[0] if args and args[0] in TABS else "overview"
        self._filter = "new"
        parts = {"overview": self.overview_part, "feedback": self.feedback_part,
                 "users": self.users_part, "demo": self.demo_part, "live": self.live_part}
        tabs = {"overview": self.tab_overview, "feedback": self.tab_feedback,
                "users": self.tab_users, "demo": self.tab_demo, "live": self.tab_live}
        for name in TABS:
            parts[name].visible = name == self.tab
            tabs[name].classes["on"] = name == self.tab
        self.feedback_panel.add_event_handler("x-changed", self._feedback_changed)
        getattr(self, "_" + self.tab)()

    # ---- overview
    def _overview(self):
        d = state.call("admin_overview")
        self.s_users.text, self.s_admins.text = str(d["users"]), str(d["admins"])
        self.s_admins_label.text = "admin" if d["admins"] == 1 else "admins"
        self.s_feedback.text, self.s_items.text = str(d["feedback_new"]), str(d["items"])
        self.demo_line.text = "Demo data is %s (%d demo people). Manage it in the Demo data tab." % (
            d["demo"]["state"], d["demo"]["counts"].get("users", 0))

    # ---- feedback
    def _feedback(self):
        d = state.call("list_feedback", None)
        self._fb = d
        items = [i for i in d["items"] if self._filter == "all" or i["status"] == self._filter]
        self.feedback_panel.items = items
        self.no_feedback.visible = not items
        labels = {"new": "New", "read": "Read", "done": "Done", "all": "All"}
        for key, el in (("new", self.f_new), ("read", self.f_read), ("done", self.f_done), ("all", self.f_all)):
            n = len(d["items"]) if key == "all" else d["counts"].get(key, 0)
            el.text = "%s (%d)" % (labels[key], n)
            el.role = ["seg", "on"] if key == self._filter else ["seg"]

    def _set_filter(self, value):
        self._filter = value
        self._feedback()

    @handle("lifetime_button", "click")
    def lifetime_button_click(self, **event_args):
        from ...Dialogs.LifetimeSales import LifetimeSales
        alert(LifetimeSales(), buttons=[], role="app-dialog", large=True)

    @handle("f_new", "click")
    def f_new_click(self, **event_args):
        self._set_filter("new")

    @handle("f_read", "click")
    def f_read_click(self, **event_args):
        self._set_filter("read")

    @handle("f_done", "click")
    def f_done_click(self, **event_args):
        self._set_filter("done")

    @handle("f_all", "click")
    def f_all_click(self, **event_args):
        self._set_filter("all")

    def _feedback_changed(self, **event_args):
        self._feedback()

    # ---- users
    def _users(self, query=None):
        d = state.call("list_users", query or None)
        self.users_panel.items = d["users"]
        self.users_count.text = state.plural(d["total"], "person", "people")

    @handle("search_box", "pressed_enter")
    def search_box_pressed_enter(self, **event_args):
        self._users(self.search_box.text)

    @handle("search_button", "click")
    def search_button_click(self, **event_args):
        self._users(self.search_box.text)

    # ---- the live face (studio PC)
    def _live(self):
        d = state.call("admin_live")
        if d is None:
            return
        if d["online"]:
            self.live_status.text = "Online: %s, %s of %s in use" % (
                d["host"] or "the studio PC", d["busy"], state.plural(d["max"], "seat"))
            ready = [f["label"] for f in d["faces"] if f["ready"]]
            self.live_detail.text = "Faces ready: %s. Speech-to-text: %s. AI for gap answers: %s. Sessions end after %d s of quiet or %d min. %s served since it started.%s" % (
                ", ".join(ready) or "none this app knows", d["stt"] or "off", (d.get("llm_name") or "yes") if d["llm"] else "none", d["idle"],
                d["session"] // 60, state.plural(d["served"], "visitor"),
                " (Stand-in test face, not the real one.)" if d["stage"] == "fake" else
                " (Text only: answers from this machine, no live video.)" if d["stage"] == "text-only" else "")
        else:
            self.live_status.text = "Offline"
            self.live_detail.text = ("Last seen %s." % state.ago(d["seen"])) if d["seen"] else \
                "It hasn't connected yet. On the PC: put this app's server Uplink key in agent-face/.env, then start it."
        self.live_status.role = ["ad-live-status", "on" if d["online"] else "off"]
        seats = d.get("seats") or []
        busy = d["online"] and (d["busy"] or seats)
        self.live_seats.visible = bool(busy)
        if seats:
            self.live_seats.text = "In use: " + "; ".join(
                "%s (%s, started %s)" % (x["agent"] or "an agent", "Try tab" if x["mode"] == "preview" else "talk page",
                                         state.ago(x["at"])) for x in seats)
        elif busy:
            self.live_seats.text = "In use by a session this app didn't record (started before this update). "                                    "It ends by itself after %d s of quiet." % d["idle"]
        self.live_kick.visible = bool(seats)
        self.live_relay.text = {
            "ok": "Relay: Cloudflare is set up, so phones on mobile data and strict office networks can connect.",
            "not set": "Relay: not set up. Visitors on mobile data or strict networks may not get video. Add the App Secrets cf_turn_key_id and cf_turn_api_token (Cloudflare dashboard, Realtime, TURN).",
        }.get(d["relay"], "Relay: Cloudflare didn't answer just now. It is tried again in two minutes.")
        mode = d.get("demo_mode") or ""
        for el, val in ((self.demo_off, ""), (self.demo_gaps, "grounded"), (self.demo_open, "open")):
            setattr(anvil.js.get_dom_node(el), "checked", mode == val)
        ready = {t["key"]: t["ready"] for t in d.get("tools") or []}
        on = set(d.get("demo_tools") or [])
        for key in DEMO_TOOLS:
            node = anvil.js.get_dom_node(getattr(self, "dt_" + key))
            setattr(node, "checked", key in on)
            setattr(node, "disabled", not ready.get(key, True))
        if not ready.get("web_search", True):
            anvil.js.get_dom_node(self.dt_web_label).textContent = "Web search (add the App Secret tavily_api_key first)"

    @handle("live_kick", "click")
    def live_kick_click(self, **event_args):
        if not confirm("Whoever is on the live face now loses the video (their chat keeps working). The seat is free "
                       "straight away.", title="End all live sessions?",
                       buttons=[("Cancel", False), ("End them", True)], role="app-dialog"):
            return
        r = state.call("admin_end_live")
        if r:
            state.toast("Ended %s. Seats in use: %s" % (state.plural(r["ended"], "session"), r["busy"]), "ok")
            self._live()

    @handle("live_refresh", "click")
    def live_refresh_click(self, **event_args):
        self._live()

    def demo_ai_change(self, event):
        mode = "open" if getattr(anvil.js.get_dom_node(self.demo_open), "checked") else             "grounded" if getattr(anvil.js.get_dom_node(self.demo_gaps), "checked") else ""
        tools = [k for k in DEMO_TOOLS if getattr(anvil.js.get_dom_node(getattr(self, "dt_" + k)), "checked")]
        if state.call("set_demo_ai", mode, tools):
            state.toast({"open": "Demo guides answer freely, with %d tool%s" % (len(tools), "" if len(tools) == 1 else "s"),
                         "grounded": "Demo guides fill gaps from approved material"}.get(mode, "Demo guides stay with approved answers"), "ok")

    # ---- demo data
    def _demo(self):
        d = state.call("admin_overview")["demo"]
        counts = ", ".join("%s %s" % (v, k) for k, v in d["counts"].items())
        self.demo_status.text = "Status: %s · %s" % (d["state"], counts)
        self.demo_load_button.text = "Reload demo data" if d["state"] == "loaded" else "Load demo data"

    @handle("demo_load_button", "click")
    def demo_load_button_click(self, **event_args):
        if confirm("Demo people and content are added (any old demo rows are replaced).", title="Load the demo data?",
                   buttons=[("Cancel", False), ("Load", True)], role="app-dialog"):
            if state.call("demo_load"):
                state.toast("Done", "ok")
                self._demo()

    @handle("demo_remove_button", "click")
    def demo_remove_button_click(self, **event_args):
        if confirm("Every demo row is deleted. Real data stays.", title="Remove the demo data?",
                   buttons=[("Cancel", False), ("Remove", True)], role="app-dialog"):
            if state.call("demo_remove"):
                state.toast("Done", "ok")
                self._demo()
