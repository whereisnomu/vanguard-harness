"""Bounded literal search in the intersection of a request and task ownership."""

import ast
import hashlib
import io
import re
import tokenize
import json
import os
import stat
from contextlib import ExitStack, contextmanager
from functools import lru_cache
from pathlib import Path, PurePosixPath, PureWindowsPath

from . import native_search
from .contracts import owns, safe_relative
from .evaluation import is_link
from .redact import redact

ENTRY_LIMIT = 1000
FILE_LIMIT = 200
BYTE_LIMIT = 8 * 1024 * 1024
FILE_BYTES = 2 * 1024 * 1024
RESPONSE_BYTES = 12000
CACHE_DIRS = {".cache", ".mypy_cache", ".pytest_cache", ".ruff_cache", ".tox", ".nox"}
LINE_BREAKS = "\n\r\v\f\x1c\x1d\x1e\x85\u2028\u2029"


class Skipped(Exception):
    """Fixed reason code, not an OS error that could disclose a path."""


def relative_path(value):
    safe_relative(value)
    path = PurePosixPath(value)
    if path.as_posix() != value.removesuffix("/") or any(
        part.endswith((".", " ")) or PureWindowsPath(part).is_reserved()
        or any(ord(char) < 32 or char in '<>"|' for char in part)
        for part in path.parts
    ):
        raise ValueError("Expected a canonical relative search path")
    value.encode("utf-8")
    return path.as_posix()


def excluded(path, private):
    folded = path.casefold()
    return private(folded) or bool(CACHE_DIRS.intersection(folded.split("/")))


def search_roots(scopes, path=None):
    """Derive literal roots without enumerating any out-of-scope siblings."""
    narrowed = relative_path(path) if path is not None else None
    roots = set()
    for scope in scopes:
        root = scope.rstrip("/")
        if narrowed is None or owns(root, [narrowed + "/"]):
            roots.add(scope)
        elif owns(narrowed, [scope]):
            roots.add(narrowed + ("/" if scope.endswith("/") else ""))
    return sorted(root for root in roots if not any(
        other != root and other.endswith("/") and owns(root.rstrip("/"), [other])
        for other in roots
    ))


@lru_cache(maxsize=1)
def windows_file_api():
    from ctypes import WinDLL, POINTER, wintypes as win

    kernel = WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.argtypes = [win.LPCWSTR, win.DWORD, win.DWORD, win.LPVOID,
                                   win.DWORD, win.DWORD, win.HANDLE]
    kernel.CreateFileW.restype = win.HANDLE
    kernel.GetFinalPathNameByHandleW.argtypes = [win.HANDLE, win.LPWSTR, win.DWORD, win.DWORD]
    kernel.GetFinalPathNameByHandleW.restype = win.DWORD
    kernel.GetFileInformationByHandleEx.argtypes = [win.HANDLE, win.INT, POINTER(win.DWORD), win.DWORD]
    kernel.GetFileInformationByHandleEx.restype = win.BOOL
    kernel.CloseHandle.argtypes = [win.HANDLE]
    return kernel


def _windows_handle_attributes(handle):
    from ctypes import WinError, get_last_error, sizeof
    from ctypes.wintypes import DWORD

    attributes = (DWORD * 2)()
    if not windows_file_api().GetFileInformationByHandleEx(handle, 9, attributes, sizeof(attributes)):
        raise WinError(get_last_error())
    if attributes[0] & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise Skipped("linked_entry")
    return attributes[0]


def _windows_identity(handle):
    from ctypes import WinError, get_last_error, sizeof
    from ctypes.wintypes import DWORD

    # FILE_ID_INFO is a volume serial followed by a 128-bit file ID.
    raw = (DWORD * 6)()
    if not windows_file_api().GetFileInformationByHandleEx(handle, 18, raw, sizeof(raw)):
        raise WinError(get_last_error())
    data = bytes(raw)
    return int.from_bytes(data[:8], "little"), int.from_bytes(data[8:24], "little")


