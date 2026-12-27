/* Agent Studio on somebody's own website. One line puts a small button in the corner:

     <script src="https://agentstudio.arkvital.com/_/theme/as-widget.js" data-agent="the-agent" async></script>

   Talks to server_code/Widget.py. Nothing but one small request happens until the button is pressed; the face
   (as-face.js) loads then. Everything lives in a shadow root, so the website's styles and this never mix. It uses no
   cookies and no storage. When the agent is off, or this website isn't on its list, it stays away and says why in the
   browser console. If a Content-Security-Policy blocks it, allow the script's address in script-src, connect-src and img-src. */
(function () {
  'use strict';
  var me = document.currentScript, slug = me && me.getAttribute('data-agent');
  if (!slug || !window.fetch || !document.head.attachShadow) return;
  var THEME = me.src.replace(/as-widget\.js.*$/, ''), BASE = THEME.replace(/_\/theme\/$/, ''), API = BASE + '_/api/widget/';
  var fr = (document.documentElement.lang || navigator.language || 'en').slice(0, 2).toLowerCase() === 'fr';
  var T = {
    en: { ask: 'Ask {n}', close: 'Close', type: 'Type a question', send: 'Send', by: 'Approved by {b}', other: 'Français', thinking: 'One moment',
          oops: "That didn't get through. Please try again.", full: 'Open the full page', demo: 'Example: this guide and the expert are invented. What you type can be read in the demo for 7 days.', chat: 'Chat with {n}',
          ai: 'AI agent, not a person.', keep: 'Questions are kept {d} days.', person: 'Talk to a person', personq: 'I want to talk to a person.', call: 'Call {p}', urgent: 'Urgent: call {p}', rec: 'See the record' },
    fr: { ask: 'Demandez à {n}', close: 'Fermer', type: 'Écrivez une question', send: 'Envoyer', by: 'Approuvé par {b}', other: 'English', thinking: 'Un instant',
          oops: "Le message n'est pas passé. Réessayez.", full: 'Ouvrir la page complète', demo: 'Exemple : ce guide et cet expert sont inventés. Ce que vous écrivez peut être lu dans la démo pendant 7 jours.', chat: 'Discuter avec {n}',
          ai: "Agent d'IA, pas une personne.", keep: 'Questions gardées {d} jours.', person: 'Parler à une personne', personq: 'Je veux parler à une personne.', call: 'Appeler le {p}', urgent: 'Urgent : appelez le {p}', rec: 'Voir le dossier' }
  };
  var CSS = ':host{all:initial}*{box-sizing:border-box}' +
    '.w{--bg:#fff;--ink:#0b1026;--mute:#3d466c;--line:#cdd3ec;--soft:#eceef9;--b:#5a45db;--on:#fff;--ok:#0d7468;--bt:var(--b);font:16px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif;color:var(--ink);position:fixed;bottom:max(18px,env(safe-area-inset-bottom));right:18px;z-index:2147483000}' +
    '.w{color-scheme:light dark}.log{scrollbar-width:thin}.w.left{right:auto;left:18px}@media(prefers-color-scheme:dark){.w{--bg:#172554;--ink:#f4f7ff;--mute:#bcc5e3;--line:#3c4d8a;--soft:#0f1a40;--b:#9b8cff;--on:#0b1026;--ok:#64d8cb}}' +
    'button{font:inherit;color:inherit;cursor:pointer;border:0;background:none;min-height:44px}button:focus-visible,input:focus-visible,a:focus-visible{outline:3px solid var(--bt);outline-offset:2px}' +
    '.open{display:flex;align-items:center;gap:10px;background:var(--b);color:var(--on);font-weight:600;padding:0 20px;min-height:52px;border-radius:26px;box-shadow:0 8px 26px rgba(11,16,38,.28);transition:transform .16s ease-out}.open:active{transform:scale(.97)}' +
    '.box{display:flex;flex-direction:column;width:min(380px,calc(100vw - 24px));height:min(620px,calc(100vh - 36px));height:min(620px,calc(100dvh - 36px));background:var(--bg);border:1px solid var(--line);border-radius:22px;overflow:hidden;box-shadow:0 22px 60px rgba(11,16,38,.32)}' +
    '[hidden]{display:none!important}.top{display:flex;align-items:center;gap:10px;padding:12px 8px 10px 14px}.face{width:64px;height:64px;flex:none;border-radius:50%;overflow:hidden}.face svg,.face img{width:100%;height:100%;display:block;object-fit:cover}' +
    '.id{flex:1;min-width:0}.id b{display:block;font-size:1.1rem;line-height:1.2}.id span{display:block;color:var(--mute);font-size:.86rem;line-height:1.35}.x{width:44px;font-size:1.5rem;line-height:1}' +
    '.log{flex:1;overflow-y:auto;padding:8px 14px 14px;display:flex;flex-direction:column;gap:10px;overscroll-behavior:contain}.m{max-width:88%;padding:10px 14px;border-radius:16px 16px 16px 4px;background:var(--soft);overflow-wrap:anywhere;white-space:pre-wrap}' +
    '.m.q{align-self:flex-end;background:var(--b);color:var(--on);border-radius:16px 16px 4px 16px}.m small{display:block;margin-top:6px;color:var(--ok);font-weight:600;font-size:.84rem}.m small a{color:inherit;display:inline-flex;align-items:center;min-height:28px;margin-left:8px}.ai{margin:0;padding:6px 14px;font-size:.84rem;line-height:1.4;color:var(--mute);border-bottom:1px solid var(--line);display:flex;flex-wrap:wrap;gap:0 10px;align-items:center}.ai button{color:var(--bt);font-weight:600;text-decoration:underline;padding:0;min-height:32px}.reach{display:flex;flex-direction:column;align-items:flex-start;margin-top:4px}.reach a{color:var(--bt);font-weight:600;min-height:44px;display:inline-flex;align-items:center;overflow-wrap:anywhere}' +
    '.sug{display:flex;flex-direction:column;align-items:flex-start;gap:6px}.sug button{border:1px solid var(--line);border-radius:14px;padding:8px 14px;text-align:left;color:var(--bt);font-weight:600;line-height:1.35}' +
    'form{display:flex;gap:8px;padding:10px 12px;border-top:1px solid var(--line)}input{flex:1;min-width:0;font:inherit;color:var(--ink);background:var(--bg);border:1px solid var(--mute);border-radius:12px;min-height:44px;padding:0 12px}input::placeholder{color:var(--mute);opacity:1}' +
    '.send{background:var(--b);color:var(--on);font-weight:600;border-radius:12px;padding:0 16px}.send:disabled{opacity:.6;cursor:default}.foot{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:0 12px;padding:0 14px 8px;font-size:.84rem;color:var(--mute)}.foot a,.foot button{color:var(--mute);text-decoration:underline;min-height:32px;display:inline-flex;align-items:center;padding:0}' +
    '@media(max-width:480px){.w.on{left:12px;right:12px;bottom:12px}.box{width:100%;height:min(620px,calc(100dvh - 24px))}}@media(prefers-reduced-motion:reduce){.open{transition:none}}';

  function el(tag, cls, text) { var n = document.createElement(tag); if (cls) n.className = cls; if (text !== undefined) n.textContent = text; return n; }
  function start() {
    fetch(API + 'agent?slug=' + encodeURIComponent(slug), { credentials: 'omit' }).then(function (r) {
      return r.json().then(function (d) { if (!d.ok) throw new Error(d.error || 'off'); build(d); });
    }).catch(function (e) { if (window.console) console.info('Agent Studio: the button for "' + slug + '" is not shown. ' + e.message); });
  }

  function build(d) {
    var lang = fr ? 'fr' : 'en', face = null, busy = false, greeted = false;
    var host = el('div'), root = host.attachShadow({ mode: 'open' }), st = el('style'); st.textContent = CSS;
    var w = el('div', 'w' + (d.side === 'left' ? ' left' : '')), open = el('button', 'open'), box = el('div', 'box');
    open.type = 'button'; open.setAttribute('aria-expanded', 'false'); open.setAttribute('aria-haspopup', 'dialog');
    box.hidden = true; box.setAttribute('role', 'dialog');
    var top = el('div', 'top'), fbox = el('div', 'face'), id = el('div', 'id'), nm = el('b', '', d.name), tag = el('span'), x = el('button', 'x', '\u00d7');
    fbox.setAttribute('aria-hidden', 'true'); x.type = 'button'; id.append(nm, tag); top.append(fbox, id, x);
    var ai = el('p', 'ai'), ait = el('span'), aib = el('button'); aib.type = 'button'; ai.append(ait, aib);
    if (d.color) paint(d.color);
    if (d.text_only) fbox.hidden = true;
    var log = el('div', 'log'); log.setAttribute('role', 'log'); log.setAttribute('aria-live', 'polite'); log.tabIndex = 0;
    var form = el('form'), inp = el('input'), send = el('button', 'send'); inp.maxLength = 300; inp.autocomplete = 'off'; send.type = 'submit'; form.append(inp, send);
    var foot = el('div', 'foot'), sw = el('button'), full = el('a'); sw.type = 'button'; full.href = BASE + d.talk; full.target = '_blank'; full.rel = 'noopener'; foot.append(sw, full);
    var note = d.demo ? el('div', 'foot') : null;
    box.append(top, ai, log, form, foot); if (note) box.append(note);
    w.append(open, box); root.append(st, w); document.body.append(host);

    function t(k, v) { return T[lang][k].replace(/\{\w\}/, v || ''); }
    function words() {
      open.textContent = d.label || t('ask', d.name); box.setAttribute('aria-label', t('chat', d.name)); box.lang = lang;
      x.setAttribute('aria-label', t('close')); inp.placeholder = t('type'); inp.setAttribute('aria-label', t('type')); send.textContent = t('send');
      ait.textContent = t('ai') + (d.keep_days ? ' ' + t('keep', d.keep_days) : ''); aib.textContent = t('person'); sw.textContent = t('other'); sw.lang = lang === 'en' ? 'fr' : 'en'; full.textContent = t('full'); tag.textContent = d['tagline_' + lang] || ''; if (note) note.textContent = t('demo');
    }
    function paint(hex) {                    // the website's own colour: black or white on it, whichever reads better, and plain ink for text
      var c = [1, 3, 5].map(function (i) { var v = parseInt(hex.substr(i, 2), 16) / 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); });
      var l = 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
      w.style.setProperty('--b', hex); w.style.setProperty('--on', 1.05 / (l + 0.05) >= (l + 0.05) / 0.05 ? '#fff' : '#000'); w.style.setProperty('--bt', 'var(--ink)');
    }
    function reach(m, c, urgent) {
      var box = el('div', 'reach'), one = function (text, href) { var a = el('a', '', text); a.href = href; if (/^http/.test(href)) { a.target = '_blank'; a.rel = 'noopener nofollow'; } box.append(a); };
      var tel = function (p) { return 'tel:' + p.replace(/(ext|poste|#).*$/, '').replace(/[^0-9+]/g, ''); };
      if (urgent && c.urgent_phone) one(t('urgent', c.urgent_phone), tel(c.urgent_phone));
      if (c.phone) one(t('call', c.phone), tel(c.phone));
      if (c.email) one(c.email, 'mailto:' + c.email);
      if (/^https?:/.test(c.link || '')) one(c.link.replace(/^https?:\/\//, ''), c.link);
      if (box.children.length) m.append(box);
    }
    function add(text, cls, by) {
      var m = el('div', 'm' + (cls ? ' ' + cls : ''), text); m.lang = lang; if (by) m.append(el('small', '', t('by', by)));
      log.append(m); log.scrollTop = log.scrollHeight; return m;
    }
    function greet() {
      log.textContent = ''; add(d['greeting_' + lang] || d.name);
      var s = el('div', 'sug'); (d['suggest_' + lang] || []).slice(0, 3).forEach(function (q) {
        var b = el('button', '', q); b.type = 'button'; b.onclick = function () { ask(q); inp.focus(); }; s.append(b); });
      log.append(s); log.scrollTop = 0;
    }
    function drawFace() {
      if (d.text_only) return;
      if (d.poster) { var i = el('img'); i.alt = ''; i.src = new URL(d.poster, BASE).href; fbox.append(i); return; }
      function go() { try { face = new window.AS.Face(fbox, d.face || {}, { live: false }); } catch (e) { fbox.hidden = true; } }
      if (window.AS && window.AS.Face) return go();
      var s = el('script'); s.src = THEME + 'as-face.js'; s.onload = go; s.onerror = function () { fbox.hidden = true; }; document.head.append(s);
    }
    function show(on) {
      box.hidden = !on; open.hidden = on; w.classList.toggle('on', on); open.setAttribute('aria-expanded', String(on));
      if (!on) return open.focus();
      if (!greeted) { greeted = true; drawFace(); greet(); }
      inp.focus();
    }
    function ask(q) {
      q = q.trim(); if (busy || q.length < 2) return;
      busy = send.disabled = true; add(q, 'q'); var wait = add(t('thinking'));
      fetch(API + 'ask', { method: 'POST', credentials: 'omit', headers: { 'content-type': 'text/plain' }, body: JSON.stringify({ slug: slug, question: q, lang: lang }) })
        .then(function (r) { return r.json(); }).then(function (r) {
          wait.remove(); if (!r.ok) return add(r.error || t('oops'));
          if (r.lang && r.lang !== lang) { lang = r.lang; words(); }
          var m = add(r.text, '', r.by);
          if (r.proof) { var a = el('a', '', t('rec')), sm = m.querySelector('small'); a.href = BASE + r.proof; a.target = '_blank'; a.rel = 'noopener'; if (sm) sm.append(a); }
          if (r.person) reach(m, r.person, r.kind === 'handover');
          log.scrollTop = log.scrollHeight; if (face && face.say) face.say(r.text, lang, false);
        }).catch(function () { wait.remove(); add(t('oops')); }).then(function () { busy = send.disabled = false; });
    }
    open.onclick = function () { show(true); }; x.onclick = function () { show(false); };
    box.addEventListener('keydown', function (e) { if (e.key === 'Escape') { e.stopPropagation(); show(false); } });
    form.onsubmit = function (e) { e.preventDefault(); var q = inp.value; if (busy) return; inp.value = ''; ask(q); };
    aib.onclick = function () { ask(t('personq')); };
    sw.onclick = function () { lang = lang === 'en' ? 'fr' : 'en'; words(); if (log.children.length <= 2) greet(); };
    words();
  }
  if (document.body) start(); else document.addEventListener('DOMContentLoaded', start);
})();
