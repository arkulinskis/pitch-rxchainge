# The studio PC: the live, photo-real face

Agent Studio (this repo, on Anvil) decides **what** an agent says: expert-approved answers, with receipts. A PC with
a graphics card decides **how it looks and sounds**: a photo-real face whose lips follow a natural voice, sent to the
visitor as live video. `bridge.py` is the link between the two.

```
visitor's browser  <---- live video + voice (WebRTC; Cloudflare relay when a direct path fails) ----  studio PC
       |                                                                                                 ^
       |  server calls: start, question, voice clip                                                      |  Anvil Uplink
       v                                                                                                 |  (the PC dials out)
   Agent Studio on Anvil  ---- face_pc_offer / face_pc_say / face_pc_hear / face_pc_generate ------------+
```

- **Nothing listens for the internet on the PC**, and no router or firewall setting changes. The PC dials out to Anvil
  (Uplink) and to the visitor (WebRTC). Its local web server answers the PC itself only (`FACE_BIND=127.0.0.1`).
- **One round trip sets up a call.** The browser's WebRTC offer goes to the app's server, the server hands it to the
  PC over Uplink, the PC's answer comes straight back. No polling, no table of signals.
- **The app can only ask for the seven functions in `bridge.py`**, and only with a secret the bridge makes up at start
  and gives to the app's server in its hello. Browsers never see it, so nobody can make the face say unapproved words.
- **With the PC off, nothing breaks:** talk pages keep their drawn face.

## What a visitor gets

On an agent whose owner chose a photo face (Face & voice tab), while the PC is online:

1. A still of the face and **Start live face**. Pressing it opens the video (about 2 s).
2. The face says the agent's approved greeting, then every reply, in English or French, lips in sync.
3. **Hold to speak** (or tap, speak, tap): the clip is turned into text on the PC (faster-whisper) and answered like a
   typed question. Typing works too.
4. The session ends on **End live face**, when the tab closes, after 2.5 minutes of quiet or after 10 minutes.

## Set it up (once)

The real face needs the `agent-face` folder next to this repo (LiveTalking + Wav2Lip + Kokoro on an NVIDIA card; its
`docs/DEVELOPER_GUIDE.md` rebuilds it from zero).

1. **Anvil editor** > Agent Studio > `+` (Add a feature) > **Uplink** > *Enable the Server Uplink* > copy the key
   (it starts with `server_`).
2. On the PC, open `agent-face/.env` and paste it: `ANVIL_UPLINK_KEY=server_...`
3. Double-click **`agent-face/Start Agent Face.bat`**. After about a minute the window says
   `connected: the app knows this PC is here`.
4. In the app: **Admin > Live face** shows *Online*, the faces that are ready and the seats in use.
5. Optional, for phones on mobile data and strict office networks: **Cloudflare dashboard > Realtime > TURN**, create
   a key, and add the App Secrets `cf_turn_key_id` and `cf_turn_api_token` in Anvil. Admin > Live face then says the
   relay is set up. (Same two secrets as Mafia Camp and Add a Robot.)
6. Optional, for gap answers (below): either a local model (`FACE_LLM=ollama`, free, see the Ubuntu worker) or
   `ANTHROPIC_API_KEY=...` in `agent-face/.env`.

## The Ubuntu worker (local model, no API key)

The same face can run on a Linux machine with an NVIDIA card, answering gaps with a local model through Ollama
(`qwen3:4b` on a GTX 1070 8 GB, one visitor at a time). `agent-face/tools/pack_worker.py` packs everything into one
file, and `agent-face/deploy/ubuntu/setup.sh` installs it with a systemd service. Read
`agent-face/deploy/ubuntu/README.md`. If the card can't hold both the face and the model, `FACE_WORKER_MODE=text`
(or `python pc/bridge.py --text-only`) runs the model alone: visitors keep the photo still and the chat.

## Gap answers (off by default)

An agent normally says "I don't have an approved answer for that yet" when nothing approved fits. An owner can switch
on **Knowledge > When no approved answer fits > Answer from approved material, then review**. Then the app sends the
question with the agent's approved answers and sources to the PC, the PC's model (local Ollama or Claude) phrases a reply from that material only, the
face speaks it sentence by sentence, the chat marks it *Not yet reviewed*, and it is logged in Topics for the expert.
Approved answers always come first, word for word. Needs a local model (`FACE_LLM=ollama`) or the PC's own Anthropic API key (never a Claude login; Claude
stays inside `FACE_DAILY_CALLS`). Demo guides do this only if an admin allows it (Admin > Live face); presenter mode
never does.

