"""Salla and Snapchat hand out a NEW refresh token every time we refresh, and the old one stops working.
GitHub Actions can't rewrite its own Secrets, so the latest tokens are kept in data/vault.json,
encrypted with VAULT_KEY (a secret only the engine knows). The first tokens come from Secrets."""
import base64, hashlib, json, os
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from engine import store

PATH = os.path.join(store.DATA, 'vault.json')


def _key():
    k = os.environ.get('VAULT_KEY', '').strip()
    if not k: raise RuntimeError('السر VAULT_KEY غير موجود في أسرار GitHub (Secrets)')
    return hashlib.sha256(k.encode()).digest()


def _read():
    j = store.load(PATH, None)
    if not j: return {}
    try:
        raw = AESGCM(_key()).decrypt(base64.b64decode(j['iv']), base64.b64decode(j['data']), b'misbah')
        return json.loads(raw)
    except Exception:
        return {}          # key changed: start again from Secrets


def _write(d):
    iv = os.urandom(12)
    data = AESGCM(_key()).encrypt(iv, json.dumps(d).encode(), b'misbah')
    store.save(PATH, {'iv': base64.b64encode(iv).decode(), 'data': base64.b64encode(data).decode()})


def get(name, secret_name):
    """Newest value: vault first (if it was written after the secret last changed), else the GitHub secret."""
    d = _read(); sec = os.environ.get(secret_name, '').strip()
    rec = d.get(name) or {}
    fp = hashlib.sha256(sec.encode()).hexdigest()[:12] if sec else ''
    if rec.get('value') and rec.get('from') == fp:   # you pasted a new token in Secrets -> that one wins
        return rec['value']
    return sec


def put(name, secret_name, value):
    d = _read(); sec = os.environ.get(secret_name, '').strip()
    d[name] = {'value': value, 'from': hashlib.sha256(sec.encode()).hexdigest()[:12] if sec else ''}
    _write(d)
