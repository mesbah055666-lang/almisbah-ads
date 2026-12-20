"""Writes the ad: on-screen words and the Saudi-dialect voice-over, from the product data only."""
import json, os, re, time
import requests

PRICES = {'claude-haiku-5-5': (0.10, 0.50), 'claude-sonnet-5-5': (2.0, 10.0)}
USAGE = {'in': 0, 'out': 0, 'cost': 0.0}

SYSTEM = """أنت كاتب إعلانات قصيرة لسناب شات لمتجر سعودي. تكتب إعلان فيديو عمودي مدته 15 إلى 25 ثانية لمنتج واحد.
القواعد:
- استخدم فقط المعلومات الموجودة في بيانات المنتج. لا تخترع مواصفات أو أرقام أو مزايا أو ضمان أو خصم غير مذكور.
- إذا ما فيه سعر قديم، لا تقول "خصم" ولا "تخفيض".
- النص الصوتي باللهجة السعودية البيضاء، حماسي وقصير، جمل قصيرة، بدون مبالغة كاذبة.
- اكتب الأرقام في النص الصوتي بالكلمات العربية (مثلاً: خمسمية وثلاثين ريال، مية وثمانية وعشرين جيجا).
- نصوص الشاشة قصيرة جداً. ضع الكلمة المميزة بين نجمتين مثل *كبيرة*.
- أعد JSON فقط بدون أي شرح."""

SHAPE = """أعد JSON بهذا الشكل بالضبط:
{
 "hook": ["سطر 1 (1-3 كلمات)", "سطر 2 (1-3 كلمات)"],
 "words": ["8 إلى 12 كلمة قصيرة عن استخدامات المنتج تطير في الخلفية"],
 "title": "اسم المنتج المختصر كما يُكتب (بالإنجليزي إذا كان اسمه إنجليزي، بحد أقصى 22 حرف)",
 "subtitle": "وصف قصير جداً (2-4 كلمات)",
 "specs": [{"value": "128GB", "label": "تخزين"}],
 "end": ["سطر 1", "سطر 2"],
 "vo": {"hook": "...", "hero": "...", "specs": "...", "price": "...", "cta": "..."},
 "caption": "نص منشور سناب بحد أقصى 140 حرف مع 2-3 هاشتاقات"
}
specs: من 2 إلى 4 فقط، value قصيرة (أرقام/رموز)، label كلمة أو كلمتين. إذا ما فيه مواصفات واضحة، استخدم مزايا حقيقية مذكورة.
vo.price يذكر السعر بالكلمات"""


def _parse(t):
    t = t.strip()
    t = re.sub(r'^```(?:json)?|```$', '', t, flags=re.M).strip()
    i, j = t.find('{'), t.rfind('}')
    return json.loads(t[i:j + 1])


def write(product, settings, note=''):
    if settings.get('llm_provider') == 'claude' and os.environ.get('ANTHROPIC_API_KEY'):
        try:
            return _claude(product, settings, note)
        except Exception as e:
            print('writer: Claude failed, using the simple template:', e)
    return simple(product, settings)


def _claude(product, settings, note):
    facts = {k: product.get(k) for k in ('name', 'price', 'regular_price', 'currency', 'description', 'quantity', 'brand')}
    extra = []
    if settings.get('tamara'): extra.append('المتجر يدعم التقسيط مع تمارا، تقدر تذكره بجملة قصيرة.')
    if settings.get('delivery_note'): extra.append('ملاحظة التوصيل: ' + settings['delivery_note'])
    if product.get('quantity') is not None and not product.get('unlimited') and (product.get('quantity') or 0) <= 3:
        extra.append('الكمية قليلة جداً، تقدر تقول "الكمية محدودة".')
    user = (f"المتجر: {settings.get('brand')}\nبيانات المنتج:\n{json.dumps(facts, ensure_ascii=False)}\n\n" +
            '\n'.join(extra) + (f"\n\nملاحظة صاحب المتجر لهذا الإعلان: {note}" if note else '') + '\n\n' + SHAPE)
    model = settings.get('claude_model', 'claude-haiku-5-5')
    for attempt in range(4):
        r = requests.post('https://api.anthropic.com/v1/messages', timeout=120, headers={
            'x-api-key': os.environ['ANTHROPIC_API_KEY'], 'anthropic-version': '2023-06-01', 'content-type': 'application/json'},
            json={'model': model, 'max_tokens': 1500, 'system': SYSTEM, 'messages': [{'role': 'user', 'content': user}]})
        if r.status_code in (429, 500, 503, 529): time.sleep(10 * (attempt + 1)); continue
        r.raise_for_status(); break
    j = r.json(); u = j.get('usage') or {}
    p = PRICES.get(model, (0, 0))
    USAGE['in'] += u.get('input_tokens', 0); USAGE['out'] += u.get('output_tokens', 0)
    USAGE['cost'] += u.get('input_tokens', 0) / 1e6 * p[0] + u.get('output_tokens', 0) / 1e6 * p[1]
    out = _parse(''.join(b.get('text', '') for b in j['content'] if b.get('type') == 'text'))
    return fix(out, product, settings)


def fix(s, product, settings):
    base = simple(product, settings)
    for k, v in base.items():
        if not s.get(k): s[k] = v
    s['specs'] = [x for x in s['specs'] if isinstance(x, dict) and x.get('value')][:4] or base['specs']
    for k, v in base['vo'].items():
        s['vo'].setdefault(k, v)
    s['hook'] = (s['hook'] + base['hook'])[:2]; s['end'] = (s['end'] + base['end'])[:2]
    return s


# ---------------------------------------------------------------- no-AI fallback (also used to fill gaps)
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


def simple(product, settings):
    price = product.get('price')
    p = f"{price:g}" if price else ''
    specs = _specs_from_name(product.get('name', '')) or [{'value': 'جديد', 'label': 'أصلي'}, {'value': '✓', 'label': 'متوفر الآن'}]
    return {
        'hook': ['عرض *مميز*', 'بسعر *يستاهل!*'],
        'words': ['جديد', 'أصلي', 'متوفر', 'توصيل', 'تمارا', 'عروض', 'جودة', 'ضمان المتجر'][:8],
        'title': _title(product.get('name', '')),
        'subtitle': 'متوفر الحين في المتجر',
        'specs': specs,
        'end': ['اطلبه *الحين*', 'قبل لا يخلص'],
        'vo': {'hook': 'تدوّر على عرض يستاهل؟', 'hero': 'شوف هذا.',
               'specs': 'مواصفات تكفيك وتزيد.', 'price': f'وسعره {p} ريال بس.' if p else 'وسعره يرضيك.',
               'cta': f"اطلبه الحين من {settings.get('brand', 'متجرنا')}."},
        'caption': f"{product.get('name', '')[:70]} بـ {p} ريال 🔥 {' '.join(settings.get('hashtags') or [])}".strip(),
    }
