"""The composer: decides what each ad looks like by picking parts from the library (library.py).

It never edits code. It returns a *plan* (data) that template/compose.js draws. Ways it can work (settings.compose_mode):
  mix    (default) start from an ad template that suits the product, then swap some scenes / motions / background /
         transitions with parts from other templates — a new combination every time
  free   no starting template: every part chosen on its own, by the product's industry and the script's tone
  whole  use one ad template exactly as it was designed
  legacy only the six original templates (old behaviour)
Claude (if ANTHROPIC_API_KEY is set and settings.ai_compose is on) is shown a short list of fitting parts and picks;
anything it gets wrong is replaced by the rule-based pick, so an ad is always made."""
import json, os, random, re, time
import requests
from engine import library

ROLES = ['hook', 'hero', 'specs', 'price', 'cta']
LEGACY = ['impact', 'studio', 'neon', 'sale', 'magazine', 'gallery']
IND_AR = {'sale': 'تخفيضات', 'food': 'أغذية', 'electronics': 'إلكترونيات', 'restaurant': 'مطاعم', 'realestate': 'عقارات',
          'brand': 'علامة تجارية', 'cinematic': 'سينمائي', 'modern': 'عصري'}
KEYWORDS = {
    'electronics': ['جوال', 'هاتف', 'تابلت', 'تاب', 'ايباد', 'سماع', 'شاحن', 'كيبل', 'لابتوب', 'كمبيوتر', 'شاشة', 'ساعة ذكية', 'كاميرا', 'سامسونج', 'ايفون', 'شاومي', 'ريدمي', 'هواوي',
                    'phone', 'tab', 'redmi', 'samsung', 'iphone', 'xiaomi', 'ram', 'gb', '5g', 'بلوتوث', 'باور بانك', 'راوتر', 'بلايستيشن', 'العاب', 'ألعاب الفيديو', 'ماوس'],
    'food': ['تمر', 'تمور', 'عسل', 'قهوة', 'شاي', 'بهارات', 'شوكولات', 'حلا', 'حلويات', 'مكسرات', 'زيت', 'أرز', 'رز', 'عصير', 'سناك', 'بسكويت', 'غذا', 'طعام', 'عضوي', 'كيك'],
    'restaurant': ['وجبة', 'برجر', 'برقر', 'بيتزا', 'شاورما', 'مطعم', 'كافيه', 'كوفي', 'مندي', 'كبسة', 'فطور', 'عشاء', 'توصيل طلبات', 'منيو'],
    'realestate': ['شقة', 'فيلا', 'أرض', 'ارض', 'عقار', 'دور', 'مخطط', 'إيجار', 'ايجار', 'تمليك', 'مساحة', 'غرف', 'عمارة', 'استراحة', 'مكتب للإيجار'],
    'brand': ['عطر', 'عود', 'بخور', 'دهن', 'مسك', 'ساعة', 'نظارة', 'حقيبة', 'شنطة', 'مجوهرات', 'ذهب', 'فضة', 'فاخر', 'هدية', 'بشت'],
    'modern': ['ملابس', 'تيشيرت', 'فستان', 'عباية', 'حذاء', 'جزمة', 'رياضي', 'أطفال', 'لعبة', 'اكسسوار', 'ديكور', 'مكياج', 'عناية', 'كريم'],
}
TONE_TAGS = {  # words in the script's tone/recipe -> library tags worth preferring
    'حماس': ['حماسي', 'جريء'], 'هادئ': ['ناعم', 'فخم', 'هادئ'], 'فخم': ['فخم', 'سينمائي'], 'مرح': ['مرح'], 'ساخر': ['مرح', 'جريء'],
    'سريع': ['سرعة', 'حماسي'], 'قصة': ['سينمائي', 'تحريري'], 'دراما': ['سينمائي'], 'عملي': ['عصري', 'نظيف'], 'تحدي': ['رياضي', 'جريء'],
}


