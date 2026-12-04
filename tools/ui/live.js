/* The live face, end to end, run by tools/live_e2e.py inside the real app (Anvil App Server) while a stand-in studio
   PC (pc/bridge.py --fake) is linked over Uplink. Chrome's fake microphone plays a recorded question.
   Resolves to {ok, log}. Keep log lines ASCII (the Windows console).
   Visitor: sees the photo face, starts the live session (real WebRTC video), types a question, holds to speak one,
   ends the session. */
(async function () {
  const log = [], t0 = Date.now();
  const say = (m) => log.push(((Date.now() - t0) / 1000).toFixed(1) + 's ' + m);
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  async function until(fn, what, ms) {
    const end = Date.now() + (ms || 20000);
    while (Date.now() < end) { try { const v = fn(); if (v) return v; } catch (e) {} await sleep(150); }
    throw new Error('timed out waiting for: ' + what);
  }
  const q = (s) => document.querySelector(s);
  const qq = (s) => Array.from(document.querySelectorAll(s));
  const norm = (e) => e.textContent.trim().replace(/\s+/g, ' ');
  const shown = (s) => { const e = q(s); return e && (e.offsetParent || e.getClientRects().length) ? e : null; };
  const ok = (cond, msg) => { if (!cond) throw new Error('FAILED: ' + msg); say('ok   ' + msg); };
  const ascii = (s) => s.replace(/[^\x20-\x7e]/g, '?');
  const agentMsgs = () => qq('.as-msg.agent').map(norm);
  function type(input, value) {
    input.focus();
    input.value = value;
    input.dispatchEvent(new Event('input', { bubbles: true }));
    input.dispatchEvent(new Event('change', { bubbles: true }));
  }

  try {
    if (location.hash !== '#talk/demo-classics') window.UI_READY = false;
    location.hash = '#talk/demo-classics';
    await until(() => window.UI_READY && q('.as-chat') && agentMsgs().length, 'the public demo page', 30000);

    // ---- before the session: the photo face and a Start button, no microphone yet
    const start = await until(() => shown('.as-live-btn'), 'the Start live face button (is the studio PC linked?)', 15000);
    ok(/mireille/.test(q('.as-live-poster').getAttribute('src')), 'the photo face replaces the drawn face');
    ok(!shown('.as-mic'), 'no microphone button before the live session');
    ok(/Start live face/.test(norm(start)), 'the button offers to start the live face');

    // ---- start: offer -> app server -> studio PC -> answer, then real video
    const clicked = Date.now();
    start.click();
    await until(() => q('.as-chat.is-connecting') || q('.as-chat.is-live'), 'the connecting state', 5000);
    await until(() => q('.as-chat.is-live'), 'the live session to connect', 45000);
    say('     connected ' + ((Date.now() - clicked) / 1000).toFixed(1) + ' s after the click');
    const v = q('.as-live-video');
    await until(() => v.videoWidth > 0 && !v.paused, 'video frames from the studio PC', 20000);
    const at = v.currentTime;
    await sleep(1500);
    ok(v.currentTime > at + 0.5, 'live video is playing (' + v.videoWidth + 'x' + v.videoHeight + ')');
    ok(v.srcObject.getAudioTracks().length === 1, 'the stream carries the voice track');
    ok(shown('.as-live-dot'), 'the Live badge shows');

    // ---- a typed question: the approved answer, and the server has the video say it
    let before = qq('.as-msg').length;
    type(await until(() => q('.as-ask input'), 'ask box'), 'Where can I get great smoked meat?');
    q('.as-ask .anvil-role-btn button').click();
    await until(() => qq('.as-msg').length >= before + 2, 'the typed answer', 30000);
    ok(/Schwartz/.test(agentMsgs().slice(-1)[0]), 'a typed question gets the approved answer');
    ok(/Approved by/.test(norm(qq('.as-msg.agent').slice(-1)[0])), 'and still says who approved it');

    // ---- hold to speak: the first press asks for the microphone, the second records
    const mic = await until(() => shown('.as-mic'), 'the microphone button');
    const press = (kind) => mic.dispatchEvent(new PointerEvent(kind, { bubbles: true, cancelable: true, pointerId: 1 }));
    press('pointerdown'); press('pointerup');
    await until(() => /Microphone ready/.test(q('.anvil-role-as-live-note').textContent), 'the microphone to be allowed', 15000);
    before = qq('.as-msg').length;
    press('pointerdown');
    await until(() => mic.classList.contains('rec'), 'recording');
    ok(/Listening/.test(q('.anvil-role-as-live-note').textContent), 'holding shows Listening');
    await sleep(window.LIVE_HOLD_MS || 7000);
    press('pointerup');
    await until(() => qq('.as-msg').length >= before + 2, 'the spoken question and its answer', 90000);
    const heard = norm(qq('.as-msg.me .anvil-role-as-msg-text').slice(-1)[0]);
    ok(/smoked meat/i.test(heard), 'hold-to-speak heard the question: ' + ascii(heard).slice(0, 90));
    ok(/Schwartz/.test(agentMsgs().slice(-1)[0]), 'and answered it from the approved topic');

    // ---- end
    q('.as-live-btn').click();
    await until(() => !q('.as-chat.is-live') && shown('.as-live-btn') && /Start live face/.test(norm(q('.as-live-btn'))), 'the session to end');
    ok(!shown('.as-mic'), 'ending goes back to the still photo, microphone gone');
    return { ok: true, log };
  } catch (e) {
    say(String(e && e.message || e));
    const note = q('.anvil-role-as-live-note');
    if (note) say('note: ' + ascii(note.textContent));
    qq('.anvil-alert, [data-notify="container"]').forEach((n) => say('toast: ' + ascii(norm(n)).slice(0, 160)));
    return { ok: false, log };
  }
})()
