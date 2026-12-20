import os
"""Sound made by code (no files, no licences), different for every ad.
- Effects: 4 packs (punchy, soft, cinematic, retro), every sound re-tuned from the ad's seed, some light hits dropped at random.
- Free beat: 4 styles (trap, house, khaleeji, lofi), random tempo, key and chord progression; builds up and drops on the price."""
import numpy as np, wave

SR = 44100


def _t(d): return np.arange(int(SR * d)) / SR


def _lp(x, a):
    y = np.empty_like(x); acc = 0.0
    a = np.broadcast_to(a, x.shape)
    for i in range(len(x)):
        acc += a[i] * (x[i] - acc); y[i] = acc
    return y


def _norm(y, g=0.9): return y / (np.abs(y).max() + 1e-9) * g


def _crush(y, bits=5, hold=6):
    q = np.round(y * (2 ** bits)) / (2 ** bits)
    return np.repeat(q[::hold], hold)[:len(y)]


# ---------------------------------------------------------------- effects
class Kit:
    def __init__(self, rng, pack):
        self.r, self.pack = rng, pack
        self.j = lambda a, b: rng.uniform(a, b)                   # every sound slightly different per ad

    def whoosh(self):
        d = {'punchy': .45, 'soft': .7, 'cinematic': .9, 'retro': .35}[self.pack] * self.j(.85, 1.2)
        t = _t(d); n = self.r.standard_normal(len(t)); sw = np.sin(np.pi * t / d) ** 2
        bright = {'punchy': .35, 'soft': .15, 'cinematic': .22, 'retro': .5}[self.pack] * self.j(.8, 1.2)
        y = _norm(_lp(n, .02 + bright * sw) * sw, .8)
        return _crush(y, 4, 8) if self.pack == 'retro' else y

    def hit(self, soft=False):
        if self.pack == 'retro':
            t = _t(.3); f = 220 * np.exp(-t * 9) + 40
            y = np.sign(np.sin(2 * np.pi * np.cumsum(f) / SR)) * np.exp(-t * 12)
            return _crush(_norm(y + self.r.standard_normal(len(t)) * np.exp(-t * 30) * .5, .6 if soft else .85), 4, 4)
        d = {'punchy': .9, 'soft': .6, 'cinematic': 2.2}[self.pack]
        t = _t(d); f0 = self.j(36, 52); sweep = {'punchy': 110, 'soft': 60, 'cinematic': 140}[self.pack] * self.j(.8, 1.2)
        f = f0 + sweep * np.exp(-t * self.j(14, 22))
        boom = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * {'punchy': 5.5, 'soft': 9, 'cinematic': 2.2}[self.pack])
        crack = _lp(self.r.standard_normal(len(t)), .5 if self.pack != 'soft' else .12) * np.exp(-t * 40) * .6
        tail = _lp(self.r.standard_normal(len(t)), .03) * np.exp(-t * 2.5) * (.5 if self.pack == 'cinematic' else 0)
        y = np.tanh(2.2 * (boom + crack + tail))
        return _norm(y, .55 if soft else .95)

    def pop(self):
        d = .14; t = _t(d)
        if self.pack == 'retro':
            f = self.j(700, 1300); y = np.sign(np.sin(2 * np.pi * f * t + 2 * np.pi * f * 0.5 * t * t * 8)) * np.exp(-t * 30) * .45; return _crush(y, 4, 3)
        hi = {'punchy': 700, 'soft': 380, 'cinematic': 500}[self.pack] * self.j(.8, 1.25)
        f = hi * .7 + hi * np.exp(-t * 60)
        y = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * (35 if self.pack != 'soft' else 25))
        y[:40] += self.r.standard_normal(40) * (.4 if self.pack == 'punchy' else .1)
        return y * .7

    def riser(self):
        d = {'punchy': .9, 'soft': .9, 'cinematic': 1.4, 'retro': .9}[self.pack] * self.j(.9, 1.1)
        t = _t(d); k = t / d
        n = _lp(self.r.standard_normal(len(t)), .03 + .4 * k ** 2) * k ** 2
        f = self.j(140, 220) + self.j(700, 1100) * k ** 2
        tone = (np.sign(np.sin(2 * np.pi * np.cumsum(f) / SR)) * .15 if self.pack == 'retro' else np.sin(2 * np.pi * np.cumsum(f) / SR) * .25) * k
        y = _norm(n, .6) + tone; y[-200:] *= np.linspace(1, 0, 200)
        return y * (.7 if self.pack == 'soft' else 1)

    def ding(self):
        t = _t(1.4)
        if self.pack == 'retro':
            y = np.zeros(len(t)); notes = [523.3, 659.3, 784, 1046.5]
            for i, f in enumerate(notes):
                s = int(i * .07 * SR); tt = t[:len(t) - s]; y[s:] += np.sign(np.sin(2 * np.pi * f * tt)) * np.exp(-tt * 8) * .3
            return _crush(y, 4, 3)
        root = self.r.choice([1046.5, 1174.7, 1318.5, 1396.9])
        ratios = {'punchy': (1, 1.5, 2, 3), 'soft': (1, 1.25, 1.5, 2), 'cinematic': (1, 1.335, 2, 2.67)}[self.pack]
        y = sum(a * np.sin(2 * np.pi * root * q * t) * np.exp(-t * r) for q, a, r in zip(ratios, (1, .6, .35, .2), (3.5, 4.5, 6, 8)))
        if self.pack == 'soft': y = _lp(y, .25)
        return _norm(y, .55)

    def shimmer(self):
        t = _t(1.0); y = np.zeros(len(t))
        lo, hi = {'punchy': (3000, 7500), 'soft': (1800, 4200), 'cinematic': (2500, 6000), 'retro': (1500, 3000)}[self.pack]
        for _ in range(int(self.j(9, 18))):
            o = self.r.uniform(0, .7); f = self.r.uniform(lo, hi)
            w = np.sign(np.sin(2 * np.pi * f * t)) if self.pack == 'retro' else np.sin(2 * np.pi * f * t)
            y += w * np.exp(-np.clip(t - o, 0, None) * 14) * (t >= o) * self.r.uniform(.3, 1)
        return _norm(y, .3)

    def tick(self):
        t = _t(.04); f = self.j(1800, 3000)
        y = (np.sign(np.sin(2 * np.pi * f * t)) if self.pack == 'retro' else np.sin(2 * np.pi * f * t)) * np.exp(-t * 160)
        return y * .3