def detect_industry(product, s):
    want = (s.get('industry') or 'auto').strip()
    if want and want != 'auto': return want
    text = ' '.join([product.get('name', ''), ' '.join(product.get('categories') or []), (product.get('description') or '')[:400]]).lower()
    score = {k: sum(text.count(w.lower()) * (3 if w.lower() in product.get('name', '').lower() else 1) for w in ws) for k, ws in KEYWORDS.items()}
    best = max(score, key=score.get)
    ind = best if score[best] > 0 else (s.get('industry_default') or 'electronics')
    return ind


def _tags_for(product, script, ind):
    tags = {IND_AR.get(ind, ind)}
    if product.get('regular_price') and product.get('price') and product['regular_price'] > product['price']: tags |= {'تخفيضات', 'حماسي'}
    tone = ' '.join(str(x) for x in [script.get('tone', ''), (script.get('recipe') or {}).get('tone', ''), (script.get('recipe') or {}).get('body', '')])
    for w, tt in TONE_TAGS.items():
        if w in tone: tags |= set(tt)
    return tags


def _score(it, ind, tags, recent):
    sc = 1.0
    inds = it.get('industry') or []
    t = set(it.get('tags') or [])
    if ind in inds or IND_AR.get(ind) in t: sc *= 8          # fits the product's field: far more likely, never certain
    sc *= 1 + .6 * len(t & tags)
    if 'عام' in t: sc *= 1.6
    if it['id'] in recent: sc *= .15
    return sc


def _weighted(rng, items, scores):
    tot = sum(scores)
    if not items or tot <= 0: return None
    x = rng.random() * tot
    for it, s in zip(items, scores):
        x -= s
        if x <= 0: return it
    return items[-1]


def _pick(rng, kind, ind, tags, recent, role=None, exclude=(), allowed=None, text_ad=False):
    pool = [x for x in library.of(kind) if x['id'] not in exclude and (role is None or role in (x.get('roles') or [role]))
            and (kind != 'scene' or bool(x.get('text_only')) == (text_ad and role == 'price'))]
    if allowed is not None: pool = [x for x in pool if x['id'] in allowed] or pool
    if not pool: return None
    return _weighted(rng, pool, [_score(x, ind, tags, recent) for x in pool])


# ---------------------------------------------------------------- Claude picks (optional)
def ai_pick(product, script, ind, tags, rng, recent, s):
    key = os.environ.get('ANTHROPIC_API_KEY', '').strip()
    if not key or s.get('ai_compose', True) is False or s.get('llm_provider') == 'none': return None

    def short(kind, n, role=None):
        pool = [x for x in library.of(kind) if role is None or role in (x.get('roles') or [role])]
        pool.sort(key=lambda x: -_score(x, ind, tags, recent) * rng.uniform(.6, 1.4))
        return [f"{x['id']}: {x.get('name', '')} [{'، '.join((x.get('tags') or [])[:4])}]" for x in pool[:n]]
    menu = {
        'ad_templates': short('ad', 10), 'backgrounds': short('background', 10), 'frames': short('frame', 6), 'overlays': short('overlay', 8),
        'transitions': short('transition', 12), 'text_motions': short('text_fx', 12), 'product_motions': short('product_fx', 10),
        'fonts': short('font', 8), 'sounds': short('sound', 10),
        'scenes': {r: short('scene', 8, r) for r in ROLES},
    }
    prompt = (f"أنت مخرج موشن جرافيك لإعلانات سناب شات عمودية. ركّب إعلاناً فريداً لهذا المنتج من المكتبة.\n"
              f"المنتج: {product.get('name', '')}\nالمجال: {IND_AR.get(ind, ind)}\nنبرة النص: {script.get('tone', '')}\n"
              f"الافتتاحية: {' / '.join(script.get('hook') or [])}\n\nالمكتبة (اختر بالمعرّف فقط):\n{json.dumps(menu, ensure_ascii=False)}\n\n"
              "اختر مشهداً لكل جزء، وامزج حركات من قوالب مختلفة إذا كان ذلك أنسب، لكن اجعل الكل منسجماً (ألوان، خطوط، إيقاع).\n"
              'أعد JSON فقط: {"base": "معرّف قالب أو null", "palette": {"acc": "#hex", "acc2": "#hex"}, "fonts": {"head": "id", "body": "id"}, '
              '"bg": "id", "frame": "id أو null", "overlays": ["id"], "transitions": ["id","id","id","id"], "sounds": ["id"], "music": "trap|house|khaleeji|lofi", '
              '"scenes": {"hook": {"scene": "id", "text_fx": "id", "product_fx": "id"}, "hero": {...}, "specs": {...}, "price": {...}, "cta": {...}}, "why": "سطر واحد"}')
    try:
        r = requests.post('https://api.anthropic.com/v1/messages', timeout=90, headers={'x-api-key': key, 'anthropic-version': '2023-06-01', 'content-type': 'application/json'},
                          json={'model': s.get('compose_model') or 'claude-haiku-5-5', 'max_tokens': 1200, 'temperature': 1.0, 'messages': [{'role': 'user', 'content': prompt}]})
        r.raise_for_status()
        from engine import usage
        response = r.json()
        usage.claude(response)
        txt = ''.join(b.get('text', '') for b in response['content'] if b.get('type') == 'text')
        m = re.search(r'\{.*\}', txt, re.S)
        return json.loads(m.group(0)) if m else None
    except Exception as e:
        print('AI composer skipped:', e); return None


