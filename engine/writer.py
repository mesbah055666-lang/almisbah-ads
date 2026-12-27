"""Writes the ad: on-screen words and the Saudi-dialect voice-over, from the product data only.
Every ad gets a different angle and tone, and the last ads' lines are passed in so nothing repeats."""
import json, os, random, re, time
import requests

PRICES = {'claude-haiku-5-5': (0.10, 0.50), 'claude-sonnet-5-5': (2.0, 10.0)}
USAGE = {'in': 0, 'out': 0, 'cost': 0.0}

IDEAS = json.load(open(os.path.join(os.path.dirname(__file__), 'ideas.json'), encoding='utf-8'))


def pick_recipe(rng, recent_recipes=()):
    """A random mix of hook move × body structure × CTA × tone × voice × twist, never the same hook or body as the last ads."""
    used_h = {r.get('hook') for r in recent_recipes[-4:]}; used_b = {r.get('body') for r in recent_recipes[-3:]}
    hooks = [h for h in IDEAS['hooks'] if h['id'] not in used_h] or IDEAS['hooks']
    bodies = [b for b in IDEAS['bodies'] if b['id'] not in used_b] or IDEAS['bodies']
    h, b, c = rng.choice(hooks), rng.choice(bodies), rng.choice(IDEAS['ctas'])
    return {'hook': h['id'], 'body': b['id'], 'cta': c['id'], 'tone': rng.choice(IDEAS['tones']), 'voice_of': rng.choice(IDEAS['voices_of']),
            'twist': rng.choice(IDEAS['twists']) if rng.random() < .6 else '', 'segment': rng.choice(IDEAS['segments']) if rng.random() < .5 else '',
            '_h': h, '_b': b, '_c': c}


ANGLES = [
    ('سؤال', 'ابدأ بسؤال يلمس حاجة حقيقية عند المشتري، وبعدها المنتج هو الجواب'),
    ('مشكلة وحل', 'ابدأ بمشكلة يومية قصيرة يعرفها الناس، وبعدها المنتج يحلها'),
    ('مقارنة بالسعر', 'ركّز إن اللي يحصله المشتري أكثر من اللي يدفعه، بدون ذكر منافسين'),
    ('قصة ثانية', 'موقف قصير جداً من الحياة (سطرين) يوصل للمنتج بشكل طبيعي'),
    ('استعجال', 'نبرة لحّق قبل يخلص، لكن بدون كذب: الاستعجال فقط لو الكمية قليلة أو فيه خصم'),
    ('اكتشاف', 'كأنك تكشف شي حلو لقيته: "شوفوا وش لقيت"'),
    ('مخاطبة مباشرة', 'كلّم شخص محدد: الطالب، الأم، الموظف، اللاعب.. حسب المنتج'),
    ('هدية', 'المنتج كهدية مناسبة لشخص تحبه'),
    ('أرقام', 'خلّ المواصفات والأرقام هي البطل، جمل قصيرة سريعة'),
    ('هادئ وفخم', 'نبرة هادئة وواثقة وجمل قليلة، بدون صراخ'),
]
TONES = ['حماسي وسريع', 'ودود وخفيف دم', 'واثق وهادئ', 'شبابي', 'عملي ومباشر']

SYSTEM = """أنت كاتب إعلانات قصيرة لسناب شات لمتجر سعودي. تكتب إعلان فيديو عمودي مدته 15 إلى 25 ثانية لمنتج واحد.
القواعد:
- استخدم فقط المعلومات الموجودة في بيانات المنتج. لا تخترع مواصفات أو أرقام أو مزايا أو ضمان أو خصم غير مذكور.
- إذا ما فيه سعر قديم، لا تقول "خصم" ولا "تخفيض".
- المواصفات: خذها أولاً من specs_found ومن الوصف (description) والخيارات (options) كما كتبها التاجر، واختر أقواها وأكثرها إبهاراً للمشتري. لا تكتفي باسم المنتج.
- اكتب كأنك أقوى صانع إعلانات في الخليج: أول ثانية تخطف، صور ذهنية حيّة، إيقاع سريع، وجملة ختام تعلق في الذاكرة. كل كلمة لها وظيفة، وبلا حشو.
- النص الصوتي باللهجة السعودية البيضاء، طبيعي كأنه شخص حقيقي يتكلم، جمل قصيرة، بدون مبالغة كاذبة.
- لا تستخدم قوالب جاهزة مكررة مثل "لا يفوتك" و"بسعر ما يتفوّت" و"اطلبه الحين قبل لا يخلص" إلا نادراً. نوّع.
- اكتب الأرقام في النص الصوتي بالكلمات العربية (مثلاً: خمسمية وثلاثين ريال).
- نصوص الشاشة قصيرة جداً. ضع الكلمة المميزة بين نجمتين مثل *كبيرة*.
- أعد JSON فقط بدون أي شرح."""

