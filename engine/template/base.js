/* Shared engine for all ad templates. A template defines window.T = {setup(ad), render(t)} and uses these helpers. */
const $ = id => document.getElementById(id);
const cl = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
const p = (t, s, d) => cl((t - s) / d);
const eo = x => 1 - Math.pow(1 - x, 3), ei = x => x * x * x, eio = x => x < .5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2;
const back = x => { const c = 2.2; return 1 + (c + 1) * Math.pow(x - 1, 3) + c * Math.pow(x - 1, 2); };
const rnd = i => { const x = Math.sin(i * 127.1 + 311.7) * 43758.5453; return x - Math.floor(x); };
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const hl = s => esc(s).replace(/\*([^*]+)\*/g, '<span class="c">$1</span>');
function S(el, o, tf, blur = 0) { if (!el) return; el.style.opacity = o; el.style.transform = tf || ''; el.style.filter = blur > 0.3 ? `blur(${blur}px)` : ''; }
function el(tag, cls, html, parent) { const e = document.createElement(tag); if (cls) e.className = cls; if (html != null) e.innerHTML = html; (parent || $('cam')).appendChild(e); return e; }

let A, SC, R;
const B = { impacts: [], shakes: [], flashes: [], sfx: [] };
function seeded(seed) { let s = (seed >>> 0) || 1; return () => { s ^= s << 13; s ^= s >>> 17; s ^= s << 5; return ((s >>> 0) % 1000003) / 1000003; }; }
const pick = arr => arr[Math.floor(R() * arr.length)];
const sc = k => ({ s: SC[k][0], d: SC[k][1], e: SC[k][0] + SC[k][1] });
function sfx(t, kind, gain = 1) { if (t >= 0) B.sfx.push([t, kind, gain]); }
function shakeAt(t, amp) { B.shakes.push([t, amp]); }
function flashAt(t, w = 0.14) { B.flashes.push([t, w]); }
window.fxInfo = () => ({ tx: B.txNames || [], ov: B.ovNames || [] });
function impact(t0, x, y, n = 14, color) {
  const r = el('div', 'a ring', null, $('fx')); r.style.left = x + 'px'; r.style.top = y + 'px'; if (color) r.style.borderColor = color;
  const ds = []; for (let i = 0; i < n; i++) { const d = el('div', 'a dust', null, $('fx')); d.style.left = x + 'px'; d.style.top = y + 'px'; if (color) d.style.background = color; ds.push([d, rnd(i + t0 * 7) * 6.283, 300 + rnd(i * 3 + t0) * 350]); }
  B.impacts.push({ t0, r, ds });
}
// words of a line -> spans; *word* or *two words* get the accent colour
function words(lines, box) {
  box.innerHTML = lines.map(l => { let on = false; return l.split(/\s+/).filter(Boolean).map(w => { const st = w.startsWith('*'), en = w.endsWith('*'); const c = on || st; if (st && !en) on = true; if (en) on = false; return `<span class="wd${c ? ' c' : ''}">${esc(w.replace(/\*/g, ''))}</span>`; }).join(''); }).join('<br>');
  return [...box.querySelectorAll('.wd')];
}
function priceNow(t, t0, d = 0.9) { const v = A.price_value || 0; return v ? Math.round(v * eo(p(t, t0, d))).toLocaleString('en-US') : A.price_text; }
const lab = (k, d) => { const v = (A.labels || {})[k]; return v === undefined || v === null ? d : v; };
function setText(id, v) { const e = $(id); if (!e) return; if (v) e.textContent = v; else e.style.display = 'none'; }
function waitImages() { return Promise.all([...document.images].map(im => im.complete ? 1 : new Promise(r => { im.onload = im.onerror = r; }))).then(() => document.fonts.ready); }

