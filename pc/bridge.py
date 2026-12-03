"""Studio bridge: links the face server on a PC to the Agent Studio app on Anvil.

The app (Anvil) decides WHAT an agent says: only expert-approved answers, with the receipts. This PC decides HOW it
looks and sounds: a photo-real face whose lips follow a natural voice, sent to the visitor as live video.

    visitor's browser  <----- live video + voice (WebRTC, Cloudflare relay when needed) ------  this PC
           |                                                                                      ^
           |  server calls (start, question, voice clip)                                          |  Anvil Uplink
           v                                                                                      |  (outbound only)
        Agent Studio on Anvil  ---- face_pc_offer / face_pc_say / face_pc_hear / ... -------------+

Nothing listens for the internet on this PC and no router or firewall setting changes: the PC dials out to Anvil
(Uplink) and to the visitor (WebRTC). The app can only reach the functions below, and only with the secret this
bridge made up at start and handed to the app's server in its hello (browsers never see it).

Two stages can stand behind the bridge:
  LiveStage   the real one: LiveTalking sessions (Wav2Lip mouth + Kokoro voice) on the GPU. Started by
              agent-face/run_face.py, which calls attach().
  FakeStage   no GPU, no models: a moving test card. For checking the connection and for the end-to-end test:
              python pc/bridge.py --fake --key <uplink key> [--url ws://localhost:PORT/_/uplink]
  TextStage   no face at all, only answers from a local model (Ollama): visitors keep the photo still and the
              chat, and gap answers come from this machine. For a graphics card too small for face + model:
              python pc/bridge.py --text-only          (reads ../agent-face/.env, FACE_LLM=ollama)

Settings (environment, or agent-face/.env):
  ANVIL_UPLINK_KEY       the app's SERVER Uplink key (Anvil editor: Uplink). Required.
  ANVIL_UPLINK_URL       only for a local Anvil App Server (ws://localhost:PORT/_/uplink)
  FACE_MAX_SESSIONS      visitors at once (default 2)
  FACE_IDLE_SECONDS      a quiet session is closed after this long (default 150)
  FACE_SESSION_SECONDS   the longest one session may last (default 600)
  FACE_STT_MODEL         faster-whisper model for hold-to-speak (default small)
  FACE_STT_DEVICE        cpu (default: keeps the GPU for the face) or cuda
  FACE_LLM               ollama = gap answers from a local model on this machine; claude = ANTHROPIC_API_KEY
  FACE_OLLAMA_MODEL      the local model (default qwen3:4b)
"""
import argparse
import asyncio
import atexit
import datetime
import hmac
import io
import json
import os
import pathlib
import secrets
import socket
import sys
import threading
import time

VERSION = "1.3.0"
CHECKING = {"en": "One moment, let me check.", "fr": "Un instant, je vérifie."}
HEARTBEAT_S = 30
CONNECT_GRACE_S = 40          # an offer that never becomes a call is dropped after this long
MAX_CLIP_BYTES = 1500000      # about 60 s of compressed speech


def log(msg):
    print("%s  [bridge] %s" % (datetime.datetime.now().strftime("%H:%M:%S"), msg), flush=True)


def env_int(name, default):
    try:
        return int(os.environ.get(name) or default)
    except ValueError:
        return default


def quick_gather():
    """aiortc waits up to 5 s for every network adapter to hear back from the STUN/TURN server before it answers an
    offer, and a PC with virtual adapters (Docker, WSL, VPN) always has one that never will: every visitor then
    waited 5 s for nothing. Cap that wait (FACE_GATHER_SECONDS, default 1.2: a relay login takes about 0.3 s)."""
    try:
        from aioice import ice
        original = ice.Connection.get_component_candidates
        if getattr(original, "_studio", False):
            return
        cap = max(0.3, float(os.environ.get("FACE_GATHER_SECONDS") or 1.2))

        async def get_component_candidates(self, component, addresses, timeout=5):
            return await original(self, component, addresses, min(timeout, cap))

        get_component_candidates._studio = True
        ice.Connection.get_component_candidates = get_component_candidates
    except Exception as e:  # a newer aioice with another shape: slower starts, nothing breaks
        log("couldn't shorten the connection set-up (%s); visitors wait about 5 s longer" % e)


