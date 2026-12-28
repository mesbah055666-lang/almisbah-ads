import json
import unittest
from pathlib import Path
from engine import compose, library


class AtlasTests(unittest.TestCase):
    def test_colors(self):
        seen = set()
        for entry in library.of('collection'):
            if not entry['id'].startswith('col-atlas-'):
                continue
            c = entry['colors']
            swatches = frozenset(c[k] for k in ('bg', 'acc', 'acc2', 'ink'))
            self.assertEqual(len(swatches), 4)
            self.assertNotIn(swatches, seen)
            seen.add(swatches)
            for bg in ('bg', 'bg2'):
                for ink in ('ink', 'head'):
                    self.assertGreaterEqual(compose._contrast(c[bg], c[ink]), 4.5, entry['id'])
            for bg, ink in [(c['card'], c['card_ink']), (c['acc'], '#ffffff'), (c['acc2'], '#16161d')]:
                self.assertGreaterEqual(compose._contrast(bg, ink), 4.5)
        self.assertEqual(len(seen), 80)

    def test_recipes(self):
        recipes = set()
        for ad in library.of('ad'):
            if not ad['id'].startswith('ad-atlas-'):
                continue
            key = tuple(ad['scenes'][role]['scene'] for role in compose.ROLES)
            self.assertNotIn(key, recipes)
            recipes.add(key)
            for role, scene in zip(compose.ROLES, key):
                self.assertIn(role, library.get(scene)['roles'])
        self.assertEqual(len(recipes), 240)

    def test_fonts(self):
        pack = json.loads(Path('library/packs/atlas-type.json').read_text())
        for item in pack['items']:
            if item['type'] == 'fontset':
                self.assertTrue(library.get(item['fonts']['head']))
                self.assertFalse(library.get(item['fonts']['body']).get('display_only'))
                continue
            name = item['id'].removeprefix('font-')
            self.assertTrue(Path(f'library/assets/fonts/OFL-{name}.txt').is_file())
            self.assertTrue(any(face.get('range') for face in item['faces']))
            for face in item['faces']:
                self.assertEqual(Path(face['src']).read_bytes()[:4], b'wOF2')
