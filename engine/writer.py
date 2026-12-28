"""Writes the ad: on-screen words and the Saudi-dialect voice-over, from the product data only.
Every ad gets a different angle and tone, and the last ads' lines are passed in so nothing repeats."""
import json, os, random, re, time
import requests

PRICES = {'claude-haiku-5-5': (0.10, 0.50), 'claude-sonnet-5-5': (2.0, 10.0)}
USAGE = {'in': 0, 'out': 0, 'cost': 0.0}

IDEAS = json.load(open(os.path.join(os.path.dirname(__file__), 'ideas.json'), encoding='utf-8'))


def pick_recipe(rng, recent_recipes=(), product=None, forced=None):
    """Rotate relevant, authored openings independently of story and ending."""
    from engine import library
    product = product or {}
    specs = product.get('manual_specs') or product.get('specs') or _specs_from_name(product.get('name', ''))
    price = product.get('price')
    facts = ' '.join(str(product.get(k) or '') for k in ('name', 'subtitle', 'manual_specs', 'specs')).casefold()
    allowed = {'عام'}
    if price: allowed.add('سعر')
    if specs or product.get('feature_text'): allowed.add('مواصفة')
    if price and (product.get('regular_price') or 0) > price: allowed.add('خصم')
    def fits(item):
        return (item.get('requires', 'عام') in allowed and
                (not item.get('keywords') or any(str(word).casefold() in facts for word in item['keywords'])))
    def fresh(pool, field, length):
        used = {r.get(field): i for i, r in enumerate(recent_recipes[-length:])}
        age = min(used.get(x['id'], -1) for x in pool)
        return [x for x in pool if used.get(x['id'], -1) == age]
    ideas = [x for x in library.of('idea') if x.get('desc') and fits(x)]
    if forced and not any(x['id'] == forced for x in ideas):
        raise ValueError('الفكرة المختارة لا تطابق مواصفات المنتج أو شروط السعر. اختر فكرة أخرى.')
    if ideas and product.get('kind') != 'text':
        choice = fresh(ideas, 'hook', 120)
        idea = next((x for x in ideas if x['id'] == forced), None)
        if not idea:
            idea = rng.choices(choice, [5 if x.get('keywords') else 1 for x in choice])[0]
        h = dict(id=idea['id'], name=idea['name'], how=idea['desc'], authored=True)
    else:
        h = rng.choice(fresh(IDEAS['hooks'], 'hook', 6))
    b = rng.choice(fresh(IDEAS['bodies'], 'body', 18))
    c = rng.choice(fresh(IDEAS['ctas'], 'cta', 20))
    tones = [t for t in IDEAS['tones'] if t not in [r.get('tone') for r in recent_recipes[-6:]]]
    return {'hook': h['id'], 'body': b['id'], 'cta': c['id'], 'tone': rng.choice(tones),
            'voice_of': rng.choice(IDEAS['voices_of']), 'twist': rng.choice(IDEAS['twists']),
            'segment': '', '_h': h, '_b': b, '_c': c}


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
 "labels": {"specs_title": "عنوان قسم المواصفات (2-4 كلمات)", "price_title": "سطر يمهّد للسعر (1-3 كلمات)", "price_note": "فارغ إلا إذا وردت ملاحظة صريحة عن السعر", "installment": "جملة قصيرة عن التقسيط أو فاضي", "limited": "جملة قصيرة جداً عن قلة الكمية أو فاضي", "cta": "زر الطلب (1-3 كلمات)"},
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