LEVEL = {'light': 0.45, 'normal': 0.7, 'strong': 0.95}
PACKS = ['punchy', 'soft', 'cinematic', 'retro']


def synth(recipe, rng):
    """A sound described as data (library sound items): layers of noise / sine / square / saw / tri with sweeps and envelopes,
    or a recorded file. New sounds are added from the app's studio, no code needed."""
    if recipe.get('file'):
        import subprocess
        from engine import library
        path = os.path.join(library.ROOT, recipe['file'])
        raw = subprocess.run(['ffmpeg', '-loglevel', 'error', '-i', path, '-f', 'f32le', '-ac', '1', '-ar', str(SR), '-'], capture_output=True).stdout
        x = np.frombuffer(raw, dtype='<f4').astype(float)
        return x[:int(SR * float(recipe.get('max', 4)))] * float(recipe.get('gain', 1))
    layers = recipe.get('layers') or []
    n = int(SR * max([float(l.get('start', 0)) + float(l.get('dur', .3)) for l in layers] + [.05]))
    out = np.zeros(n)
    for l in layers:
        d = float(l.get('dur', .3)); t = _t(d); m = len(t)
        f0 = float(l.get('f0', 440)) * rng.uniform(.97, 1.03); f1 = float(l.get('f1', f0))
        f = f0 * (f1 / f0) ** (t / d) if f0 > 0 and f1 > 0 else np.full(m, f0)
        ph = 2 * np.pi * np.cumsum(f) / SR
        w = l.get('wave', 'sine')
        if w == 'noise': x = rng.standard_normal(m)
        elif w == 'square': x = np.sign(np.sin(ph))
        elif w == 'saw': x = 2 * ((ph / (2 * np.pi)) % 1) - 1
        elif w == 'tri': x = 2 * np.abs(2 * ((ph / (2 * np.pi)) % 1) - 1) - 1
        else: x = np.sin(ph)
        if l.get('lp'): x = _lp(x, float(l['lp']))
        if l.get('hp'): x = x - _lp(x, float(l['hp']))
        if l.get('crackle'): x = x * (1 + (rng.random(m) < float(l['crackle']) * .02) * 6)
        a = float(l.get('attack', .004)); env = np.minimum(1, t / max(a, 1e-4)) * np.exp(-np.clip(t - a, 0, None) * float(l.get('decay', 8)))
        if l.get('sweep'): env = env * (1 + float(l['sweep']) * np.sin(np.pi * t / d))
        x = x * env * float(l.get('gain', .5))
        if l.get('drive'): x = np.tanh(x * float(l['drive'])) / max(1, float(l['drive']) * .6)
        st = int(SR * float(l.get('start', 0))); out[st:st + m] += x[:n - st]
    return out


