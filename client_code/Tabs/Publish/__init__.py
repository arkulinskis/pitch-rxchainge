from anvil import *
import anvil.js
import anvil.media
from anvil.js import window

from ._anvil_designer import PublishTemplate
from ... import lifetime, router, state


class Publish(PublishTemplate):
    """Publish tab: what's live and its link, publishing the approved topics as a new version, the version history
    with rollback, comparing two versions, the widget for the customer's website, and taking the agent offline."""

    def __init__(self, page, **properties):
        super().__init__(**properties)
        self.page = page
        d = page.data
        a = d["agent"]
        owner = d["is_owner"]
        versions = d["versions"]
        live = a["status"] == "live"
        url = window.location.origin + window.location.pathname + router.href("talk", a["slug"])
        self.live_title.text = ("Live: version %d" % a["live_version"]) if live else "Not live"
        lv = [v for v in versions if v["live"]]
        if live and lv:
            self.live_line.text = "%s · answers from %s approved by %s" % (
                lv[0]["note"], state.plural(lv[0]["topics"], "topic"), a["expert_name"] or "the owner")
        else:
            self.live_line.text = "Nobody can talk to it yet."
        self.link_row.visible = live
        self.link_box.text = url
        state.set_control_attr(self.link_box, "aria-label", "Public link")
        state.set_control_attr(self.link_box, "readonly", "readonly")
        state.set_attr(self.open_link, "href", router.href("talk", a["slug"]))
        self.silent = d["silent"]
        if live and self.silent:
            self.live_line.text += ". %s of it stay silent: withdrawn or past the check date" % state.plural(self.silent, "answer")
        approved = len([t for t in d["topics"] if t["status"] == "approved" and t["due"] != "expired"])
        fresh = len([t for t in d["topics"] if t["status"] == "approved" and t["due"] != "expired" and t["live"] != "same"])
        if approved == 0:
            self.next_line.text = "No approved topics yet. Approve at least one on the Topics tab."
        elif live and not fresh:
            self.next_line.text = "Everything approved is already live. Look at the changes to see if anything else is different."
        else:
            self.next_line.text = "%s approved and not live yet." % state.plural(fresh, "answer")
        self.next_card.visible = owner
        self.publish_button.enabled = approved > 0
        self.ver_panel.items = [dict(v, owner=owner) for v in versions]
        self.ver_panel.add_event_handler("x-rollback", self._rollback)
        self.ver_panel.add_event_handler("x-report", self._report)
        self.no_versions.visible = not versions
        self.unpublish_button.visible = owner and live
        self.compare_sec.visible = bool(versions)
        self.changes.visible = False
        self._old_new(versions, a["live_version"])
        self._widget(d["widget"], owner, a)

    # ---- comparing
    def _old_new(self, versions, live):
        names = [("Version %d: %s" % (v["number"], v["note"]), v["number"]) for v in versions]
        self.old_dd.items = names
        self.new_dd.items = [("What is approved right now", 0)] + names
        if versions:
            self.old_dd.selected_value = live or versions[0]["number"]
        self.new_dd.selected_value = 0

    @handle("compare_button", "click")
    def compare_button_click(self, **event_args):
        r = state.call("compare_versions", self.page.agent_id, self.old_dd.selected_value, self.new_dd.selected_value)
        if r:
            self.changes.show(r)
            self.changes.visible = True

    # ---- the website widget
    def _widget(self, w, owner, a):
        self.preview_link.visible = w["open"]
        state.set_attr(self.preview_link, "href", "_/api/widget/preview?slug=" + a["slug"])
        self.widget_sec.visible = owner or w["open"]
        for c in (self.w_on, self.w_sites, self.w_side, self.w_label, self.w_save):
            c.enabled = owner
        self.w_save.visible = owner
        self.w_side.items = [("Bottom right", "right"), ("Bottom left", "left")]
        self.w_on.checked, self.w_sites.text = w["on"], "\n".join(w["sites"])
        self.w_side.selected_value, self.w_label.text = w["side"], w["label"]
        self.code_box.visible = w["on"]
        base = window.location.origin + window.location.pathname
        self.w_code.text = '<script src="%s_/theme/as-widget.js" data-agent="%s" async></script>' % (base if base.endswith("/") else base + "/", a["slug"])
        state.set_control_attr(self.w_code, "readonly", "readonly")
        state.set_control_attr(self.w_code, "spellcheck", "false")
        badge = lifetime.badge()
        self.w_save.text = "Save" + (" (%s)" % badge if badge else "")

    @handle("w_save", "click")
    def w_save_click(self, **event_args):
        if self.w_on.checked and not lifetime.gate("The agent on your own website"):
            return
        r = state.call("save_widget", self.page.agent_id, {"on": bool(self.w_on.checked), "sites": (self.w_sites.text or "").replace(",", "\n").split("\n"),
                                                           "side": self.w_side.selected_value, "label": self.w_label.text})
        if r:
            live = self.page.data["agent"]["live_version"]
            state.toast("Saved" if live or not r["widget"]["on"] else "Saved. The button appears once the agent is published.", "ok")
            self.page.reload("publish")

    @handle("w_copy", "click")
    def w_copy_click(self, **event_args):
        self._copy(self.w_code, "Code copied")

    def _copy(self, box, done):
        try:
            window.navigator.clipboard.writeText(box.text)
            state.toast(done, "ok")
        except Exception:
            state.control(box).select()
            state.toast("Press Ctrl+C to copy the selected text.")

    def _report(self, number, **event_args):
        if not lifetime.gate("The approval report"):
            return
        r = state.call("get_report", self.page.agent_id, number)
        if r:
            anvil.media.download(BlobMedia("text/html", r["html"].encode("utf-8"), name=r["name"]))

    @handle("copy_button", "click")
    def copy_button_click(self, **event_args):
        self._copy(self.link_box, "Link copied")

    @handle("publish_button", "click")
    def publish_button_click(self, **event_args):
        from ...Dialogs.PublishDialog import PublishDialog
        r = alert(PublishDialog(agent_id=self.page.agent_id, live=self.page.data["agent"]["live_version"]),
                  buttons=[], role="app-dialog", large=True)
        if r:
            state.toast("Version %d is live" % r, "ok")
            self.page.reload("publish")

    def _rollback(self, number, **event_args):
        from ...Dialogs.PublishDialog import PublishDialog
        if alert(PublishDialog(agent_id=self.page.agent_id, live=self.page.data["agent"]["live_version"], back_to=number),
                 buttons=[], role="app-dialog", large=True):
            state.toast("Version %d is live again" % number, "ok")
            self.page.reload("publish")

    @handle("unpublish_button", "click")
    def unpublish_button_click(self, **event_args):
        if confirm("The public page stops answering until you publish or make a version live again.",
                   title="Take it offline?", buttons=[("Cancel", False), ("Take offline", True)], role="app-dialog"):
            if state.call("unpublish", self.page.agent_id):
                self.page.reload("publish")