@contextmanager
def windows_handle(path, *, read=False, directory=False, pin_directory=False):
    from ctypes import WinError, create_unicode_buffer, get_last_error, c_void_p

    api = windows_file_api()
    generic_read, read_attributes = 0x80000000, 0x80
    share_read, share_write, open_existing = 1, 2, 3
    open_reparse_point, backup_semantics = 0x00200000, 0x02000000
    path_text = str(path)
    if directory and not path_text.endswith(("\\", "/")):
        # The trailing separator makes the Win32 path open fail for a regular file.
        path_text += "\\"
    share = share_read if read or pin_directory else share_read | share_write
    handle = api.CreateFileW(path_text, generic_read if read else read_attributes, share,
                             None, open_existing, open_reparse_point | backup_semantics, None)
    if handle == c_void_p(-1).value:
        raise WinError(get_last_error())
    try:
        attributes = _windows_handle_attributes(handle)
        if directory and not attributes & stat.FILE_ATTRIBUTE_DIRECTORY:
            raise Skipped("not_directory")
        actual = create_unicode_buffer(32768)
        size = api.GetFinalPathNameByHandleW(handle, actual, len(actual), 0)
        if not 0 < size < len(actual) or Path(actual.value).name != path.name:
            raise Skipped("unsafe_path")
        if directory and (
            not actual.value.startswith("\\\\?\\")
            or Path(actual.value[4:]) != Path(os.path.abspath(path))
        ):
            raise Skipped("unsafe_path")
        yield handle
    finally:
        api.CloseHandle(handle)


@contextmanager
def directory_handle(path, parent_fd=None, expected=None, *, pin=False, retain=False):
    if os.name == "nt":
        with windows_handle(path, directory=True, pin_directory=pin) as handle:
            info = path.lstat()
            if is_link(info):
                raise Skipped("linked_entry")
            if not stat.S_ISDIR(info.st_mode):
                raise Skipped("not_directory")
            if not info.st_ino or _windows_identity(handle) != (info.st_dev, info.st_ino):
                raise Skipped("changed_directory")
            if expected is not None and directory_identity(info) != directory_identity(expected):
                raise Skipped("changed_directory")
            if retain:
                yield handle, directory_identity(info)
            else:
                yield handle if pin else None
    else:
        fd = os.open(path.name if parent_fd is not None else path,
                     os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent_fd)
        try:
            if expected is not None and directory_identity(os.fstat(fd)) != directory_identity(expected):
                raise Skipped("changed_directory")
            yield (fd, directory_identity(os.fstat(fd))) if retain else fd
        finally:
            os.close(fd)


def validate_directory(path, parent_fd, fd, identity=None):
    """Recheck a pinned directory before and after access; POSIX checks are not atomic with rename."""
    if os.name == "nt":
        if identity is None:
            attributes = _windows_handle_attributes(fd)
            if not attributes & stat.FILE_ATTRIBUTE_DIRECTORY:
                raise Skipped("changed_directory")
        try:
            info = path.lstat()
        except FileNotFoundError:
            raise Skipped("changed_directory") from None
        current = directory_identity(info)
        expected = identity if identity is not None else (*_windows_identity(fd), stat.S_IFDIR)
        if is_link(info) or not stat.S_ISDIR(info.st_mode) or not info.st_ino or current != expected:
            raise Skipped("changed_directory")
    else:
        try:
            info = os.stat(path, follow_symlinks=False) if parent_fd is None else entry_stat(path, parent_fd)
        except FileNotFoundError:
            raise Skipped("changed_directory") from None
        expected = identity if identity is not None else directory_identity(os.fstat(fd))
        if directory_identity(info) != expected:
            raise Skipped("changed_directory")


def entry_stat(path, parent_fd):
    if os.name == "nt":
        info = path.lstat()
    else:
        info = os.stat(path.name, dir_fd=parent_fd, follow_symlinks=False)
    if is_link(info):
        raise Skipped("linked_entry")
    return info


def fingerprint(info):
    return [info.st_dev, info.st_ino, info.st_mode, info.st_nlink, info.st_size, info.st_mtime_ns, info.st_ctime_ns]


def directory_identity(info):
    return info.st_dev, info.st_ino, stat.S_IFMT(info.st_mode)


