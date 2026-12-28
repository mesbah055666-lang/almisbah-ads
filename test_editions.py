import json
import random
import unittest

from engine import compose, editions, library, writer


class Editions(unittest.TestCase):
    def test_number_space(self):
        # One-to-one mixed-radix coordinates. Test each independent layer.
        boards = set()
        for number in range(1, 2401):
            rec = editions.build(number, {})[0]
            key = [rec[k] for k in ('scenes', 'frame', 'fonts', 'bg', 'palette')]
            boards.add(json.dumps(key, sort_keys=True))
        cuts, motions = set(), set()
        for i in range(25):
            cuts.add(tuple(editions.build(1+i*60000, {})[0]['transitions']))
            scene = editions.build(1+i*2400, {})[0]['scenes']['hero']
            motions.add((scene['text_fx'], scene['product_fx']))
        self.assertEqual(len(boards)*len(cuts)*len(motions), editions.COUNT)
        self.assertEqual(editions.digits(1_500_000), (239, 9, 24, 24))
        for i in (0, 1500001):
            self.assertRaises(ValueError, editions.digits, i)

    def test_ink_and_repeatability(self):
        for number in (1, 253, 490, 740, 971, 1500000):
            pin = 'edition-' + str(number)
            rec = compose.decide({}, {}, {}, {}, pin=pin)[0]
            self.assertEqual(rec, editions.build(number, {})[0])
            plan = compose.resolve(rec, {})
            pal = plan['palette']
            self.assertEqual(rec['palette']['ink'], pal['ink'])
            self.assertGreaterEqual(compose._contrast(pal['ink'], pal['bg']), 4.5)
            self.assertTrue(plan['calm'])
            for component in compose.parts_of(rec):
                self.assertIsNotNone(library.get(component))

    def test_rotation(self):
        rng = random.Random(32)
        state = {'recent_editions': [], 'recent_ads': []}
        for _ in range(40):
            n = editions.choose('electronics', state, {}, rng)
            board, art, cut, motion = editions.digits(n)
            self.assertNotIn(editions.board_id(board), state['recent_ads'][-24:])
            prev = [editions.digits(x) for x in state['recent_editions']]
            self.assertNotIn(art, [x[1] for x in prev[-9:]])
            self.assertNotIn(cut, [x[2] for x in prev[-24:]])
            self.assertNotIn(motion, [x[3] for x in prev[-24:]])
            state['recent_editions'].append(n)
            state['recent_ads'] = (state['recent_ads'] + [editions.board_id(board)])[-24:]

    def test_ideas(self):
        history = []
        lines = set()
        self.assertEqual(len(library.of('idea')), 160)
        for _ in range(50):
            script = writer.write({'name': 'جوال', 'price': 600}, {}, recent_recipes=history)
            self.assertNotIn(script['vo']['hook'], lines)
            lines.add(script['vo']['hook'])
            history.append(script['recipe'])
            self.assertNotEqual(library.get(script['recipe']['hook'])['requires'], 'خصم')
        discounted = {'name': 'جوال', 'price': 800, 'regular_price': 990}
        self.assertIn('190', writer.write(discounted, {}, idea_id='idea-155')['vo']['price'])
        with self.assertRaises(ValueError):
            writer.write({'name': 'عطر'}, {}, idea_id='idea-155')
        self.assertIn('جيجابايت', writer.write({'name': 'جوال 128GB'}, {})['vo']['specs'])
