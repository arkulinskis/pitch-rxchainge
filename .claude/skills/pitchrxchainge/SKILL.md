---
name: pitchrxchainge
description: Context, workflow and recipes for Agent Studio (folder pitch-rxchainge), the user's Anvil app built as native Anvil Forms (Python + HTML templates, a layout, custom components, RepeatingPanels). Agent Studio turns an expert's knowledge into a talking, bilingual (EN/FR) AI face that only says expert-approved answers: avatar studio, sources, drafting, expert review, versions with rollback, public chat page (demo: three Montréal restaurant guides). Prototype for Addanapp's RXCHAINGE pitch. Load this before any feature request, bug fix, restyle, content change or deploy for this app.
---

# Agent Studio: working on the app

**What it is:** a working prototype of the "Agent Studio" feature Addanapp pitched to RXCHAINGE (bMod's AI-agent
venture; deck https://claude.ai/artifact/Nwd2km6tvWECmXnV2wGvPM, feature 01). Producers make an agent (face + voice,
sources, topics in English | French), the invited expert approves every answer, the owner publishes a version, and
anyone can talk to it at `#talk/<slug>`. The user asked for the demo content to be **Montréal restaurants, not
medical** ("the concept is information through an AI face; content can be changed"). The public app never names
RXCHAINGE or bMod (no implied affiliation). Demo guides Mireille (classics), Théo (late night / budget), Margaux
(special nights) and their experts are invented; restaurants are real, described with general long-known facts only
(no prices or hours), with "check opening hours" lines.

