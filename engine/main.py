"""Heavy job: python -m engine.main ACTION ID ARG
Actions: sync | add_url | make | redo | prepare | publish | remind | expire | test"""
import datetime, json, os, random, subprocess, sys, traceback
from zoneinfo import ZoneInfo
from engine import store, progress, catalogue
from engine.notify import notify, push_setup

APP = os.environ.get('APP_URL', '').rstrip('/')


def link(aid): return f'{APP}/#ad/{aid}'


# ---------------------------------------------------------------- products
def sync(target='', _arg=''):
    from engine import salla
    c = store.catalog()
    previous = c['products']
    scope, _, key = target.partition('-')
    if target and (not key.isdigit() or scope not in ('product', 'category')):
        raise ValueError('نطاق التحديث غير صالح')
    now = store.now_iso()
    keep = previous.copy() if target else {}

    def update(p):
        old = previous.get(p['id'], {})
        for field in ('last_ad', 'ads', 'last_made'):
            if field in old: p[field] = old[field]
        p['checked'] = now
        keep[p['id']] = p

    if scope == 'product':
        progress.phase('products',0,1)
        try:
            p = salla.product(key)
            if p['id'] != key: raise ValueError('رقم المنتج غير مطابق')
            update(p)
        except salla.Missing:
            if key not in previous: raise
            update(dict(previous[key],status='deleted',quantity=0,unlimited=False))
    elif scope == 'category':
        ids = catalogue.branches(c['categories'], [key])
        # Products leaving this group may still belong to other groups.
        for pid, p in previous.items():
            if ids.intersection(p['categories']):
                keep[pid] = dict(p, categories=[i for i in p['categories'] if i not in ids])
        for cid in sorted(ids):
            for p in salla.products_in(cid):
                existing = keep.get(p['id'], {})
                other = existing.get('categories', []) if existing.get('checked') == now else []
                p['categories'] = list(dict.fromkeys(p['categories'] + other + [cid]))
                update(p)
    else:
        c['categories'] = salla.categories()
        for raw in salla._pages('/products'):
            update(salla.normalize(raw))
        c['synced'] = now
    c['products'] = keep
    c['last_sync'] = dict(scope=target or 'store', time=now)
    store.save_catalog(c)
    print(f"synced {target or 'store'}: {len(c['categories'])} categories, {len(keep)} products")


def new_ad(product, source, note='', collection=None):
    aid = store.new_id()
    store.save_meta(aid, {'id': aid, 'created': store.now_iso(), 'status': 'new', 'source': source, 'collection_pick': collection, 'product': product, 'note': note})
    return aid


def add_url(_id, url):
    from engine import salla
    url = (url or '').strip()
    pins = {}
    url = parse_pins(pins, url)
    if not url.startswith('http'): raise RuntimeError('الرابط غير صحيح')
    p = salla.from_url(url)
    if not p.get('images'): raise RuntimeError('ما لقيت صور المنتج في الصفحة')
    aid = new_ad(p, 'url', collection=pins.get('collection_pick'))
    make(aid)
    q = store.queue(); q['items'].append(aid); store.save_queue(q)
    return aid


def add_text(_id, arg):
    """An ad from your own words (an offer, an announcement, a message to customers) — no product needed.
    arg: JSON {"text": "...", "image": "optional picture link"} or just the text."""
    import hashlib
    try: d = json.loads(arg) if (arg or '').strip().startswith('{') else {'text': arg}
    except Exception: d = {'text': arg}
    text = (d.get('text') or '').strip()
    if len(text) < 3: raise RuntimeError('نص الإعلان قصير جداً')
    from engine import library
    imgs = [d['image'].strip()] if (d.get('image') or '').strip().startswith('http') else []
    if not imgs:                                   # no picture: the store's logo stands in for the product
        lg = library.get('logo-classic') or next(iter(library.of('logo')), None)
        imgs = [os.path.join(store.ROOT, lg['file']) if lg else os.path.join(store.ROOT, 'engine', 'template', 'logo.png')]
    first = text.split('\n')[0].strip()
    p = {'id': 'text-' + hashlib.sha1(text.encode()).hexdigest()[:8], 'kind': 'text', 'name': first[:60], 'description': text, 'price': None,
         'images': imgs, 'url': store.settings().get('store_url') or '', 'categories': []}
    aid = new_ad(p, 'text', d.get('note', ''), d.get('collection')); q = store.queue(); q['items'].insert(0, aid); store.save_queue(q)
    make(aid)
    return aid


def make_product(pid, note=''):
    """You picked a product in the app: make its ad now and put it first in line."""
    c = store.catalog()
    p = catalogue.checked(c['products'].get(str(pid), {'id': str(pid)}), c)
    if not p:
        raise RuntimeError('المنتج غير متاح للإعلان أو لا توجد صورة')
    tmp = {}; note = parse_pins(tmp, note)
    aid = new_ad(p, 'picked', note); q = store.queue()
    if tmp: m = store.meta(aid); m.update(tmp); store.save_meta(aid, m)
    make(aid, verified=p)
    q['items'].insert(0, aid); store.save_queue(q)
    return aid


