import subprocess
import sys
import unittest


class CliTests(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, "-m", "loopdemo", *args],
            capture_output=True,
            text=True,
        )

    def test_valid_depths_show_both_traces_and_counts(self):
        for loops, recurrent_trace in ((3, "0 -> 1 -> 3 -> 7"), (1, "0 -> 1")):
            with self.subTest(loops=loops):
                result = self.run_cli("--loops", str(loops))

                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(
                    result.stdout.splitlines(),
                    [
                        "Fixed trace: 0 -> 2 -> 7 -> 13",
                        "Fixed effective depth: 3",
                        "Fixed unique parameter sets: 3",
                        f"Recurrent trace: {recurrent_trace}",
                        f"Recurrent effective depth: {loops}",
                        "Recurrent unique parameter sets: 1",
                    ],
                )

    def test_invalid_depths_report_an_argument_error(self):
        for loops in ("0", "-1", "1.5"):
            with self.subTest(loops=loops):
                result = self.run_cli("--loops", loops)

                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, "")
                self.assertIn("error: argument --loops:", result.stderr)
                self.assertIn("positive integer", result.stderr)

    def test_loops_is_required(self):
        result = self.run_cli()

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("required: --loops", result.stderr)
