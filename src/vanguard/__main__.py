"""``python -m vanguard`` is equivalent to the ``vanguard`` console script."""

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
