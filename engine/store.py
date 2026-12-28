"""Data kept in the repo: settings, catalog, queue, ads, state. Videos live on the 'media' branch.
Standard library only, so the scheduler can import it without installing anything."""
import datetime, json, os, shutil, subprocess, uuid

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
DATA = os.path.join(ROOT, 'data')
MEDIA = os.path.join(ROOT, '.media')

DEFAULT_SETTINGS = {
    "brand": "متجر المصباح الأزرق",
    "store_url": "bluem.co",
    "timezone": "Asia/Riyadh",
    "publish_times": ["18:00"],          # one ad per time, every day
    "days": [0, 1, 2, 3, 4, 5, 6],        # 0 = Monday … 6 = Sunday
    "prep_hours": 3,                      # start making the ad this many hours before its time
    "mode": "approve",                    # approve | auto
    "if_no_review": "skip",               # when mode=approve and nothing approved by the time: skip | auto
    "snap_post": "spotlight",             # spotlight | story | both
    "spotlight_locale": "ar_SA",
    "categories": [],                     # Salla category ids to advertise
    "min_salla_specs": 0,
    "order": "rotate",                    # rotate | random
    "repeat_after_days": 30,              # don't advertise the same product again before this
    "skip_out_of_stock": True,
    "llm_provider": "claude",             # claude | none
    "claude_model": "claude-haiku-5-5",
    "voice_provider": "elevenlabs",       # elevenlabs | lahajati | edge | none
    "frame_originals": False,
    "eleven_rotation_ids": [],
    "eleven_voice_id": "",
    "eleven_voice_ids": [],               # more voices: the app rotates between them
    "lahajati_voice_ids": [],
    "edge_voices": ["ar-SA-HamedNeural", "ar-SA-ZariyahNeural", "ar-AE-HamdanNeural", "ar-AE-FatimaNeural", "ar-KW-FahedNeural", "ar-KW-NouraNeural"],
    "sfx_pack": "random",                 # random | punchy | soft | cinematic | retro
    "eleven_model": "eleven_multilingual_v2",
    "lahajati_voice_id": "",
    "lahajati_dialect_id": "",
    "lahajati_performance_id": "",
    "edge_voice": "ar-SA-HamedNeural",
    "tamara": True,                       # mention installments (all products)
    "tamara_categories": [],              # Salla categories whose products are always sold with Tamara
    "delivery_note": "",                  # e.g. "توصيل داخل ضباء"
    "cta": "اطلبه الآن",
    "accent": "#3120ff",
    "accent2": "#4fe3ff",
    "sfx": True,                          # sound effects on every ad
    "sfx_level": "normal",               # light | normal | strong
    "music_mode": "auto",                # auto | ai | beat | random | fixed | none
    "music_track": "",
    "music_volume": 0.22,
    "show_logo": True,
    "collections": [], "collections_off": [], "fontsets_off": [], "fontsets_use": True, "logos": [], "logo_positions": ["tr"], "logo_size": "m", "logo_style": "auto", "pace": "auto", "voice_rotate": False, "speech_speed": 1.25, "pace_vary": False,
    "compose_mode": "editions", "mix_rate": 0.45, "industry": "auto", "palette_mode": "collection", "legacy_share": 0.1, "ai_compose": True, "text_unity": 0.5, "lib_disabled": [],   # creative library (library/)
    "templates": ["impact", "studio", "neon", "sale", "magazine", "gallery"],   # which looks the app may use
    "transitions": True,                 # a different transition at every cut
    "hashtags": ["#المصباح_الأزرق", "#عروض"],
    "salla_client_id": "",
    "snap_client_id": "",
    "snap_profile_id": "",
}


def _p(*a): return os.path.join(DATA, *a)


def load(path, default=None):
    try:
        with open(path, encoding='utf-8') as f: return json.load(f)
    except Exception:
        return default


