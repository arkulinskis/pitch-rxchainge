from anvil import *
import anvil.js
import anvil.media
import anvil.server

from ._anvil_designer import ProofTemplate
from ... import router, state

T: dict = {
    "en": {"title": "The record of one answer from %s", "valid": "Still valid: %s says these words today", "older": "Approved, but %s now uses a newer version",
           "withdrawn": "No longer valid: the approval was withdrawn", "expired": "No longer valid: past its check date", "blocked": "No longer valid: it was stopped by the reviewer",
           "unapproved": "No approval on record", "offline": "%s is offline today", "ex": "Example: this agent and its expert are invented.",
           "gone": "These words aren't repeated here, because their approval no longer stands. If you relied on them, ask again.", "by": "Approved by", "on": "Approved on",
           "until": "Check again by", "none": "No end date", "ver": "Version", "pub": "%d, published %s", "src": "Sources", "team": "Written by the team, then approved", "fp": "Fingerprint of the words",
           "save": "Download the sealed record", "talk": "Talk to %s", "check": "Check a file",
           "fine": "The file carries a seal: change one letter and the check fails. The seal shows that the file came from here unchanged. It doesn't prove that the answer is true.",
           "miss": "No record here"},
    "fr": {"title": "Le dossier d'une réponse de %s", "valid": "Toujours valide : %s dit ces mots aujourd'hui", "older": "Approuvé, mais %s utilise maintenant une version plus récente",
           "withdrawn": "Plus valide : l'approbation a été retirée", "expired": "Plus valide : la date de révision est passée", "blocked": "Plus valide : arrêté par la personne responsable de la conformité",
           "unapproved": "Aucune approbation inscrite", "offline": "%s est hors ligne aujourd'hui", "ex": "Exemple : cet agent et son expert sont inventés.",
           "gone": "Ces mots ne sont pas répétés ici, parce que leur approbation ne tient plus. Si vous vous y êtes fié, posez la question de nouveau.", "by": "Approuvé par", "on": "Approuvé le",
           "until": "À revoir avant le", "none": "Sans date de fin", "ver": "Version", "pub": "%d, publiée le %s", "src": "Sources", "team": "Rédigé par l'équipe, puis approuvé", "fp": "Empreinte des mots",
           "save": "Télécharger le dossier scellé", "talk": "Parler à %s", "check": "Vérifier un fichier",
           "fine": "Le fichier porte un sceau : changez une lettre et la vérification échoue. Le sceau montre que le fichier vient d'ici, inchangé. Il ne prouve pas que la réponse est vraie.",
           "miss": "Aucun dossier ici"},
}


class Proof(ProofTemplate):
    """#proof/<slug>/<version>/<fingerprint>: what anybody who got an answer may see about it."""

    def __init__(self, args=(), **properties):
        super().__init__(**properties)
        self.args = (list(args) + ["", "", ""])[:3]
        nav = str(anvil.js.window.navigator.language or "en")[:2]
        self.lang = state.store_get("as.lang", None) or ("fr" if nav == "fr" else "en")
        L: dict = T["fr" if self.lang == "fr" else "en"]
        r = anvil.server.call("get_proof", *self.args)
        ok = bool(r.get("ok"))
        self.main.visible, self.missing.visible = ok, not ok
        text = lambda node, words: setattr(anvil.js.get_dom_node(node), "textContent", words)  # noqa: E731
        if not ok:
            text(self.missing_h, L["miss"])
            self.missing_text.text = r.get("error")
            return
        p = r["proof"]
        self.title.text = L["title"] % p["name"]
        state.heading(self.title, 1)
        line = L[p["state"]]
        self.state_line.text = line % p["name"] if "%s" in line else line
        self.state_line.role = ["rq-state", "good" if p["state"] == "valid" else "warn" if p["state"] in ("older", "offline") else "bad"]
        self.example.text, self.example.visible = L["ex"], p["demo"]
        self.words.visible, self.gone.visible = p["shown"], not p["shown"]
        self.gone.text = L["gone"]
        for k in ("q_en", "a_en", "q_fr", "a_fr"):
            getattr(self, k).text = p[{"q": "question_", "a": "answer_"}[k[0]] + k[2:]]
        by = p["approved_by"] + (", " + p["expert_title"] if p["expert_title"] else "")
        self.facts.items = [{"term": L[k], "value": v} for k, v in (
            ("by", by), ("on", p["approved_at"]), ("until", p["review_by"] or L["none"]), ("ver", L["pub"] % (p["version"], p["published"])),
            ("src", ", ".join(p["used"]) or L["team"]), ("fp", p["fp"])) if v]
        self.save_button.text = L["save"]
        self.talk_link.visible = p["live"]
        text(self.talk_text, L["talk"] % p["name"])
        state.set_attr(self.talk_link, "href", router.href("talk", p["slug"]))
        text(self.fine, L["fine"])
        text(self.check_link, L["check"])

    @handle("save_button", "click")
    def save_button_click(self, **event_args):
        r = state.call("proof_file", *(self.args + [self.lang]))
        if r:
            anvil.media.download(BlobMedia("text/html", r["html"].encode("utf-8"), name=r["name"]))
