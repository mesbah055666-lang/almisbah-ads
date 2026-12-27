"""Application counters, never store prompts, generated text or credentials."""
import datetime
import os
from zoneinfo import ZoneInfo
from engine import store


def add(**counts):
    try:
        day = datetime.datetime.now(ZoneInfo('Asia/Riyadh')).date().isoformat()
        path = os.path.join(store.DATA,'usage.json')
        data = store.load(path,{})
        data.setdefault('since',day)
        buckets = data.setdefault('days',{})
        row = buckets.setdefault(day,{})
        for key,value in counts.items():
            row[key] = row.get(key,0) + max(0,int(value or 0))
        data['updated'] = store.now_iso()
        store.save(path,data)
    except (OSError,TypeError,ValueError):
        print('Could not update usage totals')


def claude(response):
    u = response.get('usage') or {}
    if u:
        add(claude_calls=1,inputs=u.get('input_tokens'),outputs=u.get('output_tokens'),
            cached=u.get('cache_read_input_tokens'),cache_writes=u.get('cache_creation_input_tokens'))


def eleven(response, chars=0, music_ms=0):
    counts = {'music_ms':music_ms,'music_calls':1} if music_ms else {'chars':chars,'voice_calls':1}
    cost = response.headers.get('character-cost','')
    if str(cost).isdigit():
        counts.update(credits=int(cost),metered_calls=1)
    add(**counts)