def mark_used(pid):
    c = store.catalog()
    if pid in c['products']:
        c['products'][pid]['last_ad'] = store.now_iso(); c['products'][pid]['ads'] = c['products'][pid].get('ads', 0) + 1
        store.save_catalog(c)


# ---------------------------------------------------------------- making the ad
def make(aid, note='', verified=None):
    from engine import writer, render, compose, library
    from engine import voice as voice_mod
    s = store.settings(); m = store.meta(aid)
    if note: m['note'] = note
    m['status'] = 'making'; m.pop('error', None); store.save_meta(aid, m)
    try:
        st = store.state(); rng = random.Random()
        progress.phase('product')
        m['product'] = catalogue.with_features(verified or enrich(m['product'])); store.save_meta(aid, m)
        progress.phase('script')
        idea = next((key for key in m.get('force_parts') or [] if (library.get(key) or {}).get('type') == 'idea'), None)
        script = writer.write(m['product'], s, m.get('note', ''), recent=st.get('recent_lines', []), rng=rng, recent_recipes=st.get('recent_recipes', []), idea_id=idea)
        if m['product'].get('manual_specs'):
            script['specs'] = m['product']['manual_specs']
        out = store.media_path(aid, 'ad.mp4')
        music = store.pick_music(s, m.get('music'))
        progress.phase('compose')
        rec, tpl, why, plan = compose_ad(s, m, script, st)
        seed = random.randint(1, 10**6)
        s['_recent_eleven'] = st.get('recent_eleven', [])
        info = render.build(m['product'], script, s, out, music=music, template=tpl or 'compose', seed=seed, plan=plan)
    except Exception as e:
        m = store.meta(aid); m.update(status='failed', error=str(e)[:400], failed_action='make'); store.save_meta(aid, m)
        raise
    m = store.meta(aid)
    m.update(script=script, caption=script.get('caption', '')[:160], total=info['total'], voice=info.get('voice'),
             voice_percent=s.get("voice_percent",100), music_used=info.get('music'), music_stem=True, mix_volume=s.get('music_volume', .22), sfx=info.get('sfx', 0), sfx_pack=info.get('sfx_pack'), recipe=script.get('recipe'), scenes=info.get('scenes'), template=tpl or 'compose', seed=seed,
             composition=compose.summary(rec, tpl) if (rec or tpl) else None, compose_why=why, pace=render.LAST_PACE, speech_speed=round(render.LAST_VOICE.get('speed', 1), 2), logo=render.LAST_LOGO[0], speaker=voice_mod.voice_label(s, render.LAST_VOICE, info.get('voice')),
             version=m.get('version', 0) + 1, status='approved' if s.get('mode') == 'auto' else 'ready',
             approved=s.get('mode') == 'auto', cost=round(writer.USAGE['cost'], 5), warnings=warnings_of(s))
    m.pop('approved_version', None)
    store.save_meta(aid, m); store.log(aid, 'الإعلان جاهز')
    st = store.state()                                   # remember what was said, so the next ads say something else
    if info.get('voice') == 'eleven' and render.LAST_VOICE.get('eleven'):
        vid = render.LAST_VOICE['eleven']
        st['recent_eleven'] = [v for v in st.get('recent_eleven', []) if v != vid][-99:] + [vid]
    st['recent_lines'] = (st.get('recent_lines', []) + writer.lines_of(script))[-96:]
    st['recent_recipes'] = (st.get('recent_recipes', []) + [script.get('recipe') or {}])[-120:]
    if rec:
        st['recent_parts'] = (st.get('recent_parts', []) + compose.parts_of(rec))[-60:]
        if rec.get('edition'): st['recent_editions'] = (st.get('recent_editions', []) + [rec['edition']])[-32:]
        if rec.get('base'): st['recent_ads'] = (st.get('recent_ads', []) + [rec['base']])[-24:]
        if rec.get('fontset'): st['recent_fontsets'] = (st.get('recent_fontsets', []) + [rec['fontset']])[-32:]
        if rec.get('collection'): st['recent_collections'] = (st.get('recent_collections', []) + [rec['collection']])[-60:]
    if tpl: st['recent_templates'] = (st.get('recent_templates', []) + [tpl])[-6:]
    store.save_state(st)
    store.media_commit()
    catalogue.made(m['product']['id'])
    if s.get('mode') != 'auto':
        notify('إعلان جاهز للمراجعة', f"{m['product']['name'][:60]}\nيرجى مراجعته والموافقة عليه قبل موعد النشر.", click=link(aid), tags='eyes',
               actions=[('افتح الإعلان', link(aid))] if APP else None)
    return aid


