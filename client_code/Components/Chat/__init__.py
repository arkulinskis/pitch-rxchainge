from anvil import *
import anvil.js
import anvil.server
from anvil.js import window

from ._anvil_designer import ChatTemplate
from ... import face as engine
from ... import live as link
from ... import state

UI_TEXT = {
    "en": {"ph": "Ask {n} a question", "ask": "Ask", "approved": "Approved by {b}", "foot": "Answers approved by {e}",
           "foot_none": "Every answer was approved before it went live", "ver": "version {v}", "preview": "Preview: approved topics, not yet published",
           "unreviewed": "Not yet reviewed by {e}", "unreviewed_none": "Not yet reviewed",
           "live_start": "Start live face", "live_wait": "Connecting", "live_end": "End live face", "live_dot": "Live",
           "tap": "Tap for sound", "mic": "Hold to speak", "sound_on": "Sound on", "sound_off": "Sound off",
           "voice_on": "Voice on", "voice_off": "Voice off", "ai": "AI agent, not a person", "person": "Talk to a person",
           "person_q": "I want to talk to a person.", "intro": "Before we start: I'm an AI agent, not a person.",
           "keep": "Questions are kept {d} days, then deleted. Emails and phone numbers are hidden before anything is saved.",
           "keep_demo": "This is a demo: what you type can be read by anyone looking at it, for {d} days. Emails and phone numbers are hidden.",
           "note_live": "Live video. Hold the microphone to speak, or type.",
           "note_live_nomic": "Live video. Type your question.",
           "note_ended": "The live session ended. Start it again any time.",
           "note_fail": "The live video couldn't connect from here. You can keep chatting below.",
           "mic_ask": "Allow the microphone, then hold the button again.", "mic_ready": "Microphone ready. Hold the button while you speak.",
           "mic_denied": "No microphone access. Type your question instead.", "listening": "Listening. Let go to send.",
           "mic_short": "Hold the button a little longer while you speak.", "hearing": "Working out what you said",
           "writing": "Checking", "slow": "That answer took too long. Ask again in a moment."},
    "fr": {"ph": "Posez une question à {n}", "ask": "Demander", "approved": "Approuvé par {b}", "foot": "Réponses approuvées par {e}",
           "foot_none": "Chaque réponse a été approuvée avant sa mise en ligne", "ver": "version {v}", "preview": "Aperçu : sujets approuvés, pas encore publiés",
           "unreviewed": "Pas encore révisé par {e}", "unreviewed_none": "Pas encore révisé",
           "live_start": "Lancer le visage en direct", "live_wait": "Connexion", "live_end": "Arrêter le direct", "live_dot": "En direct",
           "tap": "Touchez pour le son", "mic": "Maintenez pour parler", "sound_on": "Son activé", "sound_off": "Son coupé",
           "voice_on": "Voix activée", "voice_off": "Voix coupée", "ai": "Agent d'IA, pas une personne", "person": "Parler à une personne",
           "person_q": "Je veux parler à une personne.", "intro": "Avant de commencer : je suis un agent d'IA, pas une personne.",
           "keep": "Les questions sont gardées {d} jours, puis supprimées. Les courriels et les numéros de téléphone sont masqués avant l'enregistrement.",
           "keep_demo": "Ceci est une démo : ce que vous écrivez peut être lu par quiconque la regarde, pendant {d} jours. Les courriels et les numéros de téléphone sont masqués.",
           "note_live": "Vidéo en direct. Maintenez le micro pour parler, ou écrivez.",
           "note_live_nomic": "Vidéo en direct. Écrivez votre question.",
           "note_ended": "La session en direct est terminée. Relancez-la quand vous voulez.",
           "note_fail": "La vidéo en direct n'a pas pu se connecter d'ici. Vous pouvez continuer ci-dessous.",
           "mic_ask": "Autorisez le micro, puis maintenez le bouton de nouveau.", "mic_ready": "Micro prêt. Maintenez le bouton pendant que vous parlez.",
           "mic_denied": "Pas d'accès au micro. Écrivez plutôt votre question.", "listening": "J'écoute. Relâchez pour envoyer.",
           "mic_short": "Maintenez le bouton un peu plus longtemps en parlant.", "hearing": "Je déchiffre ce que vous avez dit",
           "writing": "Je vérifie", "slow": "Cette réponse a pris trop de temps. Redemandez dans un instant."},
}


