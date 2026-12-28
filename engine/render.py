"""Builds the vertical 1080x1920 video: product pictures + the animated template, timed to the voice-over."""
import asyncio, base64, io, os, subprocess, tempfile, time
import requests
from engine import voice, sfx

HERE = os.path.dirname(__file__)
TEMPLATES = ['impact', 'studio', 'neon', 'sale', 'magazine', 'gallery']
TDIR = os.path.join(HERE, 'template')
FPS = 30
MIN = {'hook': 2.4, 'hero': 3.2, 'specs': 2.8, 'price': 3.0, 'cta': 3.4}
LAST_PACE = None
LAST_VOICE = {}
LAST_LOGO = [None]
ORDER = ['hook', 'hero', 'specs', 'price', 'cta']


# ---------------------------------------------------------------- pictures
def fetch_image(url, out):
    r = requests.get(url, timeout=60, headers={'User-Agent': 'Mozilla/5.0'}); r.raise_for_status()
    from PIL import Image
    from PIL import ImageOps
    im = ImageOps.exif_transpose(Image.open(io.BytesIO(r.content))).convert('RGBA')
    im.save(out); return out


ISNET_URL = 'https://github.com/danielgatis/rembg/releases/download/v0.0.0/isnet-general-use.onnx'
_ISNET = None


def _ai_mask(rgb):
    """Product mask from IS-Net (the background-removal model rembg uses), run with onnxruntime. None if unavailable."""
    global _ISNET
    import numpy as np, cv2
    try:
        import onnxruntime as ort
    except Exception:
        return None
    if _ISNET is None:
        path = os.path.expanduser('~/.misbah/isnet-general-use.onnx')
        if not os.path.exists(path):
            os.makedirs(os.path.dirname(path), exist_ok=True)
            r = requests.get(ISNET_URL, timeout=300, stream=True); r.raise_for_status()
            with open(path + '.part', 'wb') as f:
                for ch in r.iter_content(1 << 20): f.write(ch)
            os.replace(path + '.part', path)
        _ISNET = ort.InferenceSession(path, providers=['CPUExecutionProvider'])
    x = cv2.resize(cv2.cvtColor(rgb, cv2.COLOR_BGR2RGB), (1024, 1024), interpolation=cv2.INTER_AREA).astype(np.float32)
    x = x / max(float(x.max()), 1e-6) - 0.5
    pred = _ISNET.run(None, {_ISNET.get_inputs()[0].name: x.transpose(2, 0, 1)[None]})[0][0, 0]
    pred = (pred - pred.min()) / max(float(pred.max() - pred.min()), 1e-6)
    return cv2.resize((pred * 255).astype(np.uint8), (rgb.shape[1], rgb.shape[0]), interpolation=cv2.INTER_CUBIC)