# ---------------------------------------------------------------- building the plan
def _ok(iid, kind, role=None):
    it = library.get(iid) if isinstance(iid, str) else None
    if not it or it.get('type') != kind: return None
    if role and kind == 'scene' and role not in (it.get('roles') or [role]): return None
    return iid


def decide(product, script, s, st, pin=None, force=()):
    """-> (recipe dict of ids, legacy template name or None, why). A recipe is like an ad template, but finished."""
    rng = random.Random()
    text_ad = product.get('kind') == 'text'
    if text_ad and pin in LEGACY: pin = None
    ind = detect_industry(product, s)
    tags = _tags_for(product, script, ind)
    recent = set(st.get('recent_parts', [])[-40:]) | set(st.get('recent_ads', [])[-3:])
    mode = s.get('compose_mode') or 'mix'
    if mode == 'random': mode = rng.choice(['mix', 'mix', 'free', 'whole'])
    disabled = set(s.get('lib_disabled') or [])
    ads = [a for a in library.of('ad') if a['id'] not in disabled]

    # 1) your pick for this ad
    if pin and pin.startswith('edition-') and pin[8:].isdigit():
        from engine import editions
        return editions.build(int(pin[8:]), s, text_ad)
    if pin:
        if pin in LEGACY: return None, pin, 'اخترته أنت'
        a = library.get(pin)
        if a and a.get('type') == 'ad':
            if a.get('legacy'): return None, a['legacy'], 'اخترته أنت'
            return _from_ad(a), None, 'اخترته أنت'
    if mode == 'editions' and not any((library.get(i) or {}).get('type') != 'idea' for i in force):
        from engine import editions
        number = editions.choose(ind, st, s, rng)
        if number:
            return editions.build(number, s, text_ad)
    if mode == 'legacy' and not text_ad:
        allowed = [t for t in (s.get('templates') or LEGACY) if t in LEGACY] or LEGACY
        fresh = [t for t in allowed if t not in st.get('recent_templates', [])[-2:]] or allowed
        return None, rng.choice(fresh), 'القوالب الأصلية'

    legacy_ok = [a for a in ads if a.get('legacy') and a['legacy'] in (s.get('templates') or LEGACY)]
    modern = [a for a in ads if not a.get('legacy')]
    # Explicit pins above always win. Otherwise exhaust fresh choices first.
    modern = [a for a in modern if a['id'] not in st.get('recent_ads', [])[-24:]] or modern
    legacy_ok = [a for a in legacy_ok if a['legacy'] not in st.get('recent_templates', [])[-2:]] or legacy_ok
    if not modern: return None, rng.choice(LEGACY), 'المكتبة فاضية'
    # the six originals still come up now and then (settings.legacy_share, default 10%)
    if legacy_ok and not text_ad and rng.random() < float(s.get('legacy_share', .1)) and not force:
        a = _weighted(rng, legacy_ok, [_score(x, ind, tags, recent) for x in legacy_ok]); return None, a['legacy'], 'من القوالب الأصلية'

    ai = ai_pick(product, script, ind, tags, rng, recent, s) if mode != 'whole' else None
    why = (ai or {}).get('why') or ''
    base = library.get((ai or {}).get('base') or '') if ai else None
    if base not in modern:
        base = _weighted(rng, modern, [_score(x, ind, tags, recent) for x in modern])
    rec = _from_ad(base) if mode != 'free' else {'base': None, 'scenes': {r: {} for r in ROLES}}
    if mode == 'whole' and not force:
        _collection(rec, s, st, rng)
        _fontset(rec, s, st, rng)
        if text_ad: _text_price(rec, rng, ind, tags, recent)
        return rec, None, why or f"قالب كامل: {base.get('name')}"

    rate = float(s.get('mix_rate', .45)) if mode == 'mix' else 1.0
    used = set()
    def choose(kind, cur, role=None, p=rate, ai_val=None):
        v = _ok(ai_val, kind, role) if ai_val else None
        if v: return v
        if cur and library.get(cur) and rng.random() > p: return cur
        it = _pick(rng, kind, ind, tags, recent | used, role=role)
        return it['id'] if it else cur
    A = ai or {}
    for role in ROLES:
        cur = rec['scenes'].get(role) or {}
        a_role = (A.get('scenes') or {}).get(role) or {}
        new = {'scene': choose('scene', cur.get('scene'), role, ai_val=a_role.get('scene')),
               'text_fx': choose('text_fx', cur.get('text_fx'), ai_val=a_role.get('text_fx')),
               'product_fx': choose('product_fx', cur.get('product_fx'), ai_val=a_role.get('product_fx'))}
        if cur.get('bg') and rng.random() > rate: new['bg'] = cur['bg']
        used |= set(new.values()); rec['scenes'][role] = new
    # keep one "voice" for text motion most of the time, so the ad feels designed and not random
    if rng.random() < float(s.get('text_unity', .5)):
        main = rec['scenes']['hero']['text_fx']
        for role in ROLES:
            if rng.random() < .7: rec['scenes'][role]['text_fx'] = main
    rec['bg'] = choose('background', rec.get('bg'), p=rate * .7, ai_val=A.get('bg'))
    fr = A.get('frame') if 'frame' in A else ('keep' if rng.random() > rate * .6 else None)
    if fr == 'keep': pass
    elif fr and _ok(fr, 'frame'): rec['frame'] = fr
    else: rec['frame'] = (_pick(rng, 'frame', ind, tags, recent) or {}).get('id') if rng.random() < .45 else None
    txs = [t for t in (A.get('transitions') or []) if _ok(t, 'transition')]
    pool = list(rec.get('transitions') or [])
    while len(txs) < 4:
        if pool and rng.random() > rate: t = pool.pop(rng.randrange(len(pool)))
        else: t = (_pick(rng, 'transition', ind, tags, recent | set(txs)) or {}).get('id')
        if t: txs.append(t)
        elif not pool: break
    rec['transitions'] = txs[:4]
    ovs = [o for o in (A.get('overlays') or []) if _ok(o, 'overlay')]
    if not ovs:
        ovs = [o for o in (rec.get('overlays') or []) if rng.random() > rate * .7]
        if rng.random() < rate * .5:
            o = _pick(rng, 'overlay', ind, tags, recent | set(ovs))
            if o: ovs.append(o['id'])
    rec['overlays'] = ovs[:2]
    f = A.get('fonts') or {}
    fonts = dict(rec.get('fonts') or {})
    for k in ('head', 'body'):
        if _ok(f.get(k), 'font') and not (k == 'body' and library.get(f[k]).get('display_only')): fonts[k] = f[k]
        elif not fonts.get(k) or rng.random() < rate * .5:
            ok = None if k == 'head' else {x['id'] for x in library.of('font') if not x.get('display_only')}
            fonts[k] = (_pick(rng, 'font', ind, tags, recent, allowed=ok) or {}).get('id')
    rec['fonts'] = fonts
    if isinstance(A.get('palette'), dict) and re.match(r'^#[0-9a-fA-F]{6}$', str(A['palette'].get('acc', ''))): rec['palette'] = {k: A['palette'][k] for k in ('acc', 'acc2') if k in A['palette']}
    elif not rec.get('palette') or rng.random() < rate * .4:
        donor = _pick(rng, 'ad', ind, tags, set()) or {}
        rec['palette'] = dict(donor.get('palette') or {'acc': s.get('accent'), 'acc2': s.get('accent2')})
    snds = [x for x in (A.get('sounds') or []) if _ok(x, 'sound')]
    if not snds:
        snds = list(rec.get('sounds') or [])
        if rng.random() < rate:
            x = _pick(rng, 'sound', ind, tags, recent | set(snds))
            if x: snds.append(x['id'])
    rec['sounds'] = snds
    if A.get('music') in ('trap', 'house', 'khaleeji', 'lofi'): rec['music'] = A['music']
    for fid in force:                                     # "try this part in a real ad" from the studio
        it = library.get(fid)
        if not it: continue
        k = it['type']
        if k == 'scene':
            role = next((r for r in ROLES if r in (it.get('roles') or [])), 'hero'); rec['scenes'][role]['scene'] = fid
        elif k in ('text_fx', 'product_fx'):
            for r in ROLES: rec['scenes'][r][k] = fid
        elif k == 'background': rec['bg'] = fid
        elif k == 'frame': rec['frame'] = fid
        elif k == 'overlay': rec['overlays'] = [fid] + rec['overlays'][:1]
        elif k == 'transition': rec['transitions'] = [fid] * 4
        elif k == 'sound': rec['sounds'] = [fid] + rec['sounds']
        elif k == 'font': rec['fonts']['head'] = fid; rec['font_forced'] = True
    _collection(rec, s, st, rng)
    _fontset(rec, s, st, rng)
    if text_ad: _text_price(rec, rng, ind, tags, recent)
    _fit_light(rec, rng, ind, tags, recent)
    rec['industry'] = ind; rec['mode'] = mode
    return rec, None, why or (f"{mode}: {base.get('name', '')}" if base else mode)


