"""Atomic local snapshots. Temporary files stay beside their destination."""
import json
import os
import tempfile
import time
from pathlib import Path

# Windows refuses to replace a file that another process has open (antivirus,
# a polling reader). Retry briefly instead of failing the run.
REPLACE_ATTEMPTS = 10
REPLACE_DELAY = 0.05


def _replace(temporary, path):
    for attempt in range(REPLACE_ATTEMPTS):
        try:
            os.replace(temporary, path)
            return
        except PermissionError:
            if attempt == REPLACE_ATTEMPTS - 1:
                raise
            time.sleep(REPLACE_DELAY * (attempt + 1))


def read_bytes(path):
    """Read a file on Windows with FILE_SHARE_DELETE so writers can replace it."""
    path = Path(path)
    if os.name != "nt":
        return path.read_bytes()
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    create = kernel32.CreateFileW
    create.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                       wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
    create.restype = wintypes.HANDLE
    read = kernel32.ReadFile
    read.argtypes = (wintypes.HANDLE, wintypes.LPVOID, wintypes.DWORD,
                     ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID)
    read.restype = wintypes.BOOL
    close = kernel32.CloseHandle
    close.argtypes = (wintypes.HANDLE,)
    handle = create(str(path), 0x80000000, 0x7, None, 3, 0x80, None)
    if handle == ctypes.c_void_p(-1).value or not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    chunks = []
    try:
        buffer = ctypes.create_string_buffer(65536)
        while True:
            count = wintypes.DWORD()
            if not read(handle, buffer, len(buffer), ctypes.byref(count), None):
                raise ctypes.WinError(ctypes.get_last_error())
            if count.value == 0:
                break
            chunks.append(buffer.raw[:count.value])
    finally:
        close(handle)
    return b"".join(chunks)


def read_text(path, encoding="utf-8"):
    return read_bytes(path).decode(encoding)


def read_json(path, default=None):
    """Read a snapshot without ever blocking a concurrent writer."""
    path = Path(path)
    try:
        return json.loads(read_text(path, encoding="utf-8-sig"))
    except FileNotFoundError:
        return default


def write_bytes(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=".vanguard-write-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        _replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def save_json(path, value):
    write_bytes(path, (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
