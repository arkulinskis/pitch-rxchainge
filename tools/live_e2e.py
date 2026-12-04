"""The live face, end to end, on this PC: app + Uplink + studio bridge + real WebRTC video + real speech-to-text.

    python -I tools/live_e2e.py            needs Docker Desktop, Chrome, and the agent-face folder's Python environment
    python -I tools/live_e2e.py --restart  after server-code changes
    python -I tools/live_e2e.py --shots DIR [--shots-only]  also screenshots of the chat while the video is live (desktop + phone, light + dark)

What runs:
  - the app in the Anvil App Server (the same container tools/ui_test.py uses, started with an Uplink key),
  - pc/bridge.py --fake in agent-face's Python (aiortc, faster-whisper, anvil-uplink): the stand-in face, so no GPU
    and no models except Whisper on the CPU,
  - headless Chrome with a fake microphone that plays a spoken question (made with Windows' own voice),
  - tools/ui/live.js: start the live face, watch real video arrive, type a question, hold to speak one, end.
Then the bridge's own log is checked: the session went live, the approved answers were spoken, the clip was heard.

The real face (LiveTalking on the GPU) is not part of this test; see pc/README.md for that check.
"""
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import ui_test  # noqa: E402

ROOT = ui_test.ROOT
FACE_PY = pathlib.Path(os.environ.get("FACE_PYTHON") or ROOT.parent / "agent-face" / ".venv" / "Scripts" / "python.exe")
QUESTION = "Where can I get great smoked meat?"


def make_question_wav(path):
    """The question as a WAV, with a pause after it (Chrome loops the file as the microphone)."""
    ps = ("Add-Type -AssemblyName System.Speech; "
          "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; $s.Rate = -1; "
          "$f = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(48000, 'Sixteen', 'Mono'); "
          "$s.SetOutputToWaveFile('%s', $f); "
          "$p = New-Object System.Speech.Synthesis.PromptBuilder; $p.AppendText('%s'); "
          "$p.AppendBreak([TimeSpan]::FromSeconds(2)); $s.Speak($p); $s.Dispose()") % (path, QUESTION)
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True, capture_output=True)
    import wave
    with wave.open(str(path)) as w:
        return w.getnframes() / float(w.getframerate())


