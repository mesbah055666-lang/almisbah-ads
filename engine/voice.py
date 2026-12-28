"""AI voice-over: ElevenLabs, Lahajati (لهجاتي), or free Edge voices. One clip per scene, so pictures follow the voice."""
import asyncio, os, subprocess, time
import requests


def duration(path):
    r = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', path], capture_output=True, text=True)
    try: return float(r.stdout.strip())
    except ValueError: return 0.0


def choose(s, rng):
    """Pick this ad's voice and delivery: a different voice from your list (if you added several) and a slightly different speed and energy."""
    def pool(one, many):
        ids = [x.strip() for x in (s.get(many) or []) if x and x.strip()]
        if (s.get(one) or '').strip() and s[one].strip() not in ids: ids.append(s[one].strip())
        return ids
    vary = bool(s.get('pace_vary'))                # off: your fixed speed every time. on: fast / medium / calm per ad
    if vary:
        pace = rng.choices(['fast', 'medium', 'slow'], weights=[45, 40, 15])[0]
        speed = rng.uniform(*PACES[pace]['speed']) * float(s.get('speech_speed') or 1.25) / 1.1
    else:
        pace, speed = 'fixed', float(s.get('speech_speed') or 1.25)
    speed = max(.8, min(1.8, speed))
    rotate = bool(s.get('voice_rotate'))           # off: always your default voice. on: a different one of your list each ad
    one = lambda k, many: (s.get(k) or '').strip() or (pool(k, many) or [''])[0]
    eleven = one('eleven_voice_id', 'eleven_voice_ids')
    if rotate:
        available = list(dict.fromkeys(pool('eleven_voice_id', 'eleven_voice_ids')))
        selected = s.get('eleven_rotation_ids') or available
        candidates = [v for v in available if v in selected] or available
        recent = s.get('_recent_eleven') or []
        fresh = [v for v in candidates if v not in recent]
        if fresh:
            eleven = rng.choice(fresh)
        elif candidates:
            eleven = next(v for v in recent if v in candidates)
    return {'eleven': eleven,
            'lahajati': rng.choice(pool('lahajati_voice_id', 'lahajati_voice_ids') or ['']) if rotate else one('lahajati_voice_id', 'lahajati_voice_ids'),
            'edge': rng.choice(s.get('edge_voices') or ['ar-SA-HamedNeural']) if rotate else (s.get('edge_voice') or 'ar-SA-HamedNeural'),
            'stability': rng.uniform(.3, .55), 'style': rng.uniform(.3, .7), 'speed': speed, 'pace': pace, 'vary': vary}


# speaking pace of a whole ad. ElevenLabs accepts speed 0.7–1.2; the free voice takes a +% rate.
PACES = {'fixed': {'speed': (1, 1), 'pad': (.1, .25), 'min': .72},
         'fast': {'speed': (1.12, 1.2), 'pad': (.12, .3), 'min': .78},
         'medium': {'speed': (1.04, 1.12), 'pad': (.25, .45), 'min': .88},
         'slow': {'speed': (.95, 1.03), 'pad': (.4, .65), 'min': 1.0}}


_NAMES = {}


def voice_label(s, v, used):
    """Who spoke this ad, for the app: the ElevenLabs voice's name (asked once), or the free / Lahajati voice id."""
    if used == 'eleven':
        vid = v.get('eleven') or s.get('eleven_voice_id') or ''
        if vid and vid not in _NAMES:
            try:
                r = requests.get(f'https://api.elevenlabs.io/v1/voices/{vid}', headers={'xi-api-key': os.environ.get('ELEVEN_API_KEY', '')}, timeout=20)
                _NAMES[vid] = r.json().get('name') if r.ok else None
            except Exception: _NAMES[vid] = None
        return {'provider': 'ElevenLabs', 'id': vid, 'name': _NAMES.get(vid) or vid}
    if used == 'lahajati': return {'provider': 'لهجاتي', 'id': v.get('lahajati'), 'name': v.get('lahajati')}
    if used == 'edge': return {'provider': 'المجاني', 'id': v.get('edge'), 'name': v.get('edge')}
    return None


def line_voice(v, rng):
    """This line's delivery. ElevenLabs talks at most at 1.2×, so anything faster is added after with ffmpeg (pitch kept)."""
    x = dict(v); sp = v.get('speed', 1.25)
    if v.get('vary'): sp = max(.8, min(1.8, sp + rng.uniform(-.06, .06)))
    x['speed'] = min(1.2, sp); x['tempo'] = sp / x['speed']
    x['rate'] = f"+{int(round((sp - 1) * 100))}%" if sp >= 1 else f"{int(round((sp - 1) * 100))}%"
    return x


