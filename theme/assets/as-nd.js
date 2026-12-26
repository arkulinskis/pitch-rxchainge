/* Agent Studio's approval line in 3D (needs nd-stage.js; as-face.js for the drawn face). Every card is a real topic,
   standing at the station where it really is: sources, drafts, the approval gate, the rack of live answers, the shelf
   of paused ones, and the tray of questions nobody can answer yet. A question can travel along the front rail:
   an approved card rises to the face, or the question ends in the tray, at the barrier or at the paused shelf.

     var p = AS.path(el, data, onPick)
       data = { key, sources, gaps, second, face, cards: [{id, at: "draft"|"review"|"ready"|"live"|"held"}] }
       p.set(data)              cards glide to their new station (also from the last time this key was drawn)
       p.ride(kind, id)         kind "answer" | "held" | "unknown" | "refused"; id = the topic for answer and held
       p.focus(station)         light one station ("" = all)
       p.dispose()
     onPick(id)                 a card was pressed (every card is also a normal row in the page's list) */
(function () {
  'use strict';
  var AS = window.AS = window.AS || {}, memory = {};
  var X = { sources: -5.1, draft: -2.75, review: -0.15, live: 2.75, face: 5.55 };

  function build(ctx, P) {
    var T = ctx.THREE, S = ctx.scene, R = ctx.renderer, cards = {}, rideJob = null, focus = '', time = 0;
    R.shadowMap.enabled = true; R.shadowMap.type = T.PCFSoftShadowMap;
    R.outputColorSpace = T.SRGBColorSpace; R.toneMapping = T.ACESFilmicToneMapping; R.toneMappingExposure = 1.12;
    var root = new T.Group(); S.add(root);

    // ---- light: warm key with shadow, violet fill, teal rim
    var hemi = new T.HemisphereLight(0xffffff, 0x3a3f70, 1.0); S.add(hemi);
    var key = new T.DirectionalLight(0xfff3e2, 2.5); key.position.set(-4, 9, 6); key.castShadow = true;
    key.shadow.mapSize.set(ctx.small ? 1024 : 2048, ctx.small ? 1024 : 2048); key.shadow.radius = 6; key.shadow.bias = -0.0006; key.shadow.normalBias = 0.03;
    var sc = key.shadow.camera; sc.left = -9; sc.right = 9; sc.top = 6; sc.bottom = -6; sc.near = 1; sc.far = 24; S.add(key);
    var fill = new T.DirectionalLight(0x9b8cff, 1.1); fill.position.set(7, 4, 3); S.add(fill);
    var rim = new T.DirectionalLight(0x64d8cb, 1.3); rim.position.set(2, 4, -8); S.add(rim);

    var mats = {
      deck: new T.MeshStandardMaterial({ roughness: 0.62, metalness: 0.04 }), tray: new T.MeshStandardMaterial({ roughness: 0.5, metalness: 0.08 }),
      frame: new T.MeshStandardMaterial({ roughness: 0.32, metalness: 0.35 }), good: new T.MeshStandardMaterial({ roughness: 0.35, metalness: 0.1 }),
      warn: new T.MeshStandardMaterial({ roughness: 0.4 }), bad: new T.MeshStandardMaterial({ roughness: 0.4 }),
      paper: new T.MeshStandardMaterial({ color: 0xf7f4ec, roughness: 0.8 }), rail: new T.MeshStandardMaterial({ roughness: 0.4, metalness: 0.2 }),
      card: new T.MeshStandardMaterial({ color: 0xffffff, roughness: 0.55 }), tab: new T.MeshStandardMaterial({ color: 0xffffff, roughness: 0.35 }),
      books: [0x7a68e8, 0x2f9d90, 0xd9a441, 0xc65d7b, 0x4a5fb5].map(function (c) { return new T.MeshStandardMaterial({ color: c, roughness: 0.6 }); }),
      orb: new T.MeshStandardMaterial({ color: 0xffffff, roughness: 0.25, emissiveIntensity: 0.9 }), face: new T.MeshStandardMaterial({ color: 0xffffff, roughness: 0.55 }),
      ring: new T.MeshStandardMaterial({ roughness: 0.3, metalness: 0.2, emissiveIntensity: 0 })
    };
    var tone = {};
    function tint() {
      var dark = ctx.color('--c-bg', '#0B1026').getHSL({}).l < 0.4;
      tone = { good: ctx.color('--c-good', '#64D8CB'), brand: ctx.color('--c-brand', '#9B8CFF'), warn: ctx.color('--c-warn', '#F2B45C'),
               bad: ctx.color('--c-bad', '#FF9C94'), idle: new T.Color(dark ? 0x7f8bc0 : 0x8b94bd) };
      mats.deck.color.set(dark ? 0x26356f : 0xd3d8f0); mats.tray.color.set(dark ? 0x35468c : 0xb9c1e6); mats.frame.color.copy(tone.brand);
      mats.good.color.copy(tone.good); mats.warn.color.copy(tone.warn); mats.bad.color.copy(tone.bad); mats.rail.color.set(dark ? 0x6f7fc4 : 0x8a94cf);
      mats.orb.color.copy(tone.brand); mats.orb.emissive.copy(tone.brand); mats.ring.color.copy(tone.good); mats.ring.emissive.copy(tone.good);
      hemi.intensity = dark ? 0.95 : 1.5; key.intensity = dark ? 2.5 : 2.2;
    }

    // ---- geometry: everything has rounded, bevelled edges
    function slab(w, h, d, r, bevel) {   // w x d on the floor, h high, centred, bottom at 0
      var b = bevel === undefined ? 0.04 : bevel, s = new T.Shape(), x = w / 2 - b, y = d / 2 - b; r = Math.min(r, x, y);
      s.moveTo(-x + r, -y); s.lineTo(x - r, -y); s.quadraticCurveTo(x, -y, x, -y + r); s.lineTo(x, y - r); s.quadraticCurveTo(x, y, x - r, y);
      s.lineTo(-x + r, y); s.quadraticCurveTo(-x, y, -x, y - r); s.lineTo(-x, -y + r); s.quadraticCurveTo(-x, -y, -x + r, -y);
      var g = new T.ExtrudeGeometry(s, { depth: Math.max(0.001, h - 2 * b), bevelEnabled: true, bevelSize: b, bevelThickness: b, bevelSegments: 3, curveSegments: 8 });
      g.rotateX(-Math.PI / 2); g.translate(0, b, 0); return g;
    }
    function add(g, m, x, y, z, parent, noShadow) {
      var o = new T.Mesh(g, m); o.position.set(x || 0, y || 0, z || 0); o.castShadow = !noShadow; o.receiveShadow = true; (parent || root).add(o); return o;
    }
    add(slab(13.6, 0.34, 5.6, 0.7, 0.1), mats.deck, 0.15, -0.34, 0.25, root, true);
    // the line the work follows, let into the deck, and the rail a question rolls along
    add(slab(10.6, 0.035, 0.14, 0.07, 0.012), mats.rail, 0.2, 0, -0.35, root, true);
    add(slab(8.4, 0.05, 0.09, 0.045, 0.015), mats.rail, -1.5, 0, 1.46, root, true); add(slab(8.4, 0.05, 0.09, 0.045, 0.015), mats.rail, -1.5, 0, 1.72, root, true);

    // sources: a pile of books, as many as there are (up to 5)
    var books = [], bg = slab(1.45, 0.26, 1.05, 0.07, 0.035), pg = slab(1.36, 0.19, 1.02, 0.03, 0.01);
    add(slab(2.0, 0.12, 1.7, 0.2), mats.tray, X.sources, 0, -0.45);
    for (var i = 0; i < 5; i++) {
      var bk = new T.Group(); bk.position.set(X.sources + [0, 0.07, -0.05, 0.05, -0.02][i], 0.12 + i * 0.265, -0.45); bk.rotation.y = [0.05, -0.12, 0.16, -0.04, 0.1][i];
      add(bg, mats.books[i], 0, 0, 0, bk); add(pg, mats.paper, 0.055, 0.035, 0.03, bk); root.add(bk); books.push(bk);
    }
    // drafts: an open tray, leaning toward you
    function tray(x, z, w, d, m) {
      var g = new T.Group(); g.position.set(x, 0, z); root.add(g);
      add(slab(w, 0.1, d, 0.14), m || mats.tray, 0, 0, 0, g);
      add(slab(w, 0.26, 0.09, 0.04, 0.03), m || mats.tray, 0, 0, -d / 2 + 0.05, g); add(slab(0.09, 0.26, d, 0.04, 0.03), m || mats.tray, -w / 2 + 0.05, 0, 0, g);
      add(slab(0.09, 0.26, d, 0.04, 0.03), m || mats.tray, w / 2 - 0.05, 0, 0, g); return g;
    }
    tray(X.draft, -0.45, 2.15, 1.75);
    // the approval gate: two posts, a lintel and the stamp. A second approver = a second gate
    function gate(x) {
      var g = new T.Group(); g.position.set(x, 0, -0.45); root.add(g);
      var post = new T.CylinderGeometry(0.1, 0.12, 2.0, 24); post.translate(0, 1.0, 0);
      add(post, mats.frame, 0, 0, -0.98, g); add(post, mats.frame, 0, 0, 0.98, g);
      var foot = slab(0.5, 0.12, 0.5, 0.2); add(foot, mats.tray, 0, 0, -0.98, g); add(foot, mats.tray, 0, 0, 0.98, g);
      var top = add(slab(0.3, 0.26, 2.4, 0.12, 0.05), mats.frame, 0, 1.95, 0, g);
      var st = new T.Group(); st.position.set(0, 1.95, 0); g.add(st);
      var neck = new T.CylinderGeometry(0.07, 0.07, 0.5, 20); neck.translate(0, -0.25, 0); add(neck, mats.tray, 0, 0, 0, st);
      var pad = new T.CylinderGeometry(0.34, 0.38, 0.16, 40); pad.translate(0, -0.56, 0); add(pad, mats.good, 0, 0, 0, st);
      g.userData.stamp = st; return g;
    }
    var gate1 = gate(X.review + 0.55), gate2 = gate(X.review + 1.15); gate2.visible = false;
    // the rack of live answers: three grooved steps, cards stand upright
    for (var s = 0; s < 3; s++) add(slab(2.35, 0.2 + s * 0.26, 0.56, 0.08, 0.035), mats.tray, X.live, 0, 0.2 - s * 0.56);
    // paused shelf and "nobody knows yet" tray, in front
    tray(X.live + 0.2, 1.95, 2.0, 0.95); tray(-3.6, 2.45, 1.9, 0.72);
    // the barrier for subjects that are off limits
    var bar = new T.Group(); bar.position.set(-1.75, 0, 2.3); root.add(bar);
    add(new T.CylinderGeometry(0.11, 0.14, 0.62, 24).translate(0, 0.31, 0), mats.frame, 0, 0, 0, bar);
    var arm = new T.Group(); arm.position.set(0, 0.56, 0); bar.add(arm);
    var ag = slab(0.11, 0.11, 1.35, 0.05, 0.03); ag.translate(0, 0, -0.62); add(ag, mats.bad, 0, 0, 0, arm); arm.rotation.x = 1.25;
    // the face on its stand
    var head = new T.Group(); head.position.set(X.face, 1.55, -0.25); head.rotation.y = -0.3; root.add(head);
    var disc = new T.CylinderGeometry(0.95, 0.95, 0.12, 72); disc.rotateX(Math.PI / 2); add(disc, mats.tray, 0, 0, -0.02, head);
    var pic = add(new T.CircleGeometry(0.88, 72), mats.face, 0, 0, 0.05, head, true); pic.receiveShadow = false;
    var ring = add(new T.TorusGeometry(0.98, 0.075, 20, 96), mats.ring, 0, 0, 0.03, head);
    add(new T.CylinderGeometry(0.09, 0.11, 0.9, 24).translate(0, -1.2, 0), mats.frame, 0, 0, -0.05, head);
    add(slab(1.25, 0.14, 1.0, 0.4), mats.tray, X.face, 0, -0.25);

    // ---- cards: one instanced mesh for the paper, one for the coloured tab
    var MAX = 64, cg = slab(0.62, 0.05, 0.44, 0.05, 0.015); cg.rotateX(Math.PI / 2); cg.translate(0, 0.24, 0);   // upright, bottom at 0
    var tg = slab(0.62, 0.066, 0.1, 0.04, 0.012); tg.rotateX(Math.PI / 2); tg.translate(0, 0.43, 0.0);
    var lg = slab(0.4, 0.056, 0.03, 0.012, 0.004); lg.rotateX(Math.PI / 2);
    var paper = new T.InstancedMesh(cg, mats.card, MAX), tab = new T.InstancedMesh(tg, mats.tab, MAX), ink = new T.InstancedMesh(lg, new T.MeshStandardMaterial({ color: 0x9aa2c4, roughness: 0.7 }), MAX * 2);
    [paper, tab, ink].forEach(function (m) { m.frustumCulled = false; m.castShadow = m !== ink; m.receiveShadow = true; m.count = 0; root.add(m); });
    ctx.pickables.push(paper);
    var orb = add(new T.SphereGeometry(0.17, 32, 24), mats.orb, 0, 0, 0); orb.visible = false;
    var slips = []; var sg = slab(0.5, 0.03, 0.34, 0.03, 0.008);
    for (i = 0; i < 6; i++) { var sl = add(sg, mats.warn, -4.15 + i * 0.22, 0.12 + i * 0.03, 2.45 + (i % 2) * 0.05); sl.rotation.y = (i % 3 - 1) * 0.2; sl.visible = false; slips.push(sl); }

    var CAP = { draft: 12, review: 6, ready: 4, live: 18, held: 6 };
    function place(at, i, n) {   // where card i of n stands: position, rotation (x = lean back)
      var col, row;
      if (at === 'draft') { col = i % 3; row = Math.floor(i / 3); return [X.draft - 0.62 + col * 0.62, 0.13 + row * 0.055, -0.2 - row * 0.05, -1.45, (col - 1) * -0.06]; }
      if (at === 'review') { var sp = Math.min(0.28, 1.1 / Math.max(1, n)); return [X.review - 0.85 + i * sp, 0.02, -0.75 + i * 0.34, -0.12, 0.62]; }
      if (at === 'ready') return [X.live - 1.5 - i * 0.05, 0.02, -0.75 + i * 0.36, -0.12, 0.62];
      if (at === 'held') { col = i % 3; row = Math.floor(i / 3); return [X.live - 0.35 + col * 0.56, 0.13 + row * 0.055, 2.12 - row * 0.04, -1.45, 0.05 * (col - 1)]; }
      var k = Math.min(n, 18), per = k <= 6 ? 3 : 6, step = per === 3 ? 0.7 : 0.35;
      row = Math.floor(i / per); col = i % per;
      return [X.live - (per - 1) * step / 2 + col * step, 0.19 + row * 0.26, 0.24 - row * 0.56 + (per === 6 ? (col % 2) * 0.1 - 0.05 : 0), -0.2, 0];
    }
    var list = [], D = {}, dummy = new T.Object3D(), col = new T.Color(), gone = new T.Matrix4().makeScale(0, 0, 0);
    function set(data, first) {
      D = data || {}; var groups = {}, old = first ? (memory[D.key] || {}) : cards; cards = {}; list = [];
      (D.cards || []).forEach(function (c) { (groups[c.at] = groups[c.at] || []).push(c); });
      Object.keys(groups).forEach(function (at) {
        groups[at].slice(0, CAP[at] || 0).forEach(function (c, i, a) {
          if (list.length >= MAX) return;
          var p = place(at, i, a.length), o = old[c.id];
          var card = { id: c.id, at: at, to: p, p: (o ? o.p : p).slice(), lift: 0 };
          if (o && o.at !== at && !ctx.still) card.jump = 0.0001; else card.p = p.slice();
          cards[c.id] = card; list.push(card);
        });
      });
      memory[D.key] = cards;
      books.forEach(function (b, i) { b.visible = i < Math.min(5, D.sources || 0); });
      slips.forEach(function (b, i) { b.visible = i < Math.min(6, D.gaps || 0); });
      gate2.visible = !!D.second; face(D.face); draw(0);
    }
    var lastFace = '';
    function face(cfg) {
      var k = JSON.stringify(cfg || {}); if (k === lastFace) return; lastFace = k;
      var im = new Image(), photo = cfg && cfg.photo, c = document.createElement('canvas'); c.width = c.height = 512;
      im.onload = function () {
        c.getContext('2d').drawImage(im, 0, 0, 512, 512);
        var t = new T.CanvasTexture(c); t.colorSpace = T.SRGBColorSpace; t.anisotropy = 4; if (mats.face.map) mats.face.map.dispose(); mats.face.map = t; mats.face.needsUpdate = true; P.redraw();
      };
      if (photo) im.src = '_/theme/faces/' + encodeURIComponent(photo) + '.jpg';
      else if (AS.faceSVG) {
        var svg = AS.faceSVG(cfg || {}); if (!/xmlns=/.test(svg)) svg = svg.replace('<svg', '<svg xmlns="http://www.w3.org/2000/svg"');
        if (!/<svg[^>]* width=/.test(svg)) svg = svg.replace('<svg', '<svg width="512" height="512"');
        im.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(svg);
      }
    }
    function colour(c) { return c.at === 'live' ? tone.good : c.at === 'held' ? tone.bad : c.at === 'ready' ? tone.brand : c.at === 'review' ? tone.warn : tone.idle; }
    function draw(dt) {
      var n = 0;
      list.forEach(function (c, i) {
        if (c.jump) {
          c.jump = Math.min(1, c.jump + dt / 1.1); var e = 1 - Math.pow(1 - c.jump, 3);
          if (!c.from) c.from = c.p.slice();
          for (var k = 0; k < 5; k++) c.p[k] = c.from[k] + (c.to[k] - c.from[k]) * e;
          c.lift = Math.sin(Math.PI * c.jump) * 1.1; if (c.jump >= 1) { c.jump = 0; c.from = null; c.lift = 0; }
        }
        var p = c.p, o = c.over;   // over = position while it is being spoken
        dummy.position.set(o ? o[0] : p[0], (o ? o[1] : p[1]) + c.lift, o ? o[2] : p[2]);
        dummy.rotation.set(o ? o[3] : p[3], o ? o[4] : p[4], 0, 'YXZ'); dummy.scale.setScalar(o ? o[5] : 1); dummy.updateMatrix();
        paper.setMatrixAt(i, dummy.matrix); tab.setMatrixAt(i, dummy.matrix);
        col.copy(colour(c)); if (focus && focus !== c.at) col.lerp(tone.idle, 0.75); tab.setColorAt(i, col);
        col.set(0xffffff); if (focus && focus !== c.at) col.multiplyScalar(0.55); paper.setColorAt(i, col);
        var m = dummy.matrix.clone(), off = new T.Matrix4();
        ink.setMatrixAt(n++, m.clone().multiply(off.makeTranslation(-0.04, 0.27, 0.0))); ink.setMatrixAt(n++, m.multiply(off.makeTranslation(-0.08, 0.17, 0.0)));
      });
      paper.count = tab.count = list.length; ink.count = n;
      [paper, tab, ink].forEach(function (m) { m.instanceMatrix.needsUpdate = true; if (m.instanceColor) m.instanceColor.needsUpdate = true; });
      paper.computeBoundingSphere();
    }

    // ---- a question on its way
    function ease(t) { t = Math.max(0, Math.min(1, t)); return t * t * (3 - 2 * t); }
    function reset() { if (rideJob && rideJob.card) { rideJob.card.over = null; rideJob.card.lift = 0; } orb.visible = false; orb.scale.setScalar(1); arm.rotation.x = 1.25; mats.ring.emissiveIntensity = 0; mats.ring.color.copy(tone.good); rideJob = null; }
    function ride(kind, id) {
      reset(); var card = cards[id]; if ((kind === 'answer' || kind === 'held') && !card) card = null;
      rideJob = { kind: kind, card: card, t: 0 }; if (ctx.still) { step(9); draw(0); } P.redraw();
    }
    function step(dt) {
      var j = rideJob; if (!j) return; j.t += dt; var t = j.t, stop = j.kind === 'answer' ? 1.9 : j.kind === 'held' ? 2.2 : j.kind === 'refused' ? -2.1 : -3.6;
      var go = ease(t / 1.5), x0 = -5.6;
      orb.visible = t < 5.5; orb.position.set(x0 + (stop - x0) * go, 0.23, 1.59); orb.rotation.z = -orb.position.x / 0.17;
      if (j.kind === 'answer' && j.card) {
        var up = ease((t - 1.4) / 1.1), p = j.card.p, q = [X.face - 1.5, 1.15, 0.75, 0, 0.12, 1.9];
        orb.position.y += ease((t - 1.35) / 0.5) * 0.5; orb.scale.setScalar(Math.max(0.001, 1 - ease((t - 1.5) / 0.5)));
        j.card.over = [p[0] + (q[0] - p[0]) * up, p[1] + (q[1] - p[1]) * up + Math.sin(Math.PI * up) * 0.5, p[2] + (q[2] - p[2]) * up, p[3] * (1 - up), p[4] + (q[4] - p[4]) * up, 1 + 0.9 * up];
        mats.ring.emissiveIntensity = up * (1.1 + 0.35 * Math.sin(t * 7));
      } else if (j.kind === 'held' && j.card) {
        orb.position.y += Math.abs(Math.sin(Math.max(0, t - 1.5) * 5)) * 0.18 * Math.max(0, 1 - (t - 1.5) / 1.5);
        j.card.lift = ease((t - 1.4) / 0.6) * 0.38; mats.ring.color.lerp(tone.bad, ease((t - 1.5) / 0.5));
      } else if (j.kind === 'refused') {
        arm.rotation.x = 1.25 - ease((t - 0.7) / 0.5) * 1.25; var bk = ease((t - 1.6) / 1.2); orb.position.x -= bk * 1.5;
      } else if (j.kind === 'unknown') {
        var dn = ease((t - 1.4) / 0.7); orb.position.set(orb.position.x, 0.23 + Math.sin(Math.PI * dn) * 0.7, 1.59 + dn * 0.86);
      }
    }

    tint(); set(P.data, true);
    var obs = new MutationObserver(function () { tint(); draw(0); P.redraw(); }); obs.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme', 'class'] });
    P.api = { set: function (d) { set(d, false); }, ride: ride, focus: function (f) { focus = f || ''; draw(0); } };
    if (P.wait) { ride(P.wait[0], P.wait[1]); P.wait = null; }
    return {
      frame: function (t, dt) {
        time += dt; step(dt); draw(dt); head.rotation.y = -0.3 + Math.sin(time * 0.6) * 0.05;
        var w = list.some(function (c) { return c.at === 'review'; }), a = Math.pow(Math.max(0, Math.sin(time * 1.3)), 6) * 0.42;
        gate1.userData.stamp.position.y = 1.95 - (w ? a : 0);
      },
      resize: function (w, h) {   // keep the whole deck in view at any shape
        var c = ctx.camera, a = w / h, need = a < 1.15 ? 15.4 : 14.6, d = need / (2 * Math.tan(c.fov * Math.PI / 360) * a);
        d = Math.max(d, 6.2 / (2 * Math.tan(c.fov * Math.PI / 360))); var k = a < 1.15 ? 0.62 : 0.46;
        c.position.set(-0.6, 0.6 + d * Math.sin(k), 0.3 + d * Math.cos(k)); c.lookAt(0.15, a < 1.15 ? 0.1 : 0.18, 0.3);
      },
      pick: function (o, hit) { if (P.onPick && hit && hit.instanceId !== undefined && list[hit.instanceId]) P.onPick(list[hit.instanceId].id); },
      dispose: function () { obs.disconnect(); }
    };
  }

  AS.path = function (el, data, onPick) {
    var P = { data: data, onPick: onPick, api: null, wait: null, h: null };
    P.redraw = function () { if (P.h) P.h.redraw(); };
    if (window.ND) P.h = ND.stage(el, { fov: 26, camera: [0, 6, 14], look: [0, 0.4, 0], build: function (ctx) { return build(ctx, P); } });
    return {
      set: function (d) { P.data = d; if (P.api) { P.api.set(d); P.redraw(); } },
      ride: function (kind, id) { if (P.api) P.api.ride(kind, id); else P.wait = [kind, id]; },
      focus: function (f) { if (P.api) { P.api.focus(f); P.redraw(); } },
      dispose: function () { if (P.h) P.h.dispose(); }
    };
  };
})();