def enrich(p):
    if p.get('kind') == 'text': return p
    if str(p.get('id')).isdigit():
        full = catalogue.checked(p, store.catalog())
        if full: return full
    elif p.get('url'):
        from engine import salla
        full = salla.from_url(p['url'])
        if catalogue.available(full): return full
    raise RuntimeError('المنتج نافد أو تعذّر تأكيد المخزون')


def voices(*_):
    """Names and sample clips of your ElevenLabs voices, for choosing the default in the app (data/voices.json)."""
    import requests
    s = store.settings(); key = os.environ.get('ELEVEN_API_KEY', '').strip()
    ids = [x for x in dict.fromkeys([s.get('eleven_voice_id')] + list(s.get('eleven_voice_ids') or [])) if x]
    out = []
    for vid in ids:
        row = {'id': vid, 'name': vid}
        try:
            r = requests.get(f'https://api.elevenlabs.io/v1/voices/{vid}', headers={'xi-api-key': key}, timeout=30)
            if r.ok:
                j = r.json(); lab = j.get('labels') or {}
                row.update(name=j.get('name') or vid, gender=lab.get('gender'), accent=lab.get('accent'), age=lab.get('age'), preview=j.get('preview_url'))
            else: row['error'] = f'HTTP {r.status_code}'
        except Exception as e: row['error'] = str(e)[:120]
        try:                                       # an Arabic sample at your speed, so you hear how it will sound in the ads
            from engine import voice
            import random as _r
            d = os.path.join(store.DATA, 'voices'); os.makedirs(d, exist_ok=True)
            path = os.path.join(d, f'{vid}.mp3')
            v = voice.line_voice({**voice.choose({**s, 'pace_vary': False}, _r.Random(1)), 'eleven': vid}, _r.Random(1))
            voice._eleven(f"أهلاً بكم في {s.get('brand') or 'متجرنا'}، عروض جديدة وصلت، واطلبها الآن قبل نفادها.", path, s, v)
            if v.get('tempo', 1) > 1.02: voice._tempo(path, v['tempo'])
            row['sample'] = f'data/voices/{vid}.mp3'
        except Exception as e: row.setdefault('error', 'sample: ' + str(e)[:100])
        out.append(row)
    store.save(os.path.join(store.DATA, 'voices.json'), {'time': store.now_iso(), 'voices': out})
    notify('تم تحديث قائمة الأصوات', '، '.join(v['name'] for v in out)[:300], tags='microphone')


def warnings_of(s):
    """Plain-Arabic notes when a paid service was skipped, so the owner sees why (e.g. the free voice was used)."""
    from engine import writer, voice
    out = []
    for w in writer.WARN: out.append('لم يُستخدم Claude لكتابة النص، واستُخدمت العبارات الجاهزة. السبب: ' + w)
    for w in voice.WARN:
        if w.startswith('ElevenLabs music'): out.append('لم تُولَّد الموسيقى بالذكاء الاصطناعي، واستُخدم الإيقاع المجاني. السبب: ' + w)
        elif not w.startswith('edge'): out.append('لم يُستخدم الصوت المختار، واستُخدم الصوت المجاني. السبب: ' + w)
    return out[:6]