SHAPE = """أعد JSON بهذا الشكل بالضبط:
{
 "hook": ["سطر 1 (1-3 كلمات)", "سطر 2 (1-3 كلمات)"],
 "words": ["8 إلى 12 كلمة قصيرة عن استخدامات المنتج"],
 "title": "اسم المنتج المختصر كما يُكتب (بالإنجليزي إذا اسمه إنجليزي، حد أقصى 22 حرف)",
 "subtitle": "وصف قصير جداً (2-4 كلمات)",
 "specs": [{"value": "128GB", "label": "تخزين"}],
 "labels": {"specs_title": "عنوان قسم المواصفات (2-4 كلمات)", "price_title": "سطر يمهّد للسعر (1-3 كلمات)", "price_note": "مثل: شامل الضريبة", "installment": "جملة قصيرة عن التقسيط أو فاضي", "limited": "جملة قصيرة جداً عن قلة الكمية أو فاضي", "cta": "زر الطلب (1-3 كلمات)"},
 "end": ["سطر 1", "سطر 2"],
 "vo": {"hook": "...", "hero": "...", "specs": "...", "price": "...", "cta": "..."},
 "caption": "نص منشور سناب بحد أقصى 140 حرف مع 2-3 هاشتاقات",
 "template": "واحد من: impact, studio, neon, sale, magazine, gallery (impact حماسي أزرق للإلكترونيات، studio فخم فاتح للعطور والأشياء الأنيقة، neon ليلي للقيمنق والسماعات، sale للخصومات والكمية القليلة، magazine للأزياء والمنزل، gallery لما يكون للمنتج أكثر من صورة)",
 "music": "English prompt for instrumental background music that fits this product, the angle and the tone (genre, mood, instruments, tempo)"
}
specs: من 2 إلى 4 مأخوذة من specs_found أو الوصف إن وُجدت (اختصر الصياغة فقط)، value قصيرة، label كلمة أو كلمتين.
vo: أي جزء ممكن يكون فاضي "" لو الأحلى إن الموسيقى تتكلم فيه، لكن لازم hero أو specs فيه كلام، و price و cta فيهم كلام."""


def _parse(t):
    t = re.sub(r'^```(?:json)?|```$', '', t.strip(), flags=re.M).strip()
    i, j = t.find('{'), t.rfind('}')
    return json.loads(t[i:j + 1])


def tamara_ok(product, settings):
    """Installments with Tamara: always for products in your Tamara categories (from Salla), otherwise per the general switch."""
    cats = {str(c) for c in (settings.get('tamara_categories') or [])}
    if cats and cats & {str(c) for c in (product.get('categories') or [])}: return True
    return bool(settings.get('tamara'))


WARN = []                     # why the paid writer was skipped (shown on the ad in the app)


def write(product, settings, note='', recent=None, rng=None, recent_recipes=()):
    rng = rng or random.Random()
    recipe = pick_recipe(rng, list(recent_recipes))
    if settings.get('llm_provider') == 'claude' and os.environ.get('ANTHROPIC_API_KEY'):
        try:
            return _claude(product, settings, note, recent or [], rng, recipe)
        except Exception as e:
            print('writer: Claude failed, using the phrase banks:', e)
            WARN.append(f'Claude: {str(e)[:300]}')
    out = simple(product, settings, rng, recent or []); out['recipe'] = {k: v for k, v in recipe.items() if not k.startswith('_')}
    return out


