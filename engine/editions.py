"""Stable edition numbers, without storing millions of near-identical files."""
from engine import library

# 240 storyboards × 25 transition sequences × 25 motion pairs × 10 visual treatments.
COUNT = 1_500_000
TEXT = ('fade', 'rise', 'mask-up', 'atlas-4', 'blur')
CUTS = (
    (0, 3, 9, 5), (6, 1, 7, 2), (11, 4, 10, 3), (2, 5, 8, 0), (7, 9, 6, 4),
)


def digits(number):
    if not 1 <= number <= COUNT:
        raise ValueError('رقم التصميم خارج النطاق')
    rest, board = divmod(number - 1, 240)
    rest, art = divmod(rest, 10)
    cut, motion = divmod(rest, 25)
    return board, art, cut, motion


def board_id(board):
    return f'ad-atlas-{board // 10 + 1:02}-{board % 10 + 1:02}'


def visual_ids(board, art, cut, motion):
    # Extra positions retain the original Atlas and gallery layouts.
    return ((board + 3*motion + art) % 18, (board//3 + art + 3*cut) % 10,
            (board//5 + cut + motion) % 8)


def choose(industry, st, settings, rng):
    disabled = set(settings.get('lib_disabled', []))
    boards = [b for b in range(240) if board_id(b) not in disabled and library.get(board_id(b))]
    fresh = [b for b in boards if board_id(b) not in st.get('recent_ads', [])] or boards
    matches = [b for b in fresh if industry in library.get(board_id(b)).get('industry', [])]
    if not fresh:
        return None
    last = [digits(n) for n in st.get('recent_editions', [])]
    def rotate(column, size):
        used = {entry[column] for entry in last[-(size-1):]}
        return rng.choice([x for x in range(size) if x not in used])
    art, motion, cut = rotate(1,10), rotate(3,25), rotate(2,25)
    previous = [visual_ids(*x) for x in last[-8:]]
    def variety(b):
        now = visual_ids(b, art, cut, motion)
        return sum(weight * (len(previous)-age) for age, old in enumerate(reversed(previous))
                   for k, weight in enumerate((5,3,2)) if now[k] == old[k])
    pool = matches or fresh
    best = min(map(variety, pool))
    board = rng.choice([b for b in pool if variety(b) == best])
    return 1 + board + 240 * (art + 10 * (motion + 25 * cut))


def build(number, settings, text_ad=False):
    from engine.compose import _from_ad
    board, art, cut, motion = digits(number)
    base = library.get(board_id(board))
    rec = _from_ad(base)
    color = library.get(f'col-atlas-{(board*13 + art*7)%80+1:02}')
    disabled = set(settings.get('collections_off', [])) | set(settings.get('lib_disabled', []))
    allowed = settings.get('collections') or []
    if not color or color['id'] in disabled or (allowed and color['id'] not in allowed):
        options = [x for x in library.of('collection') if x['id'] not in disabled
                   and (not allowed or x['id'] in allowed) and x.get('colors', {}).get('bg')]
        color = options[board % len(options)] if options else None
    if color:
        rec.update(collection=color['id'], palette=dict(color['colors'], fixed=True))
    # Keep headline and body faces reproducible even when an editor disables a set.
    off = set(settings.get('fontsets_off') or []) | disabled
    available = [s for s in library.of('fontset') if s['id'] not in off]
    if any(item['id'] in off and item.get('fonts') == rec['fonts'] for item in library.of('fontset')) and available:
        rec['fonts'] = dict(available[board % len(available)]['fonts'])
    rec.update(mode='editions', edition=number, calm=True, bg=f'bg-palette-atlas-{art}')
    rec['transitions'] = [f'tr-silk-{(n + cut%5)%12:02}' for n in CUTS[cut//5]]
    for scene in rec['scenes'].values():
        scene.update(text_fx='tx-'+TEXT[motion//5], product_fx='pr-silk-'+str(motion%5))
    if art < 5:
        hero = rec['scenes']['hero']
        hero['scene'] = 'sc-hero-gallery-' + str(art)
    if not text_ad:
        for role, idx in zip(('hero','hook','specs'), visual_ids(board, art, cut, motion)):
            scene = f'sc-visual-{role}-{idx}'
            if scene not in disabled and library.get(scene):
                rec['scenes'][role]['scene'] = scene
    if text_ad:
        rec['scenes']['price']['scene'] = 'sc-price-message'
    return rec, None, f'تصميم رقم {number:,}'
