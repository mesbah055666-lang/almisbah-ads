"""Scheduler, run by GitHub every few minutes. Standard library only (starts in seconds).
Decides one action for the heavy job and prints it as GitHub Actions outputs."""
import datetime, os, sys
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from engine import store  # noqa: E402

GRACE = datetime.timedelta(hours=3)      # an ad approved late still goes out within this window


def slots(s, now):
    """Today's and yesterday's publish slots as (key, datetime)."""
    out = []
    for back in (1, 0):
        d = (now - datetime.timedelta(days=back)).date()
        if d.weekday() not in (s.get('days') or list(range(7))): continue
        for hm in sorted(set(s.get('publish_times') or ['18:00'])):
            hh, mm = map(int, str(hm).split(':')[:2])
            dt = datetime.datetime(d.year, d.month, d.day, hh, mm, tzinfo=now.tzinfo)
            out.append((dt.strftime('%Y-%m-%d %H:%M'), dt))
    return out


def allowed(m, s, now, slot):
    if m.get('approved'): return True
    if s.get('mode') == 'auto': return True
    return s.get('if_no_review') == 'auto' and now >= slot


def decide(now=None):
    s, st = store.settings(), store.state()
    tz = ZoneInfo(s.get('timezone', 'Asia/Riyadh'))
    now = now or datetime.datetime.now(tz)
    prep = datetime.timedelta(hours=min(12, max(0.5, float(s.get('prep_hours', 3)))))
    if os.path.exists(os.path.join(store.DATA, 'diag_request.json')): return 'diag', '', ''
    if s.get('paused'): return '', '', ''
    for key, slot in slots(s, now):
        aid = st['slots'].get(key)
        if not aid:
            if slot - prep <= now < slot + datetime.timedelta(minutes=45):
                return 'prepare', key, ''
            continue
        m = store.meta(aid); status = m.get('status')
        if m.get('deleted') or status in ('published', 'skipped'): continue
        if status in ('ready', 'approved') and now >= slot:
            if allowed(m, s, now, slot) and now < slot + GRACE:
                return 'publish', aid, key
            if not allowed(m, s, now, slot) and key not in (st.get('reminded') or {}):
                return 'remind', aid, key
            if now >= slot + GRACE:
                return 'expire', aid, key
        if status == 'failed' and m.get('failed_action') == 'publish' and m.get('retries', 0) < 2 and now < slot + GRACE:
            return 'publish', aid, key
    return '', '', ''


if __name__ == '__main__':
    a, i, g = decide()
    print('decided:', a or 'nothing', i)
    out = os.environ.get('GITHUB_OUTPUT')
    if out:
        with open(out, 'a') as f: f.write(f'action={a}\nid={i}\narg={g}\n')
