"""Heavy job: python -m engine.main ACTION ID ARG
Actions: sync | add_url | make | redo | prepare | publish | remind | expire | test"""
import datetime, json, os, random, sys, traceback
from zoneinfo import ZoneInfo
from engine import store
from engine.notify import notify, push_setup

APP = os.environ.get('APP_URL', '').rstrip('/')
OK_STOCK = ('sale',)


def link(aid): return f'{APP}/#ad/{aid}' if APP else None


# ---------------------------------------------------------------- products
def sync(_id='', _arg=''):
    from engine import salla
    s = store.settings(); c = store.catalog()
    c['categories'] = salla.categories()
    keep = {}
    for cid in s.get('categories') or []:
        for p in salla.products_in(cid):
            old = c['products'].get(p['id']) or {}
            p['last_ad'] = old.get('last_ad'); p['ads'] = old.get('ads', 0); p.setdefault('categories', [])
            if cid not in p['categories']: p['categories'].append(cid)
            keep[p['id']] = p
    c['products'] = keep; c['synced'] = store.now_iso()
    store.save_catalog(c)
    print(f"synced {len(c['categories'])} categories, {len(keep)} products")


def new_ad(product, source, note=''):
    aid = store.new_id()
    store.save_meta(aid, {'id': aid, 'created': store.now_iso(), 'status': 'new', 'source': source, 'product': product, 'note': note})
    return aid


def add_url(_id, url):
    from engine import salla
    url = (url or '').strip()
    if not url.startswith('http'): raise RuntimeError('الرابط غير صحيح')
    p = salla.from_url(url)
    if not p.get('images'): raise RuntimeError('ما لقيت صور المنتج في الصفحة')
    aid = new_ad(p, 'url'); q = store.queue(); q['items'].append(aid); store.save_queue(q)
    make(aid)
    return aid


def make_product(pid, note=''):
    """You picked a product in the app: make its ad now and put it first in line."""
    c = store.catalog(); p = c['products'].get(str(pid))
    if not p:
        from engine import salla
        p = salla.product(pid)
    aid = new_ad(p, 'picked', note); q = store.queue(); q['items'].insert(0, aid); store.save_queue(q)
    make(aid)
    return aid


def pick_product(s, st):
    c = store.catalog()
    now = datetime.datetime.utcnow()
    days = int(s.get('repeat_after_days', 30))
    cats = set(s.get('categories') or [])
    cand = []
    for p in c['products'].values():
        if cats and not cats.intersection(p.get('categories') or []): continue
        if s.get('skip_out_of_stock', True) and (p.get('status') not in OK_STOCK or (not p.get('unlimited') and p.get('quantity') == 0)): continue
        if not p.get('images'): continue
        last = p.get('last_ad')
        if last and (now - datetime.datetime.fromisoformat(last.rstrip('Z'))).days < days: continue
        cand.append(p)
    if not cand: return None
    if s.get('order') == 'random': return random.choice(cand)
    return sorted(cand, key=lambda p: (p.get('last_ad') or '', p.get('ads', 0)))[0]


def mark_used(pid):
    c = store.catalog()
    if pid in c['products']:
        c['products'][pid]['last_ad'] = store.now_iso(); c['products'][pid]['ads'] = c['products'][pid].get('ads', 0) + 1
        store.save_catalog(c)


# ---------------------------------------------------------------- making the ad
def make(aid, note=''):
    from engine import writer, render
    s = store.settings(); m = store.meta(aid)
    if note: m['note'] = note
    m['status'] = 'making'; m.pop('error', None); store.save_meta(aid, m)
    try:
        script = writer.write(m['product'], s, m.get('note', ''))
        out = store.media_path(aid, 'ad.mp4')
        info = render.build(m['product'], script, s, out)
    except Exception as e:
        m = store.meta(aid); m.update(status='failed', error=str(e)[:400], failed_action='make'); store.save_meta(aid, m)
        raise
    m = store.meta(aid)
    m.update(script=script, caption=script.get('caption', '')[:160], total=info['total'], voice=info.get('voice'),
             version=m.get('version', 0) + 1, status='approved' if s.get('mode') == 'auto' else 'ready',
             approved=s.get('mode') == 'auto', cost=round(writer.USAGE['cost'], 5))
    store.save_meta(aid, m); store.log(aid, 'الإعلان جاهز')
    store.media_commit()
    if s.get('mode') != 'auto':
        notify('إعلان جاهز للمراجعة', f"{m['product']['name'][:60]}\nراجعه ووافق عليه قبل موعد النشر.", click=link(aid), tags='eyes',
               actions=[('افتح الإعلان', link(aid))] if APP else None)
    return aid


def redo(aid, note=''):
    m = store.meta(aid); m['approved'] = False; store.save_meta(aid, m)
    return make(aid, note)


def prepare(key, _arg=''):
    s, st = store.settings(), store.state()
    if st['slots'].get(key): return
    q = store.queue(); aid = None
    while q['items'] and not aid:                     # links you pasted / products you picked go first
        cand = q['items'].pop(0); m = store.meta(cand)
        if m and not m.get('deleted') and m.get('status') in ('new', 'ready', 'approved', 'failed'): aid = cand
    store.save_queue(q)
    if not aid:
        p = pick_product(s, st)
        if not p:
            notify('ما فيه منتجات للإعلان', 'كل المنتجات في التصنيفات المختارة انعلن عنها مؤخراً أو نفدت. أضف تصنيف أو رابط منتج.', tags='warning', priority='high')
            st['slots'][key] = 'none'; store.save_state(st); return
        aid = new_ad(p, 'catalog')
    m = store.meta(aid); m['slot'] = key; store.save_meta(aid, m)
    st['slots'][key] = aid; store.save_state(st)
    if m.get('status') not in ('ready', 'approved'):
        make(aid)