def diag(*_):
    """Checks every paid service with a tiny request and writes data/diagnostics.json (never the keys themselves)."""
    import requests, time
    from engine import usage
    s = store.settings(); res = {'time': store.now_iso(), 'checks': []}
    def add(name, ok, msg): res['checks'].append({'name': name, 'ok': ok, 'msg': msg}); print(name, ok, msg)
    k = os.environ.get('ANTHROPIC_API_KEY', '').strip()
    if not k: add('Claude', False, 'السر ANTHROPIC_API_KEY غير موجود في GitHub Secrets')
    else:
        try:
            r = requests.post('https://api.anthropic.com/v1/messages', timeout=60, headers={'x-api-key': k, 'anthropic-version': '2023-06-01', 'content-type': 'application/json'},
                              json={'model': s.get('claude_model') or 'claude-haiku-5-5', 'max_tokens': 16, 'messages': [{'role': 'user', 'content': 'قل: تم'}]})
            if r.ok: usage.claude(r.json())
            add('Claude', r.ok, 'يعمل ✓ (' + (s.get('claude_model') or '') + ')' if r.ok else f'HTTP {r.status_code}: {r.text[:300]}')
        except Exception as e: add('Claude', False, str(e)[:300])
    k = os.environ.get('ELEVEN_API_KEY', '').strip()
    if not k: add('ElevenLabs', False, 'السر ELEVEN_API_KEY غير موجود في GitHub Secrets')
    else:
        h = {'xi-api-key': k}
        try:
            r = requests.get('https://api.elevenlabs.io/v1/user/subscription', headers=h, timeout=30)
            if r.ok: j = r.json(); add('ElevenLabs: الاشتراك', True, f"الخطة: {j.get('tier')} · المستخدم {j.get('character_count')} من {j.get('character_limit')} رصيد")
            elif 'user_read' in r.text: add('ElevenLabs: الاشتراك', True, 'المفتاح لا يملك صلاحية قراءة الحساب، وهذا لا يؤثر على الصوت أو الموسيقى ✓')
            else: add('ElevenLabs: الاشتراك', False, f'HTTP {r.status_code}: {r.text[:300]}')
        except Exception as e: add('ElevenLabs: الاشتراك', False, str(e)[:300])
        for vid in (s.get('eleven_voice_ids') or [s.get('eleven_voice_id')])[:5]:
            if not vid: continue
            try:
                r = requests.post(f'https://api.elevenlabs.io/v1/text-to-speech/{vid}', headers={**h, 'Content-Type': 'application/json'}, timeout=60,
                                  json={'text': 'هلا', 'model_id': s.get('eleven_model') or 'eleven_multilingual_v2'})
                if r.ok: usage.eleven(r,chars=3)
                add(f'ElevenLabs: الصوت {vid}', r.ok, 'يعمل ✓' if r.ok else f'HTTP {r.status_code}: {r.text[:300]}')
            except Exception as e: add(f'ElevenLabs: الصوت {vid}', False, str(e)[:300])
        if s.get('music_mode') in ('ai', 'auto', 'random'):
            try:
                r = requests.post('https://api.elevenlabs.io/v1/music', headers={**h, 'Content-Type': 'application/json'}, timeout=180,
                                  json={'prompt': 'short upbeat instrumental', 'music_length_ms': 3000, 'force_instrumental': True})
                if r.ok: usage.eleven(r,music_ms=3000)
                add('ElevenLabs: الموسيقى', r.ok, 'تعمل ✓' if r.ok else f'HTTP {r.status_code}: {r.text[:300]}')
            except Exception as e: add('ElevenLabs: الموسيقى', False, str(e)[:300])
    if (store.state().get('connected') or {}).get('salla') or os.environ.get('SALLA_CLIENT_SECRET'):
        from engine import salla
        try:
            t = salla._token(); add('سلة: الدخول', True, 'الرمز صالح ✓')
            r = requests.get('https://accounts.salla.sa/oauth2/user/info', headers={'Authorization': 'Bearer ' + t}, timeout=30)
            if r.ok:
                d = (r.json() or {}).get('data') or {}; m = d.get('merchant') or {}
                add('سلة: المتجر', True, f"{m.get('name') or '?'} · {m.get('domain') or m.get('username') or ''} · الصلاحيات: {d.get('context', {}).get('scope') or (r.json() or {}).get('scope') or 'غير معروفة'}")
            else: add('سلة: المتجر', False, f'HTTP {r.status_code}: {r.text[:300]}')
            for path, ar in (('/categories', 'التصنيفات'), ('/products', 'المنتجات')):
                salla.charge()
                r = requests.get(salla.API + path, params={'per_page': 1}, headers={'Authorization': 'Bearer ' + t, 'Accept': 'application/json'}, timeout=30)
                add(f'سلة: {ar}', r.ok, 'تُقرأ ✓' if r.ok else f'HTTP {r.status_code}: {r.text[:300]}')
        except Exception as e: add('سلة: الدخول', False, str(e)[:300])
    store.save(os.path.join(store.DATA, 'diagnostics.json'), res)
    try: os.remove(os.path.join(store.DATA, 'diag_request.json'))
    except FileNotFoundError: pass
    bad = [c for c in res['checks'] if not c['ok']]
    notify('فحص الخدمات: ' + ('كل شيء يعمل ✓' if not bad else f'{len(bad)} مشكلة'), '\n'.join(f"{c['name']}: {c['msg'][:90]}" for c in (bad or res['checks']))[:400], tags='mag')


def compose_ad(s, m, script, st):
    """-> (recipe, legacy template or None, why, plan). Library first; if anything about the library breaks, the six originals still work."""
    from engine import compose
    choice = m.get('collection_pick')
    if choice:
        s = dict(s, legacy_share=0, collections=[choice], palette_mode='collection')
        if s.get('compose_mode') == 'legacy':
            s['compose_mode'] = 'editions'
    try:
        rec, tpl, why = compose.decide(m['product'], script, s, st, pin=m.get('template_pick'), force=m.get('force_parts') or ())
        if choice:
            if tpl:
                raise ValueError('اختر قالبًا من استوديو المصباح لاستخدام مجموعة ألوان يدوية')
            compose.pin_collection(rec, choice, s)
        if tpl: return None, tpl, why, None
        return rec, None, why, compose.resolve(rec, s)
    except Exception as e:
        if choice: raise
        traceback.print_exc(); print('library composer failed, using an original template:', e)
        return None, choose_template(s, m, script), 'احتياطي', None


