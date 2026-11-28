/* Agent Studio live face: the browser side of the photo-real video (window.AS.Live).

   The studio PC renders the face and sends it as WebRTC video + voice. This file:
     - opens a receive-only connection (the offer goes to the PC through the app's server, the answer comes back the
       same way: one round trip, no trickle, no polling),
     - plays it in a <video>, and reports when the call ends,
     - records hold-to-speak clips with the microphone (MediaRecorder) for the PC to turn into text.
   Nothing here knows about agents or answers: Components/Chat drives it (client_code/live.py is the thin wrapper).

   var link = AS.Live(videoEl, onState)      onState('ended') when the call drops after it was live
   link.prime()                              call inside the click, so the video may play with sound later (iPhone)
   link.offer(iceServers) -> Promise<sdp>    link.accept(answerSdp) -> Promise<true = sound on | false = needs a tap>
   link.unmute()  link.mute(bool)  link.close()
   link.bindTalk(button, cb)                 cb('ask' | 'ready' | 'denied' | 'start' | 'short' | 'clip', blob, ms)
*/
(function () {
  'use strict';
  var AS = (window.AS = window.AS || {});
  var MAX_CLIP_MS = 30000;

  AS.liveOK = function () { return !!window.RTCPeerConnection; };
  AS.micOK = function () {
    return !!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia && window.MediaRecorder);
  };

  AS.Live = function (video, onState) {
    var pc = null, stream = null, mic = null, rec = null, chunks = [], recAt = 0;
    var closed = false, wasLive = false, dropTimer = null, wantMuted = false, unbind = [];

    function emit(s) { try { if (onState) onState(s); } catch (e) { /* the page's handler failed: not our problem */ } }

    function prime() {
      try {
        video.muted = false;
        var p = video.play();
        if (p && p.catch) p.catch(function () {});
      } catch (e) { /* no source yet: fine */ }
    }

    function ended() {
      if (closed || !wasLive) return;
      wasLive = false;
      emit('ended');
    }

    function watch() {
      var s = pc ? pc.connectionState : 'closed';
      clearTimeout(dropTimer);
      if (s === 'failed' || s === 'closed') ended();
      else if (s === 'disconnected') dropTimer = setTimeout(ended, 6000);  /* a blip may heal by itself */
    }

    function offer(iceServers) {
      closed = false;
      window.addEventListener('pagehide', close);  /* a closed tab hangs up, so its seat on the studio PC frees at once */
      pc = new RTCPeerConnection({ iceServers: iceServers || [] });
      stream = new MediaStream();
      pc.addTransceiver('video', { direction: 'recvonly' });
      pc.addTransceiver('audio', { direction: 'recvonly' });
      pc.ontrack = function (ev) {
        stream.addTrack(ev.track);
        if (video.srcObject !== stream) video.srcObject = stream;
      };
      var me = pc;
      /* One offer carries every address (no trickle). Waiting for the browser to finish looking can take seconds on
         a device with idle network adapters, so stop as soon as the address that matters has shown up: the relay's
         when there is a relay, else the public one; 2 s at most. */
      var relay = (iceServers || []).some(function (s) { return /^turns?:/.test([].concat(s.urls || []).join(' ')); });
      var ready = new Promise(function (resolve) {
        var settled = false, soon = null;
        var t = setTimeout(done, 2000);
        function done() {
          if (settled) return;
          settled = true;
          clearTimeout(t); clearTimeout(soon);
          me.removeEventListener('icecandidate', found);
          resolve();
        }
        function found(ev) {
          if (!ev.candidate) { done(); return; }
          var c = ev.candidate.candidate || '';
          if (!soon && (/ typ relay/.test(c) || (!relay && / typ srflx/.test(c)))) soon = setTimeout(done, 250);
        }
        me.addEventListener('icecandidate', found);
      });
      return me.createOffer().then(function (o) { return me.setLocalDescription(o); })
        .then(function () { return ready; })
        .then(function () { return me.localDescription.sdp; });
    }

    function play() {
      video.muted = wantMuted;
      return video.play().then(function () { return !video.muted; }, function () {
        video.muted = true;  /* the browser wants a tap before sound */
        return video.play().then(function () { return false; }, function () { return false; });
      });
    }

    function accept(sdp) {
      var me = pc;
      return me.setRemoteDescription({ type: 'answer', sdp: sdp }).then(function () {
        return new Promise(function (resolve, reject) {
          var t = setTimeout(function () { finish(new Error('timeout')); }, 20000);
          function finish(err) {
            clearTimeout(t);
            me.removeEventListener('connectionstatechange', check);
            if (err) reject(err); else resolve();
          }
          function check() {
            var s = me.connectionState;
            if (s === 'connected') finish();
            else if (s === 'failed' || s === 'closed') finish(new Error(s));
          }
          me.addEventListener('connectionstatechange', check);
          check();
        });
      }).then(function () {
        wasLive = true;
        me.addEventListener('connectionstatechange', watch);
        return play();
      });
    }

    function unmute() {
      wantMuted = false;
      video.muted = false;
      var p = video.play();
      if (p && p.catch) p.catch(function () {});
    }

    function mute(on) {
      wantMuted = !!on;
      if (!rec) video.muted = wantMuted;
    }

    /* ---- hold to speak */
    function micReady() {
      if (mic) return Promise.resolve(true);
      if (!AS.micOK()) return Promise.resolve(false);
      return navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, channelCount: 1 } })
        .then(function (s) { mic = s; return true; }, function () { return false; });
    }

    function recType() {
      var types = ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4', 'audio/ogg;codecs=opus'];
      for (var i = 0; i < types.length; i++) {
        if (window.MediaRecorder.isTypeSupported && window.MediaRecorder.isTypeSupported(types[i])) return types[i];
      }
      return '';
    }

    function recStart() {
      if (!mic || rec) return false;
      var type = recType();
      try {
        rec = new window.MediaRecorder(mic, type ? { mimeType: type, audioBitsPerSecond: 32000 } : {});
      } catch (e) { rec = null; return false; }
      chunks = [];
      rec.ondataavailable = function (ev) { if (ev.data && ev.data.size) chunks.push(ev.data); };
      rec.start();
      recAt = Date.now();
      video.muted = true;  /* the agent's own voice must not land in the recording */
      return true;
    }

    function recStop() {
      return new Promise(function (resolve) {
        var r = rec;
        if (!r) { resolve(null); return; }
        var ms = Date.now() - recAt;
        r.onstop = function () {
          rec = null;
          video.muted = wantMuted;
          resolve({ blob: new Blob(chunks, { type: (r.mimeType || 'audio/webm').split(';')[0] }), ms: ms });
        };
        try { r.stop(); } catch (e) { rec = null; video.muted = wantMuted; resolve(null); }
      });
    }

    function bindTalk(btn, cb) {
      var holding = false, latched = false, limit = null, asking = false;
      function tell(kind, blob, ms) { try { cb(kind, blob, ms); } catch (e) { /* page handler */ } }
      function send() {
        holding = false; latched = false;
        clearTimeout(limit);
        btn.classList.remove('rec');
        btn.setAttribute('aria-pressed', 'false');
        recStop().then(function (clip) {
          if (!clip || clip.ms < 400 || clip.blob.size < 600) tell('short');
          else tell('clip', clip.blob, clip.ms);
        });
      }
      function down(e) {
        if (btn.disabled || asking) return;
        if (e && e.preventDefault) e.preventDefault();
        if (holding) { if (latched) send(); return; }
        if (!mic) {  /* first press: the browser asks for the microphone; they press again once it's allowed */
          asking = true;
          tell('ask');
          micReady().then(function (ok) { asking = false; tell(ok ? 'ready' : 'denied'); });
          return;
        }
        if (!recStart()) { tell('denied'); return; }
        holding = true; latched = false;
        btn.classList.add('rec');
        btn.setAttribute('aria-pressed', 'true');
        limit = setTimeout(send, MAX_CLIP_MS);
        tell('start');
      }
      function up(e) {
        if (!holding || latched) return;
        if (e && e.preventDefault) e.preventDefault();
        if (Date.now() - recAt < 350) { latched = true; return; }  /* a tap: keep listening until the next tap */
        send();
      }
      function keydown(e) { if ((e.key === ' ' || e.key === 'Enter') && !e.repeat) down(e); }
      function keyup(e) { if (e.key === ' ' || e.key === 'Enter') up(e); }
      function menu(e) { e.preventDefault(); }
      var on = [['pointerdown', down], ['pointerup', up], ['pointercancel', up], ['pointerleave', up],
                ['keydown', keydown], ['keyup', keyup], ['contextmenu', menu]];
      on.forEach(function (p) { btn.addEventListener(p[0], p[1]); });
      unbind.push(function () {
        clearTimeout(limit);
        on.forEach(function (p) { btn.removeEventListener(p[0], p[1]); });
        btn.classList.remove('rec');
        btn.setAttribute('aria-pressed', 'false');
      });
    }

    function close() {
      closed = true;
      window.removeEventListener('pagehide', close);
      clearTimeout(dropTimer);
      unbind.forEach(function (f) { f(); });
      unbind = [];
      try { if (rec) rec.stop(); } catch (e) { /* already stopped */ }
      rec = null;
      if (mic) { mic.getTracks().forEach(function (t) { t.stop(); }); mic = null; }
      if (pc) { try { pc.close(); } catch (e) { /* closed */ } pc = null; }
      try { video.pause(); } catch (e) { /* nothing playing */ }
      video.srcObject = null;
    }

    return { prime: prime, offer: offer, accept: accept, unmute: unmute, mute: mute, close: close,
             bindTalk: bindTalk, micReady: micReady,
             state: function () { return pc ? pc.connectionState : 'closed'; },
             playing: function () { return !!(video.srcObject && !video.paused && video.videoWidth > 0); } };
  };
})();
