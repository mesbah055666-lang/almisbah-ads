import json, os, tempfile, unittest, subprocess, array, shutil
from unittest.mock import patch, Mock
from engine import main,store,usage


class Levels(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.d=d.name
        p=patch.object(store,'DATA',self.d)
        p.start()
        self.addCleanup(p.stop)

    def test_counts(self):
        usage.claude({'usage':{'input_tokens':154,'output_tokens':75,'cache_read_input_tokens':12}})
        usage.eleven(Mock(headers={'character-cost':'7'}),chars=14)
        usage.eleven(Mock(headers={}),music_ms=3000)
        rec=store.load(os.path.join(self.d,'usage.json'))
        row=next(iter(rec['days'].values()))
        self.assertEqual([row[k] for k in ('inputs','outputs','cached','chars','credits','music_ms','metered_calls')],[154,75,12,14,7,3000,1])

    @unittest.skipUnless(shutil.which('ffmpeg'),'needs ffmpeg')
    def test_level(self):
        def ff(*args):
            return subprocess.check_output(['ffmpeg','-y','-loglevel','error',*args],cwd=self.d)
        ff('-f','lavfi','-i','color=size=64x64:duration=1','ad.mp4')
        ff('-f','lavfi','-i','sine=frequency=500:duration=1','vo.m4a')
        ff('-f','lavfi','-i','anullsrc','-t','1','fx.m4a')
        def frames():
            return ff('-i','ad.mp4','-an','-c:v','copy','-f','h264','-')
        original=frames()
        aid='20261227-001122'
        store.save_meta(aid,dict(id=aid,status='approved',approved=True,approved_version=1,version=1,total=1))
        peaks=[]
        with patch.object(store,'media_path',return_value=os.path.join(self.d,'ad.mp4')),patch.object(store,'media_commit'),patch.object(main,'notify'):
            for i,level in enumerate((200,100),1):
                main.voice_level(aid,json.dumps(dict(version=i,percent=level)))
                m=store.meta(aid)
                self.assertFalse(m['approved'])
                self.assertEqual(m['status'],'ready')
                self.assertEqual(m['version'],i+1)
                self.assertEqual(original,frames())
                samples=array.array('h',ff('-i','ad.mp4','-vn','-f','s16le','-'))
                peaks.append(sum(abs(v) for v in samples)/len(samples))
            self.assertAlmostEqual(peaks[0]/peaks[1],2,delta=.08)
            with self.assertRaises(RuntimeError): main.voice_level(aid,'{"version":1,"percent":150}')
