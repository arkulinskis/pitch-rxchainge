/* Speech to text for the interview page, with the browser's own recognition. No sound is recorded or sent by this app.
     AS.hearWhere(lang)   Promise: "device" (the browser can do it on this device), "away" (it sends the sound to its
                          maker's service) or "none"
     AS.Hear({lang, device}, tell)   {start() -> bool, stop()}; tell(kind, text): words, maybe (still changing), end,
                          denied, network, language, error */
(function () {
  'use strict';
  var AS = window.AS = window.AS || {}, R = window.SpeechRecognition || window.webkitSpeechRecognition;
  var CODE = { en: 'en-CA', fr: 'fr-CA' };
  AS.hearWhere = function (lang) {
    if (!R) return Promise.resolve('none');
    if (typeof R.available !== 'function' || !('processLocally' in R.prototype)) return Promise.resolve('away');
    return Promise.resolve().then(function () { return R.available({ langs: [CODE[lang] || CODE.en], processLocally: true }); })
      .then(function (s) { return s === 'available' ? 'device' : 'away'; }).catch(function () { return 'away'; });
  };
  AS.Hear = function (o, tell) {
    var r = null, want = false, failed = false, quick = 0, begun = 0;
    function make() {
      r = new R(); r.lang = CODE[o.lang] || CODE.en; r.continuous = true; r.interimResults = true;
      if (o.device) r.processLocally = true;      // refuses instead of sending the sound away
      r.onresult = function (e) {
        var maybe = '';
        for (var i = e.resultIndex; i < e.results.length; i++) {
          var t = e.results[i][0].transcript;
          if (e.results[i].isFinal) { if (t.trim()) tell('words', t); } else maybe += t;
        }
        if (maybe) tell('maybe', maybe);
      };
      r.onerror = function (e) {
        if (e.error === 'no-speech' || e.error === 'aborted') return;
        failed = true; want = false;
        tell({ 'not-allowed': 'denied', 'service-not-allowed': 'denied', 'audio-capture': 'denied', network: 'network', 'language-not-supported': 'language' }[e.error] || 'error', '');
      };
      r.onend = function () {
        if (want) {                                // browsers stop after a pause: go on until the person presses stop
          quick = Date.now() - begun < 800 ? quick + 1 : 0;
          if (quick < 4) { try { begun = Date.now(); r.start(); return; } catch (e) { /* ends below */ } }
          want = false;
        }
        if (!failed) tell('end', '');
      };
    }
    return {
      start: function () { try { make(); want = true; begun = Date.now(); r.start(); return true; } catch (e) { want = false; return false; } },
      stop: function () { want = false; failed = true; if (r) { try { r.stop(); } catch (e) { /* not running */ } } }
    };
  };
})();
