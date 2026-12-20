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
    "order": "rotate",                    # rotate | random
    "repeat_after_days": 30,              # don't advertise the same product again before this
    "skip_out_of_stock": True,
    "llm_provider": "claude",             # claude | none
    "claude_model": "claude-haiku-5-5",
    "voice_provider": "elevenlabs",       # elevenlabs | lahajati | edge | none
    "eleven_voice_id": "",
    "eleven_model": "eleven_multilingual_v2",
    "lahajati_voice_id": "",
    "lahajati_dialect_id": "",
    "lahajati_performance_id": "",
    "edge_voice": "ar-SA-HamedNeural",
    "tamara": True,                       # mention installments
    "delivery_note": "",                  # e.g. "توصيل داخل ضباء"
    "cta": "اطلبه الآن",
    "accent": "#3120ff",
    "accent2": "#4fe3ff",
    "music": False,
    "show_logo": True,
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
    s = dict(DEFAULT_SETTINGS); s.update(load(_p('settings.json'), {}) or {}); return s


def queue():
    q = load(_p('queue.json'), None) or {}
    q.setdefault('items', []); return q          # ad ids waiting in line (made from pasted links or picked by hand)


def save_queue(q): save(_p('queue.json'), q)


def catalog():
    c = load(_p('catalog.json'), None) or {}
    c.setdefault('categories', []); c.setdefault('products', {}); return c


def save_catalog(c): save(_p('catalog.json'), c)


def state():
    s = load(_p('state.json'), {}) or {}
    s.setdefault('slots', {}); s.setdefault('history', {}); return s


def save_state(s): save(_p('state.json'), s)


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
    dirs = sorted([d for d in os.listdir(MEDIA) if not d.startswith('.')])
    for d in dirs[:-keep]:
        shutil.rmtree(os.path.join(MEDIA, d), ignore_errors=True)
    _git('checkout', '--orphan', 'media-new', cwd=MEDIA, check=False)
    _git('add', '-A', '.', cwd=MEDIA)
    _git('-c', 'user.name=misbah-bot', '-c', 'user.email=bot@users.noreply.github.com', 'commit', '-q', '-m', 'media', '--allow-empty', cwd=MEDIA)
    _git('push', '-f', 'origin', 'HEAD:refs/heads/media', cwd=MEDIA)
