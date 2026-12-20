"""AI voice-over: ElevenLabs, Lahajati (لهجاتي), or free Edge voices. One clip per scene, so pictures follow the voice."""
import asyncio, os, subprocess, time
import requests


def duration(path):
    r = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', path], capture_output=True, text=True)
    try: return float(r.stdout.strip())
    except ValueError: return 0.0


def _eleven(text, out, s):
    key = os.environ.get('ELEVEN_API_KEY', '').strip()
    vid = (s.get('eleven_voice_id') or '').strip()
    if not key or not vid: raise RuntimeError('ElevenLabs: أضف ELEVEN_API_KEY في الأسرار، واختر الصوت (Voice ID) من الإعدادات')
    for attempt in range(4):
        r = requests.post(f'https://api.elevenlabs.io/v1/text-to-speech/{vid}?output_format=mp3_44100_128', timeout=120,
                          headers={'xi-api-key': key, 'Content-Type': 'application/json', 'Accept': 'audio/mpeg'},
                          json={'text': text, 'model_id': s.get('eleven_model') or 'eleven_multilingual_v2', 'language_code': 'ar',
                                'voice_settings': {'stability': 0.4, 'similarity_boost': 0.8, 'style': 0.45, 'use_speaker_boost': True}})
        if r.status_code in (429, 500, 503): time.sleep(8 * (attempt + 1)); continue
        if r.status_code == 400 and 'language_code' in r.text:     # older models don't take language_code
            r = requests.post(f'https://api.elevenlabs.io/v1/text-to-speech/{vid}', timeout=120,
                              headers={'xi-api-key': key, 'Content-Type': 'application/json'},
                              json={'text': text, 'model_id': s.get('eleven_model') or 'eleven_multilingual_v2'})
        r.raise_for_status(); break
    open(out, 'wb').write(r.content)


def _lahajati(text, out, s):
    key = os.environ.get('LAHAJATI_API_KEY', '').strip()
    vid = (s.get('lahajati_voice_id') or '').strip()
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


def _edge(text, out, s):
    import edge_tts
    asyncio.run(edge_tts.Communicate(text, s.get('edge_voice') or 'ar-SA-HamedNeural', rate='+12%').save(out))


def speak(text, out, s):
    """Write an mp3 for one line. Falls back to the free voice if the paid one fails, so the ad is never silent by accident."""
    prov = s.get('voice_provider', 'elevenlabs')
    order = {'elevenlabs': [_eleven, _edge], 'lahajati': [_lahajati, _edge], 'edge': [_edge]}.get(prov, [])
    err = None
    for fn in order:
        try:
            fn(text, out, s)
            if duration(out) > 0.2: return fn.__name__.strip('_')
        except Exception as e:
            err = e; print('voice', fn.__name__, 'failed:', e)
    if order: raise RuntimeError(f'ما قدرت أسجّل الصوت: {err}')
    return None


def silence(out, secs):
    subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-f', 'lavfi', '-i', 'anullsrc=r=44100:cl=stereo', '-t', f'{secs:.3f}', '-q:a', '4', out], check=True)
