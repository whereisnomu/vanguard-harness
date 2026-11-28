"""Print the fixed and recurrent traces from the command line."""

import argparse

from . import run_fixed, run_recurrent


def _parse_loops(value: str) -> int:
    try:
        return int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("loops must be a positive integer") from error


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--loops", type=_parse_loops, required=True, help="positive recurrent depth"
    )
    args = parser.parse_args()

    try:
        recurrent = run_recurrent(args.loops)
    except ValueError as error:
        parser.error(f"argument --loops: {error}")

    for label, result in (("Fixed", run_fixed()), ("Recurrent", recurrent)):
        trace = " -> ".join(map(str, result.states))
        print(f"{label} trace: {trace}")
        print(f"{label} effective depth: {result.effective_depth}")
        print(f"{label} unique parameter sets: {result.unique_parameter_sets}")


if __name__ == "__main__":
    main()
