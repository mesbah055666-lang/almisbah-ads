"""Creative library: everything the composer can use, stored as data under library/ — never as code in the engine.

library/packs/*.json        many items in one file  {"format": "misbah-pack", "name": ..., "items": [...]}
library/items/<type>/*.json one item per file (what the app's studio writes). Same id as a pack item = it replaces it;
                            {"id": ..., "disabled": true} hides it.
library/assets/...          fonts, sounds and pictures that items point to (paths are relative to the repo root)
library/index.json          a light list of every item (no code) for the app. Rebuilt by the `lib_index` action.

Adding a template = adding a file. Thousands are fine: items are only fully read when the engine starts, and the app
reads index.json, then a single item when you open it."""
import glob, json, os, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIB = os.path.join(ROOT, 'library')
TYPES = ['ad', 'idea', 'scene', 'text_fx', 'product_fx', 'transition', 'background', 'frame', 'overlay', 'sound', 'font', 'icon', 'graphic', 'collection', 'fontset', 'logo']
META_KEYS = ['id', 'type', 'name', 'name_en', 'colors', 'fonts', 'suits', 'file', 'tags', 'industry', 'roles', 'desc', 'legacy', 'kind', 'keywords', 'family', 'disabled', 'author', 'updated']
_cache = None


def _read(path):
    try:
        with open(path, encoding='utf-8') as f: return json.load(f)
    except Exception as e:
        print('library: skipped broken file', path, e); return None


def load(force=False):
    """-> {id: item}. Pack items first (sorted by file name), then single item files, which win."""
    global _cache
    if _cache is not None and not force: return _cache
    items, src = {}, {}
    for path in sorted(glob.glob(os.path.join(LIB, 'packs', '*.json'))):
        pk = _read(path) or {}
        for it in (pk.get('items') or []):
            if isinstance(it, dict) and it.get('id') and it.get('type') in TYPES:
                items[it['id']] = it; src[it['id']] = os.path.relpath(path, ROOT)
    for path in sorted(glob.glob(os.path.join(LIB, 'items', '*', '*.json'))):
        it = _read(path)
        if isinstance(it, dict) and it.get('id'):
            if it.get('disabled'): items.pop(it['id'], None); continue
            if it.get('type') not in TYPES: continue
            items[it['id']] = it; src[it['id']] = os.path.relpath(path, ROOT)
    for k, v in items.items(): v['_src'] = src[k]
    _cache = items
    return items


def get(iid):
    return load().get(iid)


def of(kind):
    return [x for x in load().values() if x.get('type') == kind]


def clean(item):
    return {k: v for k, v in item.items() if not k.startswith('_')}


def index_entry(it):
    e = {k: it[k] for k in META_KEYS if k in it}
    e['src'] = it.get('_src', '')
    return e


def rebuild_index(*_):
    items = load(force=True)
    idx = {'version': 1, 'updated': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), 'count': len(items),
           'items': sorted((index_entry(x) for x in items.values()), key=lambda e: (TYPES.index(e['type']), e['id']))}
    with open(os.path.join(LIB, 'index.json'), 'w', encoding='utf-8') as f:
        json.dump(idx, f, ensure_ascii=False, separators=(',', ':'))
    print('library index:', len(items), 'items')
    return idx


def check():
    """Problems an ad template might have (missing parts) — shown by the lib_check action."""
    items = load(); bad = []
    for a in of('ad'):
        if a.get('legacy'): continue
        refs = [a.get('bg'), a.get('frame')] + (a.get('overlays') or []) + (a.get('transitions') or []) + (a.get('sounds') or []) + list((a.get('fonts') or {}).values())
        for role, s in (a.get('scenes') or {}).items(): refs += [s.get('scene'), s.get('text_fx'), s.get('product_fx'), s.get('bg')]
        for r in refs:
            if r and r not in items: bad.append(f"{a['id']}: ما لقيت «{r}»")
    return bad
