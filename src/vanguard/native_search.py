"""Optional native literal scanner. File access and policy remain in code_search."""

import ctypes
import os
import re
import sys
from functools import lru_cache
from pathlib import Path

_CONTROL_BYTES = re.compile(rb"[\x00-\x08\x0e-\x1f]")
_ABI_VERSION = 1


class ScanError(Exception):
    """A fixed file classification shared by both scanners."""


def _library_path():
    override = os.environ.get("VANGUARD_SEARCH_LIBRARY")
    if override:
        return Path(override).absolute()
    module = Path(__file__).resolve()
    root = module.parents[2]
    if module != root / "src" / "vanguard" / "native_search.py":
        return None
    crate = root / "native" / "search"
    if not (crate / "Cargo.toml").is_file():
        return None
    name = "vanguard_search.dll" if os.name == "nt" else (
        "libvanguard_search.dylib" if sys.platform == "darwin" else "libvanguard_search.so"
    )
    return crate / "target" / "release" / name


@lru_cache(maxsize=1)
def _load_library():
    path = _library_path()
    if path is None or not path.is_file():
        return None
    try:
        library = ctypes.CDLL(str(path))
        library.vanguard_search_abi_version.argtypes = []
        library.vanguard_search_abi_version.restype = ctypes.c_uint32
        if library.vanguard_search_abi_version() != _ABI_VERSION:
            return None
        library.vanguard_search_scan.argtypes = [
            ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t,
            ctypes.POINTER(ctypes.c_size_t), ctypes.c_size_t,
        ]
        library.vanguard_search_scan.restype = ctypes.c_ssize_t
        return library
    except (OSError, AttributeError):
        return None


def rust_available():
    """Whether a compatible, locally built library can be loaded."""
    return _load_library() is not None


def make_scanner(engine, query):
    """Create a scanner returning line numbers and optionally already decoded lines."""
    if engine == "auto":
        engine = os.environ.get("VANGUARD_SEARCH_ENGINE", "auto")
    if engine not in ("auto", "python", "rust"):
        raise ValueError("Search engine must be auto, python, or rust")
    library = _load_library() if engine != "python" else None
    if engine == "rust" and library is None:
        raise RuntimeError("Compatible Rust search library is unavailable")
    if library is None:
        def scan_python(data, limit):
            if _CONTROL_BYTES.search(data):
                raise ScanError("binary_file")
            try:
                text = data.decode("utf-8-sig")
            except UnicodeDecodeError:
                raise ScanError("invalid_utf8") from None
            if query not in text:
                return [], None
            lines = text.splitlines()
            found = []
            for index, line in enumerate(lines):
                if query in line:
                    found.append(index)
                    if len(found) == limit:
                        break
            return found, lines

        return scan_python

    needle = query.encode("utf-8")
    needle_pointer = ctypes.c_char_p(needle)

    def scan_rust(data, limit):
        # read_file_bytes returns a bytearray. Borrow its storage for the duration of the call.
        buffer = (ctypes.c_ubyte * len(data)).from_buffer(data)
        output = (ctypes.c_size_t * limit)()
        count = library.vanguard_search_scan(buffer, len(data), needle_pointer, len(needle), output, limit)
        if count == -1:
            raise ScanError("binary_file")
        if count == -2:
            raise ScanError("invalid_utf8")
        if count < 0 or count > limit:
            raise RuntimeError("Rust search returned an invalid result")
        return list(output[:count]), None

    return scan_rust
