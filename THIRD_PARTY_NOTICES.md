# Third-party material

- `.agents/skills/` contains 25 unmodified skills from [Matt Pocock](https://github.com/mattpocock/skills),
  commit `6f7f7831a625f040a8e06a0e7954826b87ce775a`. Their MIT license is
  [POCOCK-LICENSE](.agents/skills/POCOCK-LICENSE). `vanguard-build` is an added local skill.
- `.agents/skills/frontend-design/` contains Anthropic's frontend-design skill at commit
  `e4bb5d960d87126ff3b3a8af1a104b7db67560ba`, licensed under Apache-2.0.
- `.agents/skills/product-design-and-ux/`, `product-discovery/`, `product-methodology/`, and
  `web-accessibility/` contain attributed skills from Magnus Hedemark's
  [agent-skills](https://github.com/magnus919/agent-skills), commit
  `0f83b91d44d692a665b6f487c4f60fac07e632cb`, under MIT. Local routing adaptations are documented
  in each `PROVENANCE.md`; licenses are preserved beside the source.
- `legacy/` is the user's existing Local Agent Harness, preserved as a separate lightweight mode.
- Hermes Agent source and its upstream license are in `.tools/sources/hermes-release/`;
  tag `v0.23.4`, commit `8fc0374447313e276f6b9a2764bfc750190c966a`.
- The local fast-browser adapter downloads `playwright-core@1.65.1` from the npm lockfile at setup;
  the package is Apache-2.0. Microsoft Edge is installed separately and is not redistributed.
- Optional desktop voice input uses `sounddevice` (MIT) and the `transcribe-cpp` Python binding plus
  its native provider from [handy-computer/transcribe.cpp](https://github.com/handy-computer/transcribe.cpp)
  (MIT; native wheel includes ggml, miniz and Silero VAD license notices). Exact package versions are
  pinned by `uv.lock`. Whisper weights stay in the user's LM Studio model cache and are not redistributed.
- The headless client adapter uses the Python MCP SDK (`mcp`, MIT) through the optional `clients`
  dependency group, pinned by `uv.lock`; see its [upstream project](https://github.com/modelcontextprotocol/python-sdk).
- `.agents/skills/cli-anything/` vendors the Codex adapter and methodology/reference resources from
  [HKUDS/CLI-Anything](https://github.com/HKUDS/CLI-Anything), commit
  `34f519533bc175d2fe287ab8316b0dd99bb9cc43`, under Apache-2.0; the full plugin license is kept at
  `.agents/skills/cli-anything/LICENSE-CLI-ANYTHING.txt`. The local CLI-Hub integration guide and
  guardrails are Vanguard-authored. `cli-anything-hub` 0.4.1 is separately installed from its PyPI
  wheel (MIT, trusted-publisher provenance); its exact wheel and transitive hashes are in
  `integrations/cli-anything/uv.lock`.
- Ouroboros, Honcho SDK and optional Codex CLI remain separate installed packages under their
  respective licenses. Their installation does not relicense this repository or its dependencies.
- `.tools/`, `.venv/` and runtime state are excluded from the portable template archive.

The research report summarizes linked sources. External blog posts are not redistributed wholesale.

- .agents/skills/ub-mode/ is a Vanguard-specific adaptation of [unclebob/ub-mode](https://github.com/unclebob/ub-mode), pinned to commit 3da62bf3fcfd2034de41f30d920d2739e566171f under MIT. The full upstream license and copyright notice are preserved in .agents/skills/ub-mode/LICENSE. Adaptation: Vanguard-specific paraphrased skill and evidence summary; retains the upstream MIT notice; companion tools are optional and no numeric quality threshold is adopted.
