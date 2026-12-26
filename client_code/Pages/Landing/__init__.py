from anvil import *
import anvil.js
import anvil.server

from ._anvil_designer import LandingTemplate
from ... import face, state

# The app's pitch video on the Addanapp YouTube channel (APP_MAKER/youtube/manifest.json), the first frame in the Watch section.
YT_VIDEO = "anfo75-YPjk"
# The step-by-step how-to video (APP_MAKER/youtube/watch_both.py), the second frame in the Watch section.
YT_HOWTO = "eZ1saME7odU"


class Landing(LandingTemplate):
    """#landing, the front page for visitors: the live demo face, the approval line with a labelled example, the demo guides, features, FAQ.
    Static copy lives in the template; the guides come from get_landing (the live demo agents)."""

    def __init__(self, args=(), **properties):
        super().__init__(**properties)
        me = state.me()
        self.guest_cta.visible = not me
        self.member_cta.visible = bool(me)
        if me:
            state.set_attr(self.band_link, "href", "#studio")
        d = anvil.server.call("get_landing")
        guides, example = d["guides"], d["example"]
        self.line_sec.visible = bool(example)
        if example:
            anvil.js.get_dom_node(self.ex_name).textContent = example["name"]
            self.path.setup(example, rides=example["rides"])
        self.guides_panel.items = guides
        self.hero_demo.setup(guides)
        self.hero_demo.visible = bool(guides)
        self.fallback.visible = not guides
        if not guides:
            anvil.js.get_dom_node(self.fallback_face).innerHTML = face.svg({"hairStyle": "bob", "glasses": "round", "shirt": "#B0007A"})
        self.dom_nodes["yt_cover"].addEventListener("click", self._play)
        self.dom_nodes["yt_cover_howto"].addEventListener("click", self._play_howto)

    def _play(self, event):
        """Swap the pitch video's cover for YouTube's player (privacy-enhanced); nothing loads from YouTube before this click."""
        self.dom_nodes["yt_frame"].innerHTML = (
            '<iframe src="https://www.youtube-nocookie.com/embed/' + YT_VIDEO + '?autoplay=1&rel=0&playsinline=1" '
            'title="Agent Studio video" allow="autoplay; encrypted-media; picture-in-picture; fullscreen" allowfullscreen '
            'referrerpolicy="strict-origin-when-cross-origin"></iframe>')

    def _play_howto(self, event):
        """Swap the how-to video's cover for YouTube's player (privacy-enhanced); nothing loads from YouTube before this click."""
        self.dom_nodes["yt_frame_howto"].innerHTML = (
            '<iframe src="https://www.youtube-nocookie.com/embed/' + YT_HOWTO + '?autoplay=1&rel=0&playsinline=1" '
            'title="Agent Studio how-to video" allow="autoplay; encrypted-media; picture-in-picture; fullscreen" allowfullscreen '
            'referrerpolicy="strict-origin-when-cross-origin"></iframe>')
