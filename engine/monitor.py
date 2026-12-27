"""Follow the current schedule, only dispatch work when tick has a decision."""
import datetime as dt
import subprocess
import time
from zoneinfo import ZoneInfo
from engine import store, tick


def delay(s, now, st):
    if s.get('paused'):
        return None
    prep = dt.timedelta(hours=min(12,max(.5,float(s.get('prep_hours',3)))))
    waits = []
    for key, at in tick.slots(s,now):
        seconds = (at-now).total_seconds()
        aid = st['slots'].get(key)
        if not aid and s.get('schedule_since') and at < dt.datetime.fromisoformat(s['schedule_since'].replace('Z','+00:00')):
            continue
        if aid:
            m=store.meta(aid)
            if not m or m.get('deleted') or m.get('status') in ('published','skipped','failed'):
                continue
        if seconds > 0:
            until = seconds if aid else seconds-prep.total_seconds()
            if until <= 3*3600:
                waits.append(max(2,min(180 if seconds>600 else 30,until)))
        elif aid and seconds > -tick.GRACE.total_seconds():
            waits.append(60)
        elif not aid and seconds > -2700:
            waits.append(30)
    return min(waits,default=None)


def command(*args):
    return subprocess.check_output(args,text=True,timeout=45).strip()


def run():
    end=time.monotonic()+345*60
    head=command('git','rev-parse','HEAD')
    sent={}
    while time.monotonic()<end:
        try:
            latest=command('git','ls-remote','origin','refs/heads/main').split()[0]
            if latest!=head:
                command('git','fetch','-q','--depth=1','origin','main')
                command('git','checkout','-q','--detach','FETCH_HEAD')
                head=command('git','rev-parse','HEAD')
            s=store.settings()
            now=dt.datetime.now(ZoneInfo(s.get('timezone','Asia/Riyadh')))
            decision=tick.decide(now)
            wait=delay(s,now,store.state())
            print(now.isoformat(),decision[0] or 'idle','next check',wait)
            if decision[0]:
                if time.monotonic()-sent.get(decision,-1000)>180:
                    active=command('gh','run','list','--workflow','misbah.yml','--limit','12','--json','status','--jq','[.[]|select(.status!="completed")]|length')
                    if active=='0':
                        command('gh','workflow','run','misbah.yml','--ref','main','-f','action=check')
                        sent[decision]=time.monotonic()
                wait=30
            if wait is None:
                return
        except (subprocess.SubprocessError,IndexError):
            wait=30
        time.sleep(min(wait,max(0,end-time.monotonic())))


if __name__=='__main__':
    run()
