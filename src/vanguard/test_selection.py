"""Only explicitly selectable pytest commands may be narrowed."""
import re
from pathlib import Path

FULL = ["{python}", "-m", "pytest", "-q"]
LINT = ["{python}", "-m", "ruff", "check", "src", "tests", "tools"]


def select_tests(directory, paths, dependencies):
    if not paths:
        return [], "unavailable_or_empty_diff"
    targets = set()
    for path in paths:
        if not (Path(directory) / path).is_file():
            return [], "deleted_or_renamed"
        if re.fullmatch(r"tests/test_\w+\.py", path):
            targets.add(path)
        elif (re.fullmatch(r"src/(?:\w+/)+\w+\.py", path)
              and not path.endswith(("/__init__.py", "/conftest.py"))
              and dependencies.get(path)):
            targets.update(dependencies[path])
        else:
            return [], "shared_or_unknown"
    for target in targets:
        file = Path(directory) / target
        if (not re.fullmatch(r"tests/test_\w+\.py", target) or not file.is_file()
                or file.is_symlink() or not file.resolve().is_relative_to(Path(directory).resolve())):
            return [], "untrusted_target"
    return sorted(targets), "changed_tests_or_declared_dependencies"
