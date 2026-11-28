"""Python side of the live-face engine (theme/assets/as-live.js): the photo-real video from the studio PC and the
hold-to-speak recorder. Components/Chat is the only user.

    live.ok()                  True if this browser can show live video (WebRTC)
    live.mic_ok()              True if it can also record hold-to-speak clips
    live.make(video, on_state) a link: .prime() .offer(ice) -> sdp .accept(sdp) -> sound on? .unmute() .mute(on)
                               .bindTalk(button, callback) .close(); on_state("ended") when the call drops
    live.media(blob)           a recorded clip as Anvil Media, ready for a server call
    live.NULL                  a typed "nothing" for attributes that will later hold a link
"""
import anvil.js
from anvil.js import window

NULL = window.Function("return null")()


def _engine():
    return window.AS


def ok():
    return bool(_engine().liveOK())


def mic_ok():
    return bool(_engine().micOK())


def make(video, on_state):
    return _engine().Live(video, on_state)


def media(blob):
    return anvil.js.to_media(blob, name="question")