def _claude(product, settings, note, recent, rng, recipe):
    facts = {k: product.get(k) for k in ('name', 'subtitle', 'promotion', 'price', 'regular_price', 'currency', 'description', 'quantity', 'brand', 'options', 'weight') if product.get(k)}
    if product.get('feature_text'):
        facts['ميزات من التاجر لاستخدامها في الإعلان، والخانات اليدوية لها الأولوية'] = product['feature_text']
    if product.get('manual_specs'):
        facts['مواصفات يدوية معتمدة لها الأولوية عند التعارض، اذكرها في التعليق الصوتي'] = product['manual_specs']
    if product.get('specs'): facts['specs_found'] = product['specs']
    if product.get('kind') == 'text':
        facts = {'message': product.get('description'), 'store': settings.get('brand')}
        note = (note + '\n' if note else '') + ('هذا إعلان نصّي للمتجر وليس لمنتج محدد: حوّل رسالة التاجر (message) إلى إعلان قوي. '
            'لا تذكر سعراً أو خصماً غير مكتوب فيها. title = عنوان الرسالة المختصر، specs = أهم 2-4 نقاط من الرسالة (value قصيرة وlabel كلمة)، '
            'وأضف حقل "highlight": أهم عبارة في الرسالة بخط كبير (1-4 كلمات، ويمكن أن تكون رقماً مثل نسبة خصم مذكورة)، وlabels.price_title سطر يمهّد لها. '
            'vo.price يقول العبارة الأهم.')
    h, b, c = recipe['_h'], recipe['_b'], recipe['_c']
    extra = [f"وصفة هذا الإعلان (اختيرت عشوائياً عشان ما يتشابه مع اللي قبله):",
             f"- الافتتاحية: {h['name']} — {h['how']}",
             f"- بناء الإعلان: {b['name']} — {b['how']}",
             f"- الختام: {c['how']}",
             f"- النبرة: {recipe['tone']}، والمتكلم كأنه: {recipe['voice_of']}"]
    if recipe['segment']: extra.append(f"- كلّم بالذات: {recipe['segment']} (لو يناسب المنتج، وإلا اختر الفئة الأنسب)")
    if recipe['twist']: extra.append(f"- لمسة مفاجئة: {recipe['twist']}")
    extra.append('القاعدة الأهم: صدق المعلومات. لا تخترع تقييمات أو أعداد عملاء أو آراء ناس.')
    angle, tone = h['name'] + ' + ' + b['name'], recipe['tone']
    in_cat = {str(c) for c in (settings.get('tamara_categories') or [])} & {str(c) for c in (product.get('categories') or [])}
    if in_cat: extra.append('هذا المنتج متاح بالتقسيط مع تمارا: اذكر ذلك بوضوح في labels.installment وفي التعليق الصوتي.')
    elif tamara_ok(product, settings): extra.append('المتجر يدعم التقسيط مع تمارا، تقدر تذكره أو لا حسب ما يناسب.')
    else: extra.append('لا تذكر التقسيط. خلّ labels.installment فاضي.')
    if settings.get('delivery_note'): extra.append('ملاحظة التوصيل: ' + settings['delivery_note'])
    if product.get('quantity') is not None and not product.get('unlimited') and (product.get('quantity') or 0) <= 3:
        extra.append('الكمية قليلة فعلاً، تقدر تذكرها.')
    else: extra.append('لا تقول إن الكمية محدودة. خلّ labels.limited فاضي.')
    if settings.get('eleven_model') == 'eleven_v3' and settings.get('voice_provider') == 'elevenlabs':
        extra.append('تقدر تضيف في النص الصوتي وسوم أداء بالإنجليزي بين أقواس مربعة مثل [excited] [whispers] [laughs] بشكل خفيف.')
    if recent:
        extra.append('هذي جمل استُخدمت في آخر الإعلانات، لا تكررها ولا تكتب شي يشبهها:\n- ' + '\n- '.join(recent[-24:]))
    user = (f"المتجر: {settings.get('brand')}\nبيانات المنتج:\n{json.dumps(facts, ensure_ascii=False)}\n\n" + '\n'.join(extra) +
            (f"\n\nملاحظة صاحب المتجر لهذا الإعلان: {note}" if note else '') + '\n\n' + SHAPE)
    model = settings.get('claude_model', 'claude-haiku-5-5')
    for attempt in range(4):
        r = requests.post('https://api.anthropic.com/v1/messages', timeout=120, headers={
            'x-api-key': os.environ['ANTHROPIC_API_KEY'], 'anthropic-version': '2023-06-01', 'content-type': 'application/json'},
            json={'model': model, 'max_tokens': 4096, 'temperature': 1.0, 'system': SYSTEM, 'messages': [{'role': 'user', 'content': user}]})
        if r.status_code in (429, 500, 503, 529): time.sleep(10 * (attempt + 1)); continue
        r.raise_for_status(); break
    j = r.json(); u = j.get('usage') or {}
    from engine import usage
    usage.claude(j)
    if j.get('stop_reason') == 'max_tokens': print('writer: Claude reply was cut at max_tokens')
    p = PRICES.get(model, (0, 0))
    USAGE['in'] += u.get('input_tokens', 0); USAGE['out'] += u.get('output_tokens', 0)
    USAGE['cost'] += u.get('input_tokens', 0) / 1e6 * p[0] + u.get('output_tokens', 0) / 1e6 * p[1]
    out = _parse(''.join(b.get('text', '') for b in j['content'] if b.get('type') == 'text'))
    out['angle'] = angle; out['tone'] = tone; out['recipe'] = {k: v for k, v in recipe.items() if not k.startswith('_')}
    return fix(out, product, settings, rng)