def parse_pins(m, note):
    """'template=ID' and 'part=ID,ID' at the start of a note come from the app (redo sheet / studio 'try it')."""
    words = (note or '').split(' ')
    while words and ('=' in words[0]) and words[0].split('=', 1)[0] in ('template', 'part', 'collection'):
        k, v = words.pop(0).split('=', 1)
        if k == 'template': m['template_pick'] = None if v in ('auto', '') else v
        elif k == 'collection': m['collection_pick'] = None if v in ('auto', '') else v
        else: m['force_parts'] = [x for x in v.split(',') if x]
    return ' '.join(words).strip()


def lib_index(*_):
    from engine import library
    library.rebuild_index()
    bad = library.check()
    if bad: print('\n'.join(bad))
    subprocess.run(['git', 'add', 'library/index.json'], cwd=library.ROOT)
    notify('تم تحديث فهرس المكتبة', f"{len(library.load())} عنصر" + (f" — {len(bad)} ملاحظة" if bad else ''), tags='books')


def choose_template(s, m, script):
    """Never the same look twice in a row: your pick for this ad > Claude's suggestion > a fresh one at random."""
    from engine import render
    allowed = [t for t in (s.get('templates') or render.TEMPLATES) if t in render.TEMPLATES] or render.TEMPLATES
    if m.get('template_pick') in render.TEMPLATES: return m['template_pick']
    st = store.state(); recent = st.get('recent_templates', [])[-2:]
    fresh = [t for t in allowed if t not in recent] or allowed
    want = script.get('template')
    if m['product'].get('regular_price') and 'sale' in fresh and random.random() < .6: want = 'sale'
    if len(m['product'].get('images') or []) < 2 and want == 'gallery' and random.random() < .5: want = None
    tpl = want if want in fresh else random.choice(fresh)
    st['recent_templates'] = (st.get('recent_templates', []) + [tpl])[-6:]; store.save_state(st)
    return tpl


def remix(aid, track=''):
    """Change only the music (or effects level) of a finished ad, without drawing it again: about a minute."""
    from engine import render
    s = store.settings(); m = store.meta(aid)
    d = os.path.dirname(store.media_path(aid, 'ad.mp4'))
    vo, fx, video = os.path.join(d, 'vo.m4a'), os.path.join(d, 'fx.m4a'), os.path.join(d, 'ad.mp4')
    if not (os.path.exists(vo) and os.path.exists(fx)):
        m['music'] = track or None; store.save_meta(aid, m); return make(aid)     # older ad: draw it again
    choice = store.pick_music(s, track or 'none')
    import tempfile
    work = tempfile.mkdtemp()
    scenes = m.get('scenes') or {'price': [max(0, float(m.get('total') or 15) - 7), 3]}
    music_file, used = render.make_music(choice, scenes, float(m.get('total') or 15), work, s, (m.get('script') or {}).get('music', ''), seed=random.randint(1, 10**6))
    audio = os.path.join(d, 'mix.m4a')
    render.final_mix(vo, fx if s.get('sfx', True) else None, music_file, float(m.get('total') or 15), audio, float(s.get('music_volume', 0.22)), m.get('voice_percent',100))
    render.save_music(music_file, d, float(m['total']))
    render.remux(video, audio, video); os.remove(audio)
    m = store.meta(aid); m.update(music=track or 'none', music_used=used, music_stem=True, mix_volume=s.get('music_volume', .22), version=m.get('version', 0) + 1)
    if s.get('require_video_approval') and not m.get('published'):
        m.update(approved=False, status='ready')
        m.pop('approved_version', None)
    if m.get('status') == 'failed' and m.get('failed_action') == 'remix': m['status'] = 'ready'
    store.save_meta(aid, m); store.media_commit()
    notify('تم تغيير الموسيقى ✓', m['product']['name'][:60], click=link(aid), tags='musical_note')


def voice_level(aid, arg=''):
    """Mix from the original voice stem each time; never regenerate speech or frames."""
    import tempfile
    from engine import render
    m = store.meta(aid)
    data = json.loads(arg)
    level = data.get('percent')
    if type(level) is not int or not 50 <= level <= 250:
        raise ValueError('اختر مستوى بين ٥٠٪ و٢٥٠٪')
    if (m.get('status') not in ('ready','approved') or m.get('published') or m.get('bp_job')
            or m.get('deleted') or m.get('version') != data.get('version')):
        raise RuntimeError('تغيّرت النسخة أو لم تعد متاحة للتعديل')
    if m.get('voice_percent',100) == level: return
    video = store.media_path(aid,'ad.mp4')
    folder = os.path.dirname(video)
    vo, fx, music = [os.path.join(folder, k+'.m4a') for k in ('vo','fx','music')]
    if not all(os.path.isfile(p) for p in (video,vo,fx)) or (m.get('music_used') and not os.path.isfile(music)):
        raise RuntimeError('مسارات الصوت الأصلية غير مكتملة. لم يتم تغيير الفيديو.')
    progress.phase('mix')
    with tempfile.TemporaryDirectory() as tmp:
        audio = render.final_mix(vo,fx,music if m.get('music_used') else None,float(m['total']),
                                 os.path.join(tmp,'mix.m4a'),float(m.get('mix_volume',.22)),level)
        render.remux(video,audio,video)
    m.update(voice_percent=level,version=m.get('version',0)+1,approved=False,status='ready')
    m.pop('approved_version',None)
    store.save_meta(aid,m)
    store.media_commit()
    notify('تعدّل مستوى المتحدثة', 'راجع الفيديو ووافق على النسخة الجديدة قبل النشر.',click=link(aid))


