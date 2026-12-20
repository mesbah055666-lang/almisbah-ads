"""Notifications straight to the app on your phone (Web Push). ntfy still works too if you set NTFY_TOPIC.
The push keys are made once by the 'push_setup' action: the private half is kept encrypted in the vault,
the public half and each phone's subscription live in data/push.json."""
import base64, json, os
import requests
from engine import store

PUSH = os.path.join(store.DATA, 'push.json')
NOTICES = os.path.join(store.DATA, 'notices.json')   # the Android app reads this every 15 minutes


def _remember(title, message, url):
    """Keep the last 30 notices in the repo; the installed Android app shows the new ones as phone notifications."""
    import datetime
    items = store.load(NOTICES, []) or []
    nid = datetime.datetime.utcnow().strftime('%Y%m%d%H%M%S%f')
    items.append({'id': nid, 't': store.now_iso(), 'title': title, 'body': message, 'hash': ('#' + url.split('#', 1)[1]) if url and '#' in url else ''})
    store.save(NOTICES, items[-30:])


def push_setup(*_):
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives import serialization
    from engine import vault
    j = store.load(PUSH, {}) or {}
    if j.get('public_key') and vault.get('vapid_private', 'VAPID_PRIVATE_KEY'):
        return
    k = ec.generate_private_key(ec.SECP256R1())
    b64 = lambda b: base64.urlsafe_b64encode(b).rstrip(b'=').decode()
    vault.put('vapid_private', 'VAPID_PRIVATE_KEY', b64(k.private_numbers().private_value.to_bytes(32, 'big')))
    j['public_key'] = b64(k.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint))
    j['subs'] = []                    # old phones were subscribed to the old key
    store.save(PUSH, j)


def _push(payload):
    j = store.load(PUSH, {}) or {}
    subs = j.get('subs') or []
    if not subs: return False
    from engine import vault
    priv = vault.get('vapid_private', 'VAPID_PRIVATE_KEY')
    if not priv: return False
    from pywebpush import webpush, WebPushException
    keep, sent = [], False
    for s in subs:
        try:
            webpush(s['sub'], json.dumps(payload, ensure_ascii=False), vapid_private_key=priv,
                    vapid_claims={'sub': 'mailto:misbah-ads@users.noreply.github.com'}, ttl=6 * 3600)
            keep.append(s); sent = True
        except WebPushException as e:
            code = getattr(e.response, 'status_code', 0)
            if code not in (404, 410): keep.append(s)       # 404/410: that phone unsubscribed
            print('push failed', code)
        except Exception as e:
            keep.append(s); print('push failed', e)
    if len(keep) != len(subs):
        j['subs'] = keep; store.save(PUSH, j)
    return sent


def notify(title, message, click=None, tags='bulb', priority='default', actions=None):
    app = os.environ.get('APP_URL', '').strip().rstrip('/')
    url = click or (app + '/' if app else '')
    try:
        _remember(title, message, url)
    except Exception as e:
        print('notice not saved', e)
    try:
        _push({'title': title, 'body': message, 'url': url, 'urgent': priority == 'high'})
    except Exception as e:
        print('push failed', e)
    topic = os.environ.get('NTFY_TOPIC', '').strip()
    if not topic:
        print('[notify]', title, message); return
    body = {'topic': topic, 'title': title, 'message': message, 'tags': [tags],
            'priority': {'low': 2, 'default': 3, 'high': 4}.get(priority, 3)}
    if url: body['click'] = url
    if actions: body['actions'] = [{'action': 'view', 'label': l, 'url': u, 'clear': True} for l, u in actions]
    if app: body['icon'] = app + '/icon-192.png'
    try:
        requests.post('https://ntfy.sh/', json=body, timeout=20)
    except Exception as e:
        print('ntfy failed', e)
