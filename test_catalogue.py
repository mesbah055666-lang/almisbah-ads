import os, tempfile, unittest, base64
from unittest.mock import patch
from engine import catalogue, main, store, salla, render


class CatalogueTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        data = patch.object(store,'DATA',tmp.name)
        data.start()
        self.addCleanup(data.stop)
        self.p = dict(id='1',name='Test',categories=['20'],quantity=5,status='sale',images=['https://example.org/image'])
        store.save_catalog(dict(categories=[dict(id='20',parent='10')],products={str(i):dict(self.p,id=str(i)) for i in range(1,4)}))

    def test_branches(self):
        with patch.object(salla,'_pages',return_value=[dict(id=1,items=[dict(id=2)]),dict(id=3,parent_id=2)]) as pages:
            self.assertEqual(catalogue.branches(salla.categories(),['1']),{'1','2','3'})
            pages.assert_called_once_with('/categories',**{'with':'items'})

    def test_stock(self):
        for qty in [None, 0, '0', -2]:
            self.assertFalse(catalogue.available(dict(self.p,quantity=qty)))
        self.assertTrue(catalogue.available(dict(self.p,quantity=None,unlimited=True)))
        self.assertFalse(catalogue.available(dict(self.p,status='hidden')))

    def test_priority_and_cooldown(self):
        path = os.path.join(store.DATA,'selection.json')
        store.save(path,{'ids':['3','2']})
        with patch.object(salla,'product',side_effect=lambda pid:dict(self.p,id=pid,quantity=0 if pid=='3' else 2)) as get:
            self.assertEqual(catalogue.pick({})['id'],'2')
            catalogue.made('2')
            self.assertEqual(store.load(path)['ids'],['3'])
            self.assertEqual(catalogue.pick({'categories':['10']})['id'],'1')
            self.assertEqual([x.args[0] for x in get.call_args_list],['3','2','1'])

    def test_slot(self):
        with patch.object(salla,'product',return_value=self.p) as get, patch.object(main,'make') as make, patch.object(store,'settings',return_value={'categories':['10']}):
            main.prepare('slot')
            self.assertEqual(get.call_count,1)
            self.assertEqual(make.call_args.kwargs['verified']['id'],'1')

    def test_limit(self):
        import time
        store.save(os.path.join(store.DATA,'salla-usage.json'),dict(month=time.strftime('%Y-%m',time.gmtime()),count=9999))
        salla.charge()
        with self.assertRaises(RuntimeError): salla.charge()

    def test_image(self):
        from PIL import Image
        path = os.path.join(store.DATA,'front.png')
        pic = Image.new('RGBA',(200,100))
        pic.paste('blue',(10,5,90,95))
        pic.paste('red',(110,5,190,95))
        pic.save(path)
        self.assertEqual(len(render.cutout(path,path+'.png')),1)
        with open(path,'rb') as file:
            src = 'data:image/png;base64,' + base64.b64encode(file.read()).decode()
        store.save(os.path.join(store.DATA,'art','1.json'),dict(frames=[dict(image=src)]))
        out = render.prepared_images(self.p,store.DATA)[0]
        with Image.open(out) as im: self.assertEqual(im.tobytes(),pic.tobytes())

    def test_partial_sync(self):
        with patch.object(salla,'product',return_value=dict(self.p,quantity=11)) as get:
            main.sync('product-1')
            get.assert_called_once_with('1')
        c = store.catalog()
        self.assertEqual(c['products']['1']['quantity'],11)
        c['products']['3']['categories']=['other']
        untouched=c['products']['3'].copy()
        store.save_catalog(c)
        with patch.object(salla,'products_in',side_effect=lambda cid:[self.p.copy()] if cid=='20' else []) as group:
            main.sync('category-10')
            self.assertEqual(group.call_count,2)
        result=store.catalog()['products']
        self.assertEqual(result['3'],untouched)
        self.assertEqual(result['2']['categories'],[])
        self.assertEqual(result['1']['categories'],['20'])

    def test_revoice_preserves_video(self):
        import subprocess, json
        from engine import voice
        folder = store.DATA
        video = os.path.join(folder,'ad.mp4')
        def ff(*args):
            return subprocess.check_output(['ffmpeg','-loglevel','error','-y',*args])
        ff('-f','lavfi','-i','color=black:size=32x32:duration=2','-c:v','libx264',video)
        ff('-f','lavfi','-i','anullsrc','-t','2',os.path.join(folder,'fx.m4a'))
        def frames():
            return ff('-i',video,'-map','0:v','-c:v','copy','-f','h264','-')
        original = frames()
        m = dict(seed=1,product=self.p,version=1,status='ready',scenes={'hook':[0,2]},total=2,voice='edge',script={'vo':{'hook':'قديم'}})
        def silent_fixture(text,path,*args):
            ff('-f','lavfi','-i','anullsrc','-t','1',path)
            return 'edge'
        with patch.object(store,'media_path',return_value=video), patch.object(store,'meta',return_value=m), patch.object(store,'media_commit'), patch.object(store,'save_meta'), patch.object(main,'notify'), patch.object(voice,'speak',side_effect=silent_fixture):
            main.revoice('fixture',json.dumps(dict(version=1,lines={'hook':'جديد'})))
        self.assertEqual(frames(),original)
        self.assertEqual(m['script']['vo']['hook'],'جديد')

    def test_external_image_and_duplicate_sizes(self):
        p = salla.normalize({'id':1,'main_image':'https://host/a-500x500-one.jpg','images':[{'url':'https://host/b-1000x1000-one.jpg'}]})
        self.assertEqual(p['images'],['https://host/b-1000x1000-one.jpg'])
        store.save(os.path.join(store.DATA,'art','1.json'),dict(frames=[dict(image='sample')]))
        with patch.object(salla,'product',return_value=dict(self.p,images=[])):
            self.assertIsNotNone(catalogue.checked(dict(self.p,images=[]),store.catalog()))