def _classic_mask(rgb):
    """Fallback: a plain white or black studio background connected to the picture's edge."""
    import cv2, numpy as np
    def edge_parts(mask, seed=None):
        n, lab = cv2.connectedComponents(mask.astype(np.uint8))
        hit = set(lab[0, :]) | set(lab[-1, :]) | set(lab[:, 0]) | set(lab[:, -1])
        if seed is not None: hit |= set(np.unique(lab[cv2.dilate(seed.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0]))
        return np.isin(lab, [b for b in hit if b]) & mask
    dark = edge_parts(rgb.max(axis=2) < 22)
    bg = dark | edge_parts(rgb.min(axis=2) > 236, dark)
    if bg.mean() <= 0.08: return None
    a = np.where(bg, 0, 255).astype(np.uint8)
    return cv2.GaussianBlur(cv2.erode(a, np.ones((3, 3), np.uint8)), (3, 3), 0)


def _refine(rgb, a):
    """Clean edges: drop the faint halo, remove specks, and pull edge colours from inside the product (no white fringe)."""
    import cv2, numpy as np
    a = np.clip((a.astype(np.float32) - 24) * (255 / (240 - 24)), 0, 255)
    solid = (a > 128).astype(np.uint8)
    n, lab, st, _ = cv2.connectedComponentsWithStats(solid, 8)
    if n > 1:
        big = st[1:, cv2.CC_STAT_AREA].max()
        keep = np.isin(lab, [k for k in range(1, n) if st[k, cv2.CC_STAT_AREA] >= big * .015])
        near = cv2.dilate(keep.astype(np.uint8), np.ones((9, 9), np.uint8)) > 0
        a = np.where(near, a, 0)
    af = a / 255.0
    band = (af > 0) & (af < .97)
    if band.any():
        w = cv2.erode((af > .97).astype(np.float32), np.ones((3, 3), np.uint8))
        num = cv2.blur(rgb.astype(np.float32) * w[..., None], (15, 15)); den = cv2.blur(w, (15, 15))[..., None]
        inner = np.where(den > 1e-3, num / np.maximum(den, 1e-3), rgb)
        mix = (1 - af)[..., None] * band[..., None]
        rgb = (rgb * (1 - mix) + inner * mix).astype(np.uint8)
    a = cv2.GaussianBlur(a.astype(np.uint8), (3, 3), 0)
    return rgb, a


def _save_piece(rgb, a, out):
    import cv2, numpy as np
    ys, xs = np.where(a > 8)
    if len(xs):
        y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
        rgb, a = rgb[y0:y1, x0:x1], a[y0:y1, x0:x1]
    h, w = a.shape
    if max(h, w) < 900:
        f = 900 / max(h, w)
        rgb = cv2.resize(rgb, (int(w * f), int(h * f)), interpolation=cv2.INTER_CUBIC)
        a = cv2.resize(a, (int(w * f), int(h * f)), interpolation=cv2.INTER_CUBIC)
    cv2.imwrite(out, np.dstack([rgb, a])); return out


def _photo_card(rgb, out):
    """Keep the original uncropped when there is no credible foreground."""
    from PIL import Image
    return frame_original(Image.fromarray(rgb[:, :, ::-1]), out)


def frame_original(source, out):
    """Contain the entire photo inside a pearl mat with a blue gradient rim."""
    from PIL import Image, ImageDraw, ImageOps
    photo = ImageOps.exif_transpose(source).convert('RGBA')
    photo.thumbnail((1400, 1400), Image.Resampling.LANCZOS)
    pad = max(10, round(max(photo.size) * .05))
    w, h = photo.width + 2 * pad, photo.height + 2 * pad
    ramp = Image.new('RGB', (2, 2))
    ramp.putdata([(52, 66, 224), (106, 222, 250), (91, 193, 247), (31, 45, 135)])
    card = ramp.resize((w, h), Image.Resampling.BILINEAR)
    mask = Image.new('L', card.size)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w-1, h-1), pad, fill=255)
    card.putalpha(mask)
    inset = max(2, round(pad * .18))
    ImageDraw.Draw(card).rounded_rectangle((inset, inset, w-1-inset, h-1-inset), pad-inset, fill='#f8faff')
    card.alpha_composite(photo, (pad, pad))
    card.save(out)
    return out


def cutout(src, out):
    """Keep all views together. Never segment a rectangular product a second time."""
    import cv2, numpy as np
    im = cv2.imread(src, cv2.IMREAD_UNCHANGED)
    if im is None: raise RuntimeError('تعذّرت قراءة صورة المنتج')
    if im.ndim == 2: im = cv2.cvtColor(im, cv2.COLOR_GRAY2BGR)
    rgb = np.ascontiguousarray(im[..., :3])
    if im.shape[2] == 4 and (im[..., 3] < 250).mean() > 0.05:
        a = im[..., 3]
    else:
        border = np.concatenate((rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1]))
        bg = np.median(border, axis=0)
        a = None
        # Use only edge-connected background, preserving enclosed white screens.
        # A cropped coil or strap may reach the edge of a white catalogue photo.
        near_border = np.max(np.abs(border - bg), axis=1) < 12
        if near_border.all() or (bg.min() > 240 and near_border.mean() > .8):
            near = cv2.inRange(rgb, bg - 19, bg + 19)
            _, labels = cv2.connectedComponents(near, connectivity=4)
            ids = np.unique(np.concatenate((labels[0], labels[-1], labels[:, 0], labels[:, -1])))
            studio = np.isin(labels, ids[ids != 0])
            if .08 < studio.mean() < .95:
                a = np.where(studio, 0, 255).astype(np.uint8)
        fast = a is not None
        if not fast:
            try:
                a = _ai_mask(rgb)
            except Exception as e:
                print('AI cutout unavailable, using the classic one:', e)
            if a is None or not .02 < (a > 128).mean() < .97:
                a = _classic_mask(rgb)
            if a is None or not .02 < (a > 128).mean() < .97:
                return [_photo_card(rgb, out)]
        if not fast and np.percentile(np.abs(border - bg), 90) < 14:
            contrast = np.max(np.abs(rgb - bg), axis=2) > 45
            if (contrast & (a < 64)).sum() > contrast.sum() * .08:
                # Keep both views when IS-Net only retained one. Use the border
                # colour, never an internal white screen, as the flood seed.
                near = (np.max(np.abs(rgb - bg), axis=2) < 20).astype(np.uint8)
                _, labels = cv2.connectedComponents(near, connectivity=4)
                touched = np.unique(np.concatenate((labels[0], labels[-1], labels[:,0], labels[:,-1])))
                studio = np.isin(labels, touched[touched != 0])
                a = np.where(studio, 0, 255).astype(np.uint8) if .04 < studio.mean() < .97 else np.full_like(a, 255)
        if (a > 128).mean() >= .97:
            return [_photo_card(rgb, out)]
        rgb, a = _refine(rgb, a)
    return [_save_piece(rgb, a, out)]


