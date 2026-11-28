# CLI-Anything skill provenance

- Repository: https://github.com/HKUDS/CLI-Anything
- Source commit: `34f519533bc175d2fe287ab8316b0dd99bb9cc43`
- Upstream adapter: `codex-skill/SKILL.md` and `codex-skill/agents/openai.yaml`
- Upstream methodology/resources: `cli-anything-plugin/HARNESS.md`, `commands/`, `guides/`,
  `repl_skin.py`, `preview_bundle.py`, `skill_generator.py`, `templates/SKILL.md.template`,
  and `docs/PREVIEW_PROTOCOL.md`
- License: Apache-2.0, retained as `LICENSE-CLI-ANYTHING.txt`
- Local changes: broadened skill triggers to include CLI-Hub operation; added Vanguard-specific
  project isolation, approval, telemetry, source-review, and task-routing instructions; added
  `references/VANGUARD-INTEGRATION.md`; updated `agents/openai.yaml` description for both usage and
  builder workflows.

The source tree was fetched at the pinned commit. The preview protocol reference is fetched by its
commit URL, not the moving `main` branch.
