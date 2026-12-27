# Agent Studio

Turn one expert's knowledge into a talking agent with a face that answers in English and French, and only ever says
what that expert approved. Producers build the agent (face, voice, sources, topics); the invited expert approves each
answer; a published version gets a public page anyone can talk to. Built on [Anvil](https://anvil.works) as native
Anvil Forms (Python + HTML templates, a layout, custom components, RepeatingPanels).

Made as a working prototype of the "Agent Studio" feature Addanapp pitched (agent builder with expert approval). The
demo content is three invented guides to Montréal restaurants; the studio works the same for any subject.

- **App repo:** github.com/arkulinskis/pitch-rxchainge (branch `master`). Anvil pulls `master`.
- **Live:** not published yet

## What it does

**Visitors**
- Landing page with a live demo face that asks and answers its own sample questions (English, then French) with the
  expert's "Approved by" stamp; pick between three demo guides.
- Public agent page `#talk/<slug>`: the agent's live face (blinks, glances at the pointer, lip-syncs), English /
  Français switch, optional voice (the browser's own speech), suggested questions, the conversation, and who approved
  the answers. Unknown questions get "I don't know yet, passed on to <expert>"; refused subjects get a polite no.
- **Live face** (2026-11-28): on agents with a photo-real face, while the studio PC is online, the talk page shows a
  still of that face and **Start live face**. It opens live video (WebRTC, about 2 s): the face says the approved
  greeting and then every reply out loud, lips in sync, in English or French. **Hold to speak** (or tap, speak, tap)
  asks a question by voice; typing still works. Sound switch, a Live badge, **End live face**; the session also ends
  when the tab closes, after 2.5 minutes of quiet or after 10 minutes. With the PC off, the page is exactly as before
  (drawn face). Works on the public page, in Try it and in presenter mode. How it's wired: [pc/README.md](pc/README.md).
- **"Why this answer?"** under every agent reply (EN/FR): the matched approved topic, who approved it and when, the
  version it answers from (or "preview"), the sources it was drafted from, and the match strength with the shared
  words; refusals name the refused-subject rule, unknowns say they were logged for the expert.
- **Presenter mode** `#demo/<slug>` (2026-11-20): a scripted walk-through for showing the app to someone. Pick a demo
  guide; a step card (Say / Do / the scripted question) beside the live chat; "Run this step" asks it in the step's
  language; Back / Next / arrow keys; steps: meet the guide, approved answer + receipt, French, refused subject,
  unknown question logged as a gap, behind the scenes. Questions are checked server-side against the live version
  (Talk.get_demo_script), so each step gets the reply it promises. Linked from the landing page and the studio.

- **The record of one answer** `#proof/<slug>/<version>/<fingerprint>` (2026-12-26): opened from the answer itself (talk page,
  website button, landing). Words, source, approver, version, date, and whether it still stands. Sealed download;
  `#check` says whether a file is unchanged. Withdrawn or blocked words are not repeated there.
- **AI label and a way to a person**: always visible, said aloud once. Urgent words, or asking for a person, give the
  owner's contact (or say that nobody is there) instead of an answer. Questions are kept for a limited time, with
  emails and phone numbers hidden before saving.
- **Results page** `#results/<token>` for a sponsor: totals only, small counts hidden, print and CSV.

**Producers (signed in)**
- **Studio** (`#studio`): my agents, agents I review as the invited expert, and the three demo agents (look-only,
  with "Make my own copy"). New agent from a template (its face, sources and topics come along as drafts) or blank.
- **Agent editor** (`#agent/<id>/<tab>`):
  - *Overview*: identity (name, subject, tagline and greeting in English | French side by side, tone), "Getting it
    live" checklist with progress, the expert (invite / change / remove by email), questions asked and unanswered.
  - *Face & voice*: the avatar studio. Live preview, skin, hair style and colour, eyes, brows, glasses, accessory,
    top, background, Shuffle, voice speed and pitch, "Say hello" / "Dis bonjour", undo, save.
    **Photo-real live face**: choose a photo face (Mireille for now) or "Drawn face only", with a line saying
    whether the studio PC has it ready; applies on save, no publish needed.
  - *Knowledge*: sources (paste or upload .txt/.md; language detected), scope in both languages, refused subjects.
    **When no approved answer fits**: "Say so and pass the question on" (default) or "Answer from approved material,
    then review" (gap answers: an AI model phrases a reply from the approved answers and sources only, the visitor
    sees "Not yet reviewed", and the question stays open in Topics with what was said).
  - **The approval line** (2026-12-25, top of *Topics* and, with a labelled example, on the landing page): a 3D view
    (`theme/assets/as-nd.js`, Components/Path) with one card per topic at the station where it really is (drafts, at the
    gate, approved, live, paused) plus the sources and the unanswered questions. Every station is also a button that
    filters the list. "Follow a question" sends a typed question down the line to what a visitor would hear.
  - *Topics*: every question + answer in both languages with its status (draft, in review, changes asked, approved),
    filter, the topic editor (EN | FR columns, "Draft from sources" per language naming the sources used, keywords,
    save, send for review, approve, ask for changes with a note, delete), and **"Asked, not answered"**: questions grouped
    by shared words, English and French together; untick, "Write one answer", and it says how many it covers. The
    owner picks how long questions are kept. **Interview** `#interview/<id>`: one question at a time, spoken or typed;
    every answer is a draft.
  - *Try it*: the chat answering from the topics approved right now (before publishing), and which topic matched.
  - *Tests* (2026-12-25): questions the agent must get right (answered by this topic, declined, or "I don't know"). They
    run against the live version and against what Publish would make live; a broken one stops the publish until the
    owner presses "Publish anyway". Can be filled from what people really asked. **Trick questions**: 50 in English
    and French, asked of the live and the next version, with a sealed report (one run free).
  - *Trust* (2026-11-20): **coverage** (share of public questions answered with a verdict: under 10% unanswered good,
    over 20% gaps; unanswered EN vs FR; topics missing French; approved but unpublished; waiting for the expert) and
    **the record of one answer** in full (every signature, version and source, sealed download); the **audit trail** (every create, edit, back-to-draft, send, approve, changes asked + note, delete, source
    added/removed, expert change, publish, rollback, offline; who and when; filter; Show all; Download CSV).
    The topic editor shows that topic's own history.
  - *Publish*: live version + link, publish (first shows what visitors will hear differently, word by word, and the
    test result), version history with "Make live", "What changed between two versions", an approval report per version
    (paid), the agent **on your own website** (paid; one script line, `theme/assets/as-widget.js`, only on the websites
    listed; own colour, text only), the **results page for a sponsor** (paid), take offline.
- **Review** (`#review`): the expert's queue, English and French side by side, approve or ask for changes in place.

**Rules that keep the expert in charge**
- Only approved topics reach the public agent, and only from a published version (a frozen snapshot).
- Editing an approved answer sends it back to draft. Approval needs both languages, and it counts for the exact words
  the approver was shown (a fingerprint; `server_code/Guard.py`, table `signoffs`).
- Every public path (talk page, website widget, landing) goes through `Guard.speakable`: withdrawn answers, answers past
  their "check again by" date and anything never approved stay silent, also after a rollback.
- With a second approver, an answer needs both approvals. The second approver reads everything, can't edit or publish.
- A **compliance reviewer** (paid) can comment and block exact words, for the next version or at once. They can't approve,
  edit or publish, and only they can lift a block (`server_code/Compliance.py`).
- Once an expert is invited, only they can approve; with no expert the owner approves, marked "owner, no expert yet".
- Experts edit and approve but can't publish or delete; viewers (demo agents) only look.
- The live face only ever speaks what the server sends it: approved words, or (if the owner switched gap answers on)
  a reply marked "Not yet reviewed". Approved answers always come first and never go to an AI model. Demo guides fill
  gaps only if an admin allows it (Admin > Live face); presenter mode never does.

**Admins**: *Admin > Live face* shows the studio PC (online, faces ready, seats in use, speech-to-text, AI key), whether
the Cloudflare relay is set up, and the demo-guides gap switch.

**The brain** (`server_code/Engine.py`, no AI service, no key): language guess, accent-free tokens with EN+FR stop
words and a small stemmer, topic matching by weighted word overlap, refused-subject check, greeting detection, and
drafting by picking the source sentences that fit the question in the agent's tone.

**Admin**: the template's overview (people, agents made by people, feedback), users, demo data on/off.

**Paid part** (`server_code/lifetime_config.py`, off until a Stripe key is set): one complete agent is free; $149 once
adds more agents, the website widget, a second approver and approval reports.

## Setting it up in Anvil (once)

1. Anvil editor: **Create app → Clone from GitHub**, paste `https://github.com/arkulinskis/pitch-rxchainge`.
2. Check the **Users** service (email + password, Continue with Google, sign-up on).
3. Accept the **Schema Mismatch** alert with **"The schema of the source code is correct"**.
4. **App Secrets**: create `admin_emails` = your email (never written in the code). Run it, sign in with **Continue with
   Google** using that email (it becomes the admin), then **Publish**.
5. Admin status report (users, rows, errors): `/_/api/admin/status` while signed in as an admin.

<!-- libraries:start -->
## Libraries and outside services

What this project uses besides its own code. Generated by `APP_MAKER/tools/libraries.py`; to change it, edit `APP_MAKER/libraries/catalog.py` and re-run the script.

| Name | How it gets in | Used here for |
|---|---|---|
| [Nominatim](https://nominatim.org) | Outside web service | OpenStreetMap's address search: turns an address into a map position, and back. |
| [faster-whisper](https://github.com/SYSTRAN/faster-whisper) | Python package | hold-to-speak: the studio PC (pc/bridge.py) turns a visitor's voice clip into text, in English or French |
| [Cloudflare Realtime TURN](https://developers.cloudflare.com/realtime/turn/) | Outside web service | gets the live face's video from the studio PC to visitors on strict networks (server_code/LiveFace.py) |
| [Google Fonts](https://fonts.google.com) | Loaded from a CDN | Figtree, Newsreader |
| [PyAV](https://pyav.basswood-io.com) | Python package | video frames of the face (and of the stand-in test card) for aiortc, on the studio PC |
| [aiortc](https://github.com/aiortc/aiortc) | Python package | the studio PC (pc/bridge.py) sends the photo-real face's video and voice to each visitor's browser |
| [NumPy](https://numpy.org) | Python package | the stand-in test face's video frames (pc/bridge.py --fake) |

**Built into the browser:** Speech synthesis, Camera, microphone and screen, MediaRecorder, WebRTC, localStorage, Clipboard.

**Anvil platform:** Anvil, Anvil Data Tables, Anvil JS bridge (anvil.js), Anvil Secrets, Anvil Users, Anvil Email, Anvil Google service, Anvil HTTP, Anvil timezones (anvil.tz), Anvil Media.

**Build and test tools (not shipped):** Anvil Uplink (the studio PC's bridge (pc/bridge.py) joins the app with it: the server hands a visitor's video offer, the words to speak and voice clips to the PC in one call each), axe-core, Node.js, Headless Chrome (DevTools Protocol), PyYAML.

<!-- libraries:end -->

## Working on it

See `.claude/skills/pitchrxchainge/SKILL.md`. In short:

```
python tools/check.py                    # Anvil's validator, JS syntax, asset hashes, server tests -> ALL CHECKS PASSED
python -I tools/ui_test.py               # the real app in the Anvil App Server (Docker) driven by headless Chrome
python -I tools/ui_test.py --shots DIR   # + screenshots of every page (desktop/phone, light/dark, guest/member)
git push origin master                   # deploy
```

## Project layout

```
client_code/    startup.py, router.py, state.py, auth.py, legal.py, face.py (face engine wrapper)
                Layouts/Shell; Pages/ Landing Studio Agent Review Talk Auth Profile Admin
                Tabs/ Overview Look Knowledge Topics Try Publish (the editor's tabs)
                Components/ Face Chat HeroDemo; Items/ AgentCard TemplateCard TopicRow GapRow SourceRow RefuseChip
                Pick CheckStep VersionRow ReviewRow Message Suggest GuidePick GuideCard (+ NavLink FeedbackRow UserRow)
                Dialogs/ NewAgent TopicEditor AddSource ExpertDialog PublishDialog
server_code/    Agents.py (studio, editor data, roles), Topics.py (topics, review, sources, gaps), Versions.py
                (publish, rollback), Talk.py (public page, answering), Engine.py (matching + drafting),
                DemoContent.py (the three guides = templates), DemoData.py, + template modules
theme/assets/   as-face.js (the face engine), app.css, icons.css (generated), app-kit.js, theme.css, icon.svg + PNGs
tools/          check.py, assets.py, ui_test.py + ui/ (flow, phone, admin, a11y, design, seed), testing/test_server.py
```
