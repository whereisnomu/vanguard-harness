import json
from pathlib import Path
import tempfile
import unittest

from handwriting_ink_v2 import curation


CHECKOUT = Path(__file__).resolve().parents[1]


class CurationTests(unittest.TestCase):
    def setUp(self):
        # A synthetic fixture needs a separate root, not the checkout's tool cache.
        temp = tempfile.TemporaryDirectory(dir=Path.home())
        self.addCleanup(temp.cleanup)
        self.outside = Path(temp.name).resolve()
        self.root = self.outside / "corpus"
        self.root.mkdir()
        self.rows = []
        self.add_sample("s1", "w1", "c1", "x = 2")
        self.add_sample("s2", "w2", "c2", "y = 3")

    def add_sample(self, sample_id, writer_id, session_id, expected):
        path = f"{sample_id}.bin"
        (self.root / path).write_bytes(f"synthetic content {sample_id}".encode())
        self.rows.append(dict(id=sample_id, writer_id=writer_id, session_id=session_id,
                              path=path, expected=expected))

    def load(self, *, version: object = 1):
        (self.root / "manifest.json").write_text(
            json.dumps(dict(version=version, samples=self.rows)), encoding="utf-8"
        )
        return curation.load_manifest(self.root)

    def test_reads_versioned_manifest(self):
        corpus = self.load()
        self.assertIsNotNone(corpus, "a valid external manifest must load")
        self.assertEqual([(s.id, s.expected) for s in corpus.samples], [("s1", "x = 2"), ("s2", "y = 3")])

    def test_rejects_bad_schema_and_duplicate_id(self):
        for version in (2, True, "1"):
            with self.subTest(version=version), self.assertRaisesRegex(ValueError, "version"):
                self.load(version=version)
        self.rows[1]["id"] = "s1"
        with self.assertRaisesRegex(ValueError, "duplicate sample ID"):
            self.load()
        self.rows[1]["id"] = "s2"
        self.rows[1]["session_id"] = None
        with self.assertRaisesRegex(ValueError, "session_id"):
            self.load()

    def test_rejects_checkout_root_descendant_and_ancestor(self):
        for path in (CHECKOUT, CHECKOUT / "tests", CHECKOUT.parent):
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, "checkout"):
                curation.load_manifest(path)

    def test_rejects_sample_and_manifest_path_escape(self):
        external = self.outside / "outside.bin"
        external.write_bytes(b"not enrolled")
        for path in ("../outside.bin", str(external), r"..\outside.bin", "s1.bin:stream"):
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, "relative path"):
                self.rows[0]["path"] = path
                self.load()
        with self.assertRaisesRegex(ValueError, "relative path"):
            curation.load_manifest(self.root, "../outside.bin")

    def test_rejects_symlink_escapes(self):
        external = self.outside / "outside.bin"
        external.write_bytes(b"not enrolled")
        try:
            (self.root / "link.bin").symlink_to(external)
            (self.outside / "checkout").symlink_to(CHECKOUT, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks are unavailable")
        self.rows[0]["path"] = "link.bin"
        with self.assertRaisesRegex(ValueError, "outside the private root"):
            self.load()
        with self.assertRaisesRegex(ValueError, "outside the private root"):
            curation.load_manifest(self.root, "link.bin")
        with self.assertRaisesRegex(ValueError, "checkout"):
            curation.load_manifest(self.outside / "checkout")

    def test_seeded_split_keeps_transitive_writer_and_session_groups_together(self):
        self.add_sample("s3", "w1", "c3", "z")  # Joins s1 by writer.
        self.add_sample("s4", "w4", "c3", "t")  # Joins s3 by session.
        self.add_sample("s5", "w5", "c5", "v")
        corpus = self.load()
        split = curation.make_split(corpus, seed=19, holdout_fraction=0.5)
        self.assertIn("holdout_ids", split)
        held = set(split["holdout_ids"])
        tuning = set(split["tuning_ids"])
        self.assertTrue(held and tuning)
        self.assertEqual(held | tuning, {"s1", "s2", "s3", "s4", "s5"})
        self.assertFalse(held & tuning)
        linked = {"s1", "s3", "s4"}
        self.assertTrue(linked <= held or linked <= tuning)
        self.assertEqual(sum(group <= held for group in (linked, {"s2"}, {"s5"})), 2)
        self.rows.reverse()
        self.assertEqual(split, curation.make_split(self.load(), seed=19, holdout_fraction=0.5))
        self.assertGreater(len({tuple(curation.make_split(corpus, seed=seed)["holdout_ids"])
                                for seed in range(10)}), 1)

    def test_rejects_duplicate_content_crossing_splits(self):
        (self.root / "s2.bin").write_bytes((self.root / "s1.bin").read_bytes())
        self.add_sample("s3", "w3", "c3", "z")
        corpus = self.load()
        for seed in range(10):
            split = curation.make_split(corpus, seed=seed, holdout_fraction=0.5)
            held = set(split["holdout_ids"])
            self.assertEqual("s1" in held, "s2" in held)
            curation.validate_split(corpus, split)
        with self.assertRaisesRegex(ValueError, "duplicate sample content"):
            curation.validate_split(corpus, {"version": 1, "corpus_fingerprint": corpus.fingerprint,
                                           "tuning_ids": ["s1", "s3"], "holdout_ids": ["s2"]})
        self.rows[2]["writer_id"] = "w1"
        self.rows[1]["writer_id"] = "w1"
        self.add_sample("s4", "w4", "c4", "t")
        corpus = self.load()
        curation.validate_split(corpus, curation.make_split(corpus, seed=19))

    def test_rejects_invalid_or_stale_locked_split(self):
        corpus = self.load()
        lock = curation.make_split(corpus, seed=19)
        self.assertIn("holdout_ids", lock)
        curation.validate_split(corpus, json.loads(json.dumps(lock)))
        with self.assertRaisesRegex(ValueError, "exactly once"):
            curation.validate_split(corpus, dict(lock, holdout_ids=lock["tuning_ids"]))
        (self.root / "s2.bin").write_bytes(b"changed synthetic content")
        with self.assertRaisesRegex(ValueError, "fingerprint"):
            curation.validate_split(self.load(), lock)
        self.rows[1]["writer_id"] = "w1"
        with self.assertRaisesRegex(ValueError, "at least two"):
            curation.make_split(self.load(), seed=19)

    def test_rejects_group_leakage_in_saved_assignment(self):
        self.add_sample("s3", "w1", "c3", "z")
        corpus = self.load()
        lock = curation.make_split(corpus, seed=19)
        with self.assertRaisesRegex(ValueError, "writer or session"):
            curation.validate_split(corpus, dict(lock, tuning_ids=["s1", "s2"], holdout_ids=["s3"]))

    def test_scoring_flags_missing_and_unexpected_without_shrinking_denominator(self):
        self.add_sample("s3", "w3", "c3", "z")
        self.add_sample("s4", "w4", "c4", "t")
        corpus = self.load()
        lock = curation.make_split(corpus, seed=19, holdout_fraction=0.75)
        first, second, third = lock["holdout_ids"]
        tuning_id, = lock["tuning_ids"]
        expected = {s.id: s.expected for s in corpus.samples}
        observed = {first: expected[first], second: expected[second] + " ", tuning_id: "extra", "s9": "extra"}
        report = curation.score_holdout(corpus, lock, observed)
        self.assertIn("status", report)
        self.assertEqual(report["status"], "incomplete")
        self.assertEqual(report["holdout_count"], 3)
        self.assertEqual(report["prediction_count"], 4)
        self.assertEqual(report["compared_count"], 2)
        self.assertEqual(report["exact_match_count"], 1)
        self.assertEqual(report["exact_match_rate"], 1 / 3)
        self.assertEqual(report["missing_ids"], [third])
        self.assertEqual(report["unexpected_ids"], [tuning_id, "s9"])
        self.assertEqual(report["mismatched_ids"], [second])

    def test_scoring_requires_valid_lock_and_reports_complete_when_coverage_is_exact(self):
        corpus = self.load()
        lock = curation.make_split(corpus, seed=19)
        expected = {s.id: s.expected for s in corpus.samples if s.id in lock["holdout_ids"]}
        report = curation.score_holdout(corpus, lock, expected)
        self.assertIn("status", report)
        self.assertEqual(report["status"], "complete")
        self.assertEqual(report["exact_match_rate"], 1.0)
        self.assertEqual(curation.score_holdout(corpus, lock, {})["exact_match_rate"], 0.0)
        with self.assertRaisesRegex(ValueError, "fingerprint"):
            curation.score_holdout(corpus, dict(lock, corpus_fingerprint="stale"), expected)
