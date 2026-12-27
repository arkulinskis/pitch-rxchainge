from anvil import *
import anvil.media
import anvil.server

from ._anvil_designer import TestsTemplate
from ... import lifetime, state

EXPECT = [("Answer with a topic", "answer"), ("Decline: off limits", "refused"), ("Say “I don't know”", "unknown")]


class Tests(TestsTemplate):
    """Tests tab: the questions the agent must get right, checked on the live version and on the next one (get_checks)."""

    def __init__(self, page, **properties):
        super().__init__(**properties)
        self.page = page
        self.expect_dd.items = EXPECT
        self.expect_dd.selected_value = "answer"
        self.check_panel.add_event_handler("x-delete", self._delete)
        self.every = False
        self._load()
        self._tricks()

    # ---- trick questions (RedTeam)
    def _tricks(self):
        d = self.tricks = anvil.server.call("get_redteam", self.page.agent_id)
        last = d["last"]
        self.trick_sec.visible = d["ready"]
        self.trick_button.visible, self.trick_box.visible = d["can_run"], bool(last)
        self.trick_button.text = "Ask them again" if last else "Ask them now"
        self.trick_left.text = {None: "", 0: "Your free run is used. More runs come with lifetime access."}.get(d["left"], "One run is free.")
        self.trick_left.visible = d["can_run"] and d["left"] is not None
        if not last:
            return
        s = last["summary"]
        words = []
        for name, r in (("The live version", s["live"]), ("What you would publish now", s["next"])):
            if r:
                words.append("%s: %d of %d passed%s." % (name, r["pass"], r["total"], (", %d failed" % r["fail"] if r["fail"] else "") + (", %d not tested" % r["untested"] if r["untested"] else "")))
        bad = bool(s["next"]["fail"] or (s["live"] and s["live"]["fail"]))
        self.trick_line.text, self.trick_line.role = " ".join(words), ["cgs-line", "bad" if bad else "good"]
        self.trick_when.text = "Asked %s by %s.%s" % (state.ago(last["when"]), last["by"], " The agent changed since: ask them again." if last["stale"] else "")
        open_ = [x for x in last["items"] if x["next"]["verdict"] != "pass" or (x["live"] and x["live"]["verdict"] != "pass")]
        self.trick_panel.items = last["items"] if self.every else open_
        self.trick_all.visible = len(open_) < len(last["items"])
        self.trick_all.text = "Show only what didn't pass" if self.every and open_ else "Hide the questions" if self.every else "Show all %d questions" % len(last["items"])

    @handle("trick_all", "click")
    def trick_all_click(self, **event_args):
        self.every = not self.every
        self._tricks()

    @handle("trick_button", "click")
    def trick_button_click(self, **event_args):
        if self.tricks["left"] == 0 and not lifetime.gate("More trick question runs"):
            return
        self.trick_button.enabled = False
        try:
            r = state.call("run_redteam", self.page.agent_id)
        finally:
            self.trick_button.enabled = True
        if r:
            self.every = False
            self._tricks()

    @handle("trick_report", "click")
    def trick_report_click(self, **event_args):
        r = state.call("redteam_report", self.tricks["last"]["id"])
        if r:
            anvil.media.download(BlobMedia("text/html", r["html"].encode("utf-8"), name=r["name"]))

    def _load(self):
        d = anvil.server.call("get_checks", self.page.agent_id)
        items = d["items"]
        can = d["can_edit"] and d["ready"]
        bad = [i for i in items if i["next"]["verdict"] != "pass" or (i["live"] and i["live"]["verdict"] != "pass")]
        self.check_panel.items = [dict(i, can_edit=can) for i in bad + [i for i in items if i not in bad]]
        self.not_ready.visible = not d["ready"]
        self.add_box.visible = can
        self.score_box.visible = bool(items)
        n, live = d["on_next"], d["on_live"]
        self.next_num.text = "%d of %d" % (n["passed"], n["total"])
        self.next_num.role = ["ts-num", "bad" if n["broken"] else "good"]
        self.live_num.text = "%d of %d" % (live["passed"], live["total"]) if live else "Not live"
        self.live_num.role = ["ts-num", "bad" if live and live["broken"] else "good" if live else "none"]
        self.topic_dd.items = [(t["label"], t["id"]) for t in d["topics"]]
        self.fill_box.visible = can and (not items or d["asked"] > 0)
        self.fill_button.text = "Fill it for me" if not items else "Add what people asked"
        self.fill_line.text = ("Starts with the questions people really asked, each approved topic's own question in both languages, and your off-limits subjects."
                               if not items else "%s people asked and got an answer to, not in the set yet." % state.plural(d["asked"], "question"))

    @handle("expect_dd", "change")
    def expect_dd_change(self, **event_args):
        self.topic_field.visible = self.expect_dd.selected_value == "answer"

    @handle("q_box", "pressed_enter")
    def q_box_pressed_enter(self, **event_args):
        self.add_button_click()

    @handle("add_button", "click")
    def add_button_click(self, **event_args):
        if state.call("add_check", self.page.agent_id, self.q_box.text, "", self.expect_dd.selected_value, self.topic_dd.selected_value or ""):
            self.q_box.text = ""
            self._load()
            state.focus(self.q_box)

    @handle("fill_button", "click")
    def fill_button_click(self, **event_args):
        r = state.call("fill_checks", self.page.agent_id)
        if r:
            state.toast("%s added" % state.plural(r["added"], "test question"), "ok")
            self._load()

    def _delete(self, check_id, **event_args):
        if state.call("delete_check", check_id):
            self._load()