class Chat(ChatTemplate):
    """Talking to an agent (public page, the editor's Try tab, presenter mode). setup() with the agent's view, then
    people type or tap a suggested question; the face thinks, answers aloud if Voice is on, and the reply joins the
    conversation.

    Live face: when the view says the agent's photo-real face is available, a still of it replaces the drawn face
    and "Start live face" opens live video from the studio PC (theme/assets/as-live.js). While it's on, the server
    has the video speak every reply (reply["face"] == "live") and the microphone button sends hold-to-speak clips.
    If the session ends or can't start, the chat carries on with text exactly as before."""

    def __init__(self, **properties):
        self._view: dict = {}
        self._ref, self._mode, self._lang, self._voice = "", "live", "en", False
        self._strict = False
        self._told = False          # said aloud once that it is an AI
        self._msgs: list = []
        self._live = "off"          # off | connecting | on
        self._photo = False         # this agent has a photo face that is available right now
        self._note = ""             # key of the line under the question box
        self._link = link.NULL
        super().__init__(**properties)
        self.typing.visible = False
        self.voice_btn.visible = engine.speech_ok()
        self._voice = bool(state.store_get("as.voice", False)) and engine.speech_ok()
        self.suggest_panel.add_event_handler("x-ask", self._suggested)
        state.live(self.live_note)
        self._show_tools()

    def setup(self, view, ref, mode="live", lang=None, strict=False):
        self._live_end(quiet=True)
        self._view, self._ref, self._mode, self._strict = view or {}, ref, mode, bool(strict)
        nav = str(window.navigator.language or "en")[:2]
        self._lang = lang or (state.store_get("as.lang", None) or ("fr" if nav == "fr" else "en"))
        self.face.face = self._view.get("face") or {}
        self.name_label.text = self._view.get("name") or "Agent"
        lv = self._view.get("live") or {}
        self._photo = bool(lv.get("photo") and lv.get("on") and link.ok())
        if self._photo:
            poster = anvil.js.get_dom_node(self.live_poster)
            poster.setAttribute("src", lv.get("poster") or "")
            poster.setAttribute("alt", "%s, a photo-real face" % (self._view.get("name") or "The agent"))
        self._note = ""
        self._told = False
        self._msgs = []
        greet = self._view.get("greeting_" + self._lang) or self._view.get("greeting_en") or ""
        if greet:
            self._msgs.append({"who": "agent", "text": greet, "by": ""})
        self._redraw()

    # ---- language and voice
    def lang_click(self, event):
        self._lang = event.currentTarget.getAttribute("data-lang")
        state.store_set("as.lang", self._lang)
        self._redraw(keep=True)

    def voice_click(self, event):
        self._voice = not self._voice
        if self._live == "on":           # live: the switch is the video's sound, for this session only
            self._link.mute(not self._voice)
            if self._voice:
                self.live_tap.visible = False
                self._link.unmute()
        else:
            state.store_set("as.voice", self._voice)
            if not self._voice:
                self.face.stop()
        self._show_tools()

    def _show_tools(self):
        L = UI_TEXT[self._lang]
        on, busy = self._live == "on", self._live == "connecting"
        self.lang_en.classes["on"] = self._lang == "en"
        self.lang_fr.classes["on"] = self._lang == "fr"
        if on:
            label = L["sound_on"] if self._voice else L["sound_off"]
        else:
            label = L["voice_on"] if self._voice else L["voice_off"]
        anvil.js.get_dom_node(self.voice_text).textContent = label
        anvil.js.get_dom_node(self.voice_btn).setAttribute("aria-pressed", "true" if self._voice else "false")
        self.voice_btn.classes["on"] = self._voice
        self.voice_btn.visible = on or engine.speech_ok()
        # the live face
        self.box.classes["has-photo"] = self._photo
        # a photo face while the studio PC is away: the drawn-face slot shows the still photo, as big
        self.box.classes["has-still"] = not self._photo and bool((self._view.get("face") or {}).get("photo"))
        self.box.classes["is-live"] = on
        self.box.classes["is-connecting"] = busy
        self.drawn.visible = not self._photo
        self.live_box.visible = self._photo
        self.live_btn.visible = self._photo
        self.live_btn.classes["on"] = on
        self.live_wait.visible = busy
        self.live_dot.visible = on
        if not on:
            self.live_tap.visible = False
        anvil.js.get_dom_node(self.live_dot).textContent = L["live_dot"]
        anvil.js.get_dom_node(self.live_tap_text).textContent = L["tap"]
        anvil.js.get_dom_node(self.live_text).textContent = L["live_end"] if on else L["live_wait"] if busy else L["live_start"]
        btn = anvil.js.get_dom_node(self.live_btn)
        btn.setAttribute("aria-pressed", "true" if on else "false")
        setattr(btn, "disabled", busy)
        mic = on and link.mic_ok()
        self.mic_btn.visible = mic
        self.ask_row.classes["with-mic"] = mic
        anvil.js.get_dom_node(self.mic_btn).setAttribute("aria-label", L["mic"])
        anvil.js.get_dom_node(self.mic_btn).setAttribute("title", L["mic"])
        self.live_note.text = L.get(self._note, "") if self._note else ""
        self.live_note.visible = bool(self._note)

    def _say_note(self, key):
        self._note = key
        self._show_tools()

    def _redraw(self, keep=False):
        v, L = self._view, UI_TEXT[self._lang]
        self.tagline_label.text = v.get("tagline_" + self._lang) or v.get("tagline_en") or ""
        self.ask_box.placeholder = L["ph"].format(n=v.get("name") or "the agent")
        self.ask_button.text = L["ask"]
        anvil.js.get_dom_node(self.ai_text).textContent = L["ai"]
        anvil.js.get_dom_node(self.person_btn).textContent = L["person"]
        self.keep_note.visible = self._mode != "preview" and bool(v.get("keep_days"))
        self.keep_note.text = L["keep_demo" if v.get("demo") else "keep"].format(d=v.get("keep_days"))
        self.suggest_panel.items = [{"text": q} for q in (v.get("suggest_" + self._lang) or [])[:4]]
        if self._mode == "preview":
            self.foot.text = L["preview"]
        else:
            e = v.get("expert_name")
            line = L["foot"].format(e=e) if e else L["foot_none"]
            if v.get("version"):
                line += " · " + L["ver"].format(v=v.get("version"))
            self.foot.text = line
        if keep and len(self._msgs) == 1 and self._msgs[0]["who"] == "agent":  # only the greeting so far: re-greet
            self._msgs[0]["text"] = v.get("greeting_" + self._lang) or self._msgs[0]["text"]
        self.msg_panel.items = self._msgs
        self._show_tools()

    # ---- the live face
    def live_click(self, event):
        if self._live == "on":
            self._live_end()
            self._say_note("")
        elif self._live == "off" and self._photo:
            self._live_start()

    def _live_start(self):
        self._link = link.make(anvil.js.get_dom_node(self.live_video), self._live_state)
        self._link.prime()               # still inside the click: the video may then play with sound
        self._live = "connecting"
        self._note = ""
        self._show_tools()
        problem, sound = "", True
        try:
            r = anvil.server.call_s("live_begin", self._ref, self._mode)
            if r.get("ok"):
                offer = self._link.offer(r["ice"])
                r = anvil.server.call_s("live_connect", self._ref, self._mode, offer, self._lang)
            if r.get("ok"):
                sound = bool(self._link.accept(r["sdp"]))
            else:
                problem = r.get("error") or "x"
        except Exception as e:   # the browser couldn't connect (blocked network, timeout) or the call failed
            print("live face: couldn't connect: %r" % e)
            problem = "x"
        if self._live != "connecting":   # ended meanwhile (the page was left)
            return
        if problem:
            self._live_end(quiet=True)
            if problem != "x":
                state.toast(problem, "error")
            self._say_note("" if problem != "x" else "note_fail")
            return
        self._live = "on"
        self._voice = sound
        self.live_tap.visible = not sound
        self._link.bindTalk(anvil.js.get_dom_node(self.mic_btn), self._talk)
        self._say_note("note_live" if link.mic_ok() else "note_live_nomic")
        try:
            if not anvil.server.call_s("live_greet", self._lang).get("ok"):
                self._live_lost()
        except Exception:
            self._live_lost()

    def live_tap_click(self, event):
        self.live_tap.visible = False
        self._voice = True
        self._link.unmute()
        self._show_tools()

    def _live_state(self, what):
        if what == "ended" and self._live == "on":
            self._live_lost()

    def _live_lost(self):
        """The session ended on its own (time limit, the PC went away, the network dropped)."""
        self._live_end(quiet=True)
        self._say_note("note_ended")

    def _live_end(self, quiet=False):
        was = self._live
        self._live = "off"
        if self._link:
            self._link.close()
            self._link = link.NULL
        self._voice = bool(state.store_get("as.voice", False)) and engine.speech_ok()
        if was == "on" and not quiet:
            try:
                anvil.server.call_s("live_end")
            except Exception:
                pass
        self._show_tools()

    @handle("", "hide")
    def form_hide(self, **event_args):
        if self._live != "off":
            was = self._live
            self._live_end(quiet=True)
            if was == "on":
                try:
                    anvil.server.call_s("live_end")
                except Exception:
                    pass

    def _talk(self, kind, blob=None, ms=0):
        """Hold-to-speak, as the engine reports it."""
        if self._live != "on":
            return
        if kind == "clip":
            self._hear(blob)
        else:
            key = {"ask": "mic_ask", "ready": "mic_ready", "denied": "mic_denied", "start": "listening",
                   "short": "mic_short"}.get(kind, "")
            self._say_note(key)

    def _hear(self, blob):
        self._say_note("hearing")
        self._busy(True)
        try:
            r = anvil.server.call_s("live_hear", link.media(blob), self._lang)
        except Exception:
            r = {"ok": False, "error": "Something went wrong. Try again, or type your question."}
        finally:
            self._busy(False)
        if not r.get("ok"):
            if r.get("lost"):
                self._live_lost()
            else:
                self._say_note("note_live")
            state.toast(r.get("error") or "Something went wrong.", "error")
            return
        self._say_note("note_live")
        self._msgs.append({"who": "me", "text": r["heard"], "by": ""})
        self._reply(r["reply"], r["heard"])

    # ---- asking
    def person_click(self, event):
        """The way to a person: the same question anybody could type, so the server decides what is said."""
        if self.ask_button.enabled:
            self.ask_box.text = UI_TEXT[self._lang]["person_q"]
            self._ask()

    def _suggested(self, text, **event_args):
        self.ask_box.text = text
        self._ask()

    @handle("ask_box", "pressed_enter")
    def ask_box_pressed_enter(self, **event_args):
        self._ask()

    @handle("ask_button", "click")
    def ask_button_click(self, **event_args):
        self._ask()

    def ask(self, text, lang=None):
        """Ask from code (the landing page, presenter mode, tests); lang switches the language first."""
        if lang in ("en", "fr") and lang != self._lang:
            self.set_lang(lang)
        self.ask_box.text = text
        self._ask()

    def set_lang(self, lang):
        self._lang = lang if lang in ("en", "fr") else "en"
        state.store_set("as.lang", self._lang)
        self._redraw(keep=True)

    def voice_on(self):
        return self._voice

    def set_voice(self, on):
        if bool(on) != self._voice and (engine.speech_ok() or self._live == "on"):
            self.voice_click(None)

    def live_on(self):
        return self._live == "on"

    def _busy(self, on):
        self.typing.visible = on
        self.ask_button.enabled = not on
        setattr(anvil.js.get_dom_node(self.mic_btn), "disabled", bool(on))
        self.face.think(on)
        if on:
            self._scroll()

    def _ask(self):
        q = (self.ask_box.text or "").strip()
        if len(q) < 2:
            state.focus(self.ask_box)
            return
        self.ask_box.text = ""
        self._msgs.append({"who": "me", "text": q, "by": ""})
        self.msg_panel.items = self._msgs
        self._busy(True)
        try:
            r = anvil.server.call_s("talk_ask", self._ref, q, self._lang, self._mode, self._strict)
        finally:
            self._busy(False)
        if not r.get("ok"):
            self._msgs.append({"who": "agent", "text": r.get("error") or "Something went wrong.", "by": "", "kind": "error"})
            self.msg_panel.items = self._msgs
            self._scroll()
        else:
            self._reply(r["reply"], q)

    def _reply(self, rep, question=""):
        """Show a reply, and have a face say it: the live video already is (the server asked the studio PC), else
        the drawn face lip-syncs it (and reads it aloud with Voice on)."""
        if rep.get("kind") == "pending":
            rep = self._wait_more(rep)
        L = UI_TEXT[str(rep.get("lang")) if rep.get("lang") in ("en", "fr") else self._lang]
        if rep.get("kind") == "generated":
            e = self._view.get("expert_name")
            by = L["unreviewed"].format(e=e) if e else L["unreviewed_none"]
        else:
            by = L["approved"].format(b=rep["by"]) if rep.get("by") else ""
        self._msgs.append({"who": "agent", "text": rep["text"], "by": by, "kind": rep.get("kind", ""),
                           "why": rep.get("why"), "lang": rep.get("lang") or self._lang, "person": rep.get("person"),
                           "urgent": rep.get("sub") == "urgent" or bool(rep.get("urgent")),
                           "proof": rep.get("proof")})
        if rep.get("face") == "lost" and self._live == "on":
            self._live_lost()
        if rep.get("face") != "live":
            lang = rep.get("lang") or self._lang
            aloud = engine.say_as(rep["text"], lang, self._view.get("say_as"))
            if self._voice and not self._told:
                aloud, self._told = UI_TEXT["fr" if lang == "fr" else "en"]["intro"] + " " + aloud, True
            self.face.say(rep["text"], lang, self._voice, aloud)
        self.msg_panel.items = self._msgs
        self._scroll()
        self.raise_event("asked", reply=dict(rep, asked=question))

    MORE_TRIES = 8          # each talk_more call waits up to ~18 s on the studio PC: about 2 minutes in all

    def _wait_more(self, rep: dict) -> dict:
        """The studio PC is still writing (a tool, a slow model): show what it has said so far and collect the rest,
        so the words in the chat keep up with what the live face is saying."""
        L = UI_TEXT[str(rep.get("lang")) if rep.get("lang") in ("en", "fr") else self._lang]
        msg = {"who": "agent", "text": rep.get("text") or L["writing"] + "…", "by": "", "kind": "pending",
               "why": None, "lang": rep.get("lang") or self._lang}
        self._msgs.append(msg)
        self.msg_panel.items = self._msgs
        self._busy(True)
        try:
            for _ in range(self.MORE_TRIES):
                r: dict = {"ok": False}
                try:
                    r = anvil.server.call_s("talk_more", rep.get("job"))
                except Exception:
                    pass
                if not r.get("ok"):
                    break
                rep = dict(r["reply"])
                if rep.get("kind") != "pending":
                    break
                if rep.get("text") and rep["text"] != msg["text"]:
                    msg["text"] = rep["text"]
                    self.msg_panel.items = self._msgs
                    self._scroll()
        finally:
            self._busy(False)
            self._msgs.remove(msg)
        if rep.get("kind") == "pending" or not rep.get("text"):
            return {"who": "agent", "text": L["slow"], "by": "", "kind": "error", "lang": rep.get("lang") or self._lang,
                    "face": rep.get("face")}
        return rep

    def _scroll(self):
        node = anvil.js.get_dom_node(self.log)
        node.scrollTop = node.scrollHeight