def _product_contrast(plan, paths):
    """Light the area behind dark products without changing the chosen palette."""
    from PIL import Image
    from engine.compose import _contrast
    bg = plan.get('palette', {}).get('bg')
    if not bg:
        return
    for path in paths:
        with Image.open(path) as source:
            im = source.convert('RGBA')
            im.thumbnail((72, 72))
            values = sorted(v for v, a in zip(im.convert('L').getdata(), im.getchannel('A').getdata()) if a >= 150)
        if values:
            median = values[len(values)//2]
            if _contrast(bg, '#%02x%02x%02x' % ((median,)*3)) < 2.2:
                plan['product_backdrop'] = '#f3f7ff' if median < 135 else '#172443'
                break


def prepared_images(product, work, framed=False):
    from engine.catalogue import artwork
    from PIL import Image
    prefs = artwork(product.get('id'))
    excluded = set(prefs.get('excluded') or [])
    frames = [f for f in prefs.get('frames') or [] if (f.get('src') or f.get('image')) not in excluded]
    if prefs.get('automatic'):
        import random
        random.shuffle(frames)
    if not frames and (excluded or prefs.get('automatic')):
        raise ValueError('لا توجد صور معتمدة لهذا المنتج. راجع خيارات الصور.')
    paths = []
    for i, frame in enumerate(frames[:4]):
        path = os.path.join(work, f'prepared{i}.png')
        original = frame.get('src') or ''
        data = frame['image']
        if framed and frame.get('cut') and original.startswith('data:image/'):
            data = original
        elif framed and frame.get('cut') and original.startswith('https://') and original in (product.get('images') or []):
            try:
                fetch_image(original, path)
                with Image.open(path) as source:
                    photo = source.copy()
                paths.append(frame_original(photo, path))
                continue
            except (OSError, ValueError, requests.RequestException):
                pass  # offline: retain the saved view
        raw = base64.b64decode(data.split(',', 1)[1], validate=True)
        with Image.open(io.BytesIO(raw)) as im:
            if max(im.size) > 1600: raise ValueError('الصورة كبيرة جداً')
            if framed and not (frame.get('cut') == 'frame' and data == frame['image']):
                frame_original(im, path)
            else:
                im.convert('RGBA').save(path)
            paths.append(path)
    return paths


def data_url(path):
    return 'data:image/png;base64,' + base64.b64encode(open(path, 'rb').read()).decode()


# ---------------------------------------------------------------- voice + timing
def voice_and_timing(script, s, work, seed=1):
    import random
    rng = random.Random(seed)
    pick = voice.choose(s, rng)
    clips, scenes, t = {}, {}, 0.0
    used = None
    for k in ORDER:
        line = (script.get('vo') or {}).get(k, '').strip()
        d = 0.0
        if line and s.get('voice_provider') != 'none':
            path = os.path.join(work, f'vo_{k}.mp3')
            used = voice.speak(line, path, s, voice.line_voice(pick, rng)) or used
            if used == 'edge' and s.get('voice_provider') == 'elevenlabs' and s.get('voice_rotate'):
                # Keep a single speaker even if the provider fails midway.
                return voice_and_timing(script, dict(s, voice_provider='edge'), work, seed)
            d = voice.duration(path); clips[k] = path
        pc = voice.PACES.get(pick.get('pace')) or voice.PACES['medium']
        dur = max(MIN[k] * pc['min'] * rng.uniform(.92, 1.1), d + rng.uniform(*pc['pad']))   # fast ads cut quicker, calm ones breathe
        scenes[k] = [round(t, 3), round(dur, 3)]; t += dur
    total = min(59.0, t + 0.6)
    global LAST_PACE, LAST_VOICE; LAST_PACE = pick.get('pace'); LAST_VOICE = pick
    return scenes, clips, total, used


def voice_track(scenes, clips, total, out):
    """All voice lines placed on the ad's timeline, as one wav."""
    if not clips:
        voice.silence(out, total); return out
    inputs, filters = [], []
    for i, (k, path) in enumerate(clips.items()):
        delay = int((scenes[k][0] + (0.25 if k == 'hook' else 0.12)) * 1000)
        inputs += ['-i', path]; filters.append(f'[{i}:a]aformat=sample_rates=44100:channel_layouts=stereo,adelay={delay}|{delay}[a{i}]')
    lab = ''.join(f'[a{i}]' for i in range(len(clips)))
    filters.append(f'{lab}amix=inputs={len(clips)}:normalize=0:dropout_transition=0,apad,atrim=0:{total:.3f}[out]')
    subprocess.run(['ffmpeg', '-y', '-loglevel', 'error'] + inputs + ['-filter_complex', ';'.join(filters), '-map', '[out]', '-c:a', 'pcm_s16le', out], check=True)
    return out


def final_mix(vo, fx, music, total, out, music_volume=0.22, voice_percent=100):
    """voice + effects + your music. The music dips under the voice (ducking) and fades in/out."""
    if not fx:
        fx = out + '.silent.wav'; voice.silence(fx, total)
    inputs = ['-i', vo, '-i', fx]
    gain = max(50, min(250, int(voice_percent))) / 100
    f = ['[0:a]aformat=sample_rates=44100:channel_layouts=stereo,asplit=2[dry][key]',
         f'[dry]volume={gain:.2f}[v]',
         '[1:a]aformat=sample_rates=44100:channel_layouts=stereo[x]']
    mix = '[v][x]'
    n = 2
    if music and os.path.exists(music):
        inputs += ['-stream_loop', '-1', '-i', music]
        f.append(f'[2:a]aformat=sample_rates=44100:channel_layouts=stereo,atrim=0:{total:.3f},volume={music_volume:.2f},'
                 f'afade=t=in:d=0.4,afade=t=out:st={max(0, total - 1.5):.2f}:d=1.5[m0]')
        f.append('[m0][key]sidechaincompress=threshold=0.04:ratio=6:attack=15:release=350[m]')
        mix += '[m]'; n = 3
    else:
        f.append('[key]anullsink')
    f.append(f'{mix}amix=inputs={n}:normalize=0:dropout_transition=0,atrim=0:{total:.3f},alimiter=limit=0.95[out]')
    subprocess.run(['ffmpeg', '-y', '-loglevel', 'error'] + inputs + ['-filter_complex', ';'.join(f), '-map', '[out]',
                    '-c:a', 'aac', '-b:a', '192k', out], check=True)
    return out


def make_music(choice, scenes, total, work, s, prompt='', seed=1, style=None):
    """choice: a file path, 'ai', 'beat' or None -> path of a music file (or None)."""
    if choice in (None, '', 'none'): return None, None
    if choice == 'ai':
        try:
            key = os.environ.get('ELEVEN_API_KEY', '').strip()
            if not key: raise RuntimeError('no ElevenLabs key')
            body = {'prompt': (prompt or 'energetic modern khaleeji percussion with trap drums, punchy commercial') +
                    f'. Instrumental background for a {int(total)}-second product ad: strong start, build-up around second '
                    f"{scenes['price'][0]:.0f}, big hit at second {scenes['price'][0] + 1.1:.0f}, clean ending.",
                    'music_length_ms': int(max(10, total + 1) * 1000), 'force_instrumental': True}
            for attempt in range(4):                    # ElevenLabs is sometimes busy (429 / 5xx): wait and try again
                r = requests.post('https://api.elevenlabs.io/v1/music?output_format=mp3_44100_128', json=body, timeout=300,
                                  headers={'xi-api-key': key, 'Content-Type': 'application/json'})
                if r.status_code in (429, 500, 502, 503) and attempt < 3: time.sleep(15 * (attempt + 1)); continue
                break
            r.raise_for_status()
            from engine import usage
            usage.eleven(r,music_ms=body['music_length_ms'])
            out = os.path.join(work, 'music_ai.mp3'); open(out, 'wb').write(r.content)
            if voice.duration(out) > 3: return out, 'ai'
        except Exception as e:
            print('AI music failed, using the free beat:', e)
            msg = 'ElevenLabs music: ' + voice._why(e)
            if msg not in voice.WARN: voice.WARN.append(msg)
        choice = 'beat'
    if choice == 'beat':
        path, desc = sfx.beat(scenes, total, os.path.join(work, 'music_beat.wav'), seed=seed, style=style if (style and __import__('random').random() < .7) else None)
        return path, 'beat: ' + desc
    return (choice, os.path.basename(choice)) if os.path.exists(choice) else (None, None)


def save_music(source, folder, total):
    path = os.path.join(folder, 'music.m4a')
    if not source:
        if os.path.isfile(path): os.remove(path)
        return
    subprocess.run(['ffmpeg','-y','-loglevel','error','-stream_loop','-1','-i',source,'-t',str(total),'-c:a','aac','-b:a','192k',path], check=True)


def remux(video_with_any_audio, audio, out):
    tmp = out + '.part.mp4'
    subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-i', video_with_any_audio, '-i', audio, '-map', '0:v', '-map', '1:a',
                    '-c:v', 'copy', '-c:a', 'copy', '-shortest', '-movflags', '+faststart', tmp], check=True)
    os.replace(tmp, out)


