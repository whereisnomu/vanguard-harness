# Modern Web Guidance: Harness integration note

**Checked:** 2026-11-28  
**Status:** integrated in Vanguard 0.7.0; local model quality and user workflow still need a pilot.

## Evidence

- Google's [Modern Web Guidance repository](https://github.com/GoogleChrome/modern-web-guidance) provides an agent skill and a CLI to search and retrieve focused browser-platform guidance. The corpus covers HTML, CSS, DOM/JavaScript, accessibility, forms, performance and security, with compatibility and fallback information. The upstream plugin is under Apache-2.0. It is useful as just-in-time reference; it does not establish that a model will follow the result correctly.
- The upstream repository's self-reported evaluation dashboard shows improved benchmark performance when guidance is supplied. This is a vendor evaluation, not an independent study, and does not measure this Harness or Qwen 9B. Treat it as a reason to run a local pilot, not a promised quality gain.
- Chrome's [practitioner article](https://developer.chrome.com/blog/top-10-things-ai-gets-wrong-in-web-dev) provides concrete failure classes: focus and inertness, reduced motion, native form states/autofill, touch and scroll, dialog/popover, color-scheme, runtime responsive behavior, layout shifts, DOM XSS, and image priority. Use it to inform targeted retrieval and review; don't turn it into a universal checklist.
- [JavaScript Weekly #811](https://javascriptweekly.com/issues/811) is a curated discovery source that links the Chrome article and other ecosystem items. Technical requirements should be traced to the original docs/articles, not inferred from newsletter selection or sponsor copy.

## Harness choice

The planner routes tasks that change HTML, CSS, DOM or browser-side JavaScript to the `modern-web-guidance` skill. The worker searches at implementation start, retrieves only matching guides and checks browser support/fallbacks. Backend-only tasks do not carry the skill, saving prompt and tool-schema context.

The local OpenAI-compatible worker gets one narrow `modern_web_guidance` tool with `search` and `retrieve`; it cannot shell out, run a broad legacy scan or read an arbitrary path. The adapter pins npm package `1.0.2` and corpus `2026_11_16-268fb9ea`, sets `DISABLE_TELEMETRY=1`, uses a Harness-local ignored npm cache, restricts search phrases and guide IDs, and only reads bounded `mwg-guide-*.md` files from the OS temp folder. It launches Node with an allowlisted environment and blank npm user/global configuration so ambient API tokens and npm credentials are not inherited. Codex/Hermes get the skill instructions and pinned commands, with telemetry and npm config explicitly disabled, but their own execution environment remains responsible for its process isolation. First use requires Node.js 22+ and network access; downloaded package data can then be cached locally.

The npm package remains executable code under the current OS account; the narrow adapter reduces accidental authority but is not an OS sandbox. Vanguard's Git worktrees do not change that boundary.

The tool intentionally omits `legacy-scan`; a low-context local worker should use focused queries or ask the coordinator to decompose broad modernization into small target-specific tasks. Origin Trial and other volatile features remain human-gated under the upstream policy.

## Validation still needed

Run a small local comparison on representative UI tasks: baseline vs guide-enabled Qwen 9B, same prompt/spec and checks, then compare accepted quality, browser compatibility findings, human rework, latency and prompt/context size. Vendor benchmark figures do not answer those local questions. Keep this skill loaded only for applicable tasks and review retrieved sources as untrusted data.
