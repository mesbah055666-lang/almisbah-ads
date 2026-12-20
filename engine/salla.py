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


def _get(path, **params):
    for attempt in range(4):
        r = requests.get(API + path, params=params, timeout=40, headers={'Authorization': 'Bearer ' + _token(), 'Accept': 'application/json'})
        if r.status_code == 429: time.sleep(10 * (attempt + 1)); continue
        if r.status_code == 401 and attempt == 0: _tok.clear(); continue
        r.raise_for_status(); return r.json()
    r.raise_for_status()


def _pages(path, **params):
    page = 1
    while True:
        j = _get(path, page=page, per_page=60, **params)
        for x in j.get('data') or []: yield x
        pg = (j.get('pagination') or {})
        if not pg or page >= int(pg.get('totalPages') or pg.get('total_pages') or 1): break
        page += 1


def categories():
    out = []
    def walk(items, parent=None):
        for c in items:
            out.append({'id': str(c['id']), 'name': c.get('name', ''), 'parent': parent})
            walk(c.get('items') or c.get('sub_categories') or [], str(c['id']))
    walk(list(_pages('/categories')))
    return out


def _amount(v):
    if isinstance(v, dict): v = v.get('amount')
    try: return float(v)
    except (TypeError, ValueError): return None


def clean_text(h):
    t = re.sub(r'<(br|/p|/li|/div)[^>]*>', '\n', h or '', flags=re.I)
    t = html.unescape(re.sub(r'<[^>]+>', ' ', t))
    return re.sub(r'[ \t]+', ' ', re.sub(r'\n\s*\n+', '\n', t)).strip()[:1500]


def normalize(p):
    imgs = [i.get('url') for i in (p.get('images') or []) if i.get('url') and (i.get('type') in (None, 'image'))]
    if p.get('main_image') and p['main_image'] not in imgs: imgs.insert(0, p['main_image'])
    price = _amount(p.get('taxed_price')) or _amount(p.get('price'))
    regular = _amount(p.get('regular_price')); sale = _amount(p.get('sale_price'))
    return {
        'id': str(p['id']), 'name': (p.get('name') or '').strip(), 'url': (p.get('urls') or {}).get('customer') or p.get('url', ''),
        'price': price, 'regular_price': regular if (sale and regular and regular > (sale or 0)) else None,
        'currency': ((p.get('price') or {}).get('currency') if isinstance(p.get('price'), dict) else None) or 'SAR',
        'images': imgs[:6], 'description': clean_text(p.get('description')), 'quantity': p.get('quantity'),
        'unlimited': bool(p.get('unlimited_quantity')), 'status': p.get('status', 'sale'),
        'categories': [str(c.get('id')) for c in (p.get('categories') or [])],
        'brand': ((p.get('brand') or {}) or {}).get('name') if isinstance(p.get('brand'), dict) else None,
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
    return {
        'id': (pid.group(1) if pid else 'url-' + str(abs(hash(r.url)) % 10**8)), 'name': html.unescape(name or '').strip(),
        'url': r.url, 'price': price, 'regular_price': None, 'currency': offers.get('priceCurrency') or 'SAR',
        'images': [i for i in imgs if i][:6], 'description': clean_text(ld.get('description') or meta('og:description')),
        'quantity': int(qty.group(1)) if qty else None, 'unlimited': False,
        'status': 'out' if 'OutOfStock' in str(offers.get('availability')) else 'sale', 'categories': [], 'brand': None,
    }
