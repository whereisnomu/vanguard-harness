"""Controller-side VS Code live UI gate status helper."""

import argparse
import json
import subprocess
import time
from pathlib import Path

from vanguard.app_adapters import VSCodeSettingsAdapter
from vanguard.app_runtime import AppRuntime
from vanguard.app_transactions import AppTransactionJournal


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-root", required=True, type=Path)
    parser.add_argument("--code", type=Path, help="Exact installed Code.exe to use")
    parser.add_argument("--ui-observation", type=Path,
                        help="Controller-produced JSON observation; never inferred from settings.json")
    args = parser.parse_args(argv)
    if args.code is not None:
        return run_pilot(args.run_root, args.code)
    observation = None
    if args.ui_observation is not None:
        observation = json.loads(args.ui_observation.read_text(encoding="utf-8"))
    result = AppRuntime.vscode_ui_gate(args.run_root, observation=observation)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0 if result["verdict"] == "pass" else 2


def run_pilot(run_root, code):
    """Run file transaction, owned launches, independent read-back and rollback."""
    run_root = run_root.resolve()
    code = code.resolve(strict=True)
    if not code.is_file() or code.name.lower() != "code.exe":
        raise ValueError("--code must name the exact installed Code.exe")
    user_data = run_root / "user-data"
    extensions = run_root / "extensions"
    user_dir = user_data / "User"
    user_dir.mkdir(parents=True, exist_ok=True)
    extensions.mkdir(parents=True, exist_ok=True)
    settings = user_dir / "settings.json"
    settings.write_text('{"editor.tabSize":2,"editor.detectIndentation":false}\n', encoding="utf-8")
    document = run_root / "test.txt"
    document.write_text("one\ntwo\n", encoding="utf-8")
    adapter = VSCodeSettingsAdapter(user_data)
    target = str(settings)
    journal = AppTransactionJournal(run_root / "app-transactions.json")
    operation_id = "vscode-tabsize-4"
    version = subprocess.run([str(code), "--version"], check=True, capture_output=True,
                             text=True, timeout=15).stdout.splitlines()[0]
    result = journal.apply(operation_id=operation_id, adapter=adapter, target=target, value=4)
    if result["status"] != "applied":
        raise RuntimeError(f"VS Code setting apply stopped in {result['status']}")
    read_back = adapter.read(target)
    if read_back != 4:
        raise RuntimeError("independent settings file read-back did not equal 4")

    launches = []
    for phase in ("apply", "rollback"):
        current_version = subprocess.run([str(code), "--version"], check=True, capture_output=True,
                                         text=True, timeout=15).stdout.splitlines()[0]
        if current_version != version:
            raise RuntimeError("Code.exe version changed during pilot")
        process = subprocess.Popen([str(code), f"--user-data-dir={user_data}",
                                    f"--extensions-dir={extensions}", "--new-window", str(document)],
                                   cwd=run_root, stdin=subprocess.DEVNULL,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        launches.append({"phase": phase, "pid": process.pid, "version": current_version})
        time.sleep(2)
        if process.poll() is None:
            process.terminate()
            process.wait(timeout=5)
        if phase == "apply":
            result = journal.verify(operation_id=operation_id, adapter=adapter, target=target)
            if result["status"] != "verified":
                raise RuntimeError("setting changed before rollback")
            result = journal.rollback(operation_id=operation_id, adapter=adapter, target=target)
            if result["status"] != "rolled_back" or adapter.read(target) != 2:
                raise RuntimeError(f"rollback did not restore 2: {result['status']}")
    artifact = {"code": str(code), "version": version, "launches": launches,
                "file_read_back": 4, "rollback_read_back": adapter.read(target),
                "ui": "blocked-live until controller observation"}
    (run_root / "vscode-pilot.json").write_text(json.dumps(artifact, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(artifact, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