@contextmanager
def file_handle(path, parent_fd, info):
    if os.name == "nt":
        from msvcrt import open_osfhandle

        with windows_handle(path, read=True) as handle:
            if fingerprint(entry_stat(path, parent_fd)) != fingerprint(info):
                raise Skipped("changed_file")
            # The CRT owns its handle; duplicate it so the guard retains its own.
            from _winapi import DuplicateHandle, GetCurrentProcess, DUPLICATE_SAME_ACCESS

            process = GetCurrentProcess()
            dup = DuplicateHandle(process, handle, process, 0, False, DUPLICATE_SAME_ACCESS)
            try:
                fd = open_osfhandle(dup, os.O_RDONLY | os.O_BINARY)
            except BaseException:
                windows_file_api().CloseHandle(dup)
                raise
            try:
                yield fd
            finally:
                os.close(fd)
    else:
        fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent_fd)
        try:
            if fingerprint(os.fstat(fd)) != fingerprint(info):
                raise Skipped("changed_file")
            yield fd
        finally:
            os.close(fd)


@contextmanager
def locate(root, relative, private, visit=lambda: None):
    """Pin ancestry before opening or enumerating the final entry."""
    parts = relative_path(relative).split("/")
    if excluded(relative, private):
        raise Skipped("private_entry")
    with ExitStack() as stack:
        path = root
        fd = stack.enter_context(directory_handle(root))
        for part in parts[:-1]:
            visit()
            path /= part
            info = entry_stat(path, fd)
            fd = stack.enter_context(directory_handle(path, fd, expected=info))
        visit()
        path /= parts[-1]
        yield path, fd, entry_stat(path, fd)


class SiblingLocations:
    """Keep ancestry open for consecutive literal siblings and recheck its identity."""

    def __init__(self, root):
        self.root = root
        self.stack = ExitStack()
        self.parent = None
        self.ancestors = []

    def close(self):
        self.stack.close()
        self.parent = None
        self.ancestors = []

    def validate(self, visit=None):
        for index, (path, parent_fd, fd, identity) in enumerate(self.ancestors):
            if index and visit is not None:
                visit()
            validate_directory(path, parent_fd, fd, identity)

    @contextmanager
    def locate(self, relative, private, visit):
        parts = relative_path(relative).split("/")
        if excluded(relative, private):
            raise Skipped("private_entry")
        parent = tuple(parts[:-1])
        if self.parent != parent:
            self.close()
            try:
                path = self.root
                fd, identity = self.stack.enter_context(directory_handle(path, retain=True))
                self.ancestors.append((path, None, fd, identity))
                for part in parent:
                    visit()
                    path /= part
                    info = entry_stat(path, fd)
                    next_fd, identity = self.stack.enter_context(
                        directory_handle(path, fd, expected=info, retain=True))
                    self.ancestors.append((path, fd, next_fd, identity))
                    fd = next_fd
                self.parent = parent
            except BaseException:
                self.close()
                raise
        else:
            self.validate(visit)
        path, _, fd, _ = self.ancestors[-1]
        visit()
        path /= parts[-1]
        yield path, fd, entry_stat(path, fd)


def read_file_bytes(path, parent_fd, info, account):
    data = bytearray()
    with file_handle(path, parent_fd, info) as fd:
        while len(data) < info.st_size:
            block = os.read(fd, min(65536, info.st_size - len(data)))
            account(len(block))
            if not block:
                break
            data.extend(block)
        if len(data) != info.st_size or fingerprint(entry_stat(path, parent_fd)) != fingerprint(info):
            raise Skipped("changed_file")
    return data


def observation_current(root, relative, observation, private):
    """Checkpoint verification never follows a new alias or reads a grown file."""
    try:
        with locate(Path(root), relative, private) as (path, fd, info):
            if fingerprint(info) != observation["stat"]:
                return False
            expected = observation["sha256"]
            if expected is None:
                return True
            if not stat.S_ISREG(info.st_mode) or info.st_size > FILE_BYTES:
                return False
            data = read_file_bytes(path, fd, info, lambda count: None)
            return hashlib.sha256(data).hexdigest() == expected
    except (ValueError, OSError, Skipped):
        return False


MODES = ("literal", "symbol", "signature", "range", "tests")


def definitions(lines, query, signature):
    try:
        tree = ast.parse("\n".join(lines))
        nodes = [node for node in ast.walk(tree)
                 if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
                 and node.name == query]
        for node in sorted(nodes, key=lambda n: n.lineno):
            start = node.lineno - 1
            excerpt = lines[start:node.end_lineno]
            if signature:
                depth = 0
                for token in tokenize.generate_tokens(io.StringIO("\n".join(excerpt)).readline):
                    if token.type != tokenize.OP:
                        continue
                    if token.string == ":" and depth == 0:
                        row, col = token.end
                        excerpt = excerpt[:row]
                        excerpt[-1] = excerpt[-1][:col]
                        break
                    depth += int(token.string in "([{") - int(token.string in ")]}")
            yield start, excerpt
    except (SyntaxError, ValueError, RecursionError, tokenize.TokenError):
        raise Skipped("syntax_error") from None


