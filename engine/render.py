"""Builds the vertical 1080x1920 video: product pictures + the animated template, timed to the voice-over."""
import asyncio, base64, io, os, subprocess, tempfile
import requests
from engine import voice

HERE = os.path.dirname(__file__)
TEMPLATE = os.path.join(HERE, 'template', 'ad.html')
FPS = 30
MIN = {'hook': 2.4, 'hero': 3.2, 'specs': 2.8, 'price': 3.0, 'cta': 3.4}
ORDER = ['hook', 'hero', 'specs', 'price', 'cta']


# ---------------------------------------------------------------- pictures
def fetch_image(url, out):
    r = requests.get(url, timeout=60, headers={'User-Agent': 'Mozilla/5.0'}); r.raise_for_status()
    from PIL import Image
    im = Image.open(io.BytesIO(r.content)).convert('RGBA')
    im.save(out); return out


def cutout(src, out):
    """Remove a plain white or black studio background (the usual store photo) so the product floats on our scene."""
    import cv2, numpy as np
    im = cv2.imread(src, cv2.IMREAD_UNCHANGED)
    if im is None: raise RuntimeError('صورة المنتج ما انقرت')
    if im.shape[2] == 4 and (im[..., 3] < 250).mean() > 0.05:          # already transparent
        a = im[..., 3]; rgb = im[..., :3]
    else:
        rgb = im[..., :3]
        a = None
        # studio background = near-white or near-black pixels connected to the picture's edge (also strips letterbox bars)
        def edge_parts(mask, seed=None):
            n, lab = cv2.connectedComponents(mask.astype(np.uint8))
            hit = set(lab[0, :]) | set(lab[-1, :]) | set(lab[:, 0]) | set(lab[:, -1])
            if seed is not None: hit |= set(np.unique(lab[cv2.dilate(seed.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0]))
            return np.isin(lab, [b for b in hit if b]) & mask
        dark = edge_parts(rgb.max(axis=2) < 22)                  # black studio or letterbox bars
        bg = dark | edge_parts(rgb.min(axis=2) > 236, dark)     # then the white studio around the product
        if bg.mean() > 0.08:
            a = np.where(bg, 0, 255).astype(np.uint8)
        if a is None: a = np.full(rgb.shape[:2], 255, np.uint8)        # busy photo: keep it as a card
        a = cv2.GaussianBlur(cv2.erode(a, np.ones((3, 3), np.uint8)), (3, 3), 0)
    ys, xs = np.where(a > 8)
    if len(xs):
        y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
        rgb, a = rgb[y0:y1, x0:x1], a[y0:y1, x0:x1]
    h, w = a.shape
    if max(h, w) < 900:                                                    # small store photos: upscale smoothly
        f = 900 / max(h, w)
        rgb = cv2.resize(rgb, (int(w * f), int(h * f)), interpolation=cv2.INTER_CUBIC)
        a = cv2.resize(a, (int(w * f), int(h * f)), interpolation=cv2.INTER_CUBIC)
    cv2.imwrite(out, np.dstack([rgb, a])); return out


def data_url(path):
    return 'data:image/png;base64,' + base64.b64encode(open(path, 'rb').read()).decode()


# ---------------------------------------------------------------- voice + timing
def voice_and_timing(script, s, work):
    clips, scenes, t = {}, {}, 0.0
    used = None
    for k in ORDER:
        line = (script.get('vo') or {}).get(k, '').strip()
        d = 0.0
        if line and s.get('voice_provider') != 'none':
            path = os.path.join(work, f'vo_{k}.mp3')
            used = voice.speak(line, path, s) or used
            d = voice.duration(path); clips[k] = path
        dur = max(MIN[k], d + 0.5)
        scenes[k] = [round(t, 3), round(dur, 3)]; t += dur
    total = min(59.0, t + 0.6)
    return scenes, clips, total, used


def mix_audio(scenes, clips, total, out, music=None):
    inputs, filters = [], []
    for i, (k, path) in enumerate(clips.items()):
        delay = int((scenes[k][0] + (0.25 if k == 'hook' else 0.12)) * 1000)
        inputs += ['-i', path]; filters.append(f'[{i}:a]aformat=sample_rates=44100:channel_layouts=stereo,adelay={delay}|{delay}[a{i}]')
    n = len(clips)
    if music and os.path.exists(music):
        inputs += ['-stream_loop', '-1', '-i', music]
        filters.append(f'[{n}:a]aformat=sample_rates=44100:channel_layouts=stereo,volume=0.16,afade=t=out:st={total - 1.2:.2f}:d=1.2[m]')
    lab = ''.join(f'[a{i}]' for i in range(n)) + ('[m]' if music and os.path.exists(music) else '')
    cnt = n + (1 if music and os.path.exists(music) else 0)
    if not cnt:
        voice.silence(out, total); return out
    filters.append(f'{lab}amix=inputs={cnt}:normalize=0:dropout_transition=0,apad,atrim=0:{total:.3f},alimiter=limit=0.95[out]')
    subprocess.run(['ffmpeg', '-y', '-loglevel', 'error'] + inputs + ['-filter_complex', ';'.join(filters), '-map', '[out]',
                    '-c:a', 'aac', '-b:a', '160k', out], check=True)
    return out


# ---------------------------------------------------------------- drawing
async def _film(ad, total, out_video, stills=None):
    from playwright.async_api import async_playwright
    frames = int(round(total * FPS))
    async with async_playwright() as pw:
        b = await pw.chromium.launch(args=['--disable-gpu'])
        pg = await b.new_page(viewport={'width': 1080, 'height': 1920})
        await pg.goto('file://' + TEMPLATE)
        await pg.evaluate('ad => setup(ad)', ad)
        await pg.wait_for_timeout(300)
        if stills:                                     # a few frames to look at (tests, previews)
            for i, t in enumerate(stills):
                await pg.evaluate(f'new Promise(r=>{{render({t});requestAnimationFrame(()=>requestAnimationFrame(r))}})')
                await pg.screenshot(path=out_video.replace('.mp4', f'_{i}.jpg'), type='jpeg', quality=88)
            await b.close(); return
        enc = subprocess.Popen(['ffmpeg', '-y', '-loglevel', 'error', '-f', 'image2pipe', '-framerate', str(FPS), '-c:v', 'mjpeg', '-i', '-',
                                '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '19', '-pix_fmt', 'yuv420p', out_video], stdin=subprocess.PIPE)
        for i in range(frames):
            await pg.evaluate(f'new Promise(r=>{{render({i / FPS});requestAnimationFrame(()=>requestAnimationFrame(r))}})')
            enc.stdin.write(await pg.screenshot(type='jpeg', quality=90))
        enc.stdin.close(); enc.wait()
        await b.close()
        if enc.returncode: raise RuntimeError('ffmpeg failed while drawing')


def build(product, script, s, out_mp4, stills=None, work=None):
    work = work or tempfile.mkdtemp()
    imgs = []
    for i, url in enumerate(product.get('images') or []):
        try:
            raw = fetch_image(url, os.path.join(work, f'raw{i}.png')) if url.startswith('http') else url
            imgs.append(cutout(raw, os.path.join(work, f'img{i}.png')))
        except Exception as e:
            print('picture skipped', url, e)
        if len(imgs) == 2: break
    if not imgs: raise RuntimeError('المنتج ما له صور أقدر أستخدمها')
    scenes, clips, total, used = voice_and_timing(script, s, work)
    price = product.get('price')
    qty = product.get('quantity')
    ad = {
        'scenes': scenes, 'hook': script['hook'], 'words': script.get('words') or [], 'title': script['title'], 'subtitle': script.get('subtitle', ''),
        'specs': script['specs'], 'end': script['end'], 'img1': data_url(imgs[0]), 'img2': data_url(imgs[1] if len(imgs) > 1 else imgs[0]),
        'price_value': price or 0, 'price_text': f'{price:g}' if price else '', 'old_price': f"{product['regular_price']:g}" if product.get('regular_price') else '',
        'tamara': bool(s.get('tamara')), 'limited': (qty is not None and not product.get('unlimited') and qty <= 3),
        'cta': s.get('cta') or 'اطلبه الآن', 'brand': s.get('brand', ''), 'url': s.get('store_url', ''),
        'logo': s.get('show_logo', True), 'accent': s.get('accent') or '#3120ff', 'accent2': s.get('accent2') or '#4fe3ff',
    }
    if stills:
        asyncio.run(_film(ad, total, out_mp4, stills=[min(total - 0.05, x) for x in stills])); return {'scenes': scenes, 'total': total}
    silent = os.path.join(work, 'silent.mp4'); audio = os.path.join(work, 'audio.m4a')
    asyncio.run(_film(ad, total, silent))
    music = os.path.join(os.path.dirname(HERE), 'data', 'music.mp3') if s.get('music') else None
    mix_audio(scenes, clips, total, audio, music)
    tmp = out_mp4 + '.part.mp4'
    subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-i', silent, '-i', audio, '-map', '0:v', '-map', '1:a', '-c:v', 'copy', '-c:a', 'copy',
                    '-shortest', '-movflags', '+faststart', tmp], check=True)
    os.replace(tmp, out_mp4)
    thumb = out_mp4.replace('.mp4', '.jpg')
    subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-ss', f"{scenes['price'][0] + 1.6:.2f}", '-i', out_mp4, '-frames:v', '1', '-vf', 'scale=540:-1', thumb], check=False)
    return {'scenes': scenes, 'total': round(total, 2), 'voice': used}
