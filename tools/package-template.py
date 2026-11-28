"""Package reusable source, skills and docs; omit installs, credentials and runtime state."""
import argparse
import os
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXCLUDE = {".git", ".tools", ".venv", ".vanguard", "__pycache__", ".pytest_cache", ".ruff_cache",
           "dist", "learning"}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=str(ROOT.parent / "vanguard-harness-template.zip"))
    args = parser.parse_args()
    output = Path(args.out).resolve()
    with zipfile.ZipFile(output, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for directory, dirs, files in os.walk(ROOT):
            dirs[:] = [d for d in dirs if d not in EXCLUDE and not (Path(directory) / d).is_symlink()]
            for name in sorted(files):
                path = Path(directory) / name
                if path == output or path.is_symlink() or name.endswith((".pyc", ".zip")):
                    continue
                if name == "memory.sqlite3" or name.startswith("memory.sqlite3-"):
                    continue
                if name.startswith(".env") and name != ".env.example":
                    continue
                archive.write(path, "vanguard-harness/" + path.relative_to(ROOT).as_posix())
    with zipfile.ZipFile(output) as archive:
        if archive.testzip() is not None:
            raise RuntimeError("Archive CRC verification failed")
        names = set(archive.namelist())
        runtime_state = [name for name in names if name.startswith("vanguard-harness/learning/")
                         or Path(name).name == "memory.sqlite3"
                         or Path(name).name.startswith("memory.sqlite3-")]
        if runtime_state:
            raise RuntimeError("Runtime learning and memory state must stay out of the template archive")
        for required in ("README.md", "START-HERE-RU.md", "Start Vanguard.cmd",
                         "Connect Vanguard to Codex.cmd", "Start Vanguard Desktop.cmd",
                         "docs/CLIENT-CONNECTIONS.md", "src/vanguard/client_setup.py",
                         "docs/CLI-ANYTHING.md", "src/vanguard/cli_anything.py",
                         "integrations/cli-anything/pyproject.toml", "integrations/cli-anything/uv.lock",
                         ".agents/skills/cli-anything/SKILL.md",
                         ".agents/skills/cli-anything/PROVENANCE.md",
                         ".agents/skills/cli-anything/LICENSE-CLI-ANYTHING.txt",
                         ".agents/skills/cli-anything/references/HARNESS.md",
                         ".agents/skills/cli-anything/references/VANGUARD-INTEGRATION.md",
                         "src/vanguard/mcp_server.py", "tests/test_client_setup.py",
                         "tests/test_mcp_server.py", "tests/test_cli_headless.py",
                         ".agents/skills/vanguard-orchestrator/SKILL.md", "src/vanguard/runner.py",
                         "src/vanguard/sessions.py", "src/vanguard/launcher.py", "docs/specs/durable-local-workers.md",
                         "src/vanguard/learning.py", "tests/test_learning.py",
                         "docs/specs/self-evolving-learning.md",
                         "src/vanguard/desktop.py", "tests/test_desktop.py", "src/vanguard/voice_input.py",
                         "tests/test_voice_input.py", "docs/specs/voice-input.md",
                         "docs/SOFTWARE-LIFECYCLE.md",
                          "src/vanguard/conversations.py", "tests/test_conversations.py",
                          "tests/test_product_skill_routing.py", "docs/UI-UX-SKILLS.md",
                          ".agents/skills/frontend-design/SKILL.md",
                          ".agents/skills/frontend-design/LICENSE.txt",
                          ".agents/skills/frontend-design/PROVENANCE.md",
                          ".agents/skills/product-design-and-ux/SKILL.md",
                          ".agents/skills/product-design-and-ux/LICENSE.md",
                          ".agents/skills/product-design-and-ux/PROVENANCE.md",
                          ".agents/skills/product-discovery/SKILL.md",
                          ".agents/skills/product-discovery/LICENSE.md",
                          ".agents/skills/product-discovery/PROVENANCE.md",
                          ".agents/skills/product-methodology/SKILL.md",
                          ".agents/skills/product-methodology/LICENSE.md",
                          ".agents/skills/product-methodology/PROVENANCE.md",
                          ".agents/skills/web-accessibility/SKILL.md",
                          ".agents/skills/web-accessibility/LICENSE.md",
                          ".agents/skills/web-accessibility/PROVENANCE.md",
                         "research/agent-harness-lifecycle-2026/synthesis.md",
                         "research/agent-harness-lifecycle-2026/notes/modern-web-guidance.md",
                         "src/vanguard/web_guidance.py", "tests/test_modern_web_guidance.py",
                         ".agents/skills/modern-web-guidance/SKILL.md",
                         ".agents/skills/modern-web-guidance/LICENSE",
                         ".agents/skills/modern-web-guidance/PROVENANCE.md",
                         ".agents/skills/vanguard-fast-browser/SKILL.md",
                         "docs/specs/vanguard-fast-browser.md", "docs/fast-browser-benchmark.md",
                         "docs/fast-browser-release.md",
                         "integrations/fast-browser/server.cjs", "integrations/fast-browser/package-lock.json",
                         "tools/fast-browser-setup.py", "tools/benchmark-fast-browser.py",
                         "tests/test_fast_browser_mcp.py", "tests/test_fast_browser_setup.py",
                         "tests/test_fast_browser_benchmark.py",
                         "tests/test_continuation.py", "tests/test_usage.py",
                         "examples/high-extension-loop-demo/README.md",
                         "examples/high-extension-loop-demo/RELEASE.md",
                         "examples/high-extension-loop-demo/loopdemo/__init__.py",
                         "examples/high-extension-loop-demo/tests/test_core.py",
                         "examples/high-extension-loop-demo/research/evidence.md",
                         "uv.lock", "verification.json", "legacy.manifest.json",
                         ".agents/skills/vanguard-build/SKILL.md"):
            if "vanguard-harness/" + required not in names:
                raise RuntimeError("Missing required artifact: " + required)
    print(f"Packaged {len(names)} files: {output} ({output.stat().st_size:,} bytes); CRC verified")


if __name__ == "__main__":
    main()
