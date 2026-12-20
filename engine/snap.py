"""Snapchat Public Profile API: upload the encrypted video, then post it to Spotlight and/or your public Story.
Access is allow-list only: you create the OAuth app in Snap Business Manager and Snap enables it for your profile."""
import base64, os, time
import requests
from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from engine import vault

BASE = 'https://businessapi.snapchat.com/v1'
TOKEN_URL = 'https://accounts.snapchat.com/login/oauth2/access_token'
CHUNK = 32 * 1024 * 1024
_tok = {}


def token():
    if _tok.get('t') and _tok['exp'] > time.time(): return _tok['t']
    from engine import store
    cid = os.environ.get('SNAP_CLIENT_ID', '').strip() or store.settings().get('snap_client_id', '')
    cs = os.environ.get('SNAP_CLIENT_SECRET', '').strip()
    rt = vault.get('snap_refresh', 'SNAP_REFRESH_TOKEN')
    if not (cid and cs and rt):
        raise RuntimeError('سناب غير مربوط: اربطه من الإعدادات في التطبيق، وتأكد إن SNAP_CLIENT_SECRET موجود في أسرار GitHub')
    r = requests.post(TOKEN_URL, timeout=30, data={'grant_type': 'refresh_token', 'refresh_token': rt, 'client_id': cid, 'client_secret': cs})
    if not r.ok: raise RuntimeError(f'سناب رفض تجديد الدخول ({r.status_code}). اربط سناب من جديد من الإعدادات')
    j = r.json()
    if j.get('refresh_token'): vault.put('snap_refresh', 'SNAP_REFRESH_TOKEN', j['refresh_token'])
    _tok.update(t=j['access_token'], exp=time.time() + int(j.get('expires_in', 1800)) - 120)
    return _tok['t']


def _profile():
    from engine import store
    pid = os.environ.get('SNAP_PROFILE_ID', '').strip() or store.settings().get('snap_profile_id', '').strip()
    if not pid: raise RuntimeError('اكتب معرّف ملفك العام في سناب (Profile ID) في الإعدادات')
    return pid


def _h(json_body=True):
    h = {'Authorization': 'Bearer ' + token()}
    if json_body: h['Content-Type'] = 'application/json'
    return h


def _url(path): return path if path.startswith('http') else BASE.rsplit('/v1', 1)[0] + ('' if path.startswith('/') else '/') + path


def _check(r, what):
    if r.ok: return r.json() if r.content else {}
    raise RuntimeError(f'سناب: {what} فشل ({r.status_code}) {r.text[:300]}')


def upload(video_path, name='misbah-ad'):
    """Snap wants the file AES-256-CBC encrypted with a key we send along (base64), uploaded in parts of up to 32MB."""
    key, iv = os.urandom(32), os.urandom(16)
    raw = open(video_path, 'rb').read()
    pad = padding.PKCS7(128).padder(); data = pad.update(raw) + pad.finalize()
    enc = Cipher(algorithms.AES(key), modes.CBC(iv)).encryptor(); blob = enc.update(data) + enc.finalize()
    j = _check(requests.post(f'{BASE}/public_profiles/{_profile()}/media', headers=_h(), timeout=60,
                             json={'type': 'VIDEO', 'name': f'{name}-{int(time.time())}',
                                   'key': base64.b64encode(key).decode(), 'iv': base64.b64encode(iv).decode()}), 'إنشاء الملف')
    media_id, add, fin = j.get('media_id'), j.get('add_path'), j.get('finalize_path')
    if not (media_id and add and fin): raise RuntimeError(f'سناب: رد غير متوقع عند إنشاء الملف {str(j)[:200]}')
    for i in range(0, len(blob), CHUNK):
        part = i // CHUNK + 1
        for attempt in range(3):
            r = requests.post(_url(add), headers=_h(False), timeout=300,
                              data={'action': 'ADD', 'part_number': str(part)}, files={'file': (f'part{part}', blob[i:i + CHUNK], 'application/octet-stream')})
            if r.ok: break
            time.sleep(5 * (attempt + 1))
        _check(r, f'رفع الجزء {part}')
    _check(requests.post(_url(fin), headers=_h(False), timeout=120, data={'action': 'FINALIZE'}), 'إنهاء الرفع')
    return media_id


def post_spotlight(media_id, description, locale='ar_SA'):
    j = _check(requests.post(f'{BASE}/public_profiles/{_profile()}/spotlights', headers=_h(), timeout=60,
                             json={'media_id': media_id, 'locale': locale, 'description': description[:160], 'skip_save_to_profile': False}), 'نشر سبوتلايت')
    sp = j.get('spotlights') or [j]
    x = (sp[0].get('spotlight') or sp[0]) if sp else {}
    return x.get('id') or x.get('spotlight_id') or j.get('spotlight_id'), (x.get('request_status') or j.get('request_status') or 'SUBMITTED')


def post_story(media_id):
    j = _check(requests.post(f'{BASE}/public_profiles/{_profile()}/stories', headers=_h(), timeout=60, json={'media_id': media_id}), 'نشر القصة')
    st = j.get('stories') or [j]
    return ((st[0].get('story') or st[0]) if st else {}).get('id')


def publish(video_path, caption, settings):
    out = {}
    kind = settings.get('snap_post', 'spotlight')
    if kind in ('spotlight', 'both'):
        out['spotlight_id'], out['spotlight_status'] = post_spotlight(upload(video_path), caption, settings.get('spotlight_locale', 'ar_SA'))
    if kind in ('story', 'both'):
        out['story_id'] = post_story(upload(video_path))     # each post needs its own upload
    return out
