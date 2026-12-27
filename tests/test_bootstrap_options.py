import os
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
POWERSHELL = shutil.which("pwsh") or shutil.which("powershell")


def bootstrap_preview(tmp_path, *options):
    if not POWERSHELL:
        pytest.skip("PowerShell is required for bootstrap previews")
    script = tmp_path / "tools/bootstrap.ps1"
    script.parent.mkdir()
    shutil.copyfile(ROOT / "tools/bootstrap.ps1", script)
    metadata = subprocess.run(
        [POWERSHELL, "-NoProfile", "-NonInteractive", "-Command",
         "(Get-Command $env:VANGUARD_TEST_SCRIPT).Parameters.Keys -join ','"],
        env={**os.environ, "VANGUARD_TEST_SCRIPT": str(script)}, capture_output=True, text=True, check=True,
    ).stdout
    # Never run an older script that does not support a network-free preview.
    for parameter in ("WhatIf", "WithHermes", "WithOuroboros", "WithCodex"):
        assert parameter in metadata.split(",")
    result = subprocess.run(
        [POWERSHELL, "-NoProfile", "-NonInteractive", "-File", str(script), "-WhatIf", *options],
        capture_output=True, text=True, check=True,
    )
    return result.stdout + result.stderr


@pytest.mark.parametrize("options,expected,absent", [
    ((), (), ("fetch-upstream", "ouroboros.requirements", "npm.cmd", "--extra dev",
              "--extra honcho", "--extra voice")),
    (("-WithHermes",), ("fetch-upstream",), ("ouroboros.requirements", "npm.cmd")),
    (("-WithOuroboros",), ("ouroboros.requirements",), ("fetch-upstream", "npm.cmd")),
    (("-WithCodex",), ("npm.cmd",), ("fetch-upstream", "ouroboros.requirements")),
    (("-WithHermesHoncho",), ("fetch-upstream", "plugins install honcho"),
     ("ouroboros.requirements", "npm.cmd")),
    (("-WithAgents",), ("fetch-upstream", "ouroboros.requirements", "npm.cmd", "plugins install honcho"), ()),
])
def test_bootstrap_preview_selects_only_requested_integrations(tmp_path, options, expected, absent):
    output = bootstrap_preview(tmp_path, *options)
    assert "sync" in output
    for item in expected:
        assert item in output
    for item in absent:
        assert item not in output


@pytest.mark.parametrize("option,created,absent", [
    ("--hermes", ".tools/hermes-home/config.yaml", ("integrations/mcp.servers.json", ".tools/codex")),
    ("--ouroboros", "integrations/mcp.servers.json", (".tools/hermes-home", ".tools/codex")),
    ("--codex", ".tools/codex/package.json", (".tools/hermes-home", "integrations/mcp.servers.json")),
])
def test_configure_only_selected_integration(tmp_path, option, created, absent):
    tools = tmp_path / "tools"
    tools.mkdir()
    script = tools / "configure-integrations.py"
    shutil.copyfile(ROOT / "tools/configure-integrations.py", script)
    if option == "--codex":
        integrations = tmp_path / "integrations"
        integrations.mkdir()
        (integrations / "codex.package.json").write_text("{}", encoding="utf-8")
        (integrations / "codex.package-lock.json").write_text("{}", encoding="utf-8")
    subprocess.run([sys.executable, str(script), option], check=True, capture_output=True)
    assert (tmp_path / created).exists()
    assert all(not (tmp_path / path).exists() for path in absent)


def test_ouroboros_preserves_other_mcp_servers(tmp_path):
    tools = tmp_path / "tools"
    tools.mkdir()
    script = tools / "configure-integrations.py"
    shutil.copyfile(ROOT / "tools/configure-integrations.py", script)
    path = tmp_path / "integrations/mcp.servers.json"
    path.parent.mkdir()
    path.write_text(json.dumps({"mcpServers": {"other": {"command": "existing"}}}), encoding="utf-8")
    subprocess.run([sys.executable, str(script), "--ouroboros"], check=True, capture_output=True)
    servers = json.loads(path.read_text(encoding="utf-8"))["mcpServers"]
    assert servers["other"] == {"command": "existing"}
    assert "vanguard-ouroboros" in servers
