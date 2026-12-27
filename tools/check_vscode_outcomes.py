"""Controller-side live gate for a disposable VS Code settings profile."""

import argparse
import ctypes
import ctypes.wintypes
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import uuid
from pathlib import Path

from vanguard.app_adapters import VSCodeSettingsAdapter
from vanguard.app_runtime import AppRuntime
from vanguard.app_transactions import AppTransactionJournal
from vanguard.artifacts import ArtifactCollector
from vanguard.evaluation import revision
from vanguard.outcomes import OutcomeStore

_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_MAX_UI_BYTES = 10 * 1024 * 1024
_STATUS_BAR = re.compile(r"^(?:Spaces|Пробелы):\s*([1-8])$")


class ControllerObservationMissing(RuntimeError):
    """The native UI evidence input was not supplied by the controller."""


def _file_product_version(code):
    """Read Code.exe version resources without starting VS Code or touching a profile."""
    if os.name != "nt":
        raise RuntimeError("VS Code live pilot requires Windows file-version metadata")

    version = ctypes.WinDLL("version", use_last_error=True)
    version.GetFileVersionInfoSizeW.argtypes = [ctypes.c_wchar_p, ctypes.POINTER(ctypes.wintypes.DWORD)]
    version.GetFileVersionInfoSizeW.restype = ctypes.wintypes.DWORD
    version.GetFileVersionInfoW.argtypes = [ctypes.c_wchar_p, ctypes.wintypes.DWORD,
                                            ctypes.wintypes.DWORD, ctypes.wintypes.LPVOID]
    version.GetFileVersionInfoW.restype = ctypes.wintypes.BOOL
    version.VerQueryValueW.argtypes = [ctypes.wintypes.LPVOID, ctypes.c_wchar_p,
                                       ctypes.POINTER(ctypes.wintypes.LPVOID),
                                       ctypes.POINTER(ctypes.wintypes.UINT)]
    version.VerQueryValueW.restype = ctypes.wintypes.BOOL

    path = str(code)
    ignored = ctypes.wintypes.DWORD()
    size = version.GetFileVersionInfoSizeW(path, ctypes.byref(ignored))
    if not size:
        raise OSError(ctypes.get_last_error(), "unable to read Code.exe version resource", path)
    buffer = ctypes.create_string_buffer(size)
    if not version.GetFileVersionInfoW(path, 0, size, buffer):
        raise OSError(ctypes.get_last_error(), "unable to load Code.exe version resource", path)

    info_pointer = ctypes.wintypes.LPVOID()
    info_size = ctypes.wintypes.UINT()
    if not version.VerQueryValueW(buffer, "\\", ctypes.byref(info_pointer), ctypes.byref(info_size)):
        raise OSError(ctypes.get_last_error(), "Code.exe version resource has no fixed info", path)

    class FixedFileInfo(ctypes.Structure):
        _fields_ = [("signature", ctypes.wintypes.DWORD), ("struct_version", ctypes.wintypes.DWORD),
                    ("file_version_ms", ctypes.wintypes.DWORD), ("file_version_ls", ctypes.wintypes.DWORD),
                    ("product_version_ms", ctypes.wintypes.DWORD),
                    ("product_version_ls", ctypes.wintypes.DWORD)]

    info = ctypes.cast(info_pointer, ctypes.POINTER(FixedFileInfo)).contents
    if info.signature != 0xFEEF04BD or info_size.value < ctypes.sizeof(FixedFileInfo):
        raise ValueError("Code.exe fixed version resource is invalid")
    parts = [info.product_version_ms >> 16, info.product_version_ms & 0xFFFF,
             info.product_version_ls >> 16, info.product_version_ls & 0xFFFF]
    while len(parts) > 3 and parts[-1] == 0:
        parts.pop()
    return ".".join(str(part) for part in parts)