**Where it lives:**
- Folder `C:\Users\arkvi\Documents\CLAUDE\pitch-rxchainge\` = the git clone of **github.com/arkulinskis/pitch-rxchainge**, branch `master`.
  "git" layout: the folder *is* the Anvil app. Anvil pulls master; pushing is the deploy. Live: not published yet.
- Made from `C:\Users\arkvi\Documents\CLAUDE\APP_MAKER\template-forms` (native Anvil Forms, Nov 2026). Anvil's own agent
  skills describe the same model: `client-forms`, `data-models`, `server-code`, `client-modules`, `anvil-yaml`
  (github.com/anvil-works/anvil-agent-references; see APP_MAKER/ANVIL_NOTES.md, "Native Anvil Forms").
- **README.md** lists every feature. Keep it up to date.

**What the user wants:** the "Clinical editorial" direction they chose: warm paper #F7F5F2 / white surfaces, ink
#1B1A22, deep magenta brand #B0007A (a nod to RXCHAINGE's #F300A8), teal #2E6F6A = approved; dark #121117 with brand
#F27AC4. Newsreader (display, weight 600) + Figtree (body); 12px radius, hairline borders, little shadow, 8px button
radius. The landing hero (Components/HeroDemo) is the one authored moment. Claude assumes
details and builds; Claude deploys. Mobile-first: every page must fit 390 px. Light and dark.

## Workflow for any change

1. `git pull --ff-only` (Anvil commits "Edited ..." when the user changes something in the IDE; read those commits).
2. Edit: a page's template and Python side by side (`client_code/Pages/X/form_template.html` + `__init__.py`).
3. `python tools/check.py` (no -I) -> **ALL CHECKS PASSED**: Anvil's validator (`anvil validate`, type-checks every
   template and Python file against Anvil's API), JS syntax, asset hashes (`tools/assets.py`), server tests.
   Needs the Anvil CLI once: `npm install -g @anvil-works/anvil-cli`.
4. `python -I tools/ui_test.py` (Docker Desktop running) -> **ALL UI TESTS PASSED**: the folder runs as-is in the
   open-source Anvil App Server (container `pitchrxchainge-dev`) and headless Chrome walks tools/ui/flow.js, phone.js
   (true 390 px, no sideways scroll), admin.js and a11y.js (axe-core WCAG 2.2 AA on every page, light + dark, plus
   keyboard checks). Client edits show on reload; server edits need `--restart`. `--only a11y.js` runs one script.
   `--shots DIR` = screenshots of every page, desktop + phone, light + dark, guest + member: Read them.
5. Commit only your files as arkulinskis with the Co-Authored-By line; `git push origin master`.
   New tables/columns: tell the user to accept the **Schema Mismatch** alert ("The schema of the source code is correct").

## Architecture

```
anvil.yaml                 startup: module `startup`; db_schema; services; head_html (fonts, Prepsto, theme assets with ?v=)
client_code/
  startup.py               get_me, Privacy & Terms kit, router.start()
  session_guard.py         expired server session -> quiet reload at the same address (start() first in startup.py);
                           server_code/KeepAlive.py session_ping; test: python -I tools/session_test.py
  router.py                PAGES (who may open each page), NAV (main menu), _form (page -> Form), go/href/replace
  state.py                 me(), call() (expected {"ok": False} -> toast + None), toast(), store, set_attr, dates
  auth.py                  sign in / up / reset / Continue with Google / sign out
  legal.py                 Privacy & Terms (installed from APP_MAKER/legal-kit; don't edit here)
  Layouts/Shell            header + account menu + footer + phone tab bar; slot "content"; refresh(page)
  Pages/                   Landing, Auth, Home (EXAMPLE), Profile, Admin (overview, feedback, users, demo data)
  Components/              custom components (Initials = the example); wrap any JS engine here
  Items/                   RepeatingPanel item templates: NavLink, ItemCard (EXAMPLE), FeedbackRow, UserRow
  Dialogs/                 dialog Forms for alert(): AddItem (EXAMPLE)
server_code/               common.py (C.*), Accounts, Admin, DemoData, Feedback, ExampleItems (EXAMPLE), SchemaCheck
theme/assets/              app.css (tokens + pages + the role layer), icons.css (generated), app-kit.js, theme.css
                           (loading spinner), icon.svg + PNGs (tools/make_icons.py)
tools/                     check.py, assets.py, build_icons.py, make_icons.py, ui_test.py + ui/, live/drive.mjs, testing/
```

## How things are done here

- **Page** = `client_code/Pages/X/` with `<anvil-form layout="Agent_Studio.Layouts.Shell"><anvil-block slot="content">`
  and `class X(XTemplate)` taking `args=()` (the URL parts after `#x/`). Register it in router.py: `PAGES`, `_form`,
  and `NAV` if it belongs in the menu (max 4). Add its address to tools/ui/phone.js and its journey to flow.js.
- **The layout is reused between pages** (open_form keeps the Shell when the layout matches): anything in the Shell
  that depends on the user or the page goes in `Shell.refresh(page)`.
- **Navigation** = plain `<a href="#page">`; in code `router.go("page", arg)`; build links with `router.href`.
- **Static copy** = plain HTML in the template. **Text that changes** = a `Label` (role for the look).
- **Actions** = Anvil `Button` + `@handle("name", "click")`, roles `["btn", "btn-primary", "ic-plus"]`. Button roles
  are aliases of `.ui-btn` in app.css: `btn-primary`, `btn-ghost`, `btn-danger` + `btn-solid`, `btn-sm`, `btn-lg`,
  `btn-icon`, `btn-block`. Icons: role `ic-<name>` on Buttons/Links, `<i class="ic ic-<name>">` in HTML
  (names in app-kit.js `UI.ICONS`; add one there and run tools/build_icons.py).
- **Inputs** = TextBox / TextArea / DropDown / CheckBox (styled by app.css through `.ui input`, `.ui textarea`).
  Read `.text` / `.selected_value` / `.checked`; `pressed_enter` for Enter.
- **Plain HTML that changes** = `anvil:name="x"`, then `self.x.visible`, `self.x.classes["on"] = ...`,
  `self.x.style[...]`; attributes with `state.set_attr(self.x, "href", ...)`. Native clicks:
  `anvil:on-dom:click="self.x_click"` + `def x_click(self, event)`.
- **Lists** = `RepeatingPanel` + an `Items/` Form; never build repeated HTML strings. Bind fields in the item template
  (`bind:text="self.item['title']"`). Grid/flex CSS goes on the panel's items container: `.anvil-role-<role> > div`.
  Item -> page: `self.parent.raise_event("x-something", ...)` + `panel.add_event_handler("x-something", ...)`.
  Role `contents` lets a panel's items join the surrounding grid.
- **Dialogs** = a Form in `Dialogs/`, `alert(Form(...), buttons=[], role="app-dialog")`; it closes itself with
  `self.raise_event("x-close-alert", value=...)`. Yes/no: `confirm(text, title=..., buttons=[("Cancel", False), ("Delete", True)])`.
- **Toasts** = `state.toast(msg, "ok" | "error")` (Anvil Notification with roles).
- **Server calls** = `state.call("fn", ...)` for normal flows (expected `{"ok": False, "error"}` -> toast, returns None);
  a page that shows a friendly state instead (not found, private) calls `anvil.server.call` and checks `ok` itself.
  Server functions: `@anvil.server.callable(require_user=True)`, `C.require_user()` / `C.require_admin()`, ownership
  checks, return plain dicts (`C.ok(...)` / `C.fail("...")`), never other people's emails. Tables are `client: none`.
- **JavaScript** only for engines Python is too slow for (canvas, SVG drawing, WebGL, audio, maps, PDF): put it in
  `theme/assets/<name>.js`, load it in head_html (then `python tools/assets.py`), wrap it in one Python module
  (`from anvil.js import window`) and/or a `Components/` custom component. Little Hero Books is the worked example.

- **Accessibility (WCAG 2.2 AA, the legal bar; 2026-11-04)**: tools/ui/a11y.js runs axe-core on every page (light +
  dark, guest + member) and fails on serious problems; add new pages to its PUBLIC/MEMBER lists. The rules:
  - Text colours reach 4.5:1 on every surface: check new tokens (`--c-faint`, `--c-accent` used as text, status
    colours on their `-soft` fills). Text on good/bad/warn fills is `var(--c-on-status)` (white light, ink dark).
  - Every field has a name: wrap it in `<label class="ui-field"><span>Caption</span>...</label>`, or
    `state.set_control_attr(box, "aria-label", "...")` when the caption isn't a label (set it AFTER `.items` on a
    DropDown: Anvil rebuilds the select). Name/email/phone/password get `autocomplete` (set_control_attr).
  - The page's title Label is a heading: `state.heading(label, 1)` (one per page; Labels render as divs).
  - Toggle buttons say they're on: `.ui-seg` buttons get aria-pressed from the "on" class automatically (app-kit.js);
    elsewhere `state.set_control_attr(btn, "aria-pressed", ...)`. Never `role="tablist"` without real tabs.
  - Messages that appear are read out: roles msg-error/msg-note get role alert/status automatically; other changing
    Labels: `state.live(label)`. Hidden text just for screen readers: Label role `sr`.
  - When a click redraws a RepeatingPanel, keep the keyboard's place: give the item's button a `data-key` and call
    `state.refocus(panel, key)` after the event (PlanPlate's Items/Chip). Buttons have no `.focus()`: `state.focus(btn)`.
  - Images: content images get real alt text (photos: their caption); decorative ones `alt=""`; a Button icon image
    is set to alt="" automatically. Hidden anti-spam fields: `tabindex=-1`, `autocomplete=off`.

- **Design kit (2026-11-05)**: `APP_MAKER/design/README.md` is the bar for every visual change (craft floor, the
  "AI-made" tells, motion rules, worst-case data). app.css carries its CSS between `design-kit:start/end` (easing and
  duration tokens, browser surfaces, text wrapping, press feedback, gentle reduced motion): every transition uses
  `--ease-*` / `--dur-*`, no `ease-in`, no `transition: all`, no eyebrow labels, no gradient text. Checks:
  `python -I APP_MAKER/tools/design_check.py pitchrxchainge` (source; check.py prints its summary) and tools/ui/design.js
  (rendered, desktop + phone, inside ui_test.py; add new pages to its PUBLIC/MEMBER). Deliberate exceptions:
  `design-ok: <rule>` comment on the line.

## App specifics

- **Face engine** `theme/assets/as-face.js` (`window.AS`): SVG face (viewBox 200), `AS.faceSVG(cfg)`, `AS.Face(el, cfg)`
  with set / say (no Promise: Python would block on talk()) / think / stop / destroy, `AS.OPTIONS` (the Look tab's
  choices), speech via `speechSynthesis` (fr-CA preferred). Wrapped by `client_code/face.py` and `Components/Face`
  (live faces start on show, stop on hide). Face cfg keys: skin hair hairStyle eyes brows glasses accessory shirt bg
  voice{rate,pitch}; the server whitelists them (Agents.set_face).
- **Roles** (Agents.role_of): owner / expert (agents.expert_email matches the signed-in email) / viewer (any member on
  a demo agent) / admin. load_agent(id, need=(...)) is the check every agent callable starts with.
- **Topic states**: draft -> in_review -> approved | changes. Editing approved text -> draft. Approve needs EN+FR.
  With an expert invited only they approve.
- **Publishing** = Versions.snapshot (approved topics + identity) stored in versions.snapshot; agents.live_version
  points at the live one; the public page and Talk.talk_ask(mode="live") read only that. mode="preview" (Try it) uses
  the current approved topics.
- **Engine.py** is pure (tested directly in test_server.py): tune matching with `best_topic(threshold=0.42)` and the
  weights in `score()`; keywords on a topic help most. Drafting picks source sentences, never invents.
- **Gaps** = asks rows with answered False; get_agent groups repeats (count), resolve_gap resolves every repeat.
- **Demo data** (DemoContent.TEMPLATES, also the templates for new agents): slugs demo-classics / demo-nightbites /
  demo-specialnight. Users' copies come back as drafts. Asks on demo agents are flagged is_demo.
- **Editor** = Pages/Agent (one get_agent call, header) + Tabs/* built one at a time into a LinearPanel;
  `page.reload(tab)` refreshes everything; tab switches use router.replace (no page reload).
- **Trust layer (2026-11-20)**: `server_code/Audit.py`. `Audit.log(agent, action, actor, topic, detail, version)` is
  called from Topics/Versions/Agents (create, edit, reopened, submitted, approved, changes, deleted, source_added/removed,
  expert, agent_created, published, rollback, unpublished) and never raises (the `audit` table may not exist until the
  user accepts the schema: getattr(app_tables, "audit", None)). `get_trust` = coverage (Audit.coverage: live asks only,
  greedy token-overlap clusters of open gaps) + events; `topic_history`; `resolve_gaps(agent_id, ids)`. UI:
  Tabs/Trust (+ Items/ClusterRow, Items/AuditRow), TopicEditor history (lazy). Demo trail seeded by DemoData._seed_audit.
- **Why this answer?**: Talk.answer returns `why` facts (kind, version, matched questions, approved_by/at, used sources,
  strength, shared words, refused subject); Versions.snapshot now stores `used` + `approved_at` per topic (older
  snapshots just lack them). Items/Message words them in the reply's language (Items/WhyLine rows).
- **Presenter mode** `#demo/<slug>` (Pages/Demo, Items/DemoStep, public): Talk.get_demo_script picks each step's
  question from the live snapshot and keeps it only if `answer()` gives the expected kind. Chat gained
  `ask(text, lang)`, `set_lang`, `set_voice`.
- Tests read `innerText` where hidden Labels matter (a hidden Label still has textContent).
- **Live face (2026-11-28)**: the photo-real face on live video, rendered on the user's PC (`../agent-face`:
  LiveTalking + Wav2Lip + Kokoro) and steered from here. Read `pc/README.md` first. The pieces:
  - `pc/bridge.py` runs on the PC inside the face server (agent-face/run_face.py calls `attach()` when .env has
    `ANVIL_UPLINK_KEY`). It joins over **Anvil Uplink**, says hello every 30 s (`face_pc_hello`, trusted callers only)
    with a secret it made up, and registers `face_pc_offer / say / stop / close / hear / generate / status`, each of
    which demands that secret. `--fake` = the stand-in test card (no GPU).
  - `server_code/LiveFace.py`: the PC's state in app_settings `face_pc` (online = hello under 100 s ago), `PHOTO_FACES`
    (the catalog: label, still in theme/assets/faces), `view()` (talk pages: photo / poster / on), `studio_view()`
    (editor), Cloudflare TURN (`ice_servers`, secrets `cf_turn_key_id` + `cf_turn_api_token`, cached 12 h in
    app_settings `turn_cache`), and the visitor's callables `live_begin` (ICE servers) -> `live_connect` (offer in,
    answer out, the seat id kept in `anvil.server.session["live"]`) -> `live_greet` / `live_hear` (clip -> text ->
    `Talk.respond`) / `live_stop` / `live_end`. `generate()` = gap answers. Admin: `admin_live`, `set_demo_gaps`.
  - `Talk.respond()` is the one place a reply is made (typed or spoken): approved answer, optional gap answer, the
    asks row, then `LiveFace.say` when this browser has a live session with this agent. `reply["face"]` = "live" |
    "lost" | "". `Talk.resolve(ref, mode)` finds (agent, snapshot, version).
  - Browser: `theme/assets/as-live.js` (`AS.Live`: receive-only WebRTC, one offer with all addresses, autoplay with a
    "Tap for sound" fallback, MediaRecorder hold-to-speak with tap-to-latch and keyboard, hang-up on pagehide),
    wrapped by `client_code/live.py`, driven by `Components/Chat` (`_live` off | connecting | on; classes `has-photo`,
    `is-connecting`, `is-live` on `.as-chat`; while live the ask row moves under the face with CSS `order`).
  - The photo face is read from the agent row (`agents.face.photo`), not from the published snapshot: it applies on
    save. New columns `agents.gaps` ("grounded" | "approved") and `asks.reply` are read through `LiveFace.col()` and
    written in their own guarded statements, so an unaccepted schema change breaks nothing.
  - Tests: server tests register a fake PC (`fake_pc`, `anvil.server.as_pc()` in the mock); `python -I
    tools/live_e2e.py` runs the real path with `bridge.py --fake` (App Server started with `--uplink-key`, Chrome's
    fake microphone plays a Windows-voice question, real Whisper on the CPU); `--shots DIR` photographs the live
    state. The real GPU face is checked by hand (pc/README.md).

- **Round 2 (2026-12-26)**, one server module per idea, each with a docstring: `Trail.py` (record of one answer) + `Seal.py`
  (HMAC seal, `#check`), `Inbox.py` (groups, `settle`), `Privacy.py` (mask, retention, the only place that writes `asks`),
  `RedTeam.py`, `Results.py` (small numbers hidden), `Interviews.py` + `theme/assets/as-hear.js`, `Handover.py` (contact,
  urgent and person word rules), `Say.py` (pronunciation; `AS.sayAs` in as-face.js is its twin, keep both alike),
  `Compliance.py` (blocks live in `signoffs`, read through `Guard.standing`). The contact counts at once; pronunciation goes
  live with a version. New CSS uses the prefix `rq-` at the end of app.css, with the print rules.
- A question asked on *Try it* sets `page.stale`, so the next tab loads fresh data.

## Recipes

- **New table or column:** `db_schema` in anvil.yaml (same shape as the existing tables, `client: none`), then add it
  to server tests. Deploy, then the Schema Mismatch step. Personal data -> the legal kit (below).
- **New server function:** in a server module + tests in tools/testing/test_server.py (happy path, bad input,
  someone not allowed; public ones in `PUBLIC`).
- **Demo content:** DemoData.py (`is_demo=True`, `DEMO_TABLES`, children first).
- **Restyle:** tokens at the top of app.css (light and dark blocks), fonts in head_html, the spinner in theme.css
  (`python -I APP_MAKER/tools/loaders.py apply pitchrxchainge <preset>`), `LEGAL_THEME` in startup.py.
- **Icon:** edit theme/assets/icon.svg, `python -I tools/make_icons.py`, then `python tools/assets.py`.

## Gotchas

- The local App Server (1.18) lags hosted Anvil: no `HtmlComponent.attrs` (use state.set_attr), `Notification(role=)`
  raises (state.toast falls back), notifications are `.anvil-alert[data-notify]`, components are wrapped in
  `<anvil-dropzone>` (app.css: `display: contents`). app.css styles both. Test on hosted Anvil too for big changes.
- Anvil's alert() without `large=True` is a 300 px modal: our role `app-dialog` widens it.
- Headless Chrome: Anvil's service worker breaks reused profiles (drive.mjs bypasses it); phone width needs device
  emulation (`MOBILE=390,844`), windows can't go below ~500 px.
- `require_secure_passwords` rejects leaked passwords: tests use random ones.
- Heredocs in the Bash tool mangle quotes: write files with the Write tool.
- A script's `el.focus()` doesn't always match `:focus-visible`, so tests check focus rings through the CSS rules,
  not computed styles. Never put `outline: none` on `input:focus` without `:not([type=checkbox]):not([type=radio])`.
- Live face: aiortc waits 5 s for every network adapter before answering an offer (virtual adapters never
  answer): `bridge.quick_gather()` caps it, and as-live.js stops gathering once the relay (or public) address is
  there. Connecting went from 8 s to 2 s. Killing Chrome without closing the call holds a seat about 30 s (ICE
  timeout); a real tab close hangs up at once (pagehide). On a loaded PC the e2e's Whisper step can take 15 s.
- Never write Anvil's theme-colour token pattern (percent, `color:`, name, percent) in theme.css.

## Privacy & Terms (legal kit)

From `C:/Users/arkvi/Documents/CLAUDE/APP_MAKER/legal-kit`: change `apps/pitchrxchainge.json`, then there
`python -I build.py pitchrxchainge && python -I install.py pitchrxchainge` (writes theme/assets/legal-kit.js,
client_code/legal.py, server_code/legal_server.py and the head_html tag), then `python tools/assets.py` and deploy.
Sign-up keeps the tick box (`legal.consent_field()` in Pages/Auth). Feedback = Prepsto only ("Submit feedback").
- Client and server modules share ONE Python package: a server module can't have the same name as a client
  package or module (server `Items.py` + client `Items/` = "Cannot resolve imported module"). The template's example
  server module is `ExampleItems.py` for that reason.
