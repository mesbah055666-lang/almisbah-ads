"""Your Salla store: categories and products (Merchant API), and reading one product from a pasted link."""
import html, json, os, re, time
import requests
from engine import vault

API = 'https://api.salla.dev/admin/v2'
TOKEN_URL = 'https://accounts.salla.sa/oauth2/token'
_tok = {}


def _token():
    """Access token lives 14 days. Refresh it with the newest refresh token and keep the new pair."""
    if _tok.get('t') and _tok['exp'] > time.time(): return _tok['t']
    rt = vault.get('salla_refresh', 'SALLA_REFRESH_TOKEN')
    from engine import store
    cid = os.environ.get('SALLA_CLIENT_ID', '').strip() or store.settings().get('salla_client_id', '')
    cs = os.environ.get('SALLA_CLIENT_SECRET', '').strip()
    if rt and cid and cs:
        r = requests.post(TOKEN_URL, timeout=30, data={'grant_type': 'refresh_token', 'refresh_token': rt,
                                                       'client_id': cid, 'client_secret': cs})
        if r.ok:
            j = r.json()
            vault.put('salla_refresh', 'SALLA_REFRESH_TOKEN', j.get('refresh_token') or rt)
            _tok.update(t=j['access_token'], exp=time.time() + int(j.get('expires_in', 3600)) - 120)
            return _tok['t']
        print('salla refresh failed', r.status_code, r.text[:200])
    at = os.environ.get('SALLA_ACCESS_TOKEN', '').strip()
    if at:
        _tok.update(t=at, exp=time.time() + 600); return at
    raise RuntimeError('سلة غير مربوطة: اربطها من الإعدادات في التطبيق (أو أضف SALLA_ACCESS_TOKEN في أسرار GitHub)')


class Missing(RuntimeError):
    pass


def charge():
    from engine import store
    path = os.path.join(store.DATA, 'salla-usage.json')
    month = time.strftime('%Y-%m', time.gmtime())
    usage = store.load(path, {})
    count = usage.get('count', 0) if usage.get('month') == month else 0
    if count >= 10000:
        raise RuntimeError('اكتمل حد طلبات سلة لهذا الشهر')
    store.save(path, dict(month=month, count=count + 1))


def _get(path, **params):
    for attempt in range(4):
        token = _token()
        charge()
        r = requests.get(API + path, params=params, timeout=40, headers={'Authorization': 'Bearer ' + token, 'Accept': 'application/json'})
        if r.status_code == 404: raise Missing(path)
        if r.status_code == 429: time.sleep(10 * (attempt + 1)); continue
        if r.status_code == 401 and attempt == 0: _tok.clear(); continue
        if not r.ok: raise RuntimeError(f'سلة رفضت الطلب {path} (HTTP {r.status_code}): {r.text[:250]}')
        return r.json()
    raise RuntimeError(f'سلة رفضت الطلب {path} (HTTP {r.status_code}): {r.text[:250]}')


def _pages(path, **params):
    page = 1
    while True:
        j = _get(path, page=page, per_page=60, **params)
        for x in j.get('data') or []: yield x
        pg = (j.get('pagination') or {})
        total = int(pg.get('totalPages') or pg.get('total_pages') or 1)
        from engine import progress
        progress.phase('categories' if path == '/categories' else 'products', page, total)
        if page >= total: break
        page += 1


def categories():
    rows = {}
    def walk(items, parent=None):
        for c in items:
            cid = str(c['id'])
            raw = c.get('parent_id')
            ancestor = parent or (str(raw) if raw and str(raw) != '0' else None)
            rows[cid] = dict(id=cid, name=c.get('name', ''), parent=ancestor or rows.get(cid, {}).get('parent'))
            for key in ('items', 'sub_categories', 'children'):
                walk(c.get(key) or [], cid)
    walk(_pages('/categories', **{'with': 'items'}))
    return list(rows.values())


def _amount(v):
    if isinstance(v, dict): v = v.get('amount')
    try: return float(v)
    except (TypeError, ValueError): return None


def clean_text(h):
    t = re.sub(r'<(br|/p|/li|/div)[^>]*>', '\n', h or '', flags=re.I)
    t = html.unescape(re.sub(r'<[^>]+>', ' ', t))
    return re.sub(r'[ \t]+', ' ', re.sub(r'\n\s*\n+', '\n', t)).strip()[:4000]