window.setup = async ad => {
  A = ad; SC = ad.scenes; R = seeded(ad.seed || 1);
  const r = document.documentElement.style; r.setProperty('--acc', ad.accent || '#3120ff'); r.setProperty('--acc2', ad.accent2 || '#4fe3ff');
  if (ad.logo && typeof ad.logo === 'object') {          // a logo from your logo library: style, corner and size chosen per video
    const L = el('div', `a lg-${ad.logo.style || 'card'} lg-${ad.logo.pos || 'tr'} lg-${ad.logo.size || 'm'}`, `<img src="${ad.logo.src}">`); L.id = 'logo';
  } else if (ad.logo !== false) el('div', 'a', '<img src="logo.png">').id = 'logo';
  el('div', 'a', null).id = 'fx'; $('fx').style.inset = '0'; $('fx').style.zIndex = 30;
  await T.setup(ad);
  if (ad.plan && ad.plan.calm) {
    B.shakes.length = B.flashes.length = 0;
    B.impacts.forEach(({r, ds}) => { r.hidden = true; ds.forEach(([d]) => d.hidden = true); });
    B.impacts.length = 0;
  }
  if (ad.transitions !== false) { B.flashes.length = 0; setupFx(ad); }
  document.body.appendChild(Object.assign(document.createElement('div'), { id: 'flash', className: 'a' }));
  window.SFX = B.sfx.filter(e => e[0] >= 0).sort((a, b) => a[0] - b[0]);
  return waitImages();
};
window.render = t => {
  let x = 0, y = 0;
  for (const [t0, amp] of B.shakes) if (t >= t0) { const k = Math.exp(-(t - t0) * 9) * amp, f = (t - t0) * 60; x += k * Math.sin(f * 2.1); y += k * Math.cos(f * 1.7); }
  $('cam').style.transform = `translate(${x}px,${y}px)`;
  let f = 0; for (const [c, w] of B.flashes) f = Math.max(f, 1 - Math.abs(t - c) / w); $('flash').style.opacity = cl(f);
  const lg = $('logo'); if (lg) S(lg, eo(p(t, 0.2, 0.5)), `scale(${0.6 + 0.4 * back(p(t, 0.2, 0.5))})`);
  B.impacts.forEach(({ t0, r, ds }) => { const q = p(t, t0, 0.5), on = t >= t0 && q < 1; r.style.opacity = on ? (1 - q) : 0; r.style.transform = `scale(${0.2 + 2.6 * eo(q)})`; r.style.borderWidth = (14 * (1 - q) + 1) + 'px';
    ds.forEach(([d, a, dist]) => { const e = eo(q); d.style.opacity = on ? (1 - q) : 0; d.style.transform = `translate(${Math.cos(a) * dist * e}px,${Math.sin(a) * dist * e + 200 * q * q}px) scale(${1.5 - q})`; }); });
  T.render(t);
  B.ov.forEach(f => f(t)); B.tx.forEach(f => f(t));
};

/* ---------------------------------------------------------------------------------------------
   Transitions + overlays library (ideas ported from the HyperFrames catalog, Apache-2.0, see NOTICE).
   Every scene cut gets a different transition, picked from the ad's seed, so no two ads cut the same way. */