def write(product, settings, note='', recent=None, rng=None, recent_recipes=(), idea_id=None):
    rng = rng or random.Random()
    recipe = pick_recipe(rng, list(recent_recipes), product, idea_id)
    if settings.get('llm_provider') == 'claude' and os.environ.get('ANTHROPIC_API_KEY'):
        try:
            return _claude(product, settings, note, recent or [], rng, recipe)
        except Exception as e:
            print('writer: Claude failed, using the phrase banks:', e)
            WARN.append(f'Claude: {str(e)[:300]}')
    out = simple(product, settings, rng, recent or [])
    if product.get('kind') != 'text' and recipe['_h'].get('authored'):
        idea = recipe['_h']
        words = idea['name'].split()
        out['hook'] = [' '.join(words[:-1]), '*' + words[-1] + '*'] if len(words) > 1 else [idea['name']]
        out['vo']['hook'] = idea['how']
        out['vo']['cta'] = recipe['_c']['how']
        out['angle'] = idea['name']
        out['tone'] = recipe['tone']
        # Give spoken specifications their units. Leave merchant text intact.
        if not (product.get('manual_specs') or product.get('feature_text')):
            specs = [spec for spec in out['specs'] if spec.get('label') != 'المنتج']
            if specs:
                focus = int(recipe['body'].split('-')[-1]) % len(specs)
                ordered = (specs[focus:] + specs[:focus])[:2]
                lines = []
                for spec in ordered:
                    value = re.sub(r'(?<=\d)\s*GB\b', ' جيجابايت', spec['value'], flags=re.I)
                    value = re.sub(r'(?<=\d)\s*TB\b', ' تيرابايت', value, flags=re.I)
                    value = re.sub(r'(?<=\d)\s*MP\b', ' ميجابكسل', value, flags=re.I)
                    label = spec.get('label', '')
                    lines.append((label + ' ' + value).strip())
                out['vo']['specs'] = '، و'.join(lines) + '.'
                detail = ordered[0]
                out['subtitle'] = (detail.get('label', '')+' '+detail['value']).strip()[:36]
        if product.get('price') and (product.get('regular_price') or 0) > product['price']:
            before, now = product['regular_price'], product['price']
            out['vo']['price'] = f'كان بـ {before:g} ريال، والحين بـ {now:g} ريال. الفرق {before-now:g} ريال.'
    out['recipe'] = {k: v for k, v in recipe.items() if not k.startswith('_')}
    return tidy_copy(out, product, settings)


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
    extra.append('اعتبر الافتتاحية فكرة للمشهد وصغها حسب المنتج. لا تدّعي تجربة شخصية أو نتيجة اختبار. لا تستخدم قصة عميل حقيقية أو مقارنة بمنافس. إذا نقصت البيانات اختصر الكلام. التزم بتسلسل المشاهد وتجنب تكرار الجملة بين الصوت والشاشة.')
    extra.append('اكتب تعليقًا من ٢٥ إلى ٣٥ كلمة إجمالاً للمنتج البسيط. اذكر كل معلومة مرة واحدة فقط. استخدم تعبيرًا سعوديًا مفهومًا مثل منفذ الشحن، وتجنب الحشو والهمس والمبالغة. لا تستنتج من طول الكيبل أنه يصل لمكان معين. اختم باسم المتجر أو فائدة مثبتة، ولا تكرر البداية في الختام.')
    if recipe['segment']: extra.append(f"- كلّم بالذات: {recipe['segment']} (لو يناسب المنتج، وإلا اختر الفئة الأنسب)")
    if recipe['twist']: extra.append(f"- لمسة مفاجئة: {recipe['twist']}")
    extra.append('القاعدة الأهم: صدق المعلومات. لا تخترع تقييمات أو أعداد عملاء أو آراء ناس. لا تفترض الضمان أو الأصالة أو الضريبة أو سرعة التوصيل. اذكر مواصفة موثقة بلغة محكية وتجنب المبالغة وتكرار العنوان في الصوت.')
    angle, tone = h['name'] + ' + ' + b['name'], recipe['tone']
    in_cat = {str(c) for c in (settings.get('tamara_categories') or [])} & {str(c) for c in (product.get('categories') or [])}
    if in_cat: extra.append('هذا المنتج متاح بالتقسيط مع تمارا: اذكر ذلك بوضوح في labels.installment وفي التعليق الصوتي.')
    elif tamara_ok(product, settings): extra.append('المتجر يدعم التقسيط مع تمارا، تقدر تذكره أو لا حسب ما يناسب.')
    else: extra.append('لا تذكر التقسيط. خلّ labels.installment فاضي.')
    if settings.get('delivery_note'): extra.append('ملاحظة التوصيل: ' + settings['delivery_note'])
    if _limited(product):
        extra.append('الكمية قليلة فعلاً، تقدر تذكرها.')
    else: extra.append('لا تقول إن الكمية محدودة. خلّ labels.limited فاضي.')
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
    return fix(out, product, settings, rng, recent)


def line_key(value):
    text = ' '.join(value) if isinstance(value, list) else value
    text = re.sub(r'\[[^]]+\]', '', text or '').casefold()
    return re.sub(r'[\W_ـً-ٰٟ]', '', text.translate(str.maketrans('إأآى٠١٢٣٤٥٦٧٨٩','اااي0123456789')))


def fix(s, product, settings, rng, recent=()):
    base = simple(product, settings, rng, recent)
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
    if not any('ضريب' in str(product.get(k)) for k in ('description', 'feature_text', 'subtitle', 'promotion', 'manual_specs')):
        if 'ضريب' in str(lab.get('price_note')): lab['price_note'] = ''
        if 'ضريب' in s['vo']['price']:
            s['vo']['price'] = base['vo']['price']
    if product.get('kind') != 'text' and not product.get('price'):
        s['vo']['price'] = lab['price_title'] = lab['price_note'] = ''
    s['labels'] = lab
    seen = {line_key(x) for x in recent}
    for key in ('hook', 'end'):
        value = s[key][:2]
        s[key] = base[key] if line_key(value) in seen else value
        seen.add(line_key(s[key]))
    for key in ('hook', 'cta'):
        if line_key(s['vo'].get(key)) in seen:
            s['vo'][key] = base['vo'][key]
        seen.add(line_key(s['vo'].get(key)))
    first = line_key(s['hook'][:1])
    if len(first) >= 5 and first in line_key(s['end']):
        s['end'] = base['end']
    return tidy_copy(s, product, settings)


