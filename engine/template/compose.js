/* المُركِّب — builds one ad out of library parts (library/…). Nothing here knows any particular template:
   every scene, text motion, product motion, background, frame, transition, overlay and font arrives as data in ad.plan.
   Part code runs as `new Function(...)` in this page, with the helpers of base.js in scope (p, eo, back, rnd, el, …).

   ad.plan = {
     palette: {acc, acc2, ink, bg, bg2}, fonts: {head: font, body: font},
     bg: part, frame: part|null, overlays: [part], transitions: [part ×4], assets: {id: svg},
     scenes: {hook|hero|specs|price|cta: {scene: part, text_fx: part, product_fx: part, bg: part|null, params: {}}},
     extra: {id: part}            // more motions a scene may ask for by id
   }
   Contracts (what a part's `code` receives):
     scene, bg, frame, overlay : (api)                → may return t => {} ; or register with api.on(fn)
     text_fx                   : (n, q, x, i, P, t)   → style one word/line/block. q = 0→1 entering, x = 0→1 leaving
     product_fx                : (n, q, lt, x, P, t, i) → move the product. lt = seconds since it appeared
     transition                : (api, c, col)        → returns t => {} ; c = the cut time
   A part may set `legacy: "<name>"` instead of code to reuse a built-in transition/overlay of base.js. */