def track(events, total, out_wav, level='normal', seed=1, pack=None, custom=None, remap=None):
    """events: [[time, kind, gain], ...] -> stereo wav of the whole ad. Returns (path, pack).
    custom: {sound_id: recipe} from the library; remap: {built-in kind: sound_id} = use that sound instead (most of the time)."""
    rng = np.random.default_rng(seed)
    pack = pack if pack in PACKS else rng.choice(PACKS, p=[.35, .25, .25, .15])
    kit = Kit(rng, pack)
    make = {'whoosh': kit.whoosh, 'hit': kit.hit, 'hit_soft': lambda: kit.hit(True), 'pop': kit.pop, 'riser': kit.riser,
            'ding': kit.ding, 'shimmer': kit.shimmer, 'tick': kit.tick}
    for sid, rc in (custom or {}).items():
        make[sid] = (lambda rc=rc: synth(rc, rng))
    remap = {k: v for k, v in (remap or {}).items() if v in make}
    buf = np.zeros((int(SR * (total + 2.5)), 2)); variants = {}
    for i, (at, kind, gain) in enumerate(events or []):
        if kind in remap and rng.random() < .75: kind = remap[kind]
        if kind not in make: continue
        if kind in ('tick', 'pop', 'hit_soft', 'whoosh') and rng.random() < .15: continue        # not every beat gets a sound
        vs = variants.setdefault(kind, [make[kind]() for _ in range(2 if kind in ('whoosh', 'pop', 'hit_soft') else 1)])
        s = vs[i % len(vs)] * float(gain) * LEVEL.get(level, .7) * rng.uniform(.8, 1.15)
        at = at + rng.uniform(-.02, .02); p = rng.uniform(-.35, .35)
        st = max(0, int(at * SR)); en = min(len(buf), st + len(s))
        if en <= st: continue
        buf[st:en, 0] += s[:en - st] * (1 - p); buf[st:en, 1] += s[:en - st] * (1 + p)
    buf = buf[:int(SR * total)]
    peak = np.abs(buf).max()
    if peak > .98: buf *= .98 / peak
    _write(out_wav, buf)
    return out_wav, pack


def _write(path, st):
    with wave.open(path, 'wb') as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR); w.writeframes((np.clip(st, -1, 1) * 32767).astype('<i2').tobytes())


# ---------------------------------------------------------------- free background beat
def _kick(r, soft=1.0):
    t = _t(.45); f = r.uniform(42, 50) + r.uniform(90, 130) * np.exp(-t * 28)
    return np.tanh(1.6 * np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 7)) * soft


def _clap(r):
    t = _t(.3); n = r.standard_normal(len(t))
    env = sum(np.exp(-np.clip(t - o, 0, None) * 60) * (t >= o) for o in (0, .012, .024)) * .5 + np.exp(-t * 14) * .5
    return _lp(n, .45) * env * .6


def _snare(r):
    t = _t(.25); n = r.standard_normal(len(t))
    return (_lp(n, .5) * np.exp(-t * 18) + np.sin(2 * np.pi * 190 * t) * np.exp(-t * 25) * .5) * .55


def _hat(r, open_=False):
    t = _t(.25 if open_ else .06); n = r.standard_normal(len(t)); hp = n - _lp(n, .25)
    return hp * np.exp(-t * (12 if open_ else 70)) * .28


def _tom(f, d=.35, k=10):
    t = _t(d); ff = f * (1 + .6 * np.exp(-t * 30))
    return np.sin(2 * np.pi * np.cumsum(ff) / SR) * np.exp(-t * k)


def _bass(f, d):
    t = _t(d); return np.tanh(2.0 * np.sin(2 * np.pi * f * t)) * np.exp(-t * 2.2) * .55


def _saw(f, t): return 2 * ((f * t) % 1) - 1


def _pad(freqs, d, kind='saw'):
    t = _t(d); y = np.zeros(len(t))
    for f in freqs:
        for det in (-.4, .4):
            if kind == 'saw': y += _saw(f * (1 + det / 100), t)
            elif kind == 'square': y += np.sign(np.sin(2 * np.pi * f * (1 + det / 100) * t)) * .6
            else: y += np.sin(2 * np.pi * f * t) * (1 + .3 * np.sin(2 * np.pi * 5 * t))     # rhodes-ish
    y = _lp(y / (2 * len(freqs)), .06 if kind != 'rhodes' else .3)
    env = np.minimum(1, t / .08) * np.minimum(1, (d - t) / .15)
    return y * env * .22


def _pluck(f, d=.5, r=None):
    """Karplus-Strong string, a little oud-like."""
    n = int(SR * d); p = max(2, int(SR / f)); buf = (r.standard_normal(p) if r is not None else np.random.standard_normal(p)) * .5
    y = np.empty(n)
    for i in range(n):
        y[i] = buf[i % p]; buf[i % p] = .5 * (buf[i % p] + buf[(i + 1) % p]) * .994
    return y * .6


