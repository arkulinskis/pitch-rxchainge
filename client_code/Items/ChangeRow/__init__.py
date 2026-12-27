from anvil import *

from ._anvil_designer import ChangeRowTemplate

KIND = {"added": ("New", "badge-good"), "removed": ("Gone", "badge-bad"), "changed": ("Reworded", "badge-brand"),
        "about": ("Agent", "badge-brand"), "withdrawn": ("Stays silent", "badge-bad"), "expired": ("Stays silent", "badge-warn"),
        "blocked": ("Blocked", "badge-bad"), "unapproved": ("Stays silent", "badge-bad")}
WHY = {"blocked": "The compliance reviewer blocked these words.", "withdrawn": "An approver withdrew these words.", "expired": "Past its check date. Approve it again and it speaks."}


class ChangeRow(ChangeRowTemplate):
    """One difference between two versions. item = {kind, title, fields}, or a silent answer {title, reason}."""

    def __init__(self, **properties):
        super().__init__(**properties)
        k = self.item.get("kind") or self.item.get("reason")
        text, role = KIND.get(k, KIND["changed"])
        self.kind.text, self.kind.role = text, ["badge", role]
        if self.item.get("reason"):
            self.field_panel.items = [{"label": "", "parts": [{"t": WHY.get(k, "No approval on record."), "k": "same"}]}]
        else:
            self.field_panel.items = self.item["fields"]