def revoice(aid, arg=''):
    """Replace narration on the existing timeline, without touching the video stream."""
    import tempfile
    from engine import render, voice
    m, s = store.meta(aid), store.settings()
    if m.get('status') not in ('ready', 'approved') or not m.get('scenes'):
        raise RuntimeError('الإعلان غير جاهز لتعديل الصوت')
    data = json.loads(arg or '{}')
    if data.get('version') != m.get('version'):
        raise RuntimeError('تغيّرت النسخة، افتح الإعلان مجددًا')
    lines = dict(m['script']['vo'])
    for key, value in data.get('lines', {}).items():
        if key not in render.ORDER or not value.strip() or len(value) > 1000:
            raise ValueError('راجع نص التعليق')
        lines[key] = value.strip()
    video = store.media_path(aid, 'ad.mp4')
    folder = os.path.dirname(video)
    fx, music = [os.path.join(folder, k + '.m4a') for k in ('fx', 'music')]
    if not os.path.exists(video) or not os.path.exists(fx):
        raise RuntimeError('ملفات الفيديو أو المؤثرات غير متوفرة')
    if m.get('music_used') and not os.path.isfile(music) and not data.get('allowSilentMusic'):
        raise RuntimeError('لا يتوفر مسار موسيقى منفصل لهذا الإعلان')
    rng = random.Random(m['seed'])
    pick = voice.choose(s, rng)
    provider = m.get('voice')
    if provider:
        s['voice_provider'] = 'elevenlabs' if provider == 'eleven' else provider
        pick[provider] = (m.get('speaker') or {}).get('id') or pick.get(provider)
    pick['speed'] = m.get('speech_speed') or pick['speed']
    total = float(m['total'])
    with tempfile.TemporaryDirectory() as work:
        progress.phase('voice')
        clips = {}
        for key in render.ORDER:
            if not lines.get(key): continue
            path = os.path.join(work, key + '.mp3')
            used = voice.speak(lines[key], path, s, voice.line_voice(pick, rng))
            if not used or (provider and used != provider):
                raise RuntimeError('تعذر استخدام نفس المعلق. تم الاحتفاظ بالتسجيل السابق')
            start, length = m['scenes'][key]
            room = min(length, total-start) - (.25 if key == 'hook' else .12) - .05
            duration = voice.duration(path)
            if room <= 0 or duration > room * 1.35:
                raise RuntimeError('اختصر نص هذا المشهد ليتوافق مع مدته: ' + lines[key][:50])
            if duration > room:
                fitted = path + '.wav'
                subprocess.run(['ffmpeg','-loglevel','error','-i',path,'-af',f'atempo={duration/room:.5f}',fitted], check=True)
                path = fitted
            clips[key] = path
        if not clips: raise RuntimeError('لا يوجد تعليق صوتي')
        progress.phase('mix')
        vo = render.voice_track(m['scenes'], clips, total, os.path.join(work, 'vo.wav'))
        audio = render.final_mix(vo, fx, music, total, os.path.join(work, 'mix.m4a'), float(m.get('mix_volume', s.get('music_volume', .22))), m.get('voice_percent',100))
        subprocess.run(['ffmpeg','-y','-loglevel','error','-i',vo,'-c:a','aac','-b:a','192k',os.path.join(folder,'vo.m4a')], check=True)
        render.remux(video, audio, video)
    store.media_commit()
    m['script']['vo'] = lines
    if not os.path.exists(music): m['music_used'] = None
    m.update(version=m.get('version',0)+1, approved=False, status='ready', voice=used, speaker=voice.voice_label(s,pick,used))
    store.save_meta(aid,m)
    notify('تم تحديث التعليق الصوتي', m['product']['name'][:60], click=link(aid), tags='microphone')


def redo(aid, note=''):
    """note may start with 'template=NAME' (picked in the app) — the rest is your note to the writer."""
    m = store.meta(aid); m['approved'] = False
    m.pop('force_parts', None)
    note = parse_pins(m, note)
    store.save_meta(aid, m)
    return make(aid, note)