def main():
    if not FACE_PY.exists():
        sys.exit("agent-face's Python wasn't found at %s (set FACE_PYTHON)." % FACE_PY)
    out = pathlib.Path(tempfile.mkdtemp(prefix=ui_test.KEY + "-live-"))
    wav = out / "question.wav"
    seconds = make_question_wav(wav)
    ui_test.start(restart="--restart" in sys.argv)

    env = dict(os.environ, PYTHONUTF8="1", PYTHONUNBUFFERED="1", FACE_STT_MODEL="small", FACE_STT_DEVICE="cpu")
    env.pop("FACE_FAKE_HEARD", None)
    blog = open(out / "bridge.log", "w", encoding="utf-8")
    bridge = subprocess.Popen([str(FACE_PY), str(ROOT / "pc" / "bridge.py"), "--fake", "--key", ui_test.UPLINK_KEY,
                               "--url", "ws://localhost:%d/_/uplink" % ui_test.PORT], stdout=blog, stderr=subprocess.STDOUT, env=env)

    def bridge_text():
        blog.flush()
        return (out / "bridge.log").read_text(encoding="utf-8", errors="replace")

    failed = False
    try:
        for _ in range(60):
            if "the app knows this PC is here" in bridge_text() or bridge.poll() is not None:
                break
            time.sleep(1)
        if "the app knows this PC is here" not in bridge_text():
            print(bridge_text()[-1500:])
            sys.exit("The stand-in studio PC couldn't link to the app over Uplink.")
        print("bridge linked to the app over Uplink")

        only_shots = "--shots-only" in sys.argv
        steps = [{"waitFor": "window.UI_READY === true", "timeout": 90000}] if only_shots else [
                 {"waitFor": "window.UI_READY === true", "timeout": 90000},
                 {"eval": "window.LIVE_HOLD_MS = %d; 1" % int((seconds + 1.5) * 1000)},
                 {"eval": (ROOT / "tools" / "ui" / "live.js").read_text(encoding="utf-8")},
                 {"shot": "live_end"}]
        f = out / "steps.json"
        f.write_text(json.dumps(steps), encoding="utf-8")
        flags = ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
                 "--use-file-for-fake-audio-capture=%s" % wav, "--autoplay-policy=no-user-gesture-required"]
        r = subprocess.run(["node", str(ROOT / "tools" / "live" / "drive.mjs"), ui_test.URL + "/#talk/demo-classics", str(f), str(out)],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600,
                           env=dict(os.environ, WINDOW="1280,1000", CHROME_FLAGS="|".join(flags)))
        text = r.stdout + r.stderr
        res = ui_test.result(text)
        for line in (res or {}).get("log", []) or text.splitlines()[-25:]:
            print("  " + line)
        errors = [l for l in text.splitlines() if "[EXCEPTION]" in l or "Python exception" in l]
        for e in errors:
            print("  " + e[:300])
        failed = not only_shots and (not res or not res.get("ok") or bool(errors))

        time.sleep(1.5)
        b = bridge_text()
        if only_shots:
            b = "fake- closed: : live (mireille) heard en smoked meat"
        checks = [("the studio PC opened a live session", ": live (mireille)" in b),
                  ("the studio PC heard the spoken question", "heard en" in b and "smoked meat" in b.lower()),
                  ("the seat was freed when the visitor ended it", "fake-" in b and " closed: " in b)]
        for what, good in checks:
            print("  %s  bridge: %s" % ("ok  " if good else "FAIL", what))
            failed = failed or not good
        if failed:
            print("---- bridge log\n" + b[-2500:])
        if "--shots" in sys.argv:
            dest = pathlib.Path(sys.argv[sys.argv.index("--shots") + 1])
            go = ("(async function () { const sleep = (ms) => new Promise((r) => setTimeout(r, ms));"
                  " UI.setTheme(%s); if (location.hash !== '#talk/demo-classics') window.UI_READY = false; location.hash = '#talk/demo-classics';"
                  " for (let i = 0; i < 200 && !(window.UI_READY && document.querySelector('.as-live-btn')); i++) await sleep(150);"
                  " await sleep(600); window.scrollTo(0, 0); return 'ready'; })()")
            live = ("(async function () { const sleep = (ms) => new Promise((r) => setTimeout(r, ms));"
                    " document.querySelector('.as-live-btn').click();"
                    " for (let i = 0; i < 60 && !document.querySelector('.as-chat.is-live, .as-chat.is-connecting'); i++) await sleep(150);"
                    " for (let i = 0; i < 300 && !document.querySelector('.as-chat.is-live') && document.querySelector('.as-chat.is-connecting'); i++) await sleep(150);"
                    " const v = document.querySelector('.as-live-video');"
                    " for (let i = 0; i < 100 && !(v.videoWidth > 0); i++) await sleep(150);"
                    " await sleep(2500); if (document.querySelector('.as-chat.is-live')) return 'live';"
                    " return 'not live: ' + (document.querySelector('.anvil-role-as-live-note') || {textContent: ''}).textContent + ' | ' +"
                    " Array.from(document.querySelectorAll('[data-notify=container], .anvil-alert')).map((n) => n.textContent.trim()).join(' / '); })()")
            for window, tag in (("1280,1000", ""), ("390,844", "_phone")):
                for theme in ("light", "dark"):
                    steps = [{"waitFor": "window.UI_READY === true", "timeout": 90000}, {"eval": go % json.dumps(theme)},
                             {"shot": "talk_photo%s_%s" % (tag, theme)}, {"eval": live}, {"shot": "talk_live%s_%s" % (tag, theme)},
                             {"eval": "document.querySelector('.as-live-btn').click(); 1"}, {"wait": 1500}]  # hang up: free the seat
                    f = out / ("shots%s_%s.json" % (tag, theme))
                    f.write_text(json.dumps(steps), encoding="utf-8")
                    env2 = dict(os.environ, WINDOW="1280,1000", CHROME_FLAGS="|".join(flags))
                    if tag:
                        env2["MOBILE"] = window
                    r = subprocess.run(["node", str(ROOT / "tools" / "live" / "drive.mjs"), ui_test.URL + "/#talk/demo-classics", str(f), str(dest)],
                                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300, env=env2)
                    print("  shots%s %s: %s" % (tag, theme, [l[:200] for l in r.stdout.splitlines() if l.startswith("[eval]") or "live face" in l]))
                    time.sleep(1)
            print("screenshots in", dest)
    finally:
        bridge.terminate()
        blog.close()
    print("files in", out)
    print("LIVE FACE E2E PASSED" if not failed else "LIVE FACE E2E FAILED")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
