import unittest
from vanguard.handwriting_onboarding.review import apply_review, valid_label


class ReviewTests(unittest.TestCase):
    def test_explicit_decisions_and_corrections(self):
        samples = [
            {"id": "a", "text": "ст", "flags": ["edge"]},
            {"id": "b", "text": "п"},
            {"id": "c", "text": "н"},
        ]
        result = apply_review(
            samples, {"a": {"action": "accept", "text": "пр"}, "b": {"action": "reject", "reason": "clipped"}}
        )
        self.assertEqual(result["accepted"][0]["text"], "пр")
        self.assertEqual(result["accepted"][0]["original_text"], "ст")
        self.assertEqual(result["pending"], ["c"])
        self.assertEqual(samples[0]["text"], "ст")
        self.assertEqual(apply_review(samples, {})["accepted"], [])

    def test_invalid_decisions_and_labels(self):
        samples = [{"id": "a", "text": "а"}]
        for decisions in (
            {"b": {"action": "accept"}},
            {"a": {"action": "accept", "text": "<svg>"}},
            {"a": {"action": "reject", "reason": "arbitrary"}},
            {"a": {"action": "maybe"}},
        ):
            with self.assertRaises(ValueError):
                apply_review(samples, decisions)
        self.assertFalse(valid_label("../x"))
        with self.assertRaises(ValueError):
            apply_review(samples * 2, {})