def search_code(root, scopes, query, *, private, path=None, context_lines=1, max_results=20, mode="literal",
                observe=lambda path, value: None, engine="auto"):
    """Return bounded JSON data; observations are internal and never sent to the model."""
    return _search_code(root, scopes, query, private=private, path=path, context_lines=context_lines,
                        max_results=max_results, observe=observe, engine=engine, reuse_directories=True, mode=mode)


def _search_code(root, scopes, query, *, private, path=None, context_lines=1, max_results=20,
                 observe=lambda path, value: None, engine="auto", reuse_directories, mode="literal"):
    """Internal implementation; the original traversal is retained for benchmarks."""
    if (not isinstance(query, str) or not 1 <= len(query) <= 256
            or any(char in query for char in LINE_BREAKS)):
        raise ValueError("Use a literal single-line UTF-8 query of 1..256 characters")
    query.encode("utf-8")
    if type(context_lines) is not int or not 0 <= context_lines <= 2:
        raise ValueError("context_lines must be an integer in 0..2")
    if type(max_results) is not int or not 1 <= max_results <= 40:
        raise ValueError("max_results must be an integer in 1..40")
    if path is not None and excluded(relative_path(path), private):
        raise ValueError("Search path is private/runtime data")
    roots = search_roots(scopes, path)
    if path is not None and not roots:
        raise ValueError("Search path is outside the task scope")

    if mode not in MODES:
        raise ValueError("Unknown search mode")
    if mode == "range":
        if not path or not re.fullmatch(r"[1-9]\d*-[1-9]\d*", query):
            raise ValueError("Supply a file path and START-END")
        begin, end = map(int, query.split("-"))
        if not 0 <= end - begin < 400:
            raise ValueError("Expected 1..400 lines")
    scan = native_search.make_scanner("python", "") if mode == "range" else native_search.make_scanner(engine, query)
    root = Path(root).absolute()
    reasons, matches = set(), []
    entries = files = bytes_read = 0

    def visit():
        nonlocal entries
        if entries == ENTRY_LIMIT:
            raise Skipped("entry_limit")
        entries += 1

    def account(count):
        nonlocal bytes_read
        bytes_read += count

    def response():
        return {"complete": not reasons, "reasons": sorted(reasons), "matches": matches,
                "entries": entries, "files": files, "bytes_read": bytes_read}

    def fits():
        return len(json.dumps(response(), ensure_ascii=False).encode("utf-8")) <= RESPONSE_BYTES

    def inspect(target, fd, info, relative, descend, validate=None):
        nonlocal files
        if stat.S_ISDIR(info.st_mode):
            if mode == "range":
                raise Skipped("range_requires_file")
            if not descend:
                raise Skipped("directory_not_owned")
            return children(target, fd, relative, info)
        if not stat.S_ISREG(info.st_mode):
            raise Skipped("non_regular_file")
        filename = target.name
        if mode in ("signature", "symbol") and not filename.endswith((".py", ".pyi")):
            return None
        if mode == "tests" and not (filename.startswith("test_") or filename.endswith("_test.py")
                                    or "tests" in relative.split("/")[:-1]):
            return None
        if files == FILE_LIMIT:
            raise Skipped("file_limit")
        files += 1
        observation = {"stat": fingerprint(info), "sha256": None}
        try:
            if info.st_nlink > 1:
                raise Skipped("hardlinked_file")
            if info.st_size > FILE_BYTES:
                raise Skipped("file_size_limit")
            if info.st_size > BYTE_LIMIT - bytes_read:
                raise Skipped("byte_limit")
            data = read_file_bytes(target, fd, info, account)
            if validate is not None:
                # Discard data if a pinned ancestor was renamed during the read.
                try:
                    validate()
                except (OSError, Skipped):
                    observation = None
                    raise
            observation["sha256"] = hashlib.sha256(data).hexdigest()
        finally:
            if observation is not None:
                observe(relative, observation)
        if b"-----BEGIN " in data and b"PRIVATE KEY-----" in data:
            raise Skipped("private_key")
        try:
            indices, lines = scan(data, max_results - len(matches) + 1)
        except native_search.ScanError as error:
            raise Skipped(str(error)) from None
        if indices and lines is None:
            lines = data.decode("utf-8-sig").splitlines()
        if mode == "range":
            if relative != path or lines is None or end > len(lines):
                raise Skipped("range_unavailable")
            excerpts = [(begin - 1, lines[begin - 1:end])]
        elif mode in ("symbol", "signature"):
            excerpts = definitions(lines or [], query, mode == "signature")
        else:
            excerpts = None
        if excerpts is not None:
            for start, excerpt in excerpts:
                if len(matches) == max_results:
                    raise Skipped("result_limit")
                matches.append({"path": relative, "line": start + 1, "context_start": start + 1,
                                "context": redact("\n".join(excerpt)).split("\n")})
                if not fits():
                    matches.pop()
                    raise Skipped("response_limit")
            return None
        if not indices:
            return None
        for index in indices:
            line = lines[index]
            if len(matches) == max_results:
                raise Skipped("result_limit")
            first = max(0, index - context_lines)
            match = {"path": relative, "line": index + 1, "context_start": first + 1,
                     "context": [redact(text) for text in lines[first:index + context_lines + 1]]}
            matches.append(match)
            if not fits():
                reasons.add("response_limit")
                offset = line.index(query)
                match.update(context_start=index + 1,
                             context=[redact(line)[max(0, offset - 80):offset + len(query) + 80]])
                if not fits():
                    matches.pop()
                    raise Skipped("response_limit")
        return None

    def children(target, parent_fd, relative, info):
        with directory_handle(target, parent_fd, expected=info) as fd:
            with os.scandir(target if fd is None else fd) as listing:
                while True:
                    if entries == ENTRY_LIMIT:
                        # Do not pull even a lookahead entry beyond the hard budget.
                        raise Skipped("entry_limit")
                    entry = next(listing, None)
                    if entry is None:
                        break
                    visit()
                    child = relative + "/" + entry.name
                    try:
                        if excluded(child, private):
                            raise Skipped("private_entry")
                        relative_path(child)
                        if not owns(child, scopes):
                            raise Skipped("outside_scope")
                        target_child = target / entry.name
                        yield target_child, fd, entry_stat(target_child, fd), child, True
                    except ValueError:
                        reasons.add("unsafe_path")
                    except Skipped as error:
                        reasons.add(str(error))
                    except OSError:
                        reasons.add("unreadable_entry")

    def walk():
        siblings = SiblingLocations(root)
        try:
            for scope in roots:
                relative = scope.rstrip("/")
                try:
                    if reuse_directories and not scope.endswith("/"):
                        location = siblings.locate(relative, private, visit)
                    else:
                        siblings.close()
                        location = locate(root, relative, private, visit)
                    with location as (target, fd, info):
                        validate = siblings.validate if reuse_directories and not scope.endswith("/") else None
                        yield target, fd, info, relative, scope.endswith("/"), validate
                except ValueError:
                    reasons.add("unsafe_path")
                except FileNotFoundError:
                    reasons.add("missing_path")
                except OSError:
                    reasons.add("unreadable_entry")
                except Skipped as error:
                    if str(error) == "entry_limit":
                        raise
                    reasons.add(str(error))
        finally:
            siblings.close()

    # Iterative DFS keeps guard handles alive along the active path without recursion.
    stack = [walk()]
    try:
        while stack:
            try:
                entry = next(stack[-1])
            except StopIteration:
                stack.pop()
                continue
            except OSError:
                reasons.add("unreadable_entry")
                stack.pop()
                continue
            try:
                child_iterator = inspect(*entry)
                if child_iterator is not None:
                    stack.append(child_iterator)
            except Skipped as error:
                reason = str(error)
                reasons.add(reason)
                if reason in ("file_limit", "result_limit", "response_limit"):
                    break
            except OSError:
                reasons.add("unreadable_entry")
    except Skipped as error:
        reasons.add(str(error))
    finally:
        for iterator in reversed(stack):
            iterator.close()
    # Final counters/reasons can grow even after the last result was added.
    while not fits():
        reasons.add("response_limit")
        matches.pop()
    return response()
