import os
import random
import subprocess
import sys

import pytest

from vanguard.agents import private
from vanguard.code_search import search_code
from vanguard.native_search import ScanError, make_scanner, rust_available


def test_python_search_preserves_unicode_lines_and_limits(tmp_path):
    (tmp_path / "sample").write_bytes("\ufeffa\r\nёж\u2028x\vёж\fend".encode())
    result = search_code(tmp_path, ["sample"], "ёж", private=private, engine="python",
                         context_lines=0, max_results=1)
    assert result["matches"] == [{"path": "sample", "line": 2, "context_start": 2, "context": ["ёж"]}]
    assert result["reasons"] == ["result_limit"]


def test_default_engine_can_be_set_to_python(tmp_path, monkeypatch):
    (tmp_path / "sample").write_text("needle", encoding="utf-8")
    monkeypatch.setenv("VANGUARD_SEARCH_ENGINE", "python")
    assert search_code(tmp_path, ["sample"], "needle", private=private) == search_code(
        tmp_path, ["sample"], "needle", private=private, engine="python")
    monkeypatch.setenv("VANGUARD_SEARCH_ENGINE", "invalid")
    with pytest.raises(ValueError, match="Search engine"):
        search_code(tmp_path, ["sample"], "needle", private=private)


def test_rust_search_matches_python_on_mixed_input(tmp_path):
    if not rust_available():
        pytest.skip("build the optional Rust search library to run parity tests")
    randomizer = random.Random(271828)
    pieces = ["abc", "ёж", "界", "needle", "\r\n", "\n", "\r", "\v", "\f", "\x85", "\u2028", "\u2029"]
    for index in range(24):
        text = "".join(randomizer.choice(pieces) for _ in range(80))
        (tmp_path / f"{index:02}.txt").write_bytes(("\ufeff" + text).encode())
    (tmp_path / "binary").write_bytes(b"needle\x00\xff")
    (tmp_path / "invalid").write_bytes(b"needle\xff")
    scopes = [f"{index:02}.txt" for index in range(24)] + ["binary", "invalid"]
    for query in ("needle", "ёж", "界", "no match", "abc"):
        for limit in (1, 20, 40):
            options = dict(private=private, context_lines=2, max_results=limit)
            assert search_code(tmp_path, scopes, query, engine="rust", **options) == search_code(
                tmp_path, scopes, query, engine="python", **options)


def test_native_scanner_matches_python_for_byte_and_unicode_boundaries():
    if not rust_available():
        pytest.skip("build the optional Rust search library to run parity tests")
    randomizer = random.Random(314159)
    alphabet = ["a", "ёж", "界", "😀", "e\u0301", "\ufeff", "\r", "\n", "\v", "\f", "\x85",
                "\u2028", "\u2029", "\t", "\x7f"]
    buffers = [bytearray([byte]) for byte in range(256)]
    buffers += [bytearray("".join(randomizer.choices(alphabet, k=50)).encode()) for _ in range(100)]

    def outcome(scanner, data, limit):
        try:
            return scanner(data, limit)[0]
        except ScanError as error:
            return str(error)

    for query in ("a", "ёж", "😀", "\ufeff", "\t", "\x00", "e\u0301"):
        python, rust = (make_scanner(engine, query) for engine in ("python", "rust"))
        for data in buffers:
            assert outcome(rust, data, 3) == outcome(python, data, 3)


def test_missing_library_falls_back_to_python(tmp_path):
    env = os.environ.copy()
    env["VANGUARD_SEARCH_LIBRARY"] = str(tmp_path / "missing-library")
    env.pop("VANGUARD_SEARCH_ENGINE", None)
    script = """
from vanguard.native_search import make_scanner, rust_available
assert not rust_available()
assert make_scanner('auto', 'needle')(bytearray(b'needle'), 1)[0] == [0]
try:
    make_scanner('rust', 'needle')
except RuntimeError:
    pass
else:
    raise AssertionError('explicit Rust selection must fail when unavailable')
"""
    subprocess.run([sys.executable, "-c", script], env=env, check=True)
