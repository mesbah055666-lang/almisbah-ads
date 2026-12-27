import os, tempfile, unittest, datetime
from unittest.mock import patch
from engine import bulkpublish as bp, store, tick


class BulkTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p = patch.object(store,'DATA',tmp.name)
        p.start()
        self.addCleanup(p.stop)
        self.s = dict(snap_provider='bulkpublish',bp_channel='7',snap_post='both')
        self.m = dict(id='20261224-ffffff')
        self.video = os.path.join(tmp.name,'ad.mp4')
        open(self.video,'wb').close()
        self.calls = []
        self.status = {}
        self.fail = True
        mock = patch.object(bp,'request',side_effect=self.api)
        mock.start()
        self.addCleanup(mock.stop)

    def api(self,method,path,**kw):
        self.calls.append(path)
        if path=='channels':
            return {'channels':[dict(id=7,platform='snapchat',isActive=True,accountName='Store'),
                                dict(id=8,platform='youtube',isActive=True)]}
        if path=='media': return {'file':{'id':3}}
        if path=='posts':
            body=kw['json']
            self.assertEqual(body['channels'],[dict(channelId=7,platform='snapchat')])
            kind=body['postTypeOverrides']['snapchat']
            self.assertEqual(len(body['content']),0 if kind=='story' else 160)
            i=len(self.status)+1
            self.status[str(i)]='draft'
            return {'post':{'id':i}}
        i=path.split('/')[1]
        if method=='POST':
            self.status[i]='failed' if self.fail and i=='2' else 'published'
            return {}
        return dict(status=self.status[i])

    def test_check_and_schedule(self):
        bp.check()
        self.assertEqual(self.calls,['channels'])
        self.assertEqual(store.state()['bp_channels'],{'7':'Store'})
        now=datetime.datetime.now(datetime.timezone.utc)
        self.assertTrue(tick.linked_for_slot(store.state(),now,self.s))
        self.assertFalse(tick.linked_for_slot(store.state(),now,{}))
        self.assertFalse(tick.linked_for_slot(store.state(),now,dict(self.s,bp_channel='8')))

    @patch('engine.bulkpublish.time.sleep')
    def test_partial_then_retry(self, sleep):
        bp.check()
        with self.assertRaises(RuntimeError):
            bp.publish(self.video,'x'*170,self.s,self.m)
        self.fail=False
        res=bp.publish(self.video,'x'*170,self.s,store.meta(self.m['id']))
        self.assertEqual(res,dict(story_id=1,spotlight_id=2,provider='bulkpublish'))
        self.assertEqual(self.calls.count('media'),1)
        self.assertEqual(self.calls.count('posts'),2)
        self.assertEqual(self.calls.count('posts/1/publish'),1)

    def test_no_wrong_destination(self):
        bp.check()
        with self.assertRaises(RuntimeError):
            bp.publish(self.video,'caption',dict(self.s,bp_channel='8'),self.m)
        self.assertNotIn('media',self.calls)

    def test_readonly(self):
        with patch.object(bp,'request',return_value=dict(capabilities=dict(canPublishPosts=False))):
            with self.assertRaises(RuntimeError): bp.check()
        self.assertFalse(store.state()['bp_channels'])

    @patch('engine.bulkpublish.time.sleep')
    def test_scheduled_then_manual(self, sleep):
        from engine import main
        now = datetime.datetime.now(datetime.timezone.utc)
        slot = now.replace(second=0,microsecond=0) - datetime.timedelta(minutes=1)
        key = slot.strftime('%Y-%m-%d %H:%M')
        self.fail = False
        bp.check()
        st = store.state()
        st['connected']['bulkpublish'] = (slot-datetime.timedelta(days=1)).isoformat()
        st['slots'][key] = self.m['id']
        store.save_state(st)
        store.save(os.path.join(store.DATA,'settings.json'),dict(self.s,mode='auto',timezone='UTC',publish_times=[key[-5:]]))
        store.save_meta(self.m['id'],dict(self.m,status='ready',slot=key,product={'id':'1','name':'x'*180}))
        store.save_queue({'items':[self.m['id']]})
        with patch.object(store,'media_path',return_value=self.video),patch.object(main,'notify'),patch.object(main,'mark_used'),patch('engine.snap.publish') as direct:
            main.publish(self.m['id'],key)
            main.publish(self.m['id'])
            direct.assert_not_called()
        self.assertEqual(store.meta(self.m['id'])['status'],'published')
        self.assertFalse(store.queue()['items'])
        self.assertEqual(len(self.calls),9)

    def test_provider_change_prevents_catchup(self):
        bp.check()
        now = datetime.datetime.now(datetime.timezone.utc)
        switched = dict(self.s,bp_since=(now+datetime.timedelta(minutes=10)).isoformat())
        self.assertFalse(tick.linked_for_slot(store.state(),now,switched))