def fix(s, product, settings, rng):
    base = simple(product, settings, rng)
    for k, v in base.items():
        if not s.get(k): s[k] = v
    s['specs'] = [x for x in s['specs'] if isinstance(x, dict) and x.get('value')][:4] or base['specs']
    s.setdefault('vo', {})
    if not any((s['vo'].get(k) or '').strip() for k in ('hero', 'specs')): s['vo']['hero'] = base['vo']['hero']
    for k in ('price', 'cta'):
        if not (s['vo'].get(k) or '').strip(): s['vo'][k] = base['vo'][k]
    lab = s.get('labels') or {}
    for k, v in base['labels'].items():
        if k not in lab or lab[k] is None: lab[k] = v
    if not lab.get('cta'): lab['cta'] = base['labels']['cta']
    if not tamara_ok(product, settings): lab['installment'] = ''
    if not _limited(product): lab['limited'] = ''
    s['labels'] = lab
    s['hook'] = (s['hook'] + base['hook'])[:2]; s['end'] = (s['end'] + base['end'])[:2]
    return s


# ---------------------------------------------------------------- no-AI version: phrase banks, so even this varies
def _limited(product):
    return product.get('quantity') is not None and not product.get('unlimited') and (product.get('quantity') or 0) <= 3


def _specs_from_name(name):
    n = name.upper(); out = []
    m = re.search(r'(\d+)\s*\+\s*(\d+)\s*GB', n)
    if m: out += [{'value': m.group(2) + 'GB', 'label': 'تخزين'}, {'value': m.group(1) + 'GB', 'label': 'رام'}]
    else:
        for g in re.findall(r'(\d+)\s*(GB|TB)', n)[:2]: out.append({'value': g[0] + g[1], 'label': 'سعة'})
    m = re.search(r'(\d+(?:\.\d+)?)\s*(?:INCH|"|إنش|بوصة)', n)
    if m: out.insert(0, {'value': m.group(1) + '"', 'label': 'شاشة'})
    if '5G' in n: out.append({'value': '5G', 'label': 'شبكة'})
    elif 'WIFI' in n.replace('-', ''): out.append({'value': 'Wi-Fi', 'label': 'اتصال'})
    m = re.search(r'(\d+)\s*MP', n)
    if m: out.append({'value': m.group(1) + 'MP', 'label': 'كاميرا'})
    return out[:4]


def _title(name):
    t = re.split(r'\s+\d+(?:\.\d+)?\s*(?:INCH|"|GB)|\s+\d+\+\d+', name, maxsplit=1, flags=re.I)[0]
    return t.strip()[:22] or name[:22]