def tidy_copy(script, product, settings):
    """Use a factual short version when a USB-C pitch rambles or repeats."""
    if product.get('kind') == 'text':
        return script
    name = product.get('name', '')
    if not re.search(r'كيبل|كابل|سلك|cable', name, re.I):
        return script
    if len(re.findall(r'(?:تايب\s*سي|(?:usb|type)[ -]?c)', name, re.I)) < 2:
        return script
    vo = script['vo']
    spoken = ' '.join(str(v) for v in vo.values())
    text = spoken + ' ' + ' '.join(script['hook'] + script['end'])
    if len(spoken.split()) <= 40 and not re.search(r'مدخلك|طالع في مدخل|جنب الجدار|بس كذا|مدخل جهازك', text):
        return script
    anker = bool(re.search('أنكر|انكر|anker', name, re.I))
    title = 'كيبل أنكر' if anker else 'كيبل USB-C'
    script.update(hook=['تحتاج كيبل', '*تايب سي من الطرفين؟*'], title=title,
                  end=['متوفر لدى', '*' + (settings.get('brand') or 'المتجر') + '*'])
    script['labels'].update(cta='أضفه للسلة', specs_title='تفاصيل الكيبل', price_title='السعر')
    vo.update(hook='تحتاج كيبل تايب سي من الطرفين؟', hero='هذا ' + title + '.',
              cta='اطلبه من ' + (settings.get('brand') or 'المتجر') + '.')
    if 'قماش' in name and re.search(r'(?:^|\s)متر$', name) and not re.search(r'\d|نصف|ربع', name):
        script['subtitle'] = 'طول متر واحد'
        vo['specs'] = 'طوله متر واحد، وغلافه من القماش.'
    if product.get('manual_specs') or product.get('feature_text'):
        vo['specs'] = simple(product, settings)['vo']['specs']
    if product.get('price'):
        vo['price'] = f"سعره {product['price']:g} ريال."
    return script