def _is_link(path):
    info = path.lstat()
    return path.is_symlink() or bool(
        getattr(info, "st_file_attributes", 0) & getattr(ctypes.wintypes, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    )


def _sha256_file(path):
    if _is_link(path) or not path.is_file():
        raise ValueError("settings evidence path must be a regular, non-linked file")
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(64 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build_launch_argv(code, user_data, extensions, document):
    """Build the only supported launch command: exact Code.exe plus disposable paths."""
    return [str(code), f"--user-data-dir={user_data}", f"--extensions-dir={extensions}",
            "--new-window", str(document)]


def _stop_owned_code(process, identity):
    if process is None:
        return
    if AppRuntime._process_identity(process) != identity:
        raise RuntimeError("owned Code.exe identity changed; refusing shutdown")
    if process.poll() is not None:
        return
    if os.name == "nt":
        result = subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                                stdin=subprocess.DEVNULL, capture_output=True, check=False, timeout=10)
        if result.returncode != 0 and process.poll() is None:
            raise RuntimeError("unable to stop the exact disposable Code.exe process tree")
    else:
        process.terminate()
    process.wait(timeout=10)


def _launch_owned_code(code, user_data, extensions, document, *, cwd, launcher, sleeper):
    argv = build_launch_argv(code, user_data, extensions, document)
    flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
    process = launcher(argv, cwd=cwd, shell=False, stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags)
    identity = AppRuntime._process_identity(process)
    sleeper(2)
    if process.poll() is not None:
        raise RuntimeError("owned Code.exe exited before controller UI observation")
    return process, identity


def _pilot_root(run_root, repo_root):
    repo_path = Path(repo_root).expanduser().absolute()
    if _is_link(repo_path):
        raise ValueError("repository root cannot be a link or reparse point")
    repo_root = repo_path.resolve(strict=True)
    vanguard_root = repo_root / ".vanguard"
    runs_path = vanguard_root / "runs"
    if _is_link(vanguard_root) or _is_link(runs_path) or not runs_path.is_dir():
        raise ValueError("pilot run root must be inside the repository .vanguard/runs directory")
    runs_root = runs_path.resolve(strict=True)
    run_root = Path(os.path.abspath(os.fspath(Path(run_root).expanduser())))
    if run_root.parent != runs_root:
        raise ValueError("pilot run root must be a direct child of repository .vanguard/runs")
    if run_root.exists():
        if _is_link(run_root) or not run_root.is_dir():
            raise ValueError("pilot run root must be a regular directory")
        if next(run_root.iterdir(), None) is not None:
            raise FileExistsError("pilot run root is not empty; refusing to overwrite existing files")
    else:
        run_root.mkdir()
    return run_root, repo_root


def _read_controller_observation(input_stream, *, phase, expected, run_root):
    line = input_stream.readline()
    if not line:
        raise ControllerObservationMissing("controller CUA observation was not supplied")
    try:
        value = json.loads(line)
    except json.JSONDecodeError as error:
        raise ValueError("controller UI observation must be one JSON object") from error
    required = {"phase", "observed", "effective_tab_size", "status_bar_text", "window_title", "screenshot"}
    if not isinstance(value, dict) or set(value) != required:
        raise ValueError("controller UI observation has an invalid shape")
    if value["phase"] != phase or value["observed"] is not True:
        raise ValueError("controller UI observation is incomplete or bound to another phase")
    if type(value["effective_tab_size"]) is not int or value["effective_tab_size"] != expected:
        raise ValueError("controller UI tab size does not match the expected value")
    status_text = value["status_bar_text"]
    match = _STATUS_BAR.fullmatch(status_text) if isinstance(status_text, str) else None
    if match is None or int(match.group(1)) != expected:
        raise ValueError("controller UI status bar does not show the expected tab size")
    title = value["window_title"]
    if (not isinstance(title, str) or not title or len(title) > 256
            or any(ord(char) < 32 for char in title) or "test.txt" not in title.lower()):
        raise ValueError("controller UI window is not the disposable test.txt document")

    source = Path(os.path.abspath(os.fspath(Path(value["screenshot"]).expanduser())))
    try:
        source.relative_to(run_root)
    except ValueError as error:
        raise ValueError("controller screenshot must be inside the disposable run root") from error
    current = run_root
    for part in source.relative_to(run_root).parts:
        current = current / part
        if _is_link(current):
            raise ValueError("controller screenshot path crosses a link or reparse point")
    if not source.is_file() or source.stat().st_size > _MAX_UI_BYTES:
        raise ValueError("controller screenshot is missing or oversized")
    image = source.read_bytes()
    if len(image) < len(_PNG_SIGNATURE) or not image.startswith(_PNG_SIGNATURE):
        raise ValueError("controller screenshot is not a PNG image")

    collector = ArtifactCollector(run_root)
    pointer = collector.collect(image, name=f"vscode-tabsize-{expected}-{phase}.png",
                                media_type="image/png", collector="controller-ui")
    observation = {
        "observed": True,
        "source": "controller-cua",
        "phase": phase,
        "expected_tab_size": expected,
        "effective_tab_size": expected,
        "status_bar_text": status_text,
        "window_title": title,
        "artifact": pointer,
    }
    gate = AppRuntime.vscode_ui_gate(run_root, observation=observation)
    if gate["verdict"] != "pass":
        raise ValueError(f"controller UI evidence did not pass: {gate['reason']}")

    return observation, pointer, image


def _record_ui_observation(run_root, run_id, candidate_revision, phase, observation, pointer):
    criterion = "vscode-ui-tabsize-4" if phase == "apply" else "vscode-ui-tabsize-2"
    expected = observation["expected_tab_size"]
    evidence = f'{observation["status_bar_text"]}; window={observation["window_title"]}'
    return OutcomeStore(run_root, run_id).record(
        task_id="vscode-live-pilot", attempt=1, criterion_id=criterion,
        revision=candidate_revision, verdict="pass", observer="controller",
        expected=f"VS Code UI shows Spaces: {expected} for test.txt",
        observed=evidence, artifacts=[pointer],
    )


def _independent_tab_size(settings):
    value = json.loads(settings.read_text(encoding="utf-8"))
    return value.get("editor.tabSize") if isinstance(value, dict) else None


def _recover_transaction(journal, adapter, target, operation_id):
    """Reconcile before cleanup rollback; never overwrite a conflicting app value."""
    try:
        result = journal.reconcile(operation_id=operation_id, adapter=adapter, target=target)
    except KeyError:
        return None
    if result["status"] in {"applied", "verified"}:
        result = journal.rollback(operation_id=operation_id, adapter=adapter, target=target)
    return result


def run_pilot(run_root, code, *, repo_root=None, primary_settings=None,
              candidate_root=None, input_stream=None, output_stream=None, launcher=None, sleeper=None):
    """Run apply/read-back/reopen, controller CUA, rollback/reopen, and CUA again."""
    repo_root = Path(repo_root or Path(__file__).resolve().parents[1])
    run_root, repo_root = _pilot_root(run_root, repo_root)
    candidate_root = Path(candidate_root or Path(__file__).resolve().parents[1]).resolve(strict=True)
    code = Path(code).expanduser()
    if _is_link(code):
        raise ValueError("--code cannot be a link or reparse point")
    code = code.resolve(strict=True)
    if not code.is_file() or code.name.lower() != "code.exe":
        raise ValueError("--code must name the exact installed Code.exe")
    if primary_settings is None:
        raise ValueError("--primary-settings is required to prove the main profile stayed unchanged")
    primary_settings = Path(primary_settings).expanduser()
    if _is_link(primary_settings):
        raise ValueError("--primary-settings cannot be a link or reparse point")
    primary_settings = primary_settings.resolve(strict=True)
    try:
        primary_settings.relative_to(run_root)
    except ValueError:
        pass
    else:
        raise ValueError("primary profile settings cannot be inside the disposable run root")
    primary_before = _sha256_file(primary_settings)

    user_data = run_root / "user-data"
    extensions = run_root / "extensions"
    user_dir = user_data / "User"
    user_dir.mkdir(parents=True, exist_ok=False)
    extensions.mkdir(exist_ok=False)
    settings = user_dir / "settings.json"
    settings.write_text('{"editor.tabSize":2,"editor.detectIndentation":false}\n',
                        encoding="utf-8", newline="\n")
    document = run_root / "test.txt"
    document.write_text("one\ntwo\n", encoding="utf-8", newline="\n")

    adapter = VSCodeSettingsAdapter(user_data)
    target = str(settings)
    journal = AppTransactionJournal(run_root / "app-transactions.json")
    operation_id = "vscode-tabsize-4"
    run_id = uuid.uuid4().hex[:12]
    input_stream = input_stream or sys.stdin
    output_stream = output_stream or sys.stdout
    launcher = launcher or subprocess.Popen
    sleeper = sleeper or time.sleep
    version = _file_product_version(code)
    candidate_revision = revision(candidate_root)
    launches = []
    process = None
    process_identity = None
    completed = False
    report = {
        "run_id": run_id,
        "code": str(code),
        "version": version,
        "revision": candidate_revision,
        "user_data": str(user_data),
        "extensions": str(extensions),
        "document": str(document),
        "operation_id": operation_id,
        "file_read_back": {},
        "ui": {},
        "launches": launches,
    }

    try:
        inspected = journal.inspect(adapter=adapter, target=target)
        if inspected["value"] != 2:
            raise RuntimeError("disposable VS Code profile did not start at tabSize=2")
        result = journal.apply(operation_id=operation_id, adapter=adapter, target=target, value=4)
        if result["status"] != "applied":
            raise RuntimeError(f"VS Code setting apply stopped in {result['status']}")
        report["file_read_back"]["apply"] = _independent_tab_size(settings)
        if report["file_read_back"]["apply"] != 4:
            raise RuntimeError("independent settings file read-back did not equal 4")

        if _file_product_version(code) != version:
            raise RuntimeError("Code.exe version changed during pilot")
        process, process_identity = _launch_owned_code(
            code, user_data, extensions, document, cwd=run_root, launcher=launcher, sleeper=sleeper,
        )
        launches.append({"phase": "apply", "pid": process.pid, "identity": list(process_identity)})
        output_stream.write(json.dumps({
            "event": "awaiting-controller-ui-observation",
            "phase": "apply",
            "expected_status_bar": "Spaces: 4",
            "document": str(document),
        }, ensure_ascii=False) + "\n")
        output_stream.flush()
        observation, pointer, _ = _read_controller_observation(
            input_stream, phase="apply", expected=4, run_root=run_root,
        )
        if revision(candidate_root) != candidate_revision:
            raise RuntimeError("candidate revision changed during the apply observation")
        entry = _record_ui_observation(run_root, run_id, candidate_revision, "apply", observation, pointer)
        report["ui"]["apply"] = {"verdict": entry["verdict"], "status_bar_text": observation["status_bar_text"],
                                  "window_title": observation["window_title"],
                                  "artifact": entry["artifacts"][0]}

        _stop_owned_code(process, process_identity)
        process = process_identity = None
        result = journal.verify(operation_id=operation_id, adapter=adapter, target=target)
        if result["status"] != "verified":
            raise RuntimeError("setting changed before rollback")
        result = journal.rollback(operation_id=operation_id, adapter=adapter, target=target)
        if result["status"] != "rolled_back":
            raise RuntimeError(f"rollback did not restore the before value: {result['status']}")
        report["file_read_back"]["rollback"] = _independent_tab_size(settings)
        if report["file_read_back"]["rollback"] != 2:
            raise RuntimeError("independent rollback read-back did not equal 2")

        if _file_product_version(code) != version:
            raise RuntimeError("Code.exe version changed during pilot")
        process, process_identity = _launch_owned_code(
            code, user_data, extensions, document, cwd=run_root, launcher=launcher, sleeper=sleeper,
        )
        launches.append({"phase": "rollback", "pid": process.pid, "identity": list(process_identity)})
        output_stream.write(json.dumps({
            "event": "awaiting-controller-ui-observation",
            "phase": "rollback",
            "expected_status_bar": "Spaces: 2",
            "document": str(document),
        }, ensure_ascii=False) + "\n")
        output_stream.flush()
        observation, pointer, _ = _read_controller_observation(
            input_stream, phase="rollback", expected=2, run_root=run_root,
        )
        if revision(candidate_root) != candidate_revision:
            raise RuntimeError("candidate revision changed during the rollback observation")
        entry = _record_ui_observation(run_root, run_id, candidate_revision, "rollback", observation, pointer)
        report["ui"]["rollback"] = {"verdict": entry["verdict"],
                                     "status_bar_text": observation["status_bar_text"],
                                     "window_title": observation["window_title"],
                                     "artifact": entry["artifacts"][0]}
        _stop_owned_code(process, process_identity)
        process = process_identity = None

        report["file_read_back"]["final"] = _independent_tab_size(settings)
        if report["file_read_back"]["final"] != 2:
            raise RuntimeError("final disposable profile read-back did not equal 2")
        if _file_product_version(code) != version:
            raise RuntimeError("Code.exe version changed during pilot")
        primary_after = _sha256_file(primary_settings)
        report["main_profile_unchanged"] = primary_after == primary_before
        if not report["main_profile_unchanged"]:
            raise RuntimeError("primary VS Code settings fingerprint changed during pilot")
        report["transaction_status"] = journal.reconcile(
            operation_id=operation_id, adapter=adapter, target=target,
        )["status"]
        if report["transaction_status"] != "rolled_back":
            raise RuntimeError("journal did not reconcile to rolled_back")
        report["status"] = "passed"
        report["ui_verdict"] = "passed"
        completed = True
        return_code = 0
    except ControllerObservationMissing as error:
        report["status"] = "blocked-live"
        report["ui_verdict"] = "blocked"
        report["blocker"] = str(error)
        return_code = 2
    except Exception as error:
        report["status"] = "failed"
        report["ui_verdict"] = "blocked" if not report["ui"] else "failed"
        report["blocker"] = f"{type(error).__name__}: {error}"
        return_code = 1
    finally:
        if process is not None:
            _stop_owned_code(process, process_identity)
        if not completed:
            _recover_transaction(journal, adapter, target, operation_id)
        report_path = run_root / "vscode-pilot.json"
        with report_path.open("x", encoding="utf-8", newline="\n") as stream:
            json.dump(report, stream, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)
            stream.write("\n")
        output_stream.write(json.dumps(report, ensure_ascii=False, sort_keys=True) + "\n")
        output_stream.flush()
    return return_code


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-root", required=True, type=Path)
    parser.add_argument("--repo-root", type=Path, help="Repository containing the disposable run directory")
    parser.add_argument("--candidate-root", type=Path, help="Git worktree under test (defaults to this helper's checkout)")
    parser.add_argument("--code", type=Path, help="Exact installed Code.exe to use")
    parser.add_argument("--primary-settings", type=Path,
                        help="Main profile settings.json; only its SHA-256 is read before and after")
    parser.add_argument("--ui-observation", type=Path,
                        help="Controller-produced JSON with a verified run-local screenshot pointer")
    args = parser.parse_args(argv)
    if args.code is not None:
        return run_pilot(args.run_root, args.code, repo_root=args.repo_root,
                         candidate_root=args.candidate_root, primary_settings=args.primary_settings)
    observation = None
    if args.ui_observation is not None:
        observation = json.loads(args.ui_observation.read_text(encoding="utf-8"))
    result = AppRuntime.vscode_ui_gate(args.run_root, observation=observation)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0 if result["verdict"] == "pass" else 2


if __name__ == "__main__":
    raise SystemExit(main())