## Answering freely, and tools (2026-12-02)

A third gap mode, **Answer freely, then review** (Knowledge tab; Admin > Live face for the demo guides): the model
may also use general knowledge and the tools the owner switched on. Tools run **in the app** (`server_code/Tools.py`),
never on the PC: the app hands the PC function specs plus a signed ticket (agent, tools, 2-minute expiry, signed
with the PC's secret); the model asks for a tool; `bridge.py` calls `face_pc_tool` back over Uplink; the app checks
the caller, the ticket and the agent's current switches, runs it and returns text for the model and a label for the
visitor's "Why this answer?" (for example "Place details: Schwartz's (OpenStreetMap)"). While a tool runs the face
says "One moment, let me check." At most two tool rounds, then it must answer.

| Tool | What it does | Needs |
|---|---|---|
| `pass_to_expert` | logs the question as escalated in the audit trail; the expert sees it in Topics | nothing |
| `place_details` | OpenStreetMap (Nominatim) address, opening hours, phone, website + local time | nothing (1 request/s policy) |
| `search_sources` | the agent's source paragraphs that share the most words with the query | nothing |
| `web_search` | Tavily search, top 4 results | App Secret `tavily_api_key` |

Tools work with the local model (`FACE_LLM=ollama`); the Claude engine answers freely but without tools for now.

## Settings (`agent-face/.env`)

| Name | Default | Meaning |
|---|---|---|
| `ANVIL_UPLINK_KEY` | empty | The app's server Uplink key. Empty = local test page only. |
| `ANVIL_UPLINK_URL` | empty | Only for a local Anvil App Server: `ws://localhost:PORT/_/uplink`. |
| `FACE_AVATAR` | `mireille` | The face loaded at start (`vendor/LiveTalking/data/avatars/<id>`). |
| `FACE_MAX_SESSIONS` | `2` | Visitors at once. Each is one live lip-sync stream on the graphics card. |
| `FACE_IDLE_SECONDS` | `150` | A quiet visitor's seat is freed after this long. |
| `FACE_SESSION_SECONDS` | `600` | The longest one session may last. |
| `FACE_STT_MODEL` / `FACE_STT_DEVICE` | `small` / `cpu` | Speech-to-text for hold-to-speak. `cpu` keeps the card for the face. |
| `FACE_GATHER_SECONDS` | `1.2` | How long the PC looks for network paths before answering a visitor. |
| `FACE_BIND` | `127.0.0.1` | Who may reach the PC's local web page. |
| `FACE_LLM` | empty | `ollama` = local model, `claude` = Anthropic key. Empty = Claude if a key is set. |
| `FACE_OLLAMA_MODEL`, `FACE_OLLAMA_CTX` | `qwen3:4b`, `8192` | The local model and its context size. |
| `ANTHROPIC_API_KEY`, `FACE_MODEL`, `FACE_DAILY_CALLS` | | Gap answers with Claude only. |

A face the app can offer needs three things: an entry in `PHOTO_FACES` in `server_code/LiveFace.py`, a still in
`theme/assets/faces/<id>.jpg`, and the prepared avatar of the same id on the PC. Its voices: `agent-face/faces/voices.json`.

## Checks

- `python -I tools/live_e2e.py` (this repo): the whole path on one PC without the graphics card. The app runs in the
  Anvil App Server (Docker), `bridge.py --fake` stands in for the face with a moving test card, headless Chrome gets
  real WebRTC video, types a question, and holds to speak one through a fake microphone (real Whisper). Ends with
  `LIVE FACE E2E PASSED`.
- `python tools/testing/test_server.py`: the app's side with a fake PC (who may call what, lost sessions, gap answers).
- The real face: start `Start Agent Face.bat`, open a talk page of an agent with the photo face, press Start live face.

## Files

- `bridge.py`: `Bridge` (seats, time limits, Uplink functions, speech-to-text, gap answers), `LiveStage` (LiveTalking
  sessions), `FakeStage` (the test card), `TextStage` (no face, answers only), `attach()` (called by `agent-face/run_face.py`), `quick_gather()` (caps a
  5-second wait inside aiortc that every visitor otherwise paid).
- App side: `server_code/LiveFace.py`, `theme/assets/as-live.js`, `client_code/live.py`, `client_code/Components/Chat`.