def _text_price(rec, rng, ind, tags, recent):
    """A text ad has no price: its price scene becomes a big key-message scene."""
    it = _pick(rng, 'scene', ind, tags, recent, role='price', text_ad=True)
    if it: rec['scenes']['price']['scene'] = it['id']


def _hex(c):
    c = str(c or '').lstrip('#')
    return tuple(int(c[k:k + 2], 16) for k in (0, 2, 4)) if len(c) == 6 else None


def _lum(c):
    rgb = _hex(c)
    if not rgb: return .5
    f = lambda v: (v / 255) / 12.92 if v / 255 <= .03928 else ((v / 255 + .055) / 1.055) ** 2.4
    r, g, b = (f(v) for v in rgb); return .2126 * r + .7152 * g + .0722 * b


def _contrast(a, b):
    la, lb = sorted([_lum(a), _lum(b)], reverse=True); return (la + .05) / (lb + .05)


def _mix(a, b, k):
    x, y = _hex(a), _hex(b)
    if not x or not y: return a
    return '#' + ''.join(f'{round(x[i] + (y[i] - x[i]) * k):02x}' for i in range(3))


def pin_collection(rec, choice, settings):
    item = library.get(choice) or {}
    colors = item.get('colors') or {}
    if (item.get('type') != 'collection' or not colors.get('bg') or
            choice in (settings.get('lib_disabled') or []) or choice in (settings.get('collections_off') or [])):
        raise ValueError('مجموعة الألوان غير متاحة، اختر مجموعة أخرى')
    bg = colors['bg']
    mid = _mix(bg, colors.get('bg2') or bg, .5)
    ink = colors.get('ink')
    if not ink or _contrast(ink, mid) < 3:
        ink = max(('#16161d', '#ffffff'), key=lambda c: _contrast(c, mid))
    rec.update(collection=choice, ink=ink, light=_lum(mid)>.4,
               palette=dict(colors, fixed=True, ink=ink, bg2=colors.get('bg2') or bg))
    if not (library.get(rec.get('bg')) or {}).get('palette'):
        rec['bg'] = 'bg-palette-atlas-3'
    for scene in rec['scenes'].values():
        scene.pop('bg', None)


