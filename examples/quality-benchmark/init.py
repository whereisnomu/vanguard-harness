"""Initialize a new disposable benchmark Git project. Does not invoke a model."""

import argparse
import shutil
import subprocess
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("destination", type=Path)
    target = parser.parse_args().destination.resolve()
    if target.exists():
        parser.error("destination already exists; choose a new directory")
    shutil.copytree(Path(__file__).parent / "seed", target)
    subprocess.run(["git", "init", "-b", "main"], cwd=target, check=True)
    subprocess.run(["git", "add", "."], cwd=target, check=True)
    subprocess.run(["git", "-c", "user.name=Vanguard Benchmark", "-c",
                    "user.email=benchmark@localhost", "-c", "core.hooksPath=",
                    "commit", "-m", "Initialize benchmark seed"], cwd=target, check=True)
    print(target)


if __name__ == "__main__":
    main()