# ---------------------------------------------------------------- drawing
async def _film(ad, total, out_video, stills=None, template='impact'):
    from playwright.async_api import async_playwright
    frames = int(round(total * FPS))
    async with async_playwright() as pw:
        b = await pw.chromium.launch(args=['--disable-gpu'])
        pg = await b.new_page(viewport={'width': 1080, 'height': 1920})
        _film.errors = []
        pg.on('console', lambda m: _film.errors.append(m.text) if m.type == 'error' else None)
        pg.on('pageerror', lambda e: _film.errors.append(str(e)))
        await pg.goto('file://' + os.path.join(TDIR, template + '.html'))
        await pg.evaluate('ad => setup(ad)', ad)
        await pg.wait_for_timeout(300)
        events = await pg.evaluate('window.SFX || []')
        try: _film.fx = await pg.evaluate('window.fxInfo ? fxInfo() : {}')
        except Exception: _film.fx = {}
        errs = [m for m in getattr(_film, 'errors', [])]
        if errs: print('page messages:', errs[:5])
        if stills:                                     # a few frames to look at (tests, previews)
            for i, t in enumerate(stills):
                await pg.evaluate(f'new Promise(r=>{{render({t});requestAnimationFrame(()=>requestAnimationFrame(r))}})')
                await pg.screenshot(path=out_video.replace('.mp4', f'_{i}.jpg'), type='jpeg', quality=88)
            await b.close(); return events
        enc = subprocess.Popen(['ffmpeg', '-y', '-loglevel', 'error', '-f', 'image2pipe', '-framerate', str(FPS), '-c:v', 'mjpeg', '-i', '-',
                                '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '20', '-maxrate', '9M', '-bufsize', '18M', '-pix_fmt', 'yuv420p', out_video], stdin=subprocess.PIPE)
        from engine import progress
        for i in range(frames):
            if i % 15 == 0 and not stills: progress.phase('draw', i, frames)
            await pg.evaluate(f'new Promise(r=>{{render({i / FPS});requestAnimationFrame(()=>requestAnimationFrame(r))}})')
            enc.stdin.write(await pg.screenshot(type='jpeg', quality=90))
        enc.stdin.close(); enc.wait()
        await b.close()
        if enc.returncode: raise RuntimeError('ffmpeg failed while drawing')
        return events


def build(product, script, s, out_mp4, stills=None, work=None, music=None, template='impact', seed=1, plan=None):
    """template: one of the six originals, or 'compose' with a plan from compose.py (parts taken from the library)."""
    work = work or tempfile.mkdtemp(); os.makedirs(work, exist_ok=True)
    from engine import progress
    progress.phase('images')
    framed = s.get('frame_originals', False)
    imgs = prepared_images(product, work, framed)
    from engine.mobile import photos
    sources = product.get('images') or []
    if str(product.get('id')).isdigit():
        sources = photos(sources) or sources
    for i, url in enumerate([] if imgs else sources):
        try:
            raw = fetch_image(url, os.path.join(work, f'raw{i}.png')) if url.startswith('http') else url
            dest = os.path.join(work, f'img{i}.png')
            if framed:
                from PIL import Image
                with Image.open(raw) as photo:
                    imgs.append(frame_original(photo, dest))
            else:
                imgs.extend(cutout(raw, dest))
        except Exception as e:
            print('picture skipped', url, e)
        if len(imgs) >= 4: imgs = imgs[:4]; break
    if not imgs: raise RuntimeError('المنتج ما له صور أقدر أستخدمها')
    if not framed and plan and plan.get('calm'):
        _product_contrast(plan, imgs)
    progress.phase('voice')
    scenes, clips, total, used = voice_and_timing(script, s, work, seed)
    price = product.get('price')
    qty = product.get('quantity')
    ad = {
        'scenes': scenes, 'hook': script['hook'], 'words': script.get('words') or [], 'title': script['title'], 'subtitle': script.get('subtitle', ''),
        'specs': script['specs'], 'end': script['end'], 'imgs': [data_url(x) for x in imgs], 'seed': seed,
        'highlight': script.get('highlight') or '', 'price_value': price or 0, 'price_text': f'{price:g}' if price else '', 'old_price': f"{product['regular_price']:g}" if product.get('regular_price') else '',
        'tamara': __import__('engine.writer', fromlist=['x']).tamara_ok(product, s), 'limited': (qty is not None and not product.get('unlimited') and 0 < qty <= 3),
        'labels': script.get('labels') or {}, 'cta': (script.get('labels') or {}).get('cta') or s.get('cta') or 'اطلبه الآن', 'brand': s.get('brand', ''), 'url': s.get('store_url', ''),
        'logo': s.get('show_logo', True), 'transitions': s.get('transitions', True), 'accent': s.get('accent') or '#3120ff', 'accent2': s.get('accent2') or '#4fe3ff',
    }
    if s.get('show_logo', True):
        try:
            from engine import compose
            import random as _r
            light = plan.get('light_bg') if plan else template in ('studio', 'magazine')
            lg = compose.pick_logo(s, light, _r.Random(seed))
            if lg: ad['logo'] = lg; LAST_LOGO[0] = lg['id']
        except Exception as e: print('logo library skipped:', e)
    snd = {}
    if plan:
        template = 'compose'
        if s.get('transitions', True) is False: plan['transitions'] = []
        ad.update(plan=plan, transitions=False, total=total)
        if (plan.get('palette') or {}).get('acc'): ad['accent'] = plan['palette']['acc']
        if (plan.get('palette') or {}).get('acc2'): ad['accent2'] = plan['palette']['acc2']
        snd = plan.get('sound') or {}
    if stills:
        asyncio.run(_film(ad, total, out_mp4, stills=[min(total - 0.05, x) for x in stills], template=template)); return {'scenes': scenes, 'total': total}
    silent = os.path.join(work, 'silent.mp4'); audio = os.path.join(work, 'audio.m4a')
    events = asyncio.run(_film(ad, total, silent, template=template))
    stems = os.path.dirname(out_mp4)
    vo = voice_track(scenes, clips, total, os.path.join(stems, 'vo.wav'))
    pack = s.get('sfx_pack') if s.get('sfx_pack') not in (None, '', 'random') else snd.get('pack')
    fx, sfx_pack = sfx.track(events if s.get('sfx', True) else [], total, os.path.join(stems, 'fx.wav'), s.get('sfx_level', 'normal'), seed=seed, pack=pack,
                             custom=snd.get('custom'), remap=snd.get('remap'))
    progress.phase('music')
    music_file, music_used = make_music(music, scenes, total, work, s, script.get('music', ''), seed=seed, style=(plan or {}).get('music'))
    progress.phase('mix')
    final_mix(vo, fx, music_file, total, audio, float(s.get('music_volume', 0.22)), s.get('voice_percent',100))
    save_music(music_file, stems, total)
    remux(silent, audio, out_mp4)
    fxinfo = getattr(_film, 'fx', {})
    for w in (vo, fx):                                   # keep small copies so the music can be changed later without redrawing
        subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-i', w, '-c:a', 'aac', '-b:a', '192k', w[:-4] + '.m4a'], check=True)
        os.remove(w)
    thumb = out_mp4.replace('.mp4', '.jpg')
    subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-ss', f"{scenes['price'][0] + 1.6:.2f}", '-i', out_mp4, '-frames:v', '1', '-vf', 'scale=540:-1', thumb], check=False)
    return {'scenes': scenes, 'total': round(total, 2), 'voice': used, 'sfx': len(events), 'sfx_pack': sfx_pack, 'music': music_used, 'template': template, 'fx': fxinfo}