SPEC_HINT = re.compile(r'(شاشة|ذاكرة|رام|تخزين|سعة|بطارية|معالج|كاميرا|دقة|وزن|مقاس|حجم|أبعاد|لون|خامة|قماش|مادة|ضمان|منشأ|صنع|موديل|إصدار|نظام|شبكة|منفذ|شحن|قوة|واط|سرعة|مكونات|محتويات|عدد|طول|عرض|ارتفاع|سعرات|الوزن|الحجم|النوع|الماركة|بلد)', re.I)


def extract_specs(text_or_html, extra=None):
    """Specs the merchant wrote: table rows, 'label: value' lines and short bullet lines — taken as written, never invented."""
    h = text_or_html or ''
    out, seen = [], set()
    def add(label, value):
        label, value = re.sub(r'\s+', ' ', html.unescape(label or '')).strip(' :-–•*|'), re.sub(r'\s+', ' ', html.unescape(value or '')).strip(' :-–•*|')
        if not value or len(value) > 60 or len(label) > 30: return
        k = (label + value).lower()
        if k in seen: return
        seen.add(k); out.append({'label': label, 'value': value})
    for row in re.findall(r'<tr[^>]*>(.*?)</tr>', h, re.S | re.I):
        cells = [re.sub(r'<[^>]+>', ' ', c) for c in re.findall(r'<t[hd][^>]*>(.*?)</t[hd]>', row, re.S | re.I)]
        if len(cells) >= 2: add(cells[0], cells[1])
    text = clean_text(h) if '<' in h else h
    for line in text.split('\n'):
        line = line.strip(' •*-–✓✔▪◆')
        if not line: continue
        m = re.match(r'^([^:：|]{2,30})\s*[:：|]\s*(.{1,60})$', line)
        if m: add(m.group(1), m.group(2)); continue
        if len(line) <= 45 and (SPEC_HINT.search(line) or re.search(r'\d', line)): add('', line)
    for k, v in (extra or []): add(k, v)
    return out[:14]


def normalize(p):
    imgs = [i.get('url') for i in (p.get('images') or []) if i.get('url') and (i.get('type') in (None, 'image'))]
    if p.get('main_image') and p['main_image'] not in imgs: imgs.insert(0, p['main_image'])
    imgs = list(dict.fromkeys(u for u in imgs if u.replace('-thumbnail.', '-standard.') == u or u.replace('-thumbnail.', '-standard.') not in imgs))
    large = {u.split('-1000x1000-', 1)[1] for u in imgs if '-1000x1000-' in u}
    imgs = [u for u in imgs if '-500x500-' not in u or u.split('-500x500-', 1)[1] not in large]
    price = _amount(p.get('taxed_price')) or _amount(p.get('price'))
    opts = [{'name': (o.get('name') or '').strip(), 'values': [(v.get('name') or '').strip() for v in (o.get('values') or []) if isinstance(v, dict) and v.get('name')]}
            for o in (p.get('options') or []) if isinstance(o, dict)]
    regular = _amount(p.get('regular_price')); sale = _amount(p.get('sale_price'))
    return {
        'id': str(p['id']), 'name': (p.get('name') or '').strip(), 'url': (p.get('urls') or {}).get('customer') or p.get('url', ''),
        'price': price, 'regular_price': regular if (sale and regular and regular > (sale or 0)) else None,
        'currency': ((p.get('price') or {}).get('currency') if isinstance(p.get('price'), dict) else None) or 'SAR',
        'images': imgs, 'description': clean_text(p.get('description')), 'quantity': p.get('quantity'),
        'unlimited': p.get('unlimited_quantity') in (True, 1, '1', 'true'), 'status': p.get('status', 'unknown'),
        'categories': [str(c.get('id')) for c in (p.get('categories') or [])],
        'brand': ((p.get('brand') or {}) or {}).get('name') if isinstance(p.get('brand'), dict) else None,
        'subtitle': (p.get('subtitle') or '').strip(), 'promotion': ((p.get('promotion') or {}).get('title') if isinstance(p.get('promotion'), dict) else '') or '',
        'options': opts, 'weight': p.get('weight'), 'sku': p.get('sku'),
        'specs': extract_specs(p.get('description') or '', [(o['name'], '، '.join(o['values'][:5])) for o in opts if o['values']] +
                               [(x.get('name') or x.get('key') or '', str(x.get('value') or '')) for x in (p.get('specs') or p.get('specifications') or p.get('attributes') or []) if isinstance(x, dict)]),
    }