def reschedule(*_):
    from engine.tick import stale_slots
    s,st,q=store.settings(),store.state(),store.queue()
    moved=[]
    for key,aid in stale_slots(s,st):
        m=store.meta(aid)
        m.pop('slot',None)
        store.save_meta(aid,m)
        del st['slots'][key]
        st.get('reminded',{}).pop(key,None)
        moved.append(aid)
    if moved:
        q['items']=list(dict.fromkeys(moved+q['items']))
        store.save_queue(q)
        store.save_state(st)


def prepare(key, _arg=''):
    s, st = store.settings(), store.state()
    if st['slots'].get(key): return
    if len(key)==16:
        slot=datetime.datetime.strptime(key,'%Y-%m-%d %H:%M').replace(tzinfo=ZoneInfo(s.get('timezone','Asia/Riyadh')))
        if key[-5:] not in s.get('publish_times',['18:00']) or slot.weekday() not in (s.get('days') or range(7)): return
        if s.get('schedule_since') and slot < datetime.datetime.fromisoformat(s['schedule_since'].replace('Z','+00:00')): return
    q = store.queue(); aid = verified = None
    skipped = set()
    while q['items'] and not aid:                     # links you pasted / products you picked go first
        cand = q['items'].pop(0); m = store.meta(cand)
        if not m or m.get('deleted') or m.get('bp_job'): continue
        if m.get('status') in ('ready', 'approved'):
            aid = cand
        elif m.get('status') in ('new', 'failed'):
            p = m['product']
            if str(p['id']).isdigit():
                verified = catalogue.checked(p, store.catalog())
                if not verified:
                    skipped.add(p['id'])
                    continue
            aid = cand
    store.save_queue(q)
    if not aid:
        p = verified = catalogue.pick(s, skipped)
        if not p:
            notify('لا توجد منتجات متاحة للإعلان', 'راجع توفّر المنتجات والتصنيفات وحدّ المواصفات وفترة عدم التكرار، أو اختر منتجًا يدويًا.', tags='warning', priority='high')
            st['slots'][key] = 'none'; store.save_state(st); return
        aid = new_ad(p, 'catalog')
    m = store.meta(aid); m['slot'] = key; store.save_meta(aid, m)
    st['slots'][key] = aid; store.save_state(st)
    if m.get('status') not in ('ready', 'approved'):
        make(aid, verified=verified)
    elif s.get('require_video_approval') and not m.get('approved'):
        notify('فيديو بانتظار موافقتك', m['product']['name'][:60] + ' · راجعه قبل موعد ' + key[-5:], click=link(aid), tags='eyes')


def publish(aid, key=''):
    from engine import snap
    s = store.settings(); m = store.meta(aid)
    if m.get('deleted') or m.get('published') or m.get('status') in ('published','publishing'): return
    if m.get('status') not in ('ready','approved') and not (m.get('status')=='failed' and m.get('failed_action')=='publish'): return
    from engine import tick
    if s.get('require_video_approval') and not tick.reviewed(m):
        if not key:
            notify('الموافقة مطلوبة', 'افتح الفيديو ووافق على النسخة الحالية قبل النشر.', click=link(aid))
        return
    if key:
        # An Android check and cron may have both queued work before the first finished.
        now = datetime.datetime.now(ZoneInfo(s.get('timezone','Asia/Riyadh')))
        slot = dict(tick.slots(s,now)).get(key)
        if not slot or not tick.can_publish(m,s,store.state(),key,slot,now): return
    video = store.media_path(aid, 'ad.mp4')
    if not os.path.exists(video): raise RuntimeError('ملف الفيديو مفقود، أعد صنع الإعلان')
    m['status'] = 'publishing'; store.save_meta(aid, m)
    progress.phase('publish')
    caption = m.get('caption') or m['product']['name']
    if s.get('snap_provider') == 'bulkpublish':
        from engine import bulkpublish
        res = bulkpublish.publish(video, caption, s, m)
    elif m.get('bp_job'):
        raise RuntimeError('راجع المنشور السابق في BulkPublish قبل تبديل طريقة النشر')
    else:
        res = snap.publish(video, caption, s)
    m = store.meta(aid); m.update(status='published', snap=res, published=store.now_iso()); store.save_meta(aid, m)
    q = store.queue()
    if aid in q['items']:
        q['items'] = [i for i in q['items'] if i != aid]
        store.save_queue(q)
    mark_used(m['product']['id'])
    st = store.state(); st['history'][m['product']['id']] = store.now_iso(); store.save_state(st)
    kind = {'spotlight': 'سبوتلايت', 'story': 'القصة', 'both': 'سبوتلايت والقصة'}[s.get('snap_post', 'spotlight')]
    extra = '\nسبوتلايت يمر بمراجعة سناب قبل ما يظهر للناس.' if 'spotlight_id' in res else ''
    notify('تم نشر الإعلان على سناب شات ✓', f"{m['product']['name'][:60]}\nفي {kind}.{extra}", click=link(aid), tags='white_check_mark')


