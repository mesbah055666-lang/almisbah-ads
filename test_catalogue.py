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

    def test_photo_preferences(self):
        import io
        from PIL import Image
        def frame(src, color):
            buf = io.BytesIO()
            Image.new('RGB', (5, 6), color).save(buf, 'PNG')
            return dict(src=src, image='data:image/png;base64,' + base64.b64encode(buf.getvalue()).decode(), cut=False)
        bad = dict(src='excluded', image='invalid')
        prefs = dict(automatic=True, excluded=['excluded'], frames=[bad, frame('a','white'), frame('b','red')])
        with patch.object(catalogue,'artwork',return_value=prefs), patch('random.shuffle',side_effect=lambda a:a.reverse()):
            paths = render.prepared_images(self.p, store.DATA)
            self.assertEqual(len(paths), 2)
            with Image.open(paths[0]) as im:
                self.assertEqual(im.size, (5,6))
                self.assertEqual(im.getpixel((0,0)), (255,0,0,255))
            prefs['frames'] = [bad]
            with self.assertRaises(ValueError):
                render.prepared_images(self.p, store.DATA)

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

    def test_features_survive_sync_and_can_be_removed(self):
        from engine import writer
        path = os.path.join(store.DATA,'features','1.json')
        specs = [dict(label='التخزين',value='128GB')]
        store.save(path,dict(specs=specs))
        with patch.object(salla,'product',return_value=dict(self.p,specs=[])):
            main.sync('product-1')
            live = catalogue.checked(self.p,store.catalog())
        enriched = catalogue.with_features(live)
        script = writer.write(enriched,{'llm_provider':'none'})
        self.assertEqual(script['specs'],specs)
        self.assertIn('128GB',script['vo']['specs'])
        self.assertNotIn('manual_specs',store.catalog()['products']['1'])
        store.save(path,dict(specs=[]))
        self.assertEqual(catalogue.with_features(enriched)['specs'],[])

    def test_card_size(self):
        from engine import mobile
        urls=['https://x/b-749.79x1000-same.jpg','https://x/a-374.89x500-same.jpg','https://x/d-300x300-other.jpg']
        images=mobile.photos(urls)
        self.assertEqual(images[0],urls[0])
        self.assertEqual(mobile.card_photo(urls,images),urls[1])
        urls=['https://x/z-standard.webp','https://x/z-thumbnail.webp']
        self.assertEqual(mobile.card_photo(urls,mobile.photos(urls)),urls[1])
        self.assertIsNone(mobile.card_photo([],[]))

    def test_mobile_data(self):
        import gzip,json
        from engine import mobile
        self.assertEqual(mobile.photos(['https://x/a-366.6x500-same.jpg','https://x/b-733.3x1000-same.jpg',
            'https://cdn.files.salla.network/other.webp']),['https://cdn.files.salla.network/other.webp','https://x/b-733.3x1000-same.jpg'])
        def read(name):
            with gzip.open(os.path.join(store.DATA,'mobile',name+'.gz')) as f:
                return json.load(f)
        self.assertEqual(read('list')['rows'][0][0],'1')
        self.assertEqual(read('1')['1']['images'],self.p['images'])

    def test_ai_keeps_second_view(self):
        import numpy as np,cv2
        src=os.path.join(store.DATA,'studio.png')
        im=np.full((200,320,3),255,np.uint8)
        im[30:170,20:140]=[200,20,20]
        im[30:170,160:300]=[20,20,200]
        im[60:140,200:260]=255
        cv2.imwrite(src,im)
        mask=np.zeros(im.shape[:2],np.uint8)
        mask[30:170,20:140]=255
        with patch.object(render,'_ai_mask',return_value=mask):
            out=render.cutout(src,src+'.out.png')[0]
        a=cv2.imread(out,cv2.IMREAD_UNCHANGED)
        h,w=a.shape[:2]
        self.assertGreater(w/h,1.8)
        self.assertGreater(a[h//2,3*w//4,3],240)
        self.assertLess(a[h//2,int(w*.46),3],15)

    def test_pasted_text(self):
        from engine import writer
        path = os.path.join(store.DATA,'features','1.json')
        note = '• الشاشة: AMOLED\n١. الذاكرة: ٤ جيجابايت\nشحن سريع'
        store.save(path,dict(text=note))
        product = catalogue.with_features(self.p)
        script = writer.write(product,{'llm_provider':'none'})
        self.assertEqual(script['specs'][0],dict(label='الشاشة',value='AMOLED'))
        self.assertEqual(script['specs'][1]['label'],'الذاكرة')
        self.assertIn('شحن سريع',script['vo']['specs'])
        manual=[dict(label='الشاشة',value='OLED')]
        store.save(path,dict(text=note,specs=manual))
        product = catalogue.with_features(self.p)
        self.assertEqual(product['feature_text'],note)
        self.assertEqual(writer.write(product,{'llm_provider':'none'})['specs'],manual)


class StudioOptions(unittest.TestCase):
    def test_count(self):
        from engine.spec_count import count
        specs=[dict(label='اللون',value='أسود'),dict(label='الحالة',value='جاهز')]
        self.assertEqual(count(dict(specs=specs,description='جاهز.')),0)
        desc='اللون: أسود\nاللون : أسود\nشحن مجاني\nبطارية بسعة 5000 مل\nيدعم البلوتوث\nاطلب الآن'
        self.assertEqual(count(dict(description=desc,specs=specs)),3)
        self.assertEqual(count(dict(store_specs=[],specs=specs,feature_text=desc)),0)

    def test_minimum(self):
        base=dict(categories=['a'],images=['x'],description='جاهز')
        rich=dict(base,description='اللون: أخضر\nالطول: متر\nالخامة: قماش')
        catalog=dict(categories=[],products={'1':dict(base,id='1'),'2':dict(rich,id='2'),'3':dict(base,id='3')})
        with patch.object(store,'load',return_value={'ids':['3']}):
            picks=catalogue.candidates(dict(min_salla_specs=3,categories=['a']),catalog)
            self.assertEqual([p['id'] for p in picks],['3','2'])

    def test_palette_pin(self):
        from engine import library
        m={'product':{'name':'منتج'}}
        settings={'compose_mode':'editions'}
        self.assertEqual(main.parse_pins(m,'template=edition-10 collection=col-atlas-47 نص'), 'نص')
        rec, _, _, plan=main.compose_ad(settings,m,{}, {})
        self.assertEqual(rec['collection'],'col-atlas-47')
        self.assertEqual(plan['palette']['bg'],library.get('col-atlas-47')['colors']['bg'])
        self.assertEqual(settings,{'compose_mode':'editions'})
        main.parse_pins(m,'collection=auto')
        self.assertIsNone(m['collection_pick'])

    def test_visual_directions(self):
        from engine import editions
        ids=set()
        for n in range(1,241):
            scenes=editions.build(n,{})[0]['scenes']
            ids.update(x['scene'] for x in scenes.values() if x['scene'].startswith('sc-visual-'))
        self.assertEqual(len(ids),22)