def publish(aid, key=''):
    from engine import snap
    s = store.settings(); m = store.meta(aid)
    if m.get('status') == 'published': return
    video = store.media_path(aid, 'ad.mp4')
    if not os.path.exists(video): raise RuntimeError('ملف الفيديو مفقود، أعد صنع الإعلان')
    m['status'] = 'publishing'; store.save_meta(aid, m)
    res = snap.publish(video, m.get('caption') or m['product']['name'], s)
    m = store.meta(aid); m.update(status='published', snap=res, published=store.now_iso()); store.save_meta(aid, m)
    mark_used(m['product']['id'])
    st = store.state(); st['history'][m['product']['id']] = store.now_iso(); store.save_state(st)
    kind = {'spotlight': 'سبوتلايت', 'story': 'القصة', 'both': 'سبوتلايت والقصة'}[s.get('snap_post', 'spotlight')]
    extra = '\nسبوتلايت يمر بمراجعة سناب قبل ما يظهر للناس.' if 'spotlight_id' in res else ''
    notify('انتشر الإعلان على سناب ✓', f"{m['product']['name'][:60]}\nفي {kind}.{extra}", click=link(aid), tags='white_check_mark')


def remind(aid, key):
    st = store.state(); st.setdefault('reminded', {})[key] = store.now_iso(); store.save_state(st)
    m = store.meta(aid)
    notify('موعد النشر وصل ⏰', f"إعلان {m['product']['name'][:50]} ينتظر موافقتك. وافق خلال ٣ ساعات وينشر على طول.",
           click=link(aid), tags='alarm_clock', priority='high', actions=[('راجع ووافق', link(aid))] if APP else None)


def expire(aid, key):
    st = store.state(); st['slots'][key] = 'missed'; store.save_state(st)   # this time is over
    m = store.meta(aid)
    q = store.queue()
    if aid not in q['items']: q['items'].insert(0, aid)   # first in line for the next slot, ready to go
    m['status'] = 'ready'; m.pop('slot', None); store.save_meta(aid, m); store.save_queue(q)
    notify('فات موعد الإعلان', 'ما انوافق عليه، رجع لأول القائمة للموعد الجاي.', tags='hourglass')


def oauth(provider, arg):
    """Finish 'connect Salla / Snapchat' from the app: swap the one-time code for a refresh token, kept in the vault."""
    import requests
    from engine import vault
    j = json.loads(arg or '{}'); st = store.settings()
    cfgs = {'salla': ('https://accounts.salla.sa/oauth2/token', 'SALLA', 'salla_refresh', 'SALLA_REFRESH_TOKEN', 'سلة'),
            'snap': ('https://accounts.snapchat.com/login/oauth2/access_token', 'SNAP', 'snap_refresh', 'SNAP_REFRESH_TOKEN', 'سناب')}
    url, pre, name, secret, ar = cfgs[provider]
    cid = os.environ.get(pre + '_CLIENT_ID', '').strip() or st.get(provider + '_client_id', '')
    cs = os.environ.get(pre + '_CLIENT_SECRET', '').strip()
    if not (cid and cs): raise RuntimeError(f'أضف {pre}_CLIENT_SECRET في أسرار GitHub، و Client ID في الإعدادات')
    r = requests.post(url, timeout=30, data={'grant_type': 'authorization_code', 'code': j['code'], 'redirect_uri': j['redirect'],
                                             'client_id': cid, 'client_secret': cs})
    if not r.ok: raise RuntimeError(f'{ar} رفض الربط ({r.status_code}): {r.text[:200]}')
    tok = r.json()
    if not tok.get('refresh_token'): raise RuntimeError(f'{ar} ما أعطى refresh token. تأكد إن صلاحية offline_access مفعلة')
    vault.put(name, secret, tok['refresh_token'])
    st2 = store.state(); st2.setdefault('connected', {})[provider] = store.now_iso(); store.save_state(st2)
    notify(f'انربط {ar} ✓', 'الربط جاهز.' + (' اضغط «حدّث من سلة» في صفحة المنتجات.' if provider == 'salla' else ''), tags='link')


def push_test(*_):
    notify('تجربة الإشعارات ✓', 'الإشعارات شغّالة على جوالك. بيوصلك هنا كل إعلان جاهز وكل نشر.')


ACTIONS = {'oauth': oauth, 'push_setup': push_setup, 'push_test': push_test, 'sync': lambda i, a: sync(), 'make_product': make_product, 'add_url': add_url, 'make': lambda i, a: make(i, a), 'redo': lambda i, a: redo(i, a),
           'prepare': prepare, 'publish': publish, 'remind': remind, 'expire': expire}


def main():
    action, aid, arg = (sys.argv[1:] + ['', '', ''])[:3]
    try:
        ACTIONS[action](aid, arg)
    except Exception as e:
        traceback.print_exc()
        msg = str(e)[:400]
        if aid and store.meta(aid):
            m = store.meta(aid)
            m.update(status='failed', error=msg, failed_action=action, retries=m.get('retries', 0) + (1 if action == 'publish' else 0))
            store.save_meta(aid, m)
        notify('صار خطأ في المصباح إعلانات', f'{action}: {msg}', click=link(aid) if aid else None, tags='x', priority='high')
        sys.exit(1)


if __name__ == '__main__':
    main()