def save(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f: json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def settings():
    s = dict(DEFAULT_SETTINGS); s.update(load(_p('settings.json'), {}) or {})
    if s.get('require_video_approval'):
        s.update(mode='approve', if_no_review='skip')
    return s


def queue():
    q = load(_p('queue.json'), None) or {}
    q.setdefault('items', []); return q          # ad ids waiting in line (made from pasted links or picked by hand)


def save_queue(q): save(_p('queue.json'), q)


def catalog():
    c = load(_p('catalog.json'), None) or {}
    c.setdefault('categories', []); c.setdefault('products', {}); return c


def save_catalog(c):
    from engine import mobile
    save(_p('catalog.json'), c)
    mobile.build(c)


def state():
    s = load(_p('state.json'), {}) or {}
    s.setdefault('slots', {}); s.setdefault('history', {}); return s


def save_state(s): save(_p('state.json'), s)


MUSIC = os.path.join(DATA, 'music')


def music_tracks():
    return sorted(f for f in os.listdir(MUSIC) if f.lower().endswith(('.mp3', '.m4a', '.wav', '.aac', '.ogg'))) if os.path.isdir(MUSIC) else []


def pick_music(s, wanted=None):
    """Returns a file path, or 'ai' (ElevenLabs makes a track for this ad), 'beat' (free beat made by the code), or None.
    wanted: a file name, 'ai', 'beat', 'none', or None (follow the settings)."""
    import random
    tracks = music_tracks()
    if wanted == 'none': return None
    if wanted in ('ai', 'beat'): return wanted
    if wanted and wanted in tracks: return os.path.join(MUSIC, wanted)
    mode = s.get('music_mode', 'auto')
    if mode == 'none': return None
    if mode == 'fixed' and s.get('music_track') in tracks: return os.path.join(MUSIC, s['music_track'])
    if mode in ('random', 'fixed') and tracks: return os.path.join(MUSIC, random.choice(tracks))
    if mode == 'ai' or (mode == 'auto' and os.environ.get('ELEVEN_API_KEY')): return 'ai'
    return 'beat'


def ad_dir(aid): return _p('ads', aid)


def meta(aid): return load(os.path.join(ad_dir(aid), 'meta.json'), {}) or {}


def save_meta(aid, m):
    m['updated'] = now_iso(); save(os.path.join(ad_dir(aid), 'meta.json'), m)


def all_ads():
    d = _p('ads')
    return sorted(os.listdir(d)) if os.path.isdir(d) else []


def new_id(): return datetime.datetime.utcnow().strftime('%Y%m%d') + '-' + uuid.uuid4().hex[:6]


def now_iso(): return datetime.datetime.utcnow().replace(microsecond=0).isoformat() + 'Z'


def log(aid, msg):
    m = meta(aid); m.setdefault('log', []).append({'t': now_iso(), 'msg': msg}); m['log'] = m['log'][-30:]; save_meta(aid, m)


# ---------------------------------------------------------------- media branch (big files, history squashed)
def _git(*args, cwd=ROOT, check=True):
    return subprocess.run(['git'] + list(args), cwd=cwd, check=check, capture_output=True, text=True)


def media_open():
    if os.path.exists(os.path.join(MEDIA, '.git')): return MEDIA
    if os.environ.get('MISBAH_LOCAL'):          # local test: a plain folder
        os.makedirs(MEDIA, exist_ok=True); open(os.path.join(MEDIA, '.git'), 'w').close(); return MEDIA
    os.makedirs(MEDIA, exist_ok=True)
    r = _git('ls-remote', '--heads', 'origin', 'media', check=False)
    if r.returncode == 0 and r.stdout.strip():
        _git('fetch', '--depth', '1', 'origin', 'media')
        _git('worktree', 'add', '-f', '--detach', MEDIA, 'FETCH_HEAD')
    else:
        _git('worktree', 'add', '-f', '--detach', MEDIA)
        _git('checkout', '--orphan', 'media-tmp', cwd=MEDIA)
        _git('rm', '-rf', '--quiet', '.', cwd=MEDIA, check=False)
    return MEDIA


def media_path(aid, name):
    media_open(); d = os.path.join(MEDIA, aid); os.makedirs(d, exist_ok=True); return os.path.join(d, name)


def media_commit(keep=30):
    if os.environ.get('MISBAH_LOCAL') or not os.path.isdir(MEDIA): return
    try:
        from engine import progress; progress.phase('save')
    except Exception: pass
    dirs = sorted([d for d in os.listdir(MEDIA) if not d.startswith('.')])
    for d in dirs[:-keep]:
        shutil.rmtree(os.path.join(MEDIA, d), ignore_errors=True)
    for root, _, files in os.walk(MEDIA):                 # GitHub refuses files over 100 MB: shrink any big video first
        for f in files:
            fp = os.path.join(root, f)
            if f.endswith('.mp4') and os.path.getsize(fp) > 90 * 1024 * 1024:
                tmp = fp + '.small.mp4'
                subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-i', fp, '-c:v', 'libx264', '-preset', 'veryfast', '-b:v', '6M', '-maxrate', '7M', '-bufsize', '14M',
                                '-c:a', 'copy', '-movflags', '+faststart', tmp], check=False)
                if os.path.exists(tmp) and os.path.getsize(tmp) > 0: os.replace(tmp, fp)
    _git('checkout', '--orphan', 'media-new', cwd=MEDIA, check=False)
    _git('add', '-A', '.', cwd=MEDIA)
    _git('-c', 'user.name=misbah-bot', '-c', 'user.email=bot@users.noreply.github.com', 'commit', '-q', '-m', 'media', '--allow-empty', cwd=MEDIA)
    _git('push', '-f', 'origin', 'HEAD:refs/heads/media', cwd=MEDIA)
