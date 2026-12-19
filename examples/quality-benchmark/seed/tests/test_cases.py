from bench.slug import slugify
from bench.clamp import clamp
from bench.chunks import chunks
from bench.duration import parse_duration
from bench.invoice import invoice_total
import unittest

class SlugTests(unittest.TestCase):
    def test_contract(self):
        self.assertEqual(slugify("  Hello__WORLD 42! "), "hello-world-42")
        self.assertEqual(slugify("Привет!"), "")

class ClampTests(unittest.TestCase):
    def test_contract(self):
        self.assertEqual(clamp(7, 0, 5), 5)
        self.assertEqual(clamp(-1, 0, 5), 0)
        self.assertEqual(clamp(3, 0, 5), 3)
        with self.assertRaises(ValueError):
            clamp(1, 3, 2)

class ChunkTests(unittest.TestCase):
    def test_contract(self):
        self.assertEqual(chunks([1, 2, 3], 2), [[1, 2], [3]])
        self.assertEqual(chunks([], 2), [])
        with self.assertRaises(ValueError):
            chunks([1], 0)

class DurationTests(unittest.TestCase):
    def test_contract(self):
        self.assertEqual(parse_duration("2m"), 120)
        self.assertEqual(parse_duration("1h"), 3600)
        self.assertEqual(parse_duration("0s"), 0)
        for value in ("-1s", "2x", " 2s", "2"):
            with self.assertRaises(ValueError):
                parse_duration(value)

class InvoiceTests(unittest.TestCase):
    def test_contract(self):
        self.assertEqual(invoice_total([(250, 2), (100, 1)]), 600)
        self.assertEqual(invoice_total([]), 0)
        with self.assertRaises(ValueError):
            invoice_total([(100, -1)])