# ---------------------------------------------------------------- no-AI version: phrase banks, so even this varies
def _limited(product):
    return product.get('quantity') is not None and not product.get('unlimited') and 0 < (product.get('quantity') or 0) <= 3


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
    'hook': [['وش يهمّك', '*قبل الطلب؟*'], ['خلّنا نشوف', '*التفاصيل*'], ['قبل ما تختار', '*خذ نظرة*'], ['وش أول شي', '*تدقّق فيه؟*'],
             ['نظرة', '*عن قرب*'], ['تقارن بين', '*خيارين؟*'], ['هذا الخيار', '*يناسبك؟*'], ['من وين', '*تبدأ؟*']],
    'subtitle': ['نظرة سريعة', 'تفاصيل المنتج', 'خلّنا نقرّب الصورة', 'قبل ما تطلب', 'شوفه عن قرب', 'من متجرنا'],
    'specs_title': ['تفاصيل تهمّك', 'وش فيه؟', 'المواصفات', 'خلّنا نشوف', 'عن قرب', 'نظرة سريعة'],
    'price_title': ['والسعر؟', 'بكم؟', 'السعر', 'سعر المنتج', 'سعره اليوم', 'كم سعره؟'],
    'installment': ['أو قسّطها مع تمارا', 'قسّطها مع تمارا', 'تقسيط مريح مع تمارا', 'وتقدر تقسّط مع تمارا'],
    'limited': ['الكمية محدودة جداً', 'باقي قطع قليلة', 'آخر الكمية', 'الكمية على وشك تخلص'],
    'cta': ['اطلبه الآن', 'اطلب الحين', 'اطلبه من المتجر', 'احجز قطعتك', 'خذه الحين', 'تسوّق الآن'],
    'end': [['شوفه', '*في المتجر*'], ['خذ وقتك', '*وقارن*'], ['ناسبك؟', '*اطلبه*'], ['التفاصيل', '*في المتجر*'], ['القرار', '*لك*'], ['اختَر', '*اللي يناسبك*']],
    'vo_hook': ['وش يفرق معك وقت الاختيار؟', 'تبي تقارن قبل ما تطلب؟', 'خلّنا نشوفه من قريب.', 'وش رأيك بهالخيار؟', 'عندك دقيقة؟', 'خلّنا نبدأ بالتفاصيل.'],
    'vo_hero': ['هذا {t}.', 'نتكلم اليوم عن {t}.', 'قدّامك {t}.', 'خلّنا نتعرّف على {t}.', 'شوف {t} عن قرب.'],
    'vo_price': ['سعره {p} ريال.', 'وتلقاه بـ {p} ريال.', 'أما السعر، {p} ريال.', 'بكم؟ بـ {p} ريال.', 'وقيمته {p} ريال.'],
    'vo_cta': ['اطلبه من {b}.', 'شوف التفاصيل في {b}.', 'تقدر تطلبه من {b}.', 'خذ نظرة عليه في {b}.', 'إذا ناسبك، تلقاه في {b}.'],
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
    used = {line_key(x): i for i, x in enumerate(recent or ())}
    def c(opts, **values):
        choices = [o.format(**values) if isinstance(o, str) else o for o in opts]
        oldest = min(used.get(line_key(o), -1) for o in choices)
        fresh = [o for o in choices if used.get(line_key(o), -1) == oldest]
        return rng.choice(fresh)
    price = product.get('price'); p = f"{price:g}" if price else ''
    t = _title(product.get('name', ''))
    found = [x for x in (product.get('specs') or []) if x.get('value') and len(x['value']) <= 22]
    text = product.get('feature_text') or ''
    provided = product.get('manual_specs') or pasted_specs(text)
    narration = '، '.join((x.get('label', '')+' '+x['value']).strip() for x in provided)
    if text and not narration:
        narration = next((x.strip() for x in re.split(r'[.،؛!?؟\n]',text) if 0 < len(x.strip()) <= 170), '')
    specs = provided or found[:4] or _specs_from_name(product.get('name', ''))
    if specs and not narration:
        narration = '، '.join((x.get('label', '')+' '+x['value']).strip() for x in specs[:2])
    hooks, openers = BANK['hook'], BANK['vo_hook']
    if specs:
        detail = specs[0]
        label = detail.get('label', '').strip()
        if label and len(label) <= 14:
            hooks = [[label, '*'+detail['value']+'*'], ['خلّنا نشوف', '*'+label+'*']] + hooks
            openers = [f'خلّنا نبدأ بأول نقطة، {label}.', f'وش تقول لو نبدأ من هنا؟ {label}.'] + openers
    if not specs:
        specs = [{'value': t, 'label': 'المنتج'}]
    words = list(dict.fromkeys([x.get('label') for x in specs if x.get('label')] +
                               ['تفاصيل', 'اختيارك', 'عن قرب', 'المتجر', 'قارن', 'نظرة', 'تسوّق', 'المنتج']))
    rng.shuffle(words)
    price_text = f' بـ {p} ريال' if p else ''
    cta = settings.get('cta') if settings.get('cta') and settings.get('cta') not in ('اطلبه الآن',) else c(BANK['cta'])
    return {
        'hook': c(hooks), 'words': words[:8], 'title': t, 'subtitle': c(BANK['subtitle']), 'specs': specs,
        'labels': {'specs_title': c(BANK['specs_title']), 'price_title': c(BANK['price_title']) if p else '', 'price_note': '',
                   'installment': c(BANK['installment']) if tamara_ok(product, settings) else '', 'limited': c(BANK['limited']) if _limited(product) else '', 'cta': cta},
        'end': c(BANK['end']),
        'vo': {'hook': c(openers), 'hero': c(BANK['vo_hero'], t=t), 'specs': narration,
               'price': c(BANK['vo_price'], p=p) if p else '', 'cta': c(BANK['vo_cta'], b=settings.get('brand', 'متجرنا'))},
        'caption': f"{product.get('name', '')[:70]}{price_text} {' '.join(settings.get('hashtags') or [])}".strip(),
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
        'vo': {'hook': first, 'hero': rest[0] if rest else '', 'specs': '، '.join(rest[1:3]), 'price': key, 'cta': c(BANK['vo_cta'], b=settings.get('brand', 'متجرنا'))},
        'caption': f"{first[:100]} {' '.join(settings.get('hashtags') or [])}".strip(), 'music': '', 'template': None, 'angle': 'نص التاجر', 'tone': '',
    }


def lines_of(script):
    """What to remember so the next ads don't reuse it."""
    out = [' '.join(script.get('hook') or []).replace('*', ''), ' '.join(script.get('end') or []).replace('*', '')]
    out += [v for v in (script.get('vo') or {}).values() if v]
    lab = script.get('labels') or {}
    out += [script.get('subtitle'), lab.get('specs_title', ''), lab.get('price_title', ''), lab.get('cta', '')]
    return [x for x in out if x and len(x) > 2]
