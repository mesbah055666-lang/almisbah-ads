import datetime
import json
import os
import tempfile
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo
from engine import main, store, tick


class ScheduleTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        patcher = patch.object(store,'DATA',temp.name)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.s = {'mode':'approve','days':list(range(7)), 'publish_times':['18:00'],'prep_hours':3}
        self.settings = os.path.join(store.DATA,'settings.json')
        store.save(self.settings,self.s)
        self.now = datetime.datetime(2026,12,24,18,5,tzinfo=ZoneInfo('Asia/Riyadh'))
        self.key = '2026-12-24 18:00'
        self.aid = '20261223-aaaaaa'
        self.m = dict(id=self.aid,product=dict(name='Test',id='1'),status='ready',slot=self.key)
        store.save_meta(self.aid,self.m)
        self.st = dict(slots={self.key:self.aid},connected={'snap':'2026-12-20T12:00:00Z'})
        store.save_state(self.st)

    def test_missed_ticks(self):
        store.save_state(dict(slots={}))
        for day,hour,minute in [(22,13,0),(22,20,30),(23,12,31),(23,19,51)]:
            self.assertEqual(tick.decide(self.now.replace(day=day,hour=hour,minute=minute))[0],'')
        self.assertEqual(tick.decide(self.now.replace(hour=15))[0],'prepare')
        store.save(self.settings,dict(self.s,publish_times=['01:00']))
        self.assertEqual(tick.decide(self.now.replace(hour=23))[:2],('prepare','2026-12-25 01:00'))

    def test_approval_and_link_time(self):
        self.assertEqual(tick.decide(self.now)[0],'remind')
        store.save(self.settings,dict(self.s,mode='auto'))
        self.assertEqual(tick.decide(self.now),('publish',self.aid,self.key))
        self.assertEqual(tick.decide(self.now.replace(hour=17))[0],'')
        for linked in [{},{'snap':'2026-12-24T15:01:00Z'}]:
            store.save_state(dict(self.st,connected=linked))
            self.assertNotEqual(tick.decide(self.now)[0],'publish')
        store.save(self.settings,dict(self.s,mode='auto',paused=True))
        self.assertEqual(tick.decide(self.now)[0],'')

    def test_first_link(self):
        store.save_state(dict(slots={}))
        with patch.dict(os.environ,{'SNAP_CLIENT_ID':'test','SNAP_CLIENT_SECRET':'test'}),patch('requests.post') as post,patch('engine.vault.put'),patch.object(main,'notify'):
            post.return_value.json.return_value={'refresh_token':'test'}
            for expected in ('auto','approve'):
                main.oauth('snap',json.dumps({'code':'test','redirect':'test'}))
                self.assertEqual(store.settings()['mode'],expected)
                store.save(self.settings,self.s)

    def test_manual_then_schedule(self):
        from engine import snap
        store.save_queue({'items':[self.aid,'next']})
        with patch.object(main,'notify'),patch.object(store,'media_path',return_value=self.settings),patch.object(snap,'publish',return_value={}) as send:
            main.publish(self.aid)
            main.publish(self.aid,self.key)
            send.assert_called_once()
        self.assertEqual(store.queue()['items'],['next'])
        self.assertEqual(tick.decide(self.now)[0],'')

    def test_scheduled_then_manual(self):
        from engine import snap
        store.save(self.settings,dict(self.s,mode='auto'))
        with patch.object(main,'notify'),patch.object(store,'media_path',return_value=self.settings),patch.object(snap,'publish',return_value={}) as send,patch.object(main,'datetime') as clock:
            clock.datetime.now.return_value=self.now
            main.publish(self.aid,self.key)
            main.publish(self.aid)
            send.assert_called_once()

    def test_required_review_blocks_all_routes_until_same_version_approved(self):
        from engine import snap
        store.save(self.settings,dict(self.s,mode='auto',if_no_review='auto',require_video_approval=True))
        self.assertEqual(store.settings()['mode'],'approve')
        with patch.object(main,'notify'),patch.object(store,'media_path',return_value=self.settings),patch.object(snap,'publish',return_value={}) as send:
            for status in ['ready','approved','failed']:
                m=dict(self.m,status=status,version=2,approved=status!='ready',approved_version=1,failed_action='publish')
                store.save_meta(self.aid,m)
                self.assertNotEqual(tick.decide(self.now)[0],'publish')
                main.publish(self.aid)
                send.assert_not_called()
            store.save_meta(self.aid,dict(self.m,status='approved',approved=True,version=2,approved_version=2))
            self.assertEqual(tick.decide(self.now)[0],'publish')
            main.publish(self.aid)
            send.assert_called_once()

    def test_reschedule_and_no_backfill(self):
        from engine import monitor
        future='2026-12-25 18:00'
        store.save_meta(self.aid,dict(self.m,slot=future,approved=True,version=1,approved_version=1))
        store.save_state(dict(slots={future:self.aid}))
        now=self.now.replace(hour=20,minute=45)
        s=dict(self.s,publish_times=['20:00','21:00'],schedule_since=now.isoformat())
        store.save(self.settings,s)
        self.assertEqual(tick.decide(now)[0],'reschedule')
        main.reschedule()
        self.assertEqual(store.queue()['items'],[self.aid])
        self.assertEqual(tick.decide(now)[:2],('prepare','2026-12-24 21:00'))
        main.prepare('2026-12-24 21:00')
        self.assertEqual(store.meta(self.aid)['slot'],'2026-12-24 21:00')
        self.assertTrue(tick.reviewed(store.meta(self.aid)))
        self.assertLessEqual(monitor.delay(s,now.replace(minute=59),store.state()),30)

    def test_blocked_no_retry(self):
        store.save_meta(self.aid,dict(self.m,status='failed',failed_action='publish',approved=True,publish_blocked=True))
        self.assertEqual(tick.decide(self.now)[0],'')
