"""Scheduler, run by GitHub every few minutes. Standard library only (starts in seconds).
Decides one action for the heavy job and prints it as GitHub Actions outputs."""
import datetime, os, sys
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from engine import store  # noqa: E402

GRACE = datetime.timedelta(hours=3)      # an ad approved late still goes out within this window


def slots(s, now):
    """Yesterday's, today's and tomorrow's publish slots as (key, datetime)."""
    out = []
    for back in (1, 0, -1):
        d = (now - datetime.timedelta(days=back)).date()
        if d.weekday() not in (s.get('days') or list(range(7))): continue
        for hm in sorted(set(s.get('publish_times') or ['18:00'])):
            hh, mm = map(int, str(hm).split(':')[:2])
            dt = datetime.datetime(d.year, d.month, d.day, hh, mm, tzinfo=now.tzinfo)
            out.append((dt.strftime('%Y-%m-%d %H:%M'), dt))
    return out


def reviewed(m):
    return (m.get('approved') is True and m.get('version') is not None
            and m.get('approved_version') == m['version'])


def allowed(m, s, now, slot):
    if s.get('require_video_approval'): return reviewed(m)
    if m.get('approved'): return True
    if s.get('mode') == 'auto': return True
    return s.get('if_no_review') == 'auto' and now >= slot


def linked_at(st, s):
    conn = st.get('connected') or {}
    if s.get('snap_provider') == 'bulkpublish':
        if str(s.get('bp_channel')) not in st.get('bp_channels',{}): return None
        return max(conn['bulkpublish'], s.get('bp_since') or '') if conn.get('bulkpublish') else None
    return conn.get('snap')


def linked_for_slot(st, slot, s):
    linked = linked_at(st, s)
    if not linked: return False
    # Linking at night must not send an earlier missed ad.
    return datetime.datetime.fromisoformat(linked.replace('Z','+00:00')) <= slot


def can_publish(m, s, st, key, slot, now):
    return (not s.get('paused') and not m.get('deleted') and
            st['slots'].get(key) == m.get('id') and m.get('slot') == key and
            slot <= now < slot + GRACE and linked_for_slot(st, slot, s) and
            allowed(m, s, now, slot))


def stale_slots(s, st):
    """Only unposted, unsubmitted ads can move when a schedule changes."""
    for key, aid in sorted(st['slots'].items()):
        if not aid or aid in ('missed','none'): continue
        when = datetime.datetime.strptime(key,'%Y-%m-%d %H:%M')
        if (when.weekday() in (s.get('days') or range(7)) and
                key[-5:] in (s.get('publish_times') or ['18:00'])): continue
        m=store.meta(aid)
        if (m.get('slot')==key and m.get('status') in ('approved','ready')
                and not m.get('deleted') and not m.get('published') and not m.get('bp_job')):
            yield key,aid


def decide(now=None):
    s, st = store.settings(), store.state()
    tz = ZoneInfo(s.get('timezone', 'Asia/Riyadh'))
    now = now or datetime.datetime.now(tz)
    prep = datetime.timedelta(hours=min(12, max(0.5, float(s.get('prep_hours', 3)))))
    if os.path.exists(os.path.join(store.DATA, 'diag_request.json')): return 'diag', '', ''
    if s.get('paused'): return '', '', ''
    if any(stale_slots(s, st)): return 'reschedule', '', ''
    for key, slot in slots(s, now):
        aid = st['slots'].get(key)
        if not aid:
            if s.get('schedule_since') and slot < datetime.datetime.fromisoformat(s['schedule_since'].replace('Z','+00:00')):
                continue
            if slot - prep <= now < slot + datetime.timedelta(minutes=45):
                return 'prepare', key, ''
            continue
        m = store.meta(aid); status = m.get('status')
        if m.get('deleted') or status in ('published', 'skipped'): continue
        if status in ('ready', 'approved') and now >= slot:
            if can_publish(m,s,st,key,slot,now):
                return 'publish', aid, key
            if now >= slot + GRACE:
                return 'expire', aid, key
            if key not in (st.get('reminded') or {}):
                return 'remind', aid, key
        if status == 'failed' and m.get('failed_action') == 'publish' and not m.get('publish_blocked') and m.get('retries', 0) < 2 and can_publish(m,s,st,key,slot,now):
            return 'publish', aid, key
    return '', '', ''


if __name__ == '__main__':
    a, i, g = decide()
    print('decided:', a or 'nothing', i)
    out = os.environ.get('GITHUB_OUTPUT')
    if out:
        with open(out, 'a') as f: f.write(f'action={a}\nid={i}\narg={g}\n')