def _eleven(text, out, s, v):
    key = os.environ.get('ELEVEN_API_KEY', '').strip()
    vid = (v.get('eleven') or s.get('eleven_voice_id') or '').strip()
    if not key or not vid: raise RuntimeError('ElevenLabs: أضف ELEVEN_API_KEY في الأسرار، واختر الصوت (Voice ID) من الإعدادات')
    for attempt in range(4):
        r = requests.post(f'https://api.elevenlabs.io/v1/text-to-speech/{vid}?output_format=mp3_44100_128', timeout=120,
                          headers={'xi-api-key': key, 'Content-Type': 'application/json', 'Accept': 'audio/mpeg'},
                          json={'text': text, 'model_id': s.get('eleven_model') or 'eleven_multilingual_v2', 'language_code': 'ar',
                                'voice_settings': {'stability': round(v.get('stability', .4), 2), 'similarity_boost': 0.8, 'style': round(v.get('style', .45), 2),
                                                   'speed': round(v.get('speed', 1.0), 2), 'use_speaker_boost': True}})
        if r.status_code in (429, 500, 503): time.sleep(8 * (attempt + 1)); continue
        if r.status_code == 400 and 'language_code' in r.text:     # older models don't take language_code
            r = requests.post(f'https://api.elevenlabs.io/v1/text-to-speech/{vid}', timeout=120,
                              headers={'xi-api-key': key, 'Content-Type': 'application/json'},
                              json={'text': text, 'model_id': s.get('eleven_model') or 'eleven_multilingual_v2'})
        r.raise_for_status(); break
    r.raise_for_status()
    from engine import usage
    usage.eleven(r,chars=len(text))
    open(out, 'wb').write(r.content)


def _lahajati(text, out, s, v):
    key = os.environ.get('LAHAJATI_API_KEY', '').strip()
    vid = (v.get('lahajati') or s.get('lahajati_voice_id') or '').strip()
    if not key or not vid: raise RuntimeError('لهجاتي: أضف LAHAJATI_API_KEY في الأسرار، واختر الصوت من الإعدادات')
    body = {'text': text, 'id_voice': vid}
    if s.get('lahajati_dialect_id') and s.get('lahajati_performance_id'):
        body.update(input_mode='0', dialect_id=str(s['lahajati_dialect_id']), performance_id=str(s['lahajati_performance_id']))
    else:
        body.update(input_mode='1', custom_prompt_text='صوت معلن سعودي حماسي وواضح، لهجة سعودية بيضاء، إيقاع سريع لإعلان سناب')
    for attempt in range(4):
        r = requests.post('https://lahajati.ai/api/v1/text-to-speech-absolute-control', timeout=120, json=body,
                          headers={'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json', 'Accept': 'audio/mpeg'})
        if r.status_code in (429, 500, 503): time.sleep(8 * (attempt + 1)); continue
        r.raise_for_status(); break
    open(out, 'wb').write(r.content)


def _edge(text, out, s, v):
    import edge_tts
    asyncio.run(edge_tts.Communicate(text, v.get('edge') or s.get('edge_voice') or 'ar-SA-HamedNeural', rate=v.get('rate', '+12%')).save(out))


WARN = []


def _why(e):
    r = getattr(e, 'response', None)
    if r is not None:
        try: body = r.json(); body = body.get('detail', body)
        except Exception: body = r.text[:300]
        return f'HTTP {r.status_code}: {str(body)[:300]}'
    return str(e)[:300]


def _tempo(path, t):
    tmp = path + '.t.mp3'
    chain = ','.join(['atempo=2.0'] * int(t // 2) + [f'atempo={t / 2 ** int(t // 2):.3f}'])
    subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-i', path, '-filter:a', chain, '-q:a', '2', tmp], check=True)
    os.replace(tmp, path)


def speak(text, out, s, v=None):
    """Write an mp3 for one line. Falls back to the free voice if the paid one fails, so the ad is never silent by accident."""
    prov = s.get('voice_provider', 'elevenlabs')
    order = {'elevenlabs': [_eleven, _edge], 'lahajati': [_lahajati, _edge], 'edge': [_edge]}.get(prov, [])
    err = None
    for fn in order:
        try:
            fn(text, out, s, v or {})
            t = (v or {}).get('tempo', 1) if fn is not _edge else 1     # the free voice already took the full speed as its rate
            if fn is _lahajati: t = (v or {}).get('speed', 1) * (v or {}).get('tempo', 1)
            if t and abs(t - 1) > .02: _tempo(out, t)
            if duration(out) > 0.2: return fn.__name__.strip('_')
        except Exception as e:
            err = e; print('voice', fn.__name__, 'failed:', e)
            msg = f"{fn.__name__.strip('_')}: {_why(e)}"
            if msg not in WARN: WARN.append(msg)
    if order: raise RuntimeError(f'ما قدرت أسجّل الصوت: {err}')
    return None


def silence(out, secs):
    subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-f', 'lavfi', '-i', 'anullsrc=r=44100:cl=stereo', '-t', f'{secs:.3f}', '-q:a', '4', out], check=True)