PROGS = [(0, 8, 3, 10), (0, 5, 10, 3), (0, 10, 8, 10), (0, 7, 8, 5), (0, 3, 8, 7)]      # semitones from the root (minor keys)
STYLES = {'trap': (128, 150), 'house': (118, 126), 'khaleeji': (92, 108), 'lofi': (78, 90)}


def beat(scenes, total, out_wav, seed=1, style=None):
    """Returns (path, description). Builds up before the price and drops right on the price hit."""
    r = np.random.default_rng(seed + 99)
    style = style if style in STYLES else r.choice(list(STYLES), p=[.32, .26, .26, .16])
    bpm = r.uniform(*STYLES[style]); spb = 60 / bpm
    root = 110 * 2 ** (r.integers(-3, 5) / 12); prog = PROGS[r.integers(len(PROGS))]
    chords = [[root * 2 ** ((s + x) / 12) * 2 for x in (0, 3, 7)] for s in prog]
    n = int(SR * (total + 2)); L = np.zeros(n)
    q0 = scenes['price'][0]; drop = q0 + 1.12; build0 = q0 + .15
    K, C, S, H, HO = _kick(r), _clap(r), _snare(r), _hat(r), _hat(r, True)
    padk = {'trap': 'saw', 'house': 'square', 'khaleeji': 'saw', 'lofi': 'rhodes'}[style]
    swing = .18 if style == 'lofi' else 0

    def put(s, at, g=1.0):
        i = int(at * SR)
        if 0 <= i < n: L[i:i + len(s)] += (s * g)[:n - i]

    def section(t0, t1):
        if style == 'khaleeji':                                    # 12 triplet steps per bar
            step_d = spb / 3; k = 0; t = t0; scale = [0, 1, 4, 5, 7, 8, 10]
            while t < t1:
                st = k % 12; b = (k // 12) % 4
                if st == 0: put(_pad(chords[b], spb * 4, padk), t, .6)
                if st in (0, 6): put(_tom(r.uniform(85, 100), .4, 8), t, .9)             # doum
                if st in (3, 5, 9, 11): put(_tom(r.uniform(320, 380), .15, 30), t, .45)  # tak
                if st in (4, 7, 10): put(C, t, .5)                                          # hand claps
                if st % 3 == 0 and r.random() < .55: put(_pluck(root * 2 ** (scale[r.integers(7)] / 12) * 2, .5, r), t, .35)
                if st == 0: put(_bass(root / 2 * 2 ** (prog[b] / 12), spb * 2), t, .8)
                t += step_d; k += 1
            return
        t = t0; k = 0
        while t < t1:
            st = k % 16; b = (k // 16) % 4; at = t + (swing * spb / 4 if st % 2 else 0)
            fb = root / 2 * 2 ** (prog[b] / 12)
            if st == 0: put(_pad(chords[b], spb * 4, padk), at)
            if style == 'trap':
                if st in (0, 7, 10): put(K, at)
                if st in (0, 10): put(_bass(fb, spb * (1.5 if st == 0 else 1)), at)
                if st in (4, 12): put(C, at)
                put(H, at, .9 if st % 4 == 2 else .55)
                if st == 14: put(HO, at, .7)
            elif style == 'house':
                if st % 4 == 0: put(K, at)
                if st in (4, 12): put(C, at, .8)
                if st % 4 == 2: put(HO, at, .55); put(_bass(fb, spb * .4), at, .8)
                put(H, at, .35)
            else:                                                     # lofi
                if st in (0, 6, 10): put(_kick(r, .7), at)
                if st in (4, 12): put(S, at, .7)
                if st % 2 == 0: put(H, at, .35)
                if st == 0: put(_bass(fb, spb * 2), at, .6)
            t += spb / 4; k += 1

    section(0.0, build0)
    t = build0; dt = spb / 2
    while t < drop - .12:
        put(S if style != 'trap' else C, t, .3 + .6 * (t - build0) / max(.1, drop - build0)); t += dt; dt = max(spb / 8, dt * .8)
    put(_pad(chords[0], drop - build0, padk), build0, .8)
    put(K, drop, 1.3); put(_bass(root / 2, spb * 2), drop, 1.2)
    section(drop, total + .5)
    y = L[:int(SR * total)]
    if style == 'lofi': y = y + _lp(r.standard_normal(len(y)), .5) * .012 * (r.random(len(y)) < .002).astype(float) * 40      # vinyl crackle
    fade = int(SR * 1.2); y[-fade:] *= np.linspace(1, 0, fade)
    y = np.tanh(1.2 * y / (np.abs(y).max() + 1e-9)) * .9
    _write(out_wav, np.stack([y, y], 1))
    return out_wav, f'{style} {int(bpm)}bpm'