BANK = {
    'hook': [['عرض *مميز*', 'بسعر *يستاهل*'], ['تبي *شي*', '*يستاهل؟*'], ['*جديد*', 'وصلنا الحين'], ['شوفوا', 'وش *لقينا*'], ['*الحل*', 'اللي تدوره'],
             ['*قوي*', 'وسعره حلو'], ['لا *تحتار*', 'خذ هذا'], ['*أخيراً*', 'نزل عندنا'], ['يومك *أسهل*', 'مع هذا'], ['*فخامة*', 'بسعر معقول']],
    'subtitle': ['متوفر الحين في المتجر', 'وصل حديثاً', 'جاهز للتوصيل', 'الحين عندنا', 'اختيار موفّق', 'لك أو هدية'],
    'specs_title': ['كل اللي تحتاجه', 'وش فيه؟', 'المواصفات', 'خلنا نشوف', 'أرقامه تتكلم', 'من الداخل'],
    'price_title': ['والسعر؟', 'بكم؟', 'السعر', 'وأحلى شي', 'خذه بـ', 'كله بـ'],
    'price_note': ['السعر شامل الضريبة', 'شامل الضريبة', 'السعر النهائي', 'بدون رسوم مخفية'],
    'installment': ['أو قسّطها مع تمارا', 'قسّطها مع تمارا', 'تقسيط مريح مع تمارا', 'وتقدر تقسّط مع تمارا'],
    'limited': ['الكمية محدودة جداً', 'باقي قطع قليلة', 'آخر الكمية', 'الكمية على وشك تخلص'],
    'cta': ['اطلبه الآن', 'اطلب الحين', 'اطلبه من المتجر', 'احجز قطعتك', 'خذه الحين', 'تسوّق الآن'],
    'end': [['اطلبه *الحين*', 'قبل لا يخلص'], ['*جاهز*', 'لك ولبيتك'], ['المتجر', '*بانتظارك*'], ['خطوة *وحدة*', 'ويوصلك'], ['*لا تأجل*', 'اطلبه اليوم'], ['*يستاهل*', 'جرّبه بنفسك']],
    'vo_hook': ['تدوّر على شي يستاهل؟', 'خلّني أوريكم شي.', 'هذا اللي كنت تدوّره.', 'وش رايكم بهذا؟', 'لحظة، شوفوا هذا.', 'وصلنا شي حلو.'],
    'vo_hero': ['شوف هذا.', 'تعرّف على {t}.', 'هذا {t}.', '{t}، وصل الحين.', 'من أول نظرة يعجبك.'],
    'vo_specs': ['مواصفات تكفيك وتزيد.', 'كل اللي تحتاجه موجود.', 'أداء يريّحك.', 'عملي ويخدمك كل يوم.', ''],
    'vo_price': ['وسعره {p} ريال بس.', 'كله بـ {p} ريال.', 'بـ {p} ريال، شامل الضريبة.', 'سعره {p} ريال، ويستاهل.'],
    'vo_cta': ['اطلبه الحين من {b}.', 'تلقاه في {b}.', 'اطلب الحين، والرابط في الحساب.', 'لا تفوّته، موجود في {b}.'],
}


def pasted_specs(text):
    out = []
    for line in re.split(r'[\n;؛•]+', text or ''):
        line = re.sub(r'^(?:[-*✓✔]|\d+[.)-])\s*', '', line.strip()).strip()
        if not line: continue
        pair = re.split(r'\s*[:：=]\s*|\s+[-–—]\s+', line, maxsplit=1)
        label, value = pair if len(pair) == 2 else ('', line)
        if value and len(label) <= 18 and len(value) <= 28:
            out.append(dict(label=label, value=value))
    return out[:4]


