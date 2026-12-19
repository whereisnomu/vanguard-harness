"""Synthetic comparisons for opt-in graph and formula layout."""
import json
from pathlib import Path
import unittest

from handwriting_ink_v2.graph_formula import formula, graph

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / 'examples/document-generation/ink-v2-fixtures/fixtures.json'


class GraphFormulaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixtures = json.loads(FIXTURES.read_text(encoding='utf-8-sig'))

    def test_checked_in_report_is_synchronized(self):
        from handwriting_ink_v2.graph_formula import compare_fixtures
        report = compare_fixtures(FIXTURES)
        expected = json.loads(FIXTURES.with_name('comparison.json').read_text(encoding='utf-8-sig'))
        # JSON normalizes tuples to arrays before comparing the complete report.
        self.assertEqual(json.loads(json.dumps(report)), expected)
        self.assertEqual(len(expected['carnot']), len(self.fixtures['carnot']))

    def test_graph_comparisons(self):
        improved = False
        for coefficients in self.fixtures['graphs']:
            with self.subTest(coefficients=coefficients):
                args = dict(seed=self.fixtures['seed'])
                old = graph(*coefficients, **args, improved=False)
                new = graph(*coefficients, **args)
                self.assertEqual(old['intersection'], new['intersection'])
                self.assertEqual(new['intersection'], graph(*coefficients, **args)['intersection'])
                self.assertEqual(new['paths'], graph(*coefficients, **args)['paths'])
                for key in ('overlap_area', 'clipped_labels'):
                    self.assertLessEqual(new['metrics'][key], old['metrics'][key])
                improved |= new['metrics']['overlap_area'] < old['metrics']['overlap_area']
        self.assertTrue(improved)

    def test_formula_comparisons(self):
        improved = False
        for value in self.fixtures['formulas']:
            with self.subTest(value=value):
                old = formula(value, improved=False)
                new = formula(value)
                self.assertEqual([p[0] for p in old['paths']], [p[0] for p in new['paths']])
                self.assertEqual(old['metrics']['rule_count'], new['metrics']['rule_count'])
                self.assertLessEqual(new['metrics']['tight_rule_gaps'], old['metrics']['tight_rule_gaps'])
                improved |= new['metrics']['tight_rule_gaps'] < old['metrics']['tight_rule_gaps']
        self.assertTrue(improved)

    def test_invalid_inputs(self):
        for args in [(1, 2, 1, 3), (float('nan'), 0, 1, 2)]:
            with self.assertRaises(ValueError):
                graph(*args)
        for value in ['', r'\frac{', 'x'*4001]:
            with self.assertRaises(ValueError):
                formula(value)

    def test_carnot_states_and_label_clearance(self):
        from vanguard.ink_carnot import CarnotCycle
        from handwriting_ink_v2.graph_formula import carnot_graph
        improved = False
        for args in self.fixtures['carnot']:
            cycle = CarnotCycle(*args, expansion=3.0)
            old = carnot_graph(*args, seed=37, improved=False)
            new = carnot_graph(*args, seed=37)
            self.assertEqual(new['states'], cycle.states)
            self.assertEqual(old['states'], new['states'])
            for leg, (v, p) in enumerate(cycle.states):
                end_v, end_p = cycle.states[(leg+1) % 4]
                self.assertAlmostEqual(cycle.pressure(leg, v), p)
                self.assertAlmostEqual(cycle.pressure(leg, end_v), end_p)
            for key in new['metrics']:
                self.assertLessEqual(new['metrics'][key], old['metrics'][key])
            improved |= new['metrics']['state_labels_near_curve'] < old['metrics']['state_labels_near_curve']
        self.assertTrue(improved)
        with self.assertRaises(ValueError):
            carnot_graph(300, 600, 1.4)

    def test_document_pipeline(self):
        import tempfile
        import xml.etree.ElementTree as ET
        from vanguard.handwriting import layout
        from handwriting_ink_v2.graph_formula import layout_document, render_document
        bank = {c: [(["M10 40 L20 40 L20 70 L10 70 Z"], 40, 75)] for c in 'abxy'}
        doc = {'title': 'a', 'blocks': [{'math': r'\frac{a}{b}'},
                                        {'paragraph': [{'text': 'x '}, {'math': 'y'}]}]}
        legacy = layout(doc, bank, seed=7)
        pages = layout_document(doc, bank, seed=7)
        self.assertTrue(pages[0])
        self.assertNotEqual(pages, legacy)
        self.assertEqual(legacy, layout(doc, bank, seed=7))
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'doc.json'
            path.write_text(json.dumps(doc), encoding='utf-8')
            images = render_document(path, bank, seed=7, plot=(1, 2, -1, 4), carnot=(600, 300, 1.4))
            self.assertEqual(len(images), len(pages)+2)
            self.assertTrue(all(ET.fromstring(svg).tag.endswith('svg') for svg in images))
            self.assertTrue(render_document(path, bank, format='pdf').startswith(b'%PDF'))

    def test_graph_precision_and_edges(self):
        from handwriting_ink_v2.graph_formula import _equation, _number
        self.assertEqual(_equation(.123456789012345, -.987654321098765),
                         'y=0.123456789012345x-0.987654321098765')
        self.assertEqual(_number(1e-8), r'1\times 10^{-8}')
        for args in [(0, 0, 1, 0), (0, 1, -2, 0), (.1, -.2, -.3, .4)]:
            old = graph(*args, improved=False)
            new = graph(*args)
            self.assertEqual(old['intersection'], new['intersection'])
            self.assertEqual(new['metrics']['clipped_labels'], 0)

    def test_legacy_cli_defaults(self):
        from vanguard.cli import parser
        args = parser().parse_args(['document', 'handwriting', 'input.json', '--glyphs', 'glyphs.svg', '--output', 'out'])
        self.assertEqual(args.seed, 0)
        self.assertEqual(args.size, 22)
        self.assertEqual(tuple(args.format), ('svg', 'pdf'))
        self.assertFalse(args.natural_ink)
        self.assertIsNone(args.plot)
        self.assertIsNone(args.carnot)


if __name__ == '__main__':
    unittest.main()
