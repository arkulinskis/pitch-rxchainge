import anvil.js
import anvil.server
from anvil import *

from ._anvil_designer import TopicEditorTemplate
from ... import state

STATUS = {"draft": ("Draft", "badge-warn"), "in_review": ("In review", "badge-brand"),
          "changes": ("Changes asked", "badge-bad"), "approved": ("Approved", "badge-good"), "second_review": ("Second approval", "badge-brand")}
MONTHS = [("No end date", 0), ("1 month", 1), ("3 months", 3), ("6 months", 6), ("12 months", 12)]


class TopicEditor(TopicEditorTemplate):
    """One topic, English and French side by side: draft each answer from the sources, save, send to the expert,
    approve or ask for changes. Closes with True when anything was saved (the tab reloads)."""

    def __init__(self, page, topic=None, prefill="", **properties):
        super().__init__(**properties)
        self.page = page
        d = page.data
        self.topic: dict = dict(topic or {})
        self.used: list = list(self.topic.get("used") or [])
        self.changed = self.closed = False
        a = d["agent"]
        self.can_edit = d["can_edit"]
        self.role = d["role"]
        self.can_approve = self.role in ("expert", "second") or (self.role == "owner" and not a["has_expert"])
        self.months_dd.items = MONTHS
        self.months_dd.selected_value = (self.topic.get("months") or 0) if self.role == "second" else a["review_months"]
        self.second = a["second_name"] if a["has_second"] else ""
        self.expert = a["expert_name"] if a["has_expert"] else ""
        t = self.topic
        self.q_en.text = t.get("question_en") or ""
        self.q_fr.text = t.get("question_fr") or ""
        self.a_en.text = t.get("answer_en") or ""
        self.a_fr.text = t.get("answer_fr") or ""
        self.kw_box.text = t.get("keywords") or ""
        if prefill:
            if isinstance(prefill, dict):      # a group of the inbox: both languages and the words people used
                self.q_en.text, self.q_fr.text, self.kw_box.text = prefill["example"], prefill["example_fr"], prefill["keywords"]
            elif any(ch in prefill for ch in "éèàçùêâîô") or prefill.lower().startswith(("où", "ou ", "quel", "est-ce")):
                self.q_fr.text = prefill
            else:
                self.q_en.text = prefill
        for box in (self.q_en, self.q_fr, self.a_en, self.a_fr, self.kw_box):
            box.enabled = self.can_edit
        state.set_control_attr(self.months_dd, "aria-label", "How long this approval lasts")
        state.set_control_attr(self.kw_box, "aria-label", "Keywords")
        self.hist_box.visible = bool(self.topic.get("id"))
        self.hist_body.visible = False
        self._hist_loaded = False
        self.comp.add_event_handler("done", self._judged)
        self.comp_live.add_event_handler("done", self._judged)
        self._draw()
        self._draw_comp()

    def _draw_comp(self):
        """The compliance reviewer's remarks, about the words on screen and about earlier words visitors still hear."""
        t = self.topic
        self.comp.visible = self.comp_live.visible = False
        if t.get("id"):
            fp, live = t.get("fp"), t.get("live_fp")
            self.comp.show(t, self.role, heard=bool(live) and live == fp)
            if live and live != fp and (self.role == "reviewer" or t.get("live_block")):
                self.comp_live.show(dict(t, fp=live, block=t.get("live_block"), notes=[]), self.role, heard=True, title="The earlier words visitors hear now")

    def _judged(self, **event_args):
        self._done()

    def _draw(self):
        t = self.topic
        st = t.get("status") or "draft"
        anvil.js.get_dom_node(self.heading).textContent = ("Edit topic" if self.can_edit else "Topic") if t.get("id") else "New topic"
        label, role = STATUS.get(st, STATUS["draft"])
        if t.get("block"):
            label, role = "Blocked", "badge-bad"
        self.status.text, self.status.role = label, ["badge", role]
        self.status.visible = bool(t.get("id"))
        if st == "changes" and t.get("review_note"):
            self.note.text, self.note.visible = "Changes asked: " + t["review_note"], True
        elif st == "approved":
            text = "Approved by %s.%s" % (t.get("approved_by"), " Editing the words sends it back to draft." if self.can_edit else "")
            if t.get("due") == "expired":
                text = "The check date was %s, so nobody hears this answer. Still true? Approve it again." % state.short_date(t.get("review_by"))
            elif t.get("due") == "soon":
                text = "To be checked again by %s. Still true? Approve it again." % state.short_date(t.get("review_by"))
            self.note.text, self.note.visible = text, True
        elif st == "second_review":
            self.note.text, self.note.visible = "%s said yes. It goes live after %s approves the same words." % (
                t.get("first_by"), self.second or "the second approver"), True
        elif st == "in_review":
            self.note.text, self.note.visible = "Waiting for %s to approve." % (self.expert or "approval"), True
        else:
            self.note.visible = False
        self.used_label.text = ("Drafted from: " + ", ".join(self.used)) if self.used else ""
        self.used_label.visible = bool(self.used)
        e = self.can_edit
        self.draft_en.visible = self.draft_fr.visible = e
        self.save_button.visible = e
        self.delete_button.visible = e and bool(t.get("id"))
        self.submit_button.visible = e and st in ("draft", "changes") and bool(self.expert)
        turn = st == "second_review" if self.role == "second" else (st != "second_review" and (st != "approved" or bool(t.get("due"))))
        self.approve_button.visible = self.can_approve and turn
        self.approve_button.text = "Still true, approve again" if st == "approved" else "Approve"
        self.months_box.visible = self.approve_button.visible and self.page.data["ledger"]
        self.changes_button.visible = self.can_approve and bool(self.expert) and (st in ("approved", "second_review") or (
            st == "in_review" and self.role != "second"))
        self.stop_box.visible = (e or self.role == "second") and t.get("live") in ("same", "older")
        self.stop_line.text = ("Visitors hear these words now." if t.get("live") == "same" else
                               "Visitors still hear the earlier approved words, not this draft.")
        self.review_box.visible = False
        if not self.expert and self.can_approve and st != "approved":
            self.approve_button.text = "Approve (as owner)"

    def _fields(self):
        return {"question_en": self.q_en.text, "question_fr": self.q_fr.text, "answer_en": self.a_en.text,
                "answer_fr": self.a_fr.text, "keywords": self.kw_box.text, "used": self.used, "base": self.topic.get("fp") or ""}

    def _error(self, text):
        self.message.text, self.message.visible = text, bool(text)

    def _save(self):
        r = anvil.server.call("save_topic", self.page.agent_id, self.topic.get("id"), self._fields())
        if not r.get("ok"):
            self._error(r.get("error"))
            return False
        self._error("")
        self.topic = dict(self.topic, **dict(r["topic"], live=self.topic.get("live") or ""))
        self.changed = True
        return True

    # ---- history (the audit trail of this one topic, loaded on first open)
    def hist_click(self, event):
        on = not self.hist_body.visible
        if on and not self._hist_loaded:
            r = anvil.server.call("topic_history", self.topic.get("id"))
            ev = [dict(e, compact=True) for e in r.get("events") or []]
            self.hist_panel.items = ev
            self.hist_empty.text = "" if ev else (r.get("error") or "No recorded steps yet: the history starts with the next save, review or approval.")
            self.hist_empty.visible = not ev
            self._hist_loaded = not r.get("error")
        self.hist_body.visible = on
        anvil.js.get_dom_node(self.hist_text).textContent = "Hide the history" if on else "Show this topic's history"
        anvil.js.get_dom_node(self.hist_btn).setAttribute("aria-expanded", "true" if on else "false")

    # ---- drafting
    def _draft(self, lang):
        q = (self.q_en.text if lang == "en" else self.q_fr.text) or self.q_en.text or self.q_fr.text
        r = anvil.server.call("draft_answer", self.page.agent_id, q or "", lang)
        if not r.get("ok"):
            self._error(r.get("error"))
            return
        self._error("" if r["found"] else "")
        box = self.a_en if lang == "en" else self.a_fr
        box.text = r["text"]
        for u in r["used"]:
            if u not in self.used:
                self.used.append(u)
        if not r["found"]:
            state.toast("Nothing in the sources fits that question yet.", "error")
        self._draw()

    @handle("draft_en", "click")
    def draft_en_click(self, **event_args):
        self._draft("en")

    @handle("draft_fr", "click")
    def draft_fr_click(self, **event_args):
        self._draft("fr")

    # ---- actions
    def _done(self, value=True):
        """Close once: the dialog stays pressable while it fades out, so a double click must not act twice."""
        if not self.closed:
            self.closed = True
            self.raise_event("x-close-alert", value=value)

    @handle("save_button", "click")
    def save_button_click(self, **event_args):
        if self.closed:
            return
        if self._save():
            state.toast("Saved", "ok")
            self._done()

    @handle("submit_button", "click")
    def submit_button_click(self, **event_args):
        if self.closed:
            return
        if not self._save():
            return
        r = anvil.server.call("submit_topic", self.topic["id"])
        if not r.get("ok"):
            self._error(r.get("error"))
            return
        state.toast("Sent to %s for review" % self.expert, "ok")
        self._done()

    @handle("approve_button", "click")
    def approve_button_click(self, **event_args):
        if self.closed:
            return
        self.approve_button.enabled = False
        try:
            if self.can_edit and not self._save():
                return
            r = anvil.server.call("review_topic", self.topic["id"], "approve", "", self.topic.get("fp"), self.months_dd.selected_value)
        finally:
            self.approve_button.enabled = True
        if not r.get("ok"):
            self._error(r.get("error"))
            return
        if r.get("waiting"):
            state.toast("Your yes is recorded. Now it waits for %s." % r["waiting"], "ok")
        else:
            state.toast("Approved. New words go live with the next published version.", "ok")
        self._done()

    @handle("changes_button", "click")
    def changes_button_click(self, **event_args):
        if self.closed:
            return
        if not self.review_box.visible:
            self.review_box.visible = True
            state.focus(self.review_note)
            self.changes_button.text = "Send the note"
            return
        r = anvil.server.call("review_topic", self.topic["id"], "changes", self.review_note.text or "", self.topic.get("fp"))
        if not r.get("ok"):
            self._error(r.get("error"))
            return
        state.toast("Note sent, and the public agent stopped saying it" if r.get("stopped") else "Note sent", "ok")
        self._done()

    @handle("stop_button", "click")
    def stop_button_click(self, **event_args):
        if confirm("The public page and your website stop saying it right away. It comes back only when somebody approves the words again.",
                   title="Stop saying this answer?", buttons=[("Cancel", False), ("Stop it now", True)], role="app-dialog"):
            if state.call("stop_answer", self.topic["id"]):
                state.toast("Stopped. Visitors no longer hear it.", "ok")
                self._done()

    @handle("delete_button", "click")
    def delete_button_click(self, **event_args):
        live = self.topic.get("live") in ("same", "older")
        options = [("Cancel", ""), ("Delete", "keep")] + ([("Delete and stop it now", "stop")] if live else [])
        text = ("Visitors hear this answer now. Delete it and the live version keeps it until you publish again, or stop it right away."
                if live else "The topic and its two answers go. The audit trail keeps a line about it.")
        how = alert(text, title="Delete this topic?", buttons=options, role="app-dialog")
        if how:
            if state.call("delete_topic", self.topic["id"], how == "stop"):
                self._done()

    @handle("close_button", "click")
    def close_button_click(self, **event_args):
        self._done(self.changed)