def simple(product, settings, rng=None, recent=()):
    rng = rng or random.Random()
    used = set(recent or ())
    def c(opts):                                   # random, but not something the last ads already said
        flat = lambda o: ' '.join(o).replace('*', '') if isinstance(o, list) else o
        fresh = [o for o in opts if flat(o) not in used]
        return rng.choice(fresh or opts)
    price = product.get('price'); p = f"{price:g}" if price else ''
    t = _title(product.get('name', ''))
    found = [x for x in (product.get('specs') or []) if x.get('value') and len(x['value']) <= 22]
    text = product.get('feature_text') or ''
    provided = product.get('manual_specs') or pasted_specs(text)
    narration = '، '.join((x['label']+' '+x['value']).strip() for x in provided)
    if text and not narration:
        narration = next((x.strip() for x in re.split(r'[.،؛!?؟\n]',text) if 0 < len(x.strip()) <= 170), '')
    specs = provided or (found[:4] if len(found) >= 2 else None) or _specs_from_name(product.get('name', '')) or [{'value': 'جديد', 'label': 'أصلي'}, {'value': '✓', 'label': 'متوفر الآن'}]
    words = ['جديد', 'أصلي', 'متوفر', 'توصيل', 'عروض', 'جودة', 'ضمان المتجر', 'هدية', 'يومي', 'عملي']
    rng.shuffle(words)
    cta = settings.get('cta') if settings.get('cta') and settings.get('cta') not in ('اطلبه الآن',) else c(BANK['cta'])
    return {
        'hook': c(BANK['hook']), 'words': words[:8], 'title': t, 'subtitle': c(BANK['subtitle']), 'specs': specs,
        'labels': {'specs_title': c(BANK['specs_title']), 'price_title': c(BANK['price_title']), 'price_note': c(BANK['price_note']),
                   'installment': c(BANK['installment']) if tamara_ok(product, settings) else '', 'limited': c(BANK['limited']) if _limited(product) else '', 'cta': cta},
        'end': c(BANK['end']),
        'vo': {'hook': c(BANK['vo_hook']), 'hero': c(BANK['vo_hero']).format(t=t), 'specs': narration or c(BANK['vo_specs']),
               'price': c(BANK['vo_price']).format(p=p) if p else 'وسعره يرضيك.', 'cta': c(BANK['vo_cta']).format(b=settings.get('brand', 'متجرنا'))},
        'caption': f"{product.get('name', '')[:70]} بـ {p} ريال {' '.join(settings.get('hashtags') or [])}".strip(),
        'music': '', 'template': None, 'angle': 'بنك العبارات', 'tone': '',
    } if product.get('kind') != 'text' else _simple_text(product, settings, c, cta)


def _simple_text(product, settings, c, cta):
    """Fallback for an ad made from the owner's own words: the words themselves, split into title, points and the key line."""
    lines = [l.strip(' -•*') for l in (product.get('description') or '').split('\n') if l.strip(' -•*')]
    first = lines[0] if lines else product.get('name', '')
    rest = lines[1:5]
    nums = re.findall(r'\d+\s*[%٪]|\d+', ' '.join(lines))
    key = nums[0] if nums else ' '.join(first.split()[:4])
    return {
        'hook': [' '.join(first.split()[:3]), ' '.join(first.split()[3:6])] if len(first.split()) > 3 else [first], 'words': first.split()[:8],
        'title': first[:40], 'subtitle': (rest[0] if rest else '')[:40], 'specs': [{'value': x[:30], 'label': ''} for x in rest[:4]] or [{'value': first[:30], 'label': ''}],
        'labels': {'specs_title': c(BANK['specs_title']), 'price_title': '', 'price_note': '', 'installment': '', 'limited': '', 'cta': cta},
        'highlight': key, 'end': c(BANK['end']),
        'vo': {'hook': first, 'hero': rest[0] if rest else '', 'specs': '، '.join(rest[1:3]), 'price': key, 'cta': c(BANK['vo_cta']).format(b=settings.get('brand', 'متجرنا'))},
        'caption': f"{first[:100]} {' '.join(settings.get('hashtags') or [])}".strip(), 'music': '', 'template': None, 'angle': 'نص التاجر', 'tone': '',
    }


def lines_of(script):
    """What to remember so the next ads don't reuse it."""
    out = [' '.join(script.get('hook') or []).replace('*', ''), ' '.join(script.get('end') or []).replace('*', '')]
    out += [v for v in (script.get('vo') or {}).values() if v]
    lab = script.get('labels') or {}
    out += [lab.get('specs_title', ''), lab.get('price_title', ''), lab.get('cta', '')]
    return [x for x in out if x and len(x) > 2]