class Busy(Exception):
    """Every seat is taken."""


# ------------------------------------------------------------------------------------------------ stages
class FakeStage:
    """A stand-in face: a test card whose "mouth" opens while it would be speaking. No GPU, no models."""
    name = "fake"

    def __init__(self):
        self.state: dict = {}
        self.said: list = []          # (sid, text, lang) in order: tests read it

    def avatars(self):
        return [a.strip() for a in (os.environ.get("FACE_FAKE_AVATARS") or "mireille").split(",") if a.strip()]

    async def open(self, avatar):
        import numpy as np
        from aiortc.mediastreams import AudioStreamTrack, VideoStreamTrack
        from av import VideoFrame
        sid = "fake-" + secrets.token_hex(6)
        st = self.state[sid] = {"until": 0.0, "n": 0}

        class Card(VideoStreamTrack):
            async def recv(self):
                pts, time_base = await self.next_timestamp()
                st["n"] += 1
                img = np.zeros((384, 384, 3), np.uint8)
                img[:] = (58, 22, 48)
                img[96:288, 112:272] = (151, 184, 235)                      # a "face"
                x = 112 + (st["n"] * 3) % 140
                img[150:166, x:x + 20] = (32, 42, 59)                       # eyes drift: proof the video is live
                h = 26 if (time.time() < st["until"] and (st["n"] // 3) % 2) else 6
                img[236:236 + h, 160:224] = (60, 40, 150)                   # the mouth
                frame = VideoFrame.from_ndarray(img, format="bgr24")
                frame.pts, frame.time_base = pts, time_base
                return frame

        return sid, AudioStreamTrack(), Card()

    def has(self, sid):
        return sid in self.state

    def say(self, sid, text, info, interrupt=False):
        st = self.state.get(sid)
        if st is None:
            return False
        base = time.time() if interrupt else max(time.time(), st["until"])
        st["until"] = base + 0.06 * len(text)
        self.said.append((sid, text, (info or {}).get("lang")))
        return True

    def stop(self, sid):
        if sid in self.state:
            self.state[sid]["until"] = 0.0

    async def close(self, sid):
        self.state.pop(sid, None)


class TextStage:
    """No face: the PC only phrases gap answers (local model). The app sees no faces, so nobody gets live video."""
    name = "text-only"

    def avatars(self):
        return []

    async def open(self, avatar):
        raise Busy()

    def has(self, sid):
        return False

    def say(self, sid, text, info, interrupt=False):
        return False

    def stop(self, sid):
        pass

    async def close(self, sid):
        pass


class LiveStage:
    """The real face: one LiveTalking session per visitor (lip-synced video + Kokoro voice). Needs LiveTalking's
    folder on sys.path and its models loaded, which agent-face/run_face.py does before calling attach()."""
    name = "livetalking"

    def __init__(self, lt_dir):
        self.dir = pathlib.Path(lt_dir)

    def avatars(self):
        root = self.dir / "data" / "avatars"
        if not root.is_dir():
            return []
        return sorted(d.name for d in root.iterdir() if d.is_dir() and (d / "face_imgs").is_dir())

    async def open(self, avatar):
        from server.session_manager import MaxSessionError, session_manager
        from server.webrtc import HumanPlayer
        try:
            sid = await session_manager.create_session({"avatar": avatar})
        except MaxSessionError:
            raise Busy()
        player = HumanPlayer(session_manager.get_session(sid))
        return sid, player.audio, player.video

    def _get(self, sid):
        from server.session_manager import session_manager
        return session_manager.get_session(sid)

    def has(self, sid):
        return self._get(sid) is not None

    def say(self, sid, text, info, interrupt=False):
        s = self._get(sid)
        if s is None:
            return False
        if interrupt:
            s.flush_talk()
        s.put_msg_txt(text, dict(info or {}))
        return True

    def stop(self, sid):
        s = self._get(sid)
        if s is not None:
            s.flush_talk()

    async def close(self, sid):
        from server.session_manager import session_manager
        session_manager.remove_session(sid)


# ------------------------------------------------------------------------------------------------ the bridge
class Bridge:
    def __init__(self, stage, loop=None, voices=None):
        quick_gather()
        self.stage = stage
        self.loop = loop
        self.secret = secrets.token_urlsafe(24)
        self.sessions: dict = {}
        self.max = max(1, env_int("FACE_MAX_SESSIONS", 2))
        self.idle_s = max(30, env_int("FACE_IDLE_SECONDS", 150))
        self.max_s = max(60, env_int("FACE_SESSION_SECONDS", 600))
        self.voices = voices or {}          # avatar -> {"en": kokoro voice, "fr": kokoro voice}
        self.stats = {"started": time.time(), "sessions": 0, "said": 0, "heard": 0, "generated": 0}
        self._jobs: dict = {}                # generate jobs still running or not yet collected by the app
        self._jobs_lock = threading.Lock()
        self._offer_lock = None
        self._stt = None
        self._stt_lock = threading.Lock()
        self._server = None

    # ---- helpers
    def check(self, secret):
        return isinstance(secret, str) and hmac.compare_digest(secret, self.secret)

    def _run(self, coro, timeout=25):
        return asyncio.run_coroutine_threadsafe(coro, self.loop).result(timeout)

    def has_llm(self):
        if os.environ.get("FACE_FAKE_LLM"):
            return True
        try:
            from face import brain
        except ImportError:
            return False
        kind = brain.backend()
        if kind == "ollama":
            return brain.local_ready()
        if kind == "claude":
            try:
                import anthropic  # noqa: F401
                return True
            except ImportError:
                return False
        return False

    def llm_name(self):
        try:
            from face import brain
        except ImportError:
            return ""
        kind = brain.backend()
        return ("local " + brain.OLLAMA_MODEL) if kind == "ollama" else ("Claude " + brain.MODEL) if kind == "claude" else ""

    def status(self):
        return {"version": VERSION, "host": socket.gethostname()[:40], "stage": self.stage.name,
                "avatars": self.stage.avatars(), "busy": len(self.sessions), "max": self.max,
                "llm": self.has_llm(), "llm_name": self.llm_name(), "stt": os.environ.get("FACE_STT_MODEL") or "small",
                "idle": self.idle_s, "session": self.max_s,
                "served": self.stats["sessions"], "up_minutes": int((time.time() - self.stats["started"]) / 60)}

    # ---- sessions (these run on the face server's event loop)
    async def _offer(self, req):
        from aiortc import RTCConfiguration, RTCIceServer, RTCPeerConnection, RTCSessionDescription
        from aiortc.rtcrtpsender import RTCRtpSender
        t0 = time.time()
        if self._offer_lock is None:
            self._offer_lock = asyncio.Lock()
        async with self._offer_lock:
            if len(self.sessions) >= self.max:
                return {"error": "busy"}
            avatars = self.stage.avatars()
            avatar = req.get("avatar") or (avatars[0] if avatars else "")
            if avatar not in avatars:
                return {"error": "no_avatar"}
            try:
                sid, audio, video = await self.stage.open(avatar)
            except Busy:
                return {"error": "busy"}
            servers = []
            for s in req.get("ice") or []:
                try:
                    servers.append(RTCIceServer(urls=s.get("urls"), username=s.get("username"),
                                                credential=s.get("credential")))
                except Exception:
                    pass
            pc = RTCPeerConnection(RTCConfiguration(iceServers=servers))
            now = time.time()
            self.sessions[sid] = {"pc": pc, "avatar": avatar, "started": now, "last": now, "connected": False}

        @pc.on("connectionstatechange")
        async def changed():
            state = pc.connectionState
            if state == "connected" and sid in self.sessions:
                self.sessions[sid]["connected"] = True
                self.sessions[sid]["last"] = time.time()
                log("session %s: live (%s)" % (sid[:8], avatar))
            elif state in ("failed", "closed"):
                await self._close(sid, "the visitor left")

        try:
            pc.addTrack(audio)
            pc.addTrack(video)
            caps = RTCRtpSender.getCapabilities("video").codecs
            prefer = [c for c in caps if c.name == "H264"] + [c for c in caps if c.name == "VP8"] + \
                     [c for c in caps if c.name == "rtx"]
            for tr in pc.getTransceivers():
                if tr.kind == "video" and prefer:
                    tr.setCodecPreferences(prefer)
            await pc.setRemoteDescription(RTCSessionDescription(sdp=req["sdp"], type="offer"))
            await pc.setLocalDescription(await pc.createAnswer())
        except Exception as e:
            await self._close(sid, "the offer failed")
            log("offer failed: %s: %s" % (type(e).__name__, e))
            return {"error": "failed"}
        self.stats["sessions"] += 1
        log("session %s: seat opened, answer ready in %.1f s" % (sid[:8], time.time() - t0))
        return {"sid": sid, "sdp": pc.localDescription.sdp, "idle": self.idle_s, "max": self.max_s}

    async def _close(self, sid, why=""):
        s = self.sessions.pop(sid, None)
        if s is None:
            return
        log("session %s closed%s" % (sid[:8], (": " + why) if why else ""))
        try:
            await asyncio.wait_for(s["pc"].close(), 5)   # aiortc's close can hang on Windows
        except Exception:
            pass
        try:
            await self.stage.close(sid)
        except Exception:
            pass

    async def _reap(self):
        """Free the seats of visitors who went quiet, never connected, or used up their time."""
        while True:
            await asyncio.sleep(5)
            now = time.time()
            for sid, s in list(self.sessions.items()):
                if now - s["started"] > self.max_s:
                    await self._close(sid, "time limit")
                elif now - s["last"] > self.idle_s:
                    await self._close(sid, "quiet for too long")
                elif not s["connected"] and now - s["started"] > CONNECT_GRACE_S:
                    await self._close(sid, "never connected")

    def start(self, loop=None):
        """Call once the event loop exists (from the loop's own thread or any other)."""
        self.loop = loop or self.loop
        asyncio.run_coroutine_threadsafe(self._reap(), self.loop)

    # ---- what the app may ask for (Uplink threads)
    def offer(self, req):
        if not isinstance(req, dict) or not isinstance(req.get("sdp"), str):
            return {"error": "failed"}
        return self._run(self._offer(req), 28)

    def close(self, sid):
        self._run(self._close(sid, "ended by the app"), 10)
        return True

    def _touch(self, sid):
        s = self.sessions.get(sid)
        if s is None or not self.stage.has(sid):
            return None
        s["last"] = time.time()
        return s

    def say(self, sid, text, lang="en", interrupt=True):
        s = self._touch(sid)
        text = str(text or "").strip()
        if s is None:
            return False
        if not text:
            return True
        lang = "fr" if lang == "fr" else "en"
        info = {"lang": lang}
        voice = (self.voices.get(s["avatar"]) or {}).get(lang)
        if voice:
            info["voice"] = voice
        self.stats["said"] += 1
        return bool(self.stage.say(sid, text, info, bool(interrupt)))

    def stop(self, sid):
        if self._touch(sid) is None:
            return False
        self.stage.stop(sid)
        return True

    def _whisper(self):
        with self._stt_lock:
            if self._stt is None:
                from faster_whisper import WhisperModel
                name = os.environ.get("FACE_STT_MODEL") or "small"
                device = (os.environ.get("FACE_STT_DEVICE") or "cpu").lower()
                t0 = time.time()
                if device == "cuda":
                    self._stt = WhisperModel(name, device="cuda", compute_type="float16")
                else:
                    self._stt = WhisperModel(name, device="cpu", compute_type="int8")
                log("speech-to-text ready: %s on %s (%.1f s)" % (name, device, time.time() - t0))
            return self._stt

    def warm_stt(self):
        def go():
            try:
                self._whisper()
            except Exception as e:
                log("speech-to-text isn't available (%s: %s): hold-to-speak will say so" % (type(e).__name__, e))
        threading.Thread(target=go, daemon=True).start()

    def hear(self, sid, data, lang=""):
        """A voice clip (webm/opus or mp4/aac from the browser's recorder) -> {"text", "lang"}."""
        if self._touch(sid) is None:
            return {"error": "gone"}
        if not data or len(data) > MAX_CLIP_BYTES:
            return {"error": "clip"}
        self.stage.stop(sid)   # barge-in: stop talking while we work out what was said
        hint = "fr" if lang == "fr" else "en"
        canned = os.environ.get("FACE_FAKE_HEARD")
        if canned:
            return {"text": canned, "lang": hint}
        try:
            model = self._whisper()
        except Exception:
            return {"error": "stt"}
        t0 = time.time()
        with self._stt_lock:
            def run(language):
                segments, info = model.transcribe(io.BytesIO(data), language=language, beam_size=1, vad_filter=True,
                                                  condition_on_previous_text=False)
                return " ".join(s.text.strip() for s in segments).strip(), info.language
            try:
                text, found = run(None)
                if found not in ("en", "fr"):       # this agent speaks English and French only
                    text, found = run(hint)
            except Exception as e:
                log("couldn't read a voice clip (%s: %s)" % (type(e).__name__, e))
                return {"error": "clip"}
        self.stats["heard"] += 1
        log("heard %s in %.1f s: %s" % (found, time.time() - t0, text[:80]))
        return {"text": text, "lang": found}

    GEN_WAIT_S = 18          # one app call waits at most this long: Anvil ends a server call after about 30 s
    GEN_KEEP_S = 300         # a finished answer nobody collected is dropped after this

    def generate(self, sid, pack, question, lang="en", history=None):
        """Fill a gap: the AI model (local Ollama or Claude) phrases an answer from the material in `pack`, speaking
        each sentence as it arrives. It runs in its own thread, so a slow answer (tools, two model rounds) never hits
        the app's call limit: after GEN_WAIT_S this returns {"pending": job, "text": what's said so far} and the app
        collects the rest with face_pc_result(job). None = no model, over today's Claude budget, or nothing to say:
        the app then says its own "no approved answer yet" line."""
        lang = "fr" if lang == "fr" else "en"
        if os.environ.get("FACE_FAKE_LLM"):
            text = "Test answer drawn from the approved material."
            if sid:
                self.say(sid, text, lang, True)
            return {"text": text, "spoken": bool(sid and self._touch(sid)), "done": True}
        if not self.has_llm():
            return None
        from face import brain
        pack = pack if isinstance(pack, dict) else {}
        mode = "open" if pack.get("mode") == "open" else "grounded"
        try:
            b = brain.Brain(agent=pack, mode=mode)
        except Exception as e:
            log("generate: bad agent pack (%s)" % e)
            return None
        if getattr(b, "_client", None) is None or (b.backend != "ollama" and not brain._count_call()):
            return None
        b.history = [m for m in (history or []) if isinstance(m, dict)][-6:]
        job = {"said": [], "used": [], "done": threading.Event(), "sid": sid, "at": time.time()}
        first = [True]
        ticket = pack.get("ticket")
        if pack.get("tools") and ticket and self._server is not None:
            b.tools = [t for t in pack["tools"] if isinstance(t, dict)][:6]

            def run_tool(name, args):
                r = self._server.call("face_pc_tool", ticket, name, args)
                r = r if isinstance(r, dict) else {}
                job["used"].append({"name": name, "label": str(r.get("label") or "")})
                log("tool %s -> %s" % (name, str(r.get("label") or "")[:80]))
                return r.get("result") or ""

            def on_tool(name):
                if sid and first[0]:           # a spoken "one moment" while the tool runs (only before any answer)
                    self.say(sid, CHECKING[lang], lang, True)
                    first[0] = False
            b.run_tool, b.on_tool = run_tool, on_tool

        def work():
            try:
                for sentence, info in b._grounded(question, lang):
                    if info.get("kind") != "generated":
                        break
                    job["said"].append(sentence)
                    if sid:
                        self.say(sid, sentence, lang, first[0])
                        first[0] = False
            except Exception as e:
                log("generate failed: %s: %s" % (type(e).__name__, e))
            finally:
                job["done"].set()

        jid = secrets.token_hex(8)
        with self._jobs_lock:
            now = time.time()
            for k in [k for k, j in self._jobs.items() if now - j["at"] > self.GEN_KEEP_S]:
                self._jobs.pop(k, None)
            self._jobs[jid] = job
        threading.Thread(target=work, name="generate-" + jid, daemon=True).start()
        return self.result(jid)

    def result(self, jid, wait=None):
        """The answer of a generate job: finished, or {"pending": jid, "text": so far} after `wait` seconds."""
        with self._jobs_lock:
            job = self._jobs.get(str(jid or ""))
        if job is None:
            return None
        if not job["done"].wait(self.GEN_WAIT_S if wait is None else wait):
            return {"pending": jid, "text": " ".join(job["said"]), "done": False}
        with self._jobs_lock:
            self._jobs.pop(jid, None)
        if not job["said"]:
            return None
        self.stats["generated"] += 1
        sid = job["sid"]
        return {"text": " ".join(job["said"]), "spoken": bool(sid and self._touch(sid)), "tools": job["used"],
                "done": True}

    # ---- Anvil Uplink
    def connect(self, key, url=None):
        import anvil.server
        self._server = anvil.server
        bridge = self

        def guarded(name):
            def deco(f):
                def inner(secret=None, *args):
                    if not bridge.check(secret):
                        raise RuntimeError("Not allowed.")
                    try:
                        return f(*args)
                    except Exception as e:
                        log("%s failed: %s: %s" % (name, type(e).__name__, e))
                        raise RuntimeError("The face PC hit a problem (%s)." % type(e).__name__)
                inner.__name__ = name
                return anvil.server.callable(name)(inner)
            return deco

        @guarded("face_pc_offer")
        def _offer(req):
            return bridge.offer(req)

        @guarded("face_pc_say")
        def _say(sid, text, lang="en", interrupt=True):
            return bridge.say(sid, text, lang, interrupt)

        @guarded("face_pc_stop")
        def _stop(sid):
            return bridge.stop(sid)

        @guarded("face_pc_close")
        def _close(sid):
            return bridge.close(sid)

        @guarded("face_pc_hear")
        def _hear(sid, clip, lang=""):
            data = clip.get_bytes() if hasattr(clip, "get_bytes") else clip
            return bridge.hear(sid, data, lang)

        @guarded("face_pc_generate")
        def _generate(sid, pack, question, lang="en", history=None):
            return bridge.generate(sid, pack, question, lang, history)

        @guarded("face_pc_result")
        def _result(jid):
            return bridge.result(jid)

        @guarded("face_pc_status")
        def _status():
            return bridge.status()

        log("connecting to Anvil%s ..." % ((" at " + url) if url else ""))
        if url:
            anvil.server.connect(key, url=url, quiet=True)
        else:
            anvil.server.connect(key, quiet=True)
        if self.hello():
            log("connected: the app knows this PC is here (%d face%s, %d seat%s)" % (
                len(self.stage.avatars()), "" if len(self.stage.avatars()) == 1 else "s",
                self.max, "" if self.max == 1 else "s"))

        def beat():
            while True:
                time.sleep(HEARTBEAT_S)
                self.hello()
        threading.Thread(target=beat, daemon=True).start()
        atexit.register(self.bye)

    def hello(self):
        try:
            info = self.status()
            info["secret"] = self.secret
            self._server.call("face_pc_hello", info)
            return True
        except Exception as e:
            if "uplink key" in str(e).lower():
                log("Anvil says the Uplink key is wrong. Copy the SERVER key again (Anvil editor: Uplink) into "
                    "ANVIL_UPLINK_KEY in agent-face/.env, then start again.")
                os._exit(3)
            log("couldn't say hello to the app (%s: %s); trying again in %d s" % (type(e).__name__, str(e)[:120], HEARTBEAT_S))
            return False

    def bye(self):
        try:
            self._server.call("face_pc_bye")
        except Exception:
            pass


def load_voices(path):
    try:
        return json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def attach(aio_app, lt_dir, key, url=None, voices=None):
    """For agent-face/run_face.py: start the bridge on LiveTalking's own event loop once its web app is up."""
    bridge = Bridge(LiveStage(lt_dir), voices=voices)

    async def on_startup(app):
        bridge.start(asyncio.get_running_loop())
        bridge.warm_stt()
        threading.Thread(target=bridge.connect, args=(key, url), daemon=True).start()

    aio_app.on_startup.append(on_startup)
    return bridge


def use_agent_face():
    """--text-only: borrow agent-face's brain and settings (its .env) without starting the face."""
    face_dir = pathlib.Path(os.environ.get("FACE_DIR") or pathlib.Path(__file__).resolve().parents[2] / "agent-face")
    if not (face_dir / "face" / "brain.py").exists():
        sys.exit("agent-face wasn't found at %s (set FACE_DIR)." % face_dir)
    sys.path.insert(0, str(face_dir))
    import run_face
    run_face.load_env()
    return face_dir


def main():
    ap = argparse.ArgumentParser(description="Agent Studio face bridge, started alone: stand-in face or text only")
    ap.add_argument("--fake", action="store_true", help="the stand-in test card (no GPU, no models)")
    ap.add_argument("--text-only", action="store_true", help="no face: gap answers from the local model only")
    ap.add_argument("--key", default="")
    ap.add_argument("--url", default="")
    args = ap.parse_args()
    if not (args.fake or args.text_only):
        sys.exit("The real face is started by agent-face/run_face.py. Here only: python pc/bridge.py --fake | --text-only")
    if args.text_only:
        use_agent_face()
    key = args.key or os.environ.get("ANVIL_UPLINK_KEY", "")
    url = args.url or os.environ.get("ANVIL_UPLINK_URL", "")
    if not key:
        sys.exit("Give the app's SERVER Uplink key: --key server_... (or ANVIL_UPLINK_KEY in agent-face/.env)")
    loop = asyncio.new_event_loop()
    bridge = Bridge(TextStage() if args.text_only else FakeStage(), loop)
    bridge.start()
    if args.text_only:
        from face import brain
        if brain.backend() == "ollama":
            log("loading the local model %s ..." % brain.OLLAMA_MODEL)
            log("local model ready" if brain.local_warm() and brain.local_ready(0) else
                "the local model isn't answering yet: is Ollama running and the model pulled? (ollama pull %s)" % brain.OLLAMA_MODEL)
    threading.Thread(target=bridge.connect, args=(key, url or None), daemon=True).start()
    log("text-only worker running. Ctrl+C to stop." if args.text_only else "stand-in face running. Ctrl+C to stop.")
    try:
        loop.run_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
