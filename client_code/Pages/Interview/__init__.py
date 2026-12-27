from anvil import *
import anvil.js
import anvil.server
from anvil.js import window

from ._anvil_designer import InterviewTemplate
from ... import face as engine
from ... import router, state

DEVICE = "Your browser can turn speech into text on this device. The sound stays here. This app gets only the text, and nothing is recorded."
AWAY = ("Your browser sends the sound to a speech service of the company that makes it (in Chrome that is Google, in Edge Microsoft, in Safari Apple) and gets text back. "
        "This app gets only the text, and it keeps no recording. What the browser's maker does with the sound is in their privacy policy. Don't say anything about other people that is private.")
NONE = "This browser can't turn speech into text, so type your answers. They count exactly the same."


class Interview(InterviewTemplate):
    """#interview/<agent id>: one question after the other; the expert talks or types. theme/assets/as-hear.js does the
    listening with the browser's own speech recognition, on the device when the browser can."""

    def __init__(self, args=(), **properties):
        self._hear = engine.NULL
        super().__init__(**properties)
        self.agent_id = args[0] if args else ""
        self.i, self.kept, self.voice, self.on = 0, 0, "", False
        self.questions: list = []
        self.consent.visible = self.hearing.visible = self.done.visible = False
        back = router.href("agent", self.agent_id, "topics")
        state.set_attr(self.back_link, "href", back)
        state.set_attr(self.done_link, "href", back)
        state.live(self.voice_note)
        nav = str(window.navigator.language or "en")[:2]
        self.lang = "fr" if (state.store_get("as.lang", None) or nav) == "fr" else "en"
        try:
            d = anvil.server.call("get_interview", self.agent_id)
        except Exception as e:
            if type(e).__name__ != "PermissionDenied":
                raise
            d = None
        self.missing.visible, self.card.visible = d is None, d is not None
        self.title.text = "Interview for %s" % d["name"] if d else "Interview"
        state.heading(self.title, 1)
        if d:
            self.questions = d["questions"]
            self._draw()
        else:
            self.back_link.visible = False

    # ---- questions
    def _draw(self):
        self._stop()
        fr = self.lang == "fr"
        self.l_en.classes["on"], self.l_fr.classes["on"] = not fr, fr
        end = self.i >= len(self.questions)
        self.card.visible, self.done.visible = not end, end
        self.count.text = "" if end else "Question %d of %d. %s kept." % (self.i + 1, len(self.questions), self.kept)
        if end:
            self.done_text.text = ("%s waiting on the Topics tab. Add the other language there, then send them for approval." % state.plural(self.kept, "draft")
                                   if self.kept else "Nothing was kept. Come back any time.")
            anvil.js.get_dom_node(self.done_h).textContent = "That's all for now"
            return
        q = self.questions[self.i]
        self.why.text = q["why"]
        self.q_box.text = q[self.lang] or q["fr" if self.lang == "en" else "en"]
        self.a_box.text = ""
        for box in (self.q_box, self.a_box):
            state.set_control_attr(box, "lang", self.lang)

    def lang_click(self, event):
        lang = event.currentTarget.getAttribute("data-lang")
        if lang == self.lang:
            return
        text, old = self.a_box.text, self.i
        self.lang, self.voice = lang, ""
        self._draw()
        if old == self.i and text:
            self.a_box.text = text

    @handle("skip_button", "click")
    def skip_button_click(self, **event_args):
        self.i += 1
        self._draw()

    @handle("keep_button", "click")
    def keep_button_click(self, **event_args):
        self._stop()
        q = self.questions[self.i]
        other = q["fr" if self.lang == "en" else "en"]
        asked = (self.q_box.text or "").strip()
        self.keep_button.enabled = False
        try:
            r = state.call("keep_answer", self.agent_id, {"question": asked, "other": other if other != asked else "", "lang": self.lang, "text": self.a_box.text or "",
                                                          "topic_id": q["topic_id"], "keywords": q["keywords"]})
            if not r:
                return
            left = state.call("settle", self.agent_id, r["topic_id"], q["ids"]) if q["ids"] else None
        finally:
            self.keep_button.enabled = True
        self.kept += 1
        state.toast("Kept as a draft" + (". It would answer %s people asked." % state.plural(left["closed"], "question") if left and left["closed"] else ""), "ok")
        self.i += 1
        self._draw()
        if self.i < len(self.questions):
            state.focus(self.a_box)

    # ---- the voice
    def mic_click(self, event):
        if self.on:
            self._stop()
            return
        if not self.voice:
            self.voice = str(anvil.js.await_promise(window.AS.hearWhere(self.lang)))      # "device", "away" or "none"
        if self.voice == "none":
            self.voice_note.text = NONE
            state.focus(self.a_box)
        elif state.store_get("as.voice_ok", "") == self.voice and self.voice == "device":
            self._listen()
        else:
            self.consent_text.text = DEVICE if self.voice == "device" else AWAY
            self.consent.visible = True
            state.focus(self.yes_button)

    @handle("yes_button", "click")
    def yes_button_click(self, **event_args):
        self.consent.visible = False
        state.store_set("as.voice_ok", self.voice)
        self._listen()

    @handle("no_button", "click")
    def no_button_click(self, **event_args):
        self.consent.visible = False
        state.focus(self.a_box)

    def _listen(self):
        self._hear = window.AS.Hear({"lang": self.lang, "device": self.voice == "device"}, self._heard)
        self._mic(bool(self._hear.start()))

    def _mic(self, on):
        self.on = on
        node = anvil.js.get_dom_node(self.mic)
        node.setAttribute("aria-pressed", "true" if on else "false")
        self.mic.classes["rq-on"] = on
        anvil.js.get_dom_node(self.mic_text).textContent = "Stop listening" if on else "Use my voice"
        self.voice_note.text = ("Listening on this device." if self.voice == "device" else "Listening. The sound goes to your browser's speech service.") if on else ""
        if not on:
            self.hearing.visible = False

    def _heard(self, kind, text=""):
        if kind == "words":
            now = (self.a_box.text or "").rstrip()
            self.a_box.text = (now + " " if now else "") + str(text).strip()
            self.hearing.visible = False
        elif kind == "maybe":
            self.hearing.text, self.hearing.visible = str(text), bool(text)
        elif kind == "end":
            self._mic(False)
        else:
            self._mic(False)
            self.voice_note.text = {"denied": "No microphone access. Type your answer instead: it counts the same.", "network": "The browser's speech service can't be reached. Type your answer instead.",
                                    "language": "This browser can't listen in this language. Type your answer instead."}.get(kind, "Listening stopped. Try again, or type.")

    def _stop(self):
        if self._hear:
            self._hear.stop()
            self._hear = engine.NULL
        if self.on:
            self._mic(False)

    @handle("", "hide")
    def form_hide(self, **event_args):
        self._stop()
