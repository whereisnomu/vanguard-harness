import unittest

import loopdemo


class TraceTests(unittest.TestCase):
    def test_fixed_trace_and_counts(self):
        result = loopdemo.run_fixed()

        self.assertEqual(result.states, (0, 2, 7, 13))
        self.assertEqual(result.effective_depth, 3)
        self.assertEqual(result.unique_parameter_sets, 3)
        with self.assertRaises(AttributeError):
            result.states = ()

    def test_recurrent_traces_and_counts(self):
        for loops, expected in ((1, (0, 1)), (3, (0, 1, 3, 7))):
            with self.subTest(loops=loops):
                result = loopdemo.run_recurrent(loops)

                self.assertEqual(result.states, expected)
                self.assertEqual(result.effective_depth, loops)
                self.assertEqual(result.unique_parameter_sets, 1)

    def test_nonzero_initial_state_and_repeatability(self):
        fixed = loopdemo.run_fixed(initial=4)
        recurrent = loopdemo.run_recurrent(3, initial=4)

        self.assertEqual(fixed.states, (4, 6, 19, 37))
        self.assertEqual(recurrent.states, (4, 9, 19, 39))
        self.assertEqual(loopdemo.run_fixed(initial=4), fixed)
        self.assertEqual(loopdemo.run_recurrent(3, initial=4), recurrent)

    def test_rejects_invalid_recurrent_depths(self):
        for loops in (0, -1, 1.0, "3", None, True, False):
            with self.subTest(loops=loops), self.assertRaises(ValueError):
                loopdemo.run_recurrent(loops)