def _collection(rec, s, st, rng):
    """Colour collections from the studio: the design stays, its colours (text, headings, backgrounds, cards, transitions…),
    fonts and backgrounds come from one collection. Unreadable combinations are corrected automatically."""
    mode = s.get('palette_mode') or 'collection'
    if mode not in ('collection', 'mix'): return
    off = set(s.get('collections_off') or []) | set(s.get('lib_disabled') or [])
    on = [c['id'] for c in library.of('collection') if c['id'] not in off]
    pick = [c for c in (s.get('collections') or []) if c in on]
    if pick: on = pick
    if not on: return
    if mode == 'mix' and rng.random() < .35: return          # 'mix': now and then keep the template's own colours
    recent = st.get('recent_collections', [])[-max(1, len(on) // 2):]
    fresh = [x for x in on if x not in recent] or on
    # Keep the art direction of the chosen design while rotating colours.
    base_tags = set((library.get(rec.get('base')) or {}).get('tags', []))
    related = [x for x in fresh if base_tags.intersection(library.get(x).get('tags', []))]
    c = library.get(rng.choice(related or fresh))
    col = dict(c.get('colors') or {})
    if col.get('acc') and not col.get('bg'):                  # a collection with no background colour gets one from its main colour
        col['bg'], col['bg2'] = _mix(col['acc'], '#000000', .75), _mix(col['acc'], '#000000', .45)
    pal = {k: col[k] for k in ('acc', 'acc2', 'head', 'card', 'card_ink') if col.get(k)}
    if col.get('tx'): pal['tx'] = [x for x in col['tx'] if x][:3]
    if not pal.get('tx'): pal['tx'] = [x for x in (pal.get('acc'), pal.get('acc2')) if x]   # transitions in the collection's colours only
    pal['fixed'] = True                                       # tells the video page not to add colours of its own
    f = c.get('fonts') or {}
    rec['fonts'] = {**(rec.get('fonts') or {}), **{k: v for k, v in f.items() if v and library.get(v)}}
    bg_mode = c.get('bg_mode') or 'palette'                  # by default a collection shows only its own colours
    own = [x['id'] for x in library.of('background') if x.get('palette')] if col.get('bg') and bg_mode in ('palette', 'both') else []
    lib = [b for b in (c.get('backgrounds') or []) if library.get(b)] if bg_mode in ('library', 'both') else []
    if own or lib:
        rec['bg'] = rng.choice(own + lib)
    if rec.get('bg') in own:                                   # the collection's own background colours
        bg = col['bg']; bg2 = col.get('bg2') or _mix(bg, col.get('acc') or bg, .35)
        pal.update(bg=bg, bg2=bg2)
        light = _lum(_mix(bg, bg2, .5)) > .4
        auto_ink = '#16161d' if light else '#ffffff'
        ink = col.get('ink') if col.get('ink') and _contrast(col['ink'], _mix(bg, bg2, .5)) >= 3 else auto_ink
        rec['ink'] = ink; rec['light'] = light
        if pal.get('head') and _contrast(pal['head'], _mix(bg, bg2, .5)) < 2.5: pal.pop('head')
    else:
        rec.pop('ink', None); rec.pop('light', None)
        bgi = library.get(rec.get('bg') or '') or {}
        if pal.get('head'):                                   # heading colour must read on the library background too
            base = '#f4f4f8' if bgi.get('ink') else '#101018'
            if _contrast(pal['head'], base) < 2.5: pal.pop('head')
    if pal.get('card') and pal.get('card_ink') and _contrast(pal['card'], pal['card_ink']) < 3.5: pal.pop('card_ink')
    rec['palette'] = pal
    ovs = [o for o in (c.get('overlays') or []) if library.get(o)]
    if ovs and rng.random() < .6: rec['overlays'] = [rng.choice(ovs)]
    rec['collection'] = c['id']


def _fontset(rec, s, st, rng):
    """A font set: a heading font and a text font chosen to go together. One enabled set per video, rotating."""
    if s.get('fontsets_use') is False or rec.get('font_forced'): return
    off = set(s.get('fontsets_off') or []) | set(s.get('lib_disabled') or [])
    ok = lambda f: f and library.get(f) and library.get(f).get('type') == 'font'
    on = [c for c in library.of('fontset') if c['id'] not in off and ok((c.get('fonts') or {}).get('head')) and ok((c.get('fonts') or {}).get('body'))]
    if not on: return
    recent = st.get('recent_fontsets', [])[-max(1, len(on) // 2):]
    fresh = [x for x in on if x['id'] not in recent] or on
    style = set((library.get(rec.get('base')) or {}).get('tags', []))
    if style & {'تقني', 'نظيف', 'عصري', 'هندسي', 'رياضي'}:
        style.add('عصري')
    elif style & {'مرح', 'حماسي'}:
        style.add('مرح')
    elif style & {'هادئ', 'فخم', 'تراثي'}:
        style.update(['تراثي', 'أنيق'])
    c = rng.choice([x for x in fresh if style.intersection(x.get('tags', []))] or fresh)
    rec['fonts'] = {'head': c['fonts']['head'], 'body': c['fonts']['body']}
    rec['fontset'] = c['id']


def pick_logo(s, light_bg, rng):
    """One of your logos for this video: one that reads well on this background, placed and sized from your logo settings."""
    import base64
    pool = [x for x in library.of('logo') if x.get('file') and x['id'] not in (s.get('lib_disabled') or [])]
    if s.get('logos'): pool = [x for x in pool if x['id'] in s['logos']] or pool
    if not pool: return None
    tone = 'light' if light_bg else 'dark'
    fits = [x for x in pool if x.get('suits') in (tone, 'any', None)] or pool
    lg = rng.choice(fits)
    path = os.path.join(library.ROOT, lg['file'])
    if not os.path.exists(path): return None
    style = s.get('logo_style') or 'auto'
    if style == 'auto': style = lg.get('style') or ('plain' if lg.get('suits') in (tone, 'any') else 'card')
    if lg.get('suits') not in (tone, 'any', None): style = 'card'       # wrong tone for this background: put it on a card
    pos = rng.choice(s.get('logo_positions') or ['tr'])
    size = s.get('logo_size') or 'm'
    mime = 'image/svg+xml' if path.endswith('.svg') else 'image/png'
    return {'src': f'data:{mime};base64,' + base64.b64encode(open(path, 'rb').read()).decode(), 'style': style, 'pos': pos, 'size': size, 'id': lg['id']}


def _fit_light(rec, rng, ind, tags, recent):
    """Some parts glow (neon) and only work on a dark background: swap them out when the background is light."""
    bg = library.get(rec.get('bg') or '') or {}
    if not bg.get('ink') and not rec.get('light'): return
    darks = {x['id'] for x in library.load().values() if x.get('dark_only')}
    for role in ROLES:
        cur = rec['scenes'][role]
        for kind in ('scene', 'text_fx', 'product_fx'):
            if cur.get(kind) in darks:
                ok = {x['id'] for x in library.of(kind) if not x.get('dark_only')}
                it = _pick(rng, kind, ind, tags, recent, role=role if kind == 'scene' else None, allowed=ok)
                if it: cur[kind] = it['id']


def _from_ad(a):
    return {'base': a['id'], 'scenes': json.loads(json.dumps(a.get('scenes') or {})), 'bg': a.get('bg'), 'frame': a.get('frame'),
            'overlays': list(a.get('overlays') or []), 'transitions': list(a.get('transitions') or []), 'fonts': dict(a.get('fonts') or {}),
            'palette': dict(a.get('palette') or {}), 'sounds': list(a.get('sounds') or []), 'music': a.get('music')}


def resolve(rec, s, root_prefix='../../'):
    """Ids -> full parts the page can draw. Missing ids are filled with any part of the same kind (an ad never fails on a typo)."""
    rng = random.Random()
    def part(iid, kind, role=None):
        it = library.get(iid) if iid else None
        if not it or it.get('type') != kind:
            pool = [x for x in library.of(kind) if role is None or role in (x.get('roles') or [role])]
            it = rng.choice(pool) if pool else None
        return library.clean(it) if it else None
    plan = {'scenes': {}, 'extra': {}}
    for role in ROLES:
        r = (rec.get('scenes') or {}).get(role) or {}
        plan['scenes'][role] = {'scene': part(r.get('scene'), 'scene', role), 'text_fx': part(r.get('text_fx'), 'text_fx'), 'product_fx': part(r.get('product_fx'), 'product_fx'),
                                'bg': part(r['bg'], 'background') if r.get('bg') else None, 'params': r.get('params') or {}}
    plan['bg'] = part(rec.get('bg'), 'background')
    plan['frame'] = part(rec['frame'], 'frame') if rec.get('frame') else None
    plan['overlays'] = [x for x in (part(o, 'overlay') for o in rec.get('overlays') or []) if x]
    plan['transitions'] = [part(t, 'transition') for t in (rec.get('transitions') or [])][:4]
    fonts = {}
    for k, fid in (rec.get('fonts') or {}).items():
        f = part(fid, 'font') if fid else None
        if f and f.get('faces'): fonts[k] = {'family': f.get('family'), 'faces': [dict(x, src=root_prefix + x['src']) for x in f['faces']]}
    plan['fonts'] = fonts
    pal = dict(rec.get('palette') or {})
    mode = s.get('palette_mode', 'mix')
    if rec.get('collection'): pass
    elif mode == 'store' or (mode == 'mix' and rng.random() < .35):
        pal.update(acc=s.get('accent') or '#3120ff', acc2=s.get('accent2') or '#4fe3ff')
    if (plan['bg'] or {}).get('palette') and pal.get('bg') and not rec.get('ink'):
        rec = dict(rec, ink=pal.get('ink'), light=_lum(pal['bg']) > .4)
    pal['ink'] = (plan['bg'] or {}).get('ink') or rec.get('ink') or '#ffffff'      # text colour follows the background
    plan['light_bg'] = bool((plan['bg'] or {}).get('ink')) or bool(rec.get('light'))
    plan['palette'] = pal
    plan['calm'] = bool(rec.get('calm'))
    # icons + graphics travel with the plan (small svg strings)
    assets, keys = {}, []
    for it in library.of('icon') + library.of('graphic'):
        if it.get('svg'): assets[it['id']] = it['svg']
        if it.get('keywords'): keys.append([it['id'], it['keywords']])
    plan['assets'] = assets; plan['icon_keys'] = keys
    # sounds: a pack for the built-in kit, and recipes that replace some of its sounds
    pack, custom, remap = None, {}, {}
    for sid in rec.get('sounds') or []:
        it = library.get(sid)
        if not it or it.get('type') != 'sound': continue
        if it.get('kind') == 'pack' and not pack: pack = it.get('pack')
        elif it.get('kind') in ('synth', 'file'):
            custom[sid] = library.clean(it)
            if it.get('replaces'): remap.setdefault(it['replaces'], sid)
    plan['sound'] = {'pack': pack, 'custom': custom, 'remap': remap}
    plan['music'] = rec.get('music')
    return plan


def summary(rec, legacy=None):
    if legacy: return {'legacy': legacy}
    name = lambda i: (library.get(i) or {}).get('name', i) if i else None
    return {'edition': rec.get('edition'), 'base': rec.get('base'), 'base_name': name(rec.get('base')), 'mode': rec.get('mode'), 'industry': rec.get('industry'),
            'scenes': {r: {k: v for k, v in (rec['scenes'].get(r) or {}).items()} for r in ROLES},
            'bg': rec.get('bg'), 'frame': rec.get('frame'), 'overlays': rec.get('overlays'), 'transitions': rec.get('transitions'),
            'fonts': rec.get('fonts'), 'palette': rec.get('palette'), 'sounds': rec.get('sounds'), 'music': rec.get('music'),
            'collection': rec.get('collection'), 'collection_name': name(rec.get('collection')), 'fontset': rec.get('fontset'), 'fontset_name': name(rec.get('fontset'))}


def parts_of(rec):
    if not rec: return []
    ids = [rec.get('bg'), rec.get('frame')] + (rec.get('overlays') or []) + (rec.get('transitions') or [])
    for r in ROLES: ids += list((rec['scenes'].get(r) or {}).values())
    return [i for i in ids if isinstance(i, str)]
