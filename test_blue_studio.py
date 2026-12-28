import random
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image, ImageDraw
from engine import compose, library, render, writer


class BlueStudio(unittest.TestCase):
    def test_library(self):
        self.assertFalse(library.check())
        ads = [a for a in library.of('ad') if a['id'].startswith('ad-blue-')]
        self.assertEqual(len(ads), 12)
        for ad in ads:
            colors = library.get(ad['id'].replace('ad-', 'col-'))['colors']
            plan = compose.resolve(compose._from_ad(ad), {})
            self.assertEqual(plan['palette']['ink'], colors['ink'])
            for role in compose.ROLES:
                self.assertIn(role, plan['scenes'][role]['scene']['roles'])
            for bg in ('bg', 'bg2'):
                self.assertGreater(compose._contrast(colors['ink'], colors[bg]), 4.5)

    def test_recent_template_and_pin(self):
        recent = 'ad-blue-pulse'
        state = {'recent_ads': [recent]}
        opts = {'legacy_share': 0}
        with patch.object(compose, 'ai_pick', return_value={'base': recent}):
            self.assertNotEqual(compose.decide({}, {}, opts, state)[0]['base'], recent)
            self.assertEqual(compose.decide({}, {}, opts, state, pin=recent)[0]['base'], recent)

    def test_recent_rendered_lines(self):
        product = {'name': 'جوال 128GB', 'price': 899}
        history = []
        for i in range(5):
            ad = writer.simple(product, {}, random.Random(3), history)
            for line in (ad['hook'], ad['vo']['price'], ad['vo']['cta']):
                self.assertNotIn(writer.line_key(line), map(writer.line_key, history))
            self.assertIn('128GB', ad['vo']['specs'])
            history.extend(writer.lines_of(ad))
        self.assertEqual(writer.line_key('[excited] إطْلبه بـ ١٠!'), writer.line_key('اطلبه ب10'))

    def test_generated_copy(self):
        product = {'name': 'جوال', 'price': 899}
        script = writer.simple(product, {})
        script['hook'] = ['قـارن', 'معنا!']
        script['vo']['price'] = 'السعر شامل الضريبة'
        script['labels']['price_note'] = 'شامل الضريبة'
        ad = writer.fix(script, product, {}, random.Random(0), ['قارن معنا'])
        self.assertNotEqual(writer.line_key(ad['hook']), 'قارنمعنا')
        self.assertNotIn('ضريبة', str(ad))
        self.assertIn('899', ad['vo']['price'])

    def test_sparse_product(self):
        ad = writer.simple({'name': 'حقيبة', 'quantity': 0}, {})
        self.assertFalse(ad['labels']['limited'] or ad['vo']['price'])
        self.assertNotIn('ريال', ad['caption'])
        self.assertNotIn('أصلي', str(ad))
        self.assertNotIn('ضريبة', str(ad))

    @patch.object(render, '_ai_mask', return_value=None)
    def test_cut_and_frame(self, model):
        with tempfile.TemporaryDirectory() as folder:
            src, out = [str(Path(folder) / name) for name in ('src.png', 'out.png')]
            pic = Image.new('RGB', (300, 200), 'white')
            draw = ImageDraw.Draw(pic)
            draw.rectangle((40, 40, 260, 160), outline='blue', width=12)
            pic.save(src)
            render.cutout(src, out)
            model.assert_not_called()
            with Image.open(out) as im:
                self.assertEqual(im.getpixel((im.width//2, im.height//2))[3], 255)
            draw.rectangle((0, 0, 150, 199), fill='red')
            draw.rectangle((151, 0, 299, 199), fill='blue')
            pic.save(src)
            render.cutout(src, out)
            model.assert_called_once()
            with Image.open(out) as im:
                self.assertEqual(im.size, (330, 230))
                self.assertEqual(im.getpixel((0, 0))[3], 0)
                self.assertEqual(im.crop((15, 15, 315, 215)).convert('RGB').tobytes(), pic.tobytes())


class ProductPresentation(unittest.TestCase):
    def test_partial_white_border(self):
        with tempfile.TemporaryDirectory() as folder:
            src, out = (Path(folder) / n for n in ('src.png', 'out.png'))
            im = Image.new('RGB', (400, 400), 'white')
            draw = ImageDraw.Draw(im)
            draw.rectangle((50, 50, 120, 220), fill='#222222')
            draw.line((120, 400, 400, 160), width=46, fill='#222222')
            im.save(src)
            with patch.object(render, '_ai_mask') as model:
                render.cutout(str(src), str(out))
                model.assert_not_called()
            with Image.open(out) as cut:
                self.assertGreater(cut.getchannel('A').getbbox()[2], 320)
            dark = {'palette': {'bg': '#101020'}}
            light = {'palette': {'bg': '#ffffff'}}
            for plan in (dark, light):
                render._product_contrast(plan, [out])
            self.assertIn('product_backdrop', dark)
            self.assertNotIn('product_backdrop', light)

    def test_cable_copy(self):
        script = dict(hook=['طالع بمدخلك'], end=['وبعدها اطلب'], labels={}, vo={})
        product = dict(name='كيبل انكر قماش تايب سي تايب سي متر', price=70)
        writer.tidy_copy(script, product, {'brand':'المصباح الأزرق'})
        self.assertNotIn('مدخلك', str(script))
        self.assertIn('متر واحد', script['vo']['specs'])
        self.assertIn('70', script['vo']['price'])
        self.assertEqual(script['labels']['cta'], 'أضفه للسلة')