def remind(aid, key):
    st = store.state(); m = store.meta(aid)
    if m.get('deleted') or m.get('published') or key in st.get('reminded',{}): return
    st.setdefault('reminded', {})[key] = store.now_iso(); store.save_state(st)
    from engine.tick import linked_at
    if not linked_at(st,store.settings()):
        notify('سناب غير مربوط', 'الإعلان جاهز. اربط سناب من الإعدادات ثم افتح الإعلان للنشر اليدوي.', click=link(aid), tags='alarm_clock')
        return
    notify('حان موعد النشر ⏰', f"إعلان {m['product']['name'][:50]} بانتظار موافقتك، ويُنشر فور الموافقة خلال ٣ ساعات.",
           click=link(aid), tags='alarm_clock', priority='high', actions=[('راجع ووافق', link(aid))] if APP else None)


def expire(aid, key):
    st = store.state()
    if st['slots'].get(key) != aid or store.meta(aid).get('published'): return
    st['slots'][key] = 'missed'; store.save_state(st)   # this time is over
    m = store.meta(aid)
    q = store.queue()
    if aid not in q['items']: q['items'].insert(0, aid)   # first in line for the next slot, ready to go
    m['status'] = 'ready'; m.pop('slot', None); store.save_meta(aid, m); store.save_queue(q)
    notify('فات موعد الإعلان', 'لم تتم الموافقة عليه، وأُعيد إلى مقدمة القائمة للموعد القادم.', tags='hourglass')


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
    st2 = store.state()
    if provider == 'snap' and not (st2.get('connected') or {}).get('snap'):
        path = os.path.join(store.DATA, 'settings.json')
        config = store.load(path, {})
        if config.pop('auto_on_snap_link', True) and not config.get('require_video_approval'):
            config['mode'] = 'auto'
        else:
            config.update(mode='approve', if_no_review='skip')
        store.save(path,config)
    st2.setdefault('connected', {})[provider] = store.now_iso()
    store.save_state(st2)
    if provider == 'salla':   # bring in categories and products right away
        try: sync(); notify('تم ربط سلة ✓', 'اكتمل الربط وجُلبت تصنيفاتك ومنتجاتك. اختر التصنيفات من صفحة المنتجات.', tags='link'); return
        except Exception as e: print('first sync failed:', e)
    notify(f'تم ربط {ar} ✓', 'اكتمل الربط.' + (' اضغط «تحديث من سلة» في صفحة المنتجات.' if provider == 'salla' else ''), tags='link')


def push_test(*_):
    notify('إشعار تجريبي ✓', 'الإشعارات تعمل على جهازك، وستصلك هنا تنبيهات الإعلانات الجاهزة وعمليات النشر.')


def bp_check(*args):
    from engine import bulkpublish
    bulkpublish.check()
    notify('تم فحص BulkPublish','اختر قناة سناب من الإعدادات واحفظ طريقة النشر.')


ACTIONS = {'reschedule': reschedule, 'voice_level': voice_level, 'bp_check': bp_check, 'revoice': revoice, 'voices': voices, 'add_text': add_text, 'diag': diag, 'lib_index': lib_index, 'remix': remix, 'oauth': oauth, 'push_setup': push_setup, 'push_test': push_test, 'sync': sync, 'make_product': make_product, 'add_url': add_url, 'make': lambda i, a: make(i, a), 'redo': lambda i, a: redo(i, a),
           'prepare': prepare, 'publish': publish, 'remind': remind, 'expire': expire}


def main():
    action, aid, arg = (sys.argv[1:] + ['', '', ''])[:3]
    if action in ('voice_level', 'revoice', 'make', 'redo', 'prepare', 'add_url', 'add_text', 'make_product', 'publish', 'remix', 'sync'): progress.start()
    try:
        ACTIONS[action](aid, arg)
        progress.stop(False)
    except Exception as e:
        progress.stop(True)
        traceback.print_exc()
        msg = str(e)[:400]
        if action == 'publish' and store.meta(aid).get('published'):
            notify('تم إرسال الإعلان إلى سناب', 'تعذر تحديث بعض بيانات المتابعة. لا تُعد الإرسال.', click=link(aid), tags='warning')
            sys.exit(1)
        if action not in ('revoice','voice_level') and aid and store.meta(aid):
            m = store.meta(aid)
            if action=='publish':
                m['publish_blocked']=any(code in msg for code in ('BulkPublish (403)','BulkPublish (429)','BulkPublish (401)'))
            m.update(status='failed', error=msg, failed_action=action, retries=m.get('retries', 0) + (1 if action == 'publish' else 0))
            store.save_meta(aid, m)
        notify('حدث خطأ في المصباح إعلانات', f'{action}: {msg}', click=link(aid) if aid else None, tags='x', priority='high')
        sys.exit(1)


if __name__ == '__main__':
    main()
