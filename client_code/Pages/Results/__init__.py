from anvil import *
import anvil.js
import anvil.media
import anvil.server
from anvil.js import window

from ._anvil_designer import ResultsTemplate
from ... import state

HOW = {"answered": "Answered with approved words", "person": "Sent to a person", "declined": "Declined: off limits", "open": "No approved answer yet"}
LANG = {"en": "English", "fr": "French"}
WHERE = {"page": "On the agent's own page", "widget": "On the website"}
PERIOD = {"month": "This month so far", "last": "Last month", "all": "All time"}


class Results(ResultsTemplate):
    """#results/<token>: totals for the sponsor. Nothing anybody typed is on it."""

    def __init__(self, args=(), **properties):
        super().__init__(**properties)
        self.token = args[0] if args else ""
        self.data: dict = {}
        self._load("all" if self.token == "example" else "month")

    def _load(self, period):
        r = anvil.server.call("get_results", self.token, period)
        ok = bool(r.get("ok"))
        self.main.visible, self.missing.visible = ok, not ok
        if not ok:
            self.missing_text.text = r.get("error")
            return
        d = self.data = r["results"]
        self.title.text = "%s: results" % d["name"]
        state.heading(self.title, 1)
        window.document.title = "%s: results · Agent Studio" % d["name"]
        self.period_seg.visible = not d["example"]
        for p in PERIOD:
            getattr(self, "p_" + p).classes["on"] = p == period
        self.sub.text = "%s%s, made %s" % (d["title"] + ". " if d["title"] and not d["example"] else "", "Invented numbers to show the page" if d["example"] else PERIOD[period], state.short_date(d["made"]) + " " + d["made"][:4])
        enough = d["n"] is not None
        self.body.visible, self.few.visible = enough, not enough
        self.few.text = "Fewer than %d questions in this period. Too few to show without pointing at single people." % d["min"]
        self.csv_button.enabled = enough
        self.note.text = ("Counts under %d are hidden, and sometimes one more, so nobody can be worked out from the totals. Questions people typed are never shown here. "
                          "“Answered” means the visitor heard words the expert approved. It doesn't measure whether that helped them." % d["min"])
        if not enough:
            return
        self.n_all.text = str(d["n"])
        self.n_rate.text = "%d%%" % d["rate"] if d["rate"] is not None else "Hidden"
        top = max([c["n"] or 0 for c in d["topics"]] or [1]) or 1
        self.how_panel.items = self._bars(d["how"], HOW, d["n"])
        self.lang_panel.items = self._bars(d["langs"], LANG, d["n"])
        self.where_panel.items = self._bars(d["where"], WHERE, d["n"])
        self.topic_panel.items = [{"label": c["label"], "n": c["n"], "of": top, "min": d["min"]} for c in d["topics"]]
        k = d["small_topics"]
        self.small_topics.visible = bool(k)
        self.small_topics.text = "%s not listed: asked too rarely." % state.plural(k, "topic")

    def _bars(self, cells, names, total):
        return [{"label": names[c["key"]], "n": c["n"], "of": total, "min": self.data["min"]} for c in cells]

    def period_click(self, event):
        self._load(event.currentTarget.getAttribute("data-p"))

    @handle("print_button", "click")
    def print_button_click(self, **event_args):
        window.print()

    @handle("csv_button", "click")
    def csv_button_click(self, **event_args):
        d = self.data
        hid = "fewer than %d or hidden" % d["min"]
        rows = [("Group", "What", "Count"), ("All", "Questions asked", d["n"])]
        for name, cells, names in (("What happened", d["how"], HOW), ("Language", d["langs"], LANG), ("Where", d["where"], WHERE)):
            rows += [(name, names[c["key"]], hid if c["n"] is None else c["n"]) for c in cells]
        rows += [("Topic", c["label"], c["n"]) for c in d["topics"]]

        def cell(v):
            v = str(v)
            v = "'" + v if v[:1] in "=+-@" else v           # a spreadsheet must not run a question as a formula
            return '"%s"' % v.replace('"', '""')
        text = "\ufeff" + "\r\n".join(",".join(cell(x) for x in r) for r in rows) + "\r\n"
        anvil.media.download(BlobMedia("text/csv", text.encode("utf-8"), name="results-%s.csv" % d["period"]))
