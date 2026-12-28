"""Eligibility is local. Only candidates about to enter production get a live lookup."""
import datetime as dt
import os
from engine import store, salla, spec_count


def branches(rows, selected):
    ids = set(map(str, selected))
    while True:
        more = {x['id'] for x in rows if x.get('parent') in ids} - ids
        if not more:
            return ids
        ids.update(more)


def available(p):
    return p.get('status') == 'sale' and (p.get('unlimited') or (salla._amount(p.get('quantity')) or 0) > 0)


def artwork(pid):
    if str(pid).isdigit():
        return store.load(os.path.join(store.DATA, 'art', f'{pid}.json')) or {}
    return {}


def checked(p, catalog):
    pid = str(p['id'])
    if not pid.isdigit():
        return None
    try:
        live = salla.product(pid)
    except salla.Missing:
        live = dict(p, status='deleted', quantity=0, unlimited=False)
    if live['id'] != pid:
        raise ValueError('معرّف منتج سلة لا يطابق الطلب')
    full = {**p, **{k: v for k, v in live.items() if v not in (None, '', [], {})}}
    for k in ('quantity', 'unlimited', 'status', 'price', 'regular_price'):
        full[k] = live.get(k)
    for field in ('manual_specs', 'store_specs', 'feature_text'):
        full.pop(field, None)
    if 'description' in live:
        full['description'] = live.get('description') or ''
    full['specs'] = live.get('specs', p.get('store_specs', p.get('specs', []))) or []
    full['checked'] = store.now_iso()
    if pid in catalog['products']:
        catalog['products'][pid] = full
        store.save_catalog(catalog)
    if available(full) and (full.get('images') or artwork(pid).get('frames')):
        return full


def candidates(s, c):
    cats = branches(c['categories'], s.get('categories') or [])
    now = dt.datetime.utcnow()
    days = int(s.get('repeat_after_days', 30))
    pending = store.load(os.path.join(store.DATA, 'selection.json'), {}).get('ids', [])
    done = set()
    for pid in pending:
        p = c['products'].get(pid)
        if p and pid not in done:
            done.add(pid)
            yield p
    minimum = int(s.get("min_salla_specs") or 0)
    pool = []
    for pid, p in c['products'].items():
        if pid in done or not cats.intersection(p.get('categories') or []):
            continue
        if minimum and spec_count.count(p) < minimum:
            continue
        if not p.get('images') and not artwork(pid).get('frames'):
            continue
        last = max(p.get('last_ad') or '', p.get('last_made') or '')
        if last and (now - dt.datetime.fromisoformat(last.rstrip('Z'))).days < days:
            continue
        pool.append(p)
    if s.get('order') == 'random':
        import random
        random.shuffle(pool)
    else:
        pool.sort(key=lambda p: (max(p.get('last_ad') or '', p.get('last_made') or ''), p.get('ads', 0)))
    for p in pool:
        yield p


def pick(s, exclude=()):
    c = store.catalog()
    minimum = int(s.get('min_salla_specs') or 0)
    manual = set(store.load(os.path.join(store.DATA, 'selection.json'), {}).get('ids', []))
    attempts = 0
    for p in candidates(s, c):
        if p['id'] in exclude:
            continue
        # A recent negative lookup can only postpone a product, never authorize an ad.
        if not available(p) and p.get('checked'):
            if dt.datetime.utcnow() - dt.datetime.fromisoformat(p['checked'].rstrip('Z')) < dt.timedelta(hours=24):
                continue
        if attempts >= 12:
            break
        attempts += 1
        valid = checked(p, c)
        if valid and (not minimum or p['id'] in manual or spec_count.count(valid) >= minimum):
            return valid
    return None


def made(pid):
    c = store.catalog()
    if pid in c['products']:
        c['products'][pid]['last_made'] = store.now_iso()
        store.save_catalog(c)
    path = os.path.join(store.DATA, 'selection.json')
    selection = store.load(path, {})
    if pid in selection.get('ids', []):
        selection['ids'].remove(pid)
        store.save(path, selection)


def with_features(product):
    pid = str(product.get('id'))
    if not pid.isdigit(): return product
    prefs = store.load(os.path.join(store.DATA, 'features', pid + '.json'), {}) or {}
    manual = []
    for item in prefs.get('specs', [])[:4]:
        label = str(item.get('label') or '').strip()[:18]
        value = str(item.get('value') or '').strip()[:28]
        if value: manual.append(dict(label=label, value=value))
    # Always use the unmodified catalog fields as the base, even after a redo.
    base = product.get('store_specs', product.get('specs') or [])
    labels = {s['label'].casefold() for s in manual if s['label']}
    merged = manual + [s for s in base if (s.get('label') or '').casefold() not in labels and s not in manual]
    text = str(prefs.get('text') or '').strip()[:4000]
    return dict(product, specs=merged, store_specs=base, manual_specs=manual, feature_text=text)
