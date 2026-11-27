"""Create only absent project-local configs; never overwrite user credentials/settings."""
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
home = ROOT / ".tools/hermes-home"
home.mkdir(parents=True, exist_ok=True)
config = home / "config.yaml"
if not config.exists():
    config.write_text('''_config_version: 54
model:
  provider: lmstudio
  default: qwen3.8-9b-abliterated-25
  base_url: http://127.0.0.1:1234/v1
  context_length: 16384
terminal:
  backend: local
  cwd: .
agent:
  max_turns: 24
skills:
  creation_nudge_interval: 0
  external_dirs:
    - ''' + json.dumps(str(ROOT / ".agents/skills").replace("\\", "/")) + '\n', encoding="utf-8")
    print("Created local Hermes model configuration")
servers = {"mcpServers": {"vanguard-ouroboros": {
    "command": str(ROOT / ".tools/ouroboros-env/Scripts/ooo.exe"),
    "args": ["mcp", "serve", "--runtime", "codex", "--llm-backend", "codex"],
    "env": {"OUROBOROS_TELEMETRY": "0"}}}}
path = ROOT / "integrations/mcp.servers.json"
path.parent.mkdir(exist_ok=True)
path.write_text(json.dumps(servers, indent=2) + "\n", encoding="utf-8")
package = ROOT / ".tools/codex/package.json"
if not package.exists():
    package.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ROOT / "integrations/codex.package.json", package)
    shutil.copyfile(ROOT / "integrations/codex.package-lock.json", package.with_name("package-lock.json"))
print("Generated project-local MCP connection file; no global config changed")