const TX = {
  tiles(c, col) { const g = el('div', 'a', '', $('tx')); g.style.inset = '0'; const cells = []; const order = pick(['diag', 'rand', 'center']);
    for (let r = 0; r < 10; r++) for (let k = 0; k < 6; k++) { const d = el('div', 'a', '', g); Object.assign(d.style, { left: k * 180 + 'px', top: r * 192 + 'px', width: '181px', height: '193px', background: col });
      const w = order === 'diag' ? (r + k) / 15 : order === 'center' ? Math.hypot(r - 4.5, k - 2.5) / 5.2 : rnd(r * 6 + k + c); cells.push([d, w]); }
    return t => cells.forEach(([d, w]) => { const a = eo(p(t, c - .3 + w * .18, .14)), b = eo(p(t, c + .02 + w * .18, .14)); d.style.transform = `scale(${a * (1 - b)})`; }); },
  iris(c, col) { const d = el('div', 'a', '', $('tx')); d.style.inset = '0'; d.style.background = col;
    return t => { const a = eio(p(t, c - .28, .28)), b = eio(p(t, c, .3)); d.style.clipPath = b > 0 ? `circle(150% at 50% 50%)` : `circle(${a * 115}% at 50% 50%)`; d.style.webkitMaskImage = b > 0 ? `radial-gradient(circle at 50% 50%, transparent ${b * 120}%, #000 ${b * 120 + .5}%)` : ''; d.style.opacity = t > c - .3 && t < c + .32 ? 1 : 0; }; },
  blinds(c, col) { const bars = []; for (let i = 0; i < 8; i++) { const d = el('div', 'a', '', $('tx')); Object.assign(d.style, { left: 0, width: '1080px', top: i * 240 + 'px', height: '241px', background: i % 2 ? col : 'color-mix(in srgb,' + col + ' 80%,#fff)', transformOrigin: i % 2 ? 'left' : 'right' }); bars.push(d); }
    return t => bars.forEach((d, i) => { const a = eio(p(t, c - .3 + i * .015, .26)), b = eio(p(t, c + .02 + i * .015, .26)); d.style.transformOrigin = b > 0 ? (i % 2 ? 'right' : 'left') : (i % 2 ? 'left' : 'right'); d.style.transform = `scaleX(${b > 0 ? 1 - b : a})`; }); },
  diag(c, col) { const d = el('div', 'a', '', $('tx')); Object.assign(d.style, { left: '-900px', top: '-600px', width: '2900px', height: '3200px', background: col }); const s = pick([1, -1]);
    return t => { const a = eio(p(t, c - .3, .3)), b = eio(p(t, c, .3)); d.style.transform = `rotate(${25 * s}deg) translateX(${(1 - a) * 3000 * s - b * 3000 * s}px)`; }; },
  doors(c, col) { const L = el('div', 'a', '', $('tx')), Rr = el('div', 'a', '', $('tx')); [L, Rr].forEach((d, i) => Object.assign(d.style, { top: 0, height: '1920px', width: '541px', left: i ? '540px' : '0', background: col, boxShadow: i ? '-20px 0 40px rgba(0,0,0,.3)' : '20px 0 40px rgba(0,0,0,.3)' }));
    return t => { const a = eio(p(t, c - .28, .28)), b = eio(p(t, c + .04, .3)), k = b > 0 ? 1 - b : a; L.style.transform = `translateX(${-(1 - k) * 560}px)`; Rr.style.transform = `translateX(${(1 - k) * 560}px)`; }; },
  clock(c, col) { const d = el('div', 'a', '', $('tx')); d.style.inset = '0'; d.style.background = col;
    return t => { const a = p(t, c - .3, .3), b = p(t, c, .3); const deg = b > 0 ? 360 * eio(b) : 360 * eio(a);
      d.style.webkitMaskImage = b > 0 ? `conic-gradient(from 0deg at 50% 50%, transparent ${deg}deg, #000 ${deg}deg)` : `conic-gradient(from 0deg at 50% 50%, #000 ${deg}deg, transparent ${deg}deg)`; d.style.opacity = t > c - .3 && t < c + .3 ? 1 : 0; }; },
  stack(c, col) { const cols = [ 'var(--acc2)', '#fff', col ], ls = cols.map(k => { const d = el('div', 'a', '', $('tx')); Object.assign(d.style, { left: 0, width: '1080px', height: '1920px', top: 0, background: k }); return d; });
    return t => ls.forEach((d, i) => { const a = eio(p(t, c - .36 + i * .07, .24)), b = eio(p(t, c + .02 + i * .05, .26)); d.style.transform = `translateY(${(1 - a) * 1920 - b * 1920}px)`; }); },
  bubbles(c, col) { const bs = []; for (let i = 0; i < 14; i++) { const d = el('div', 'a', '', $('tx')); const s = 500 + rnd(i + c) * 500; Object.assign(d.style, { width: s + 'px', height: s + 'px', borderRadius: '50%', background: i % 3 ? col : 'var(--acc2)', left: (rnd(i * 2 + c) * 1080 - s / 2) + 'px', top: (rnd(i * 3 + 7 + c) * 1920 - s / 2) + 'px' }); bs.push([d, rnd(i * 5 + c) * .12]); }
    return t => bs.forEach(([d, w]) => { const a = eo(p(t, c - .32 + w, .2)), b = ei(p(t, c + .02 + w, .2)); d.style.transform = `scale(${a * 1.6 * (1 - b)})`; }); },
  glitch(c, col) { const sl = []; for (let i = 0; i < 14; i++) { const d = el('div', 'a', '', $('tx')); Object.assign(d.style, { left: 0, width: '1080px', top: (i * 1920 / 14) + 'px', height: (1920 / 14 + 1) + 'px', background: [col, 'var(--acc2)', 'var(--acc)', '#fff'][i % 4] }); sl.push(d); }
    return t => { const on = t > c - .18 && t < c + .18; sl.forEach((d, i) => { const f = Math.floor(t * 40); d.style.opacity = on && rnd(f + i) > .35 ? 1 : 0; d.style.transform = `translateX(${(rnd(f * 3 + i) - .5) * 600}px) scaleY(${.3 + rnd(f + i * 7)})`; }); }; },
  flare(c) { const g = el('div', 'a', '', $('tx')); Object.assign(g.style, { left: '-460px', top: '-40px', width: '2000px', height: '2000px', borderRadius: '50%', background: 'radial-gradient(circle,#fff 0%,rgba(255,255,255,.95) 18%,color-mix(in srgb,var(--acc2) 70%,transparent) 38%,transparent 62%)', mixBlendMode: 'screen' });
    const st = el('div', 'a', '', $('tx')); Object.assign(st.style, { left: '-500px', top: '940px', width: '2080px', height: '40px', background: 'linear-gradient(90deg,transparent,#fff,transparent)', mixBlendMode: 'screen' });
    return t => { const k = 1 - Math.abs(t - c) / .28, v = cl(k); g.style.opacity = v; g.style.transform = `scale(${.2 + 1.1 * eo(v)})`; st.style.opacity = v; st.style.transform = `scaleX(${.3 + v})`; }; },
  zoomblur(c) { return t => { const k = cl(1 - Math.abs(t - c) / .22); if (k > 0) { const cam = $('cam'); cam.style.transform += ` scale(${1 + .35 * k})`; cam.style.filter = `blur(${k * 22}px) brightness(${1 + k * .6})`; } else $('cam').style.filter = ''; }; },
  stripes(c, col) { const ss = []; for (let i = 0; i < 9; i++) { const d = el('div', 'a', '', $('tx')); Object.assign(d.style, { left: '-800px', top: (-600 + i * 380) + 'px', width: '2700px', height: '300px', background: i % 2 ? col : 'var(--acc2)', transform: 'rotate(-30deg)' }); ss.push(d); }
    return t => ss.forEach((d, i) => { const a = eio(p(t, c - .32 + i * .02, .24)), b = eio(p(t, c + .02 + i * .02, .24)); d.style.transform = `rotate(-30deg) translateX(${(1 - a) * 2800 - b * 2800}px)`; }); },
};
const OVER = {
  leak() { const ls = [0, 1, 2].map(i => { const d = el('div', 'a', '', $('ov')); const s = 900 + i * 300; Object.assign(d.style, { width: s + 'px', height: s + 'px', borderRadius: '50%', mixBlendMode: 'screen', background: `radial-gradient(circle, ${['rgba(255,170,90,.38)', 'rgba(79,227,255,.30)', 'rgba(255,80,200,.22)'][i]}, transparent 65%)` }); return d; });
    return t => ls.forEach((d, i) => { d.style.transform = `translate(${-300 + 900 * (.5 + .5 * Math.sin(t * (.35 + i * .12) + i * 2))}px,${-200 + 1700 * (.5 + .5 * Math.cos(t * (.27 + i * .1) + i))}px)`; }); },
  grain() { const cv = document.createElement('canvas'); cv.width = 270; cv.height = 480; const x = cv.getContext('2d'); const fr = [];
    for (let k = 0; k < 6; k++) { const im = x.createImageData(270, 480); for (let i = 0; i < im.data.length; i += 4) { const v = Math.random() * 255; im.data[i] = im.data[i + 1] = im.data[i + 2] = v; im.data[i + 3] = 22; } x.putImageData(im, 0, 0); fr.push(cv.toDataURL()); }
    const d = el('div', 'a', '', $('ov')); Object.assign(d.style, { inset: 0, backgroundSize: '1080px 1920px', imageRendering: 'pixelated', mixBlendMode: 'overlay' });
    return t => { d.style.backgroundImage = `url(${fr[Math.floor(t * 24) % fr.length]})`; }; },
  sparks() { const ps = []; for (let i = 0; i < 40; i++) { const d = el('div', 'a', '', $('ov')); const s = 4 + rnd(i) * 10; Object.assign(d.style, { left: 0, top: 0, width: s + 'px', height: s + 'px', borderRadius: '50%', background: '#fff', boxShadow: '0 0 12px var(--acc2)' }); ps.push([d, rnd(i + 3) * 1080, rnd(i + 9) * 1920, .3 + rnd(i + 5) * .8]); }
    return t => ps.forEach(([d, x, y, s], i) => { d.style.transform = `translate(${x + Math.sin(t * s * 2 + i) * 40}px,${((y - t * 120 * s) % 1920 + 1920) % 1920}px)`; d.style.opacity = .3 + .5 * Math.abs(Math.sin(t * 2 + i)); }); },
  vignette() { const d = el('div', 'a', '', $('ov')); Object.assign(d.style, { inset: 0, background: 'radial-gradient(80% 65% at 50% 50%, transparent 55%, rgba(0,0,0,.45))' }); return t => { d.style.opacity = .8 + .2 * Math.sin(t * 1.3); }; },
};
B.tx = []; B.ov = [];
function setupFx(ad) {
  if (ad.transitions === false) return;
  const tx = el('div', 'a', ''); tx.id = 'tx'; Object.assign(tx.style, { inset: 0, zIndex: 45, pointerEvents: 'none' });
  const ov = el('div', 'a', ''); ov.id = 'ov'; Object.assign(ov.style, { inset: 0, zIndex: 35, pointerEvents: 'none' });
  const pool = Object.keys(TX).filter(n => !(ad.tx_skip || []).includes(n)); const bag = [];
  ['hero', 'specs', 'price', 'cta'].forEach(k => { if (!bag.length) bag.push(...pool.slice().sort(() => R() - .5)); const n = bag.pop();
    const col = pick(['var(--acc)', 'var(--acc)', '#fff', 'color-mix(in srgb,var(--acc) 60%,#000)']); B.tx.push(TX[n](SC[k][0], col)); B.txNames = (B.txNames || []).concat(n); });
  const ovs = Object.keys(OVER); const nOv = 1 + Math.floor(R() * 2); const chosen = new Set(); while (chosen.size < nOv) chosen.add(pick(ovs));
  chosen.forEach(n => B.ov.push(OVER[n]())); B.ovNames = [...chosen];
}