(function () {
  const ROLES = ['hook', 'hero', 'specs', 'price', 'cta'];
  const FN = {};
  const ARGS = { scene: ['api'], bg: ['api'], frame: ['api'], overlay: ['api'], text_fx: ['n', 'q', 'x', 'i', 'P', 't'], product_fx: ['n', 'q', 'lt', 'x', 'P', 't', 'i'], transition: ['api', 'c', 'col'] };
  function compile(part, kind) {
    const key = kind + ':' + part.id;
    if (!FN[key]) { try { FN[key] = new Function(...ARGS[kind], part.code || ''); } catch (e) { console.error('part failed to compile', part.id, e); FN[key] = () => null; } }
    return FN[key];
  }
  const run = (part, kind, ...a) => { try { return compile(part, kind)(...a); } catch (e) { console.error('part failed', part.id, e); return null; } };
  const scopeOf = id => 'S_' + String(id).replace(/[^a-zA-Z0-9_-]/g, '_');
  let css = '';
  function addCss(part) { if (part && part.css && !addCss[part.id]) { addCss[part.id] = 1; css += '\n' + part.css.replace(/\.X\b/g, '.' + scopeOf(part.id)); } }
  const P0 = (part, over) => Object.assign({}, (part && part.params) || {}, over || {});

  let L = [];                      // [fn(t)] in drawing order
  let layers = [];                 // [{node, s, e}]

  function fontCss(f, name) {
    if (!f || !f.faces) return '';
    return f.faces.map(x => `@font-face{font-family:${name};src:url(${x.src});font-weight:${x.weight || 700}${x.range ? ';unicode-range:' + x.range : ''}}`).join('\n');
  }

  function api(role, root, part, P, set) {
    const k = role ? sc(role) : { s: 0, d: A.total || 15, e: A.total || 15 };
    const reg = fn => { if (typeof fn === 'function') L.push(t => fn(t, t - k.s)); };
    const a = {
      A, role, s: k.s, d: k.d, e: k.e, root, P, set,
      at: f => k.s + k.d * f,
      el: (tag, cls, html, parent) => el(tag, cls, html, parent || root),
      on: reg,
      text: (node, content, o = {}) => textAnim(node, content, o, set, k),
      product: (node, o = {}) => productAnim(node, o, set, k),
      img: i => A.imgs[((i || 0) % A.imgs.length + A.imgs.length) % A.imgs.length],
      icon: id => (A.plan.assets || {})[id] || '',
      graphic: id => (A.plan.assets || {})[id] || '',
      iconFor: txt => { const s = String(txt || '').toLowerCase(); for (const [id, kw] of (A.plan.icon_keys || [])) if (kw.some(k => s.includes(String(k).toLowerCase()))) return (A.plan.assets || {})[id] || ''; return ''; },
      sfx, shake: shakeAt, flash: flashAt, impact, price: priceNow, lab, esc, hl, words,
      p, eo, ei, eio, back, cl, rnd, R, pick,
      font: w => w === 'body' ? 'var(--fb)' : 'var(--fh)',
      fit: (node, max, min, chars) => { const n = (node.textContent || '').length; node.style.fontSize = Math.max(min, Math.min(max, max * (chars || 14) / Math.max(n, 1))) + 'px'; },
    };
    return a;
  }

  // ------------------------------------------------------------------ text motion
  function textAnim(node, content, o, set, k) {
    const fx = (o.fx && (A.plan.extra || {})[o.fx]) || set.text_fx;
    const P = P0(fx, o.params);
    const split = o.split || P.split || 'words';
    const lines = Array.isArray(content) ? content : String(content ?? '').split('\n');
    let units;
    if (split === 'block') { node.innerHTML = lines.map(hl).join('<br>'); node.classList.add('tu'); units = [node]; }
    else if (split === 'lines') { node.innerHTML = lines.map(l => `<span class="tu tl">${hl(l)}</span>`).join(''); units = [...node.querySelectorAll('.tu')]; }
    else {
      units = words(lines, node); units.forEach(u => u.classList.add('tu'));
      const txt = lines.join(' '), lat = (txt.match(/[A-Za-z0-9]/g) || []).length, ar = (txt.match(/[\u0600-\u06FF]/g) || []).length;
      node.style.direction = lat > ar ? 'ltr' : 'rtl';      // word order follows the language, whatever the scene's css says
    }
    const at = o.at ?? (k.s + 0.12), st = o.stagger ?? P.stagger ?? 0.07, dur = o.dur ?? P.dur ?? 0.5;
    const out = o.out ?? (k.e - 0.28);
    const span = Math.min(st * units.length, Math.max(0.3, (out - at) * 0.55));
    const step = units.length > 1 ? span / (units.length - 1) : 0;
    const times = units.map((_, i) => at + (o.reverse ? (units.length - 1 - i) : i) * step);
    if (o.sound !== false) { const kind = o.sound || P.sound; if (kind) times.forEach((t0, i) => (i === 0 || P.sound_each) && sfx(t0, kind, P.gain || 0.7)); }
    L.push(t => units.forEach((u, i) => { const q = p(t, times[i], dur), x = P.exit === false ? 0 : p(t, out, 0.26); run(fx, 'text_fx', u, q, x, i, P, t); }));
    return { units, times, end: times[times.length - 1] + dur };
  }

  // ------------------------------------------------------------------ product motion
  function productAnim(node, o, set, k) {
    const fx = (o.fx && (A.plan.extra || {})[o.fx]) || set.product_fx;
    const P = P0(fx, o.params);
    node.classList.add('pbox');
    if (A.plan.product_backdrop) {
      const mat = el('div', 'a', null, node);
      Object.assign(mat.style, {inset:'-3%', background:A.plan.product_backdrop,
        borderRadius:'9%', boxShadow:'0 20px 60px #08132e25'});
      L.push(t => {mat.style.opacity = eo(p(t, o.at ?? k.s, .4)) * (1-p(t,k.e-.24,.24));});
      Object.assign(node.style,{borderRadius:'9%'});
    }
    const w = el('div', 'pw', null, node), im = document.createElement('img');
    if (A.plan.product_backdrop) w.style.position='relative';
    if (A.plan.product_backdrop) Object.assign(im.style,{maxWidth:'91%',maxHeight:'91%',borderRadius:'7%'});
    im.src = A.imgs[((o.img || 0) % A.imgs.length)]; w.appendChild(im);
    if (!A.plan.product_backdrop && o.shadow !== false) im.style.filter = `drop-shadow(0 ${o.lift || 50}px ${o.blur || 60}px rgba(0,0,0,${o.shadowA ?? 0.5}))`;
    const at = o.at ?? (k.s + 0.05), dur = o.dur ?? P.dur ?? 0.8, out = o.out ?? (k.e - 0.25), i = o.i || 0;
    if (P.sound && o.sound !== false) sfx(at + (P.sound_at || 0), P.sound, P.gain || 0.8);
    L.push(t => { const q = p(t, at, dur), x = P.exit === false || o.exit === false ? 0 : p(t, out, 0.25); run(fx, 'product_fx', w, q, Math.max(0, t - at), x, P, t, i); });
    return { node, wrap: w, img: im, at, end: at + dur };
  }

  window.T = {
    async setup(ad) {
      const plan = ad.plan || {};
      const pal = plan.palette || {};
      const r = document.documentElement.style;
      if (pal.acc) r.setProperty('--acc', pal.acc); if (pal.acc2) r.setProperty('--acc2', pal.acc2);
      r.setProperty('--ink', pal.ink || (plan.bg && plan.bg.ink) || '#ffffff'); r.setProperty('--bg', pal.bg || '#07043a'); r.setProperty('--bg2', pal.bg2 || pal.acc || '#3120ff');
      [['head', '--head'], ['card', '--card'], ['card_ink', '--card-ink']].forEach(([k, v]) => { if (pal[k]) r.setProperty(v, pal[k]); });   // a colour collection may set these too
      if (pal.fixed) {   // a colour collection: everything drawn must come from its colours and stay readable
        const lum = c => { const v = [1, 3, 5].map(i => parseInt(c.slice(i, i + 2), 16) / 255).map(x => x <= .03928 ? x / 12.92 : ((x + .055) / 1.055) ** 2.4); return .2126 * v[0] + .7152 * v[1] + .0722 * v[2]; };
        const con = (a, b) => { const x = lum(a), y = lum(b); return (Math.max(x, y) + .05) / (Math.min(x, y) + .05); };
        const hx = c => /^#[0-9a-f]{6}$/i.test(c || ''), on = c => con(c, '#16161d') > con(c, '#ffffff') ? '#16161d' : '#ffffff';
        const mix = (a, b, t) => '#' + [1, 3, 5].map(i => Math.round(parseInt(a.slice(i, i + 2), 16) * (1 - t) + parseInt(b.slice(i, i + 2), 16) * t).toString(16).padStart(2, '0')).join('');
        if (hx(pal.acc)) r.setProperty('--acc-ink', on(pal.acc)); if (hx(pal.acc2)) r.setProperty('--acc2-ink', on(pal.acc2));
        const card = hx(pal.card) ? pal.card : '#ffffff', cink = hx(pal.card_ink) && con(pal.card_ink, card) >= 3.5 ? pal.card_ink : on(card);
        const chi = [pal.head, pal.acc, pal.acc2, pal.card_ink].find(c => hx(c) && con(c, card) >= 3) || cink;
        r.setProperty('--card-hi', chi); r.setProperty('--card-mute', mix(cink, card, .4));
        const bgc = hx(pal.bg) ? (hx(pal.bg2) ? mix(pal.bg, pal.bg2, .5) : pal.bg) : null;
        if (bgc) { const ink = pal.ink && hx(pal.ink) && con(pal.ink, bgc) >= 3 ? pal.ink : on(bgc); const h2 = [pal.acc, pal.acc2, pal.head].find(c => hx(c) && con(c, bgc) >= 2) || ink; r.setProperty('--hi2', h2); r.setProperty('--hi2-ink', on(h2)); r.setProperty('--ink2', ink); }
        else { r.setProperty('--hi2', pal.acc || '#ff2d55'); }
      }
      if (pal.bg && pal.acc2) {   // text drawn in the secondary colour must stay readable on a collection background
        const lum = c => { const v = [1, 3, 5].map(i => parseInt(c.slice(i, i + 2), 16) / 255).map(x => x <= .03928 ? x / 12.92 : ((x + .055) / 1.055) ** 2.4); return .2126 * v[0] + .7152 * v[1] + .0722 * v[2]; };
        const con = (a, b) => { const x = lum(a), y = lum(b); return (Math.max(x, y) + .05) / (Math.min(x, y) + .05); };
        const ok = c => /^#[0-9a-f]{6}$/i.test(c || '') && con(c, pal.bg) >= 2.6 && (!pal.bg2 || con(c, pal.bg2) >= 2);
        r.setProperty('--hi', [pal.acc2, pal.head, pal.acc].find(ok) || (lum(pal.bg) > .4 ? '#111111' : '#ffffff'));
      }
      const fonts = plan.fonts || {};
      css += fontCss(fonts.head, 'FH') + '\n' + fontCss(fonts.body, 'FB');
      r.setProperty('--fh', fonts.head ? `FH, C` : 'C'); r.setProperty('--fb', fonts.body ? `FB, C` : 'C');
      ad.total = ad.total || Math.max(...ROLES.map(k => ad.scenes[k][0] + ad.scenes[k][1]));
      const cam = $('cam');
      const mk = (id, z) => { const d = el('div', 'a', null, cam); d.id = id; d.style.inset = '0'; d.style.zIndex = z; return d; };
      const bgL = mk('bgl', 1), scL = mk('scl', 5), frL = mk('frl', 28);
      const tx = el('div', 'a'); tx.id = 'tx'; Object.assign(tx.style, { inset: 0, zIndex: 45, pointerEvents: 'none' });
      const ov = el('div', 'a'); ov.id = 'ov'; Object.assign(ov.style, { inset: 0, zIndex: 35, pointerEvents: 'none' });

      if (plan.bg) { addCss(plan.bg); bgL.classList.add(scopeOf(plan.bg.id)); const f = run(plan.bg, 'bg', api(null, bgL, plan.bg, P0(plan.bg, plan.bg_params), {})); if (typeof f === 'function') L.push(f); }

      ROLES.forEach((role, ri) => {
        const set = (plan.scenes || {})[role]; if (!set || !set.scene) return;
        [set.scene, set.text_fx, set.product_fx, set.bg].forEach(addCss);
        const k = sc(role);
        const lay = el('div', 'a scene ' + scopeOf(set.scene.id), null, scL); lay.style.inset = '0'; lay.dataset.role = role;
        if (set.bg) { const b = el('div', 'a ' + scopeOf(set.bg.id), null, lay); b.style.inset = '0'; const f = run(set.bg, 'bg', api(role, b, set.bg, P0(set.bg, set.bg_params), set)); if (typeof f === 'function') L.push(t => f(t, t - k.s)); }
        const box = el('div', 'a', null, lay); box.style.inset = '0';
        const last = ri === ROLES.length - 1;
        layers.push({ node: lay, s: k.s, e: last ? 1e9 : k.e });
        const f = run(set.scene, 'scene', api(role, box, set.scene, P0(set.scene, set.params), set));
        if (typeof f === 'function') L.push(t => f(t, t - k.s));
      });

      if (plan.frame) { addCss(plan.frame); frL.classList.add(scopeOf(plan.frame.id)); const f = run(plan.frame, 'frame', api(null, frL, plan.frame, P0(plan.frame, plan.frame_params), {})); if (typeof f === 'function') L.push(f); }

      const cuts = ['hero', 'specs', 'price', 'cta'];
      B.txNames = []; B.ovNames = [];
      (plan.transitions || []).slice(0, 4).forEach((part, i) => {
        if (!part || ((plan.palette || {}).fixed && part.id === 'tr-burn')) { flashAt(sc(cuts[i]).s); return; }   // fire colours don't belong to a colour collection
        addCss(part);
        const txc = (plan.palette || {}).tx || [];
        const c = sc(cuts[i]).s, col = txc.length ? txc[i % txc.length] : pick(['var(--acc)', 'var(--acc)', 'var(--acc2)', '#fff', 'color-mix(in srgb,var(--acc) 60%,#000)']);
        let f = null;
        if (part.legacy && typeof TX !== 'undefined' && TX[part.legacy]) f = TX[part.legacy](c, col);
        else f = run(part, 'transition', api(null, tx, part, P0(part), {}), c, col);
        if (typeof f === 'function') B.tx.push(f);
        if (part.sound !== null) sfx(c - (part.sound_lead ?? 0.25), part.sound || 'whoosh', 0.8);
        B.txNames.push(part.id);
      });
      if (!(plan.transitions || []).length) cuts.forEach(k => flashAt(sc(k).s));
      (plan.overlays || []).forEach(part => {
        addCss(part); let f = null;
        if (part.legacy && typeof OVER !== 'undefined' && OVER[part.legacy]) f = OVER[part.legacy]();
        else { const box = el('div', 'a ' + scopeOf(part.id), null, ov); box.style.inset = '0'; f = run(part, 'overlay', api(null, box, part, P0(part), {})); }
        if (typeof f === 'function') B.ov.push(f);
        B.ovNames.push(part.id);
      });
      const st = document.createElement('style'); st.textContent = css; document.head.appendChild(st);
      document.body.style.fontFamily = 'var(--fb)';
      const ink = (pal.ink || (plan.bg && plan.bg.ink) || '#ffffff').replace('#', ''), lum = parseInt(ink.length === 3 ? ink.replace(/./g, '$&$&') : ink, 16);
      const light = (((lum >> 16) & 255) * .3 + ((lum >> 8) & 255) * .59 + (lum & 255) * .11) > 150;
      r.setProperty('--tsh', light ? '0 6px 28px rgba(0,0,0,.45)' : 'none');
    },
    render(t) {
      layers.forEach(l => { l.node.style.display = t >= l.s && t < l.e ? '' : 'none'; });
      for (const f of L) { try { f(t); } catch (e) { if (!f.err) { console.error(e); f.err = 1; } } }
    },
  };
})();