def products_in(cat_id):
    return [normalize(p) for p in _pages('/products', category=cat_id)]


def product(pid):
    return normalize(_get(f'/products/{pid}').get('data') or {})


# ---------------------------------------------------------------- pasted link (no API needed)
UA = {'User-Agent': 'Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/131 Mobile Safari/537.36', 'Accept-Language': 'ar'}


def from_url(url):
    r = requests.get(url, headers=UA, timeout=40, allow_redirects=True); r.raise_for_status()
    h = r.text
    def meta(prop):
        m = re.search(r'<meta[^>]+(?:property|name)=["\']' + re.escape(prop) + r'["\'][^>]*content=["\']([^"\']*)', h, re.I) or \
            re.search(r'<meta[^>]+content=["\']([^"\']*)["\'][^>]*(?:property|name)=["\']' + re.escape(prop) + '["\']', h, re.I)
        return html.unescape(m.group(1)).strip() if m else ''
    ld = {}
    for block in re.findall(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', h, re.S | re.I):
        try:
            j = json.loads(block.strip())
        except Exception: continue
        for x in (j if isinstance(j, list) else j.get('@graph', [j])):
            if isinstance(x, dict) and 'Product' in str(x.get('@type')): ld = x; break
    offers = ld.get('offers') or {}
    if isinstance(offers, list): offers = offers[0] if offers else {}
    imgs = ld.get('image') or []
    if isinstance(imgs, str): imgs = [imgs]
    imgs = [i if isinstance(i, str) else i.get('url', '') for i in imgs]
    og = meta('og:image')
    if og and og not in imgs: imgs.insert(0, og)
    imgs += [u for u in re.findall(r'https://cdn\.salla\.sa/[^"\'\s)]+\.(?:jpg|jpeg|png|webp)', h) if u not in imgs and '-480x' not in u and '-200x' not in u]
    price = _amount(offers.get('price')) or _amount(meta('product:price:amount')) or _amount(meta('og:price:amount'))
    name = ld.get('name') or meta('og:title') or (re.search(r'<title>(.*?)</title>', h, re.S) or [None, ''])[1]
    pid = re.search(r'/p(\d+)', r.url) or re.search(r'product[_-]?id["\']?\s*[:=]\s*["\']?(\d+)', h)
    qty = re.search(r'الكمية المتبقية\s*(\d+)', h)
    # the full description is usually inside the page's data (longer than the meta description)
    desc = ld.get('description') or meta('og:description') or ''
    for raw in re.findall(r'"description"\s*:\s*"((?:[^"\\]|\\.){80,})"', h):
        try: d = json.loads('"' + raw + '"')
        except Exception: continue
        if len(clean_text(d)) > len(clean_text(desc)): desc = d
    block = re.search(r'<(?:div|section|article)[^>]+class="[^"]*(?:product[-_]?description|description|article)[^"]*"[^>]*>(.*?)</(?:div|section|article)>\s*</', h, re.S | re.I)
    if block and len(clean_text(block.group(1))) > len(clean_text(desc)): desc = block.group(1)
    props = [(x.get('name', ''), str(x.get('value', ''))) for x in (ld.get('additionalProperty') or []) if isinstance(x, dict)]
    tables = ''.join(re.findall(r'<table[^>]*>.*?</table>', h, re.S | re.I))
    return {
        'id': (pid.group(1) if pid else 'url-' + str(abs(hash(r.url)) % 10**8)), 'name': html.unescape(name or '').strip(),
        'url': r.url, 'price': price, 'regular_price': None, 'currency': offers.get('priceCurrency') or 'SAR',
        'images': [i for i in imgs if i][:6], 'description': clean_text(desc), 'specs': extract_specs(tables + '\n' + (desc or ''), props),
        'quantity': int(qty.group(1)) if qty else None, 'unlimited': False,
        'status': 'out' if 'OutOfStock' in str(offers.get('availability')) else 'sale', 'categories': [], 'brand': None,
    }
