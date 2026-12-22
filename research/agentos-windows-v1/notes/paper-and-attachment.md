# Paper and attachment audit

Accessed 2026-12-12. This note distinguishes source observations from interpretation; product pages describe Microsoft products, while the named arXiv work is a preprint and not implementation evidence.

## Sources checked

1. **AgentOS: From Application Silos to a Natural Language-Driven Data Ecosystem** — Rui Liu et al.; arXiv; submitted 2026-03-09, revised v2 2026-03-11; [abstract/version record](https://arxiv.org/abs/2603.08938) and [full text v2](https://arxiv.org/html/2603.08938v2); source type: primary preprint; trust: high for bibliographic status and what the authors propose, not as empirical validation. Locators: v2 abstract; §2 “Vision”; §3 “Mining User Context”; §3.4 “Evaluation & Benchmarks”; §4 “Challenges and Risks.”
2. **Experimental Agentic Features** — Microsoft Support; originally published 2025-10-16 and page notes updates 2025-11-17/2025-12-05; [official page](https://support.microsoft.com/en-us/windows/ai/ai-features/experimental-agentic-features); source type: official product documentation; trust: high for the stated preview scope and Windows behavior, with the page's preview caveat.
3. **Model Context Protocol (MCP) on Windows** — Microsoft Learn; last updated 2026-06-04; [official overview](https://learn.microsoft.com/en-us/windows/ai/mcp/overview); source type: official product documentation; trust: high for the documented interface, but the page explicitly says some information is prerelease and may change.
4. **Microsoft Execution Containers overview** — Microsoft Learn; current documentation page (accessed 2026-12-12; page itself links versioned releases); [official overview](https://learn.microsoft.com/en-us/windows/apps/develop/mxc/); source type: official product documentation; trust: high for SDK model and stated limits. The overview says backend capabilities vary and Intune policy support is in private preview/varies by agent and scenario. See also its linked platform support/release docs before any deployment.
5. **Overview of Microsoft Agent 365** — Microsoft Learn; last updated 2026-12-09; [official overview](https://learn.microsoft.com/en-us/microsoft-agent-365/overview); source type: official product documentation; trust: high for service scope and availability/licensing.
6. **Agent Registry convergence with Microsoft Agent 365** — Microsoft Learn; accessed 2026-12-12; [official article](https://learn.microsoft.com/en-us/entra/agent-id/agent-registry-convergence); source type: official product documentation; trust: high for distinction between enterprise registry/control plane and Entra Agent ID identity/access.

## Observations

- The arXiv abstract says the authors “propose” a Personal Agent Operating System. Its table of contents calls §2 a “Vision”; §3 frames technical realization as KDD challenges; §3.4 discusses evaluation approaches and future frameworks. The full text reports no implemented AgentOS system, experimental method, measured results, or comparative evaluation. (Source 1: abstract; §§2, 3, 3.4.)
- The paper's concepts—single natural-language interface, intent orchestration, modular skills, context discovery—are research proposals. Its claims that GUI-first systems are inadequate and that an AgentOS will reduce cognitive overhead are argumentative framing in the paper, not quantified findings. (Source 1: §§1.2–1.3, 2.1, 5.)
- Windows agent workspace is real, but Microsoft labels the settings and Copilot Actions experimental/in preview. It is off by default; enabling it requires a device administrator and creates a separate agent account/workspace. Microsoft's docs describe a separate Windows session, scoped access, connector consent, and per-agent permissions; the documented workflow is not evidence that Windows 11 has become a generally available “Agentic OS.” (Source 2: “Enable Experimental Agentic Features,” “What is an agent workspace?,” and “File access in agent workspace.”)
- Windows ODR/MCP is a real platform interface for discovering and controlling MCP connectors. Its overview explicitly says some information is prerelease; it documents local-app and remote MCP servers, per-agent user/admin control, contained sessions by default, and an `odr.exe` management interface. This is a Windows-specific connector registry, not a universal MCP service shared by every client. (Source 3: warning and “About the ODR” / “MCP agent connectors on Windows.”)
- MXC exists as an open-source SDK for policy-described workload execution. The host chooses policy and backend; the selected backend enforces restrictions, and feature/security guarantees vary by backend, release, and host. The overview does not justify treating MXC as an automatic OS-wide sandbox for arbitrary agents; its current integration and enterprise-management coverage is conditional. (Source 4: “What is MXC?,” “How MXC works,” “Why use MXC,” and enterprise deployment note.)
- Microsoft Agent 365 is a current enterprise service for agent inventory, management, governance, security, and business-value reporting; Microsoft documents per-user licensing and qualifying Microsoft 365 prerequisites. Microsoft distinguishes it from Entra Agent ID: Agent 365 is the registry/control plane, while Entra remains the identity/access foundation. (Source 5: “Management,” “Security,” “Availability and prerequisites,” “Plans and licensing”; Source 6: “Registry convergence” and “Which registry should I use today?”)

## Interpretation for Vanguard

The attachment is directionally useful but overstates maturity when it calls Windows 11 an “Agentic OS” and presents these capabilities as a unified native layer already broadly deployed. The cited Windows components are real but have different scopes and preview/availability conditions; Agent 365 is a licensed enterprise management service, not a local personal-agent runtime. Agent ID is an identity construct, not a mechanism that lets Vanguard inspect arbitrary client transcripts.

The paper is useful as a vocabulary and research agenda, not as proof that an AgentOS architecture works or that its promised effects are measured. Transfer the concrete ideas that fit Vanguard's existing implementation: one clear entry point, durable project-scoped state, explicit intent-to-task handoff, user confirmation, limited permissions, and auditable results. Do not copy the paper's speculative data-mining, persistent surveillance, self-evolving, or system-kernel claims into v1.

For this release, local Harness runs and explicit handoff are a better fit than integrating Windows ODR/MXC or changing Windows accounts. Their product-specific contracts and preview/backend constraints would add substantial setup, and neither solves cross-client chat-history compatibility. Keep external client histories opt-in and out of model context unless a separate verified adapter and explicit consent are added.

## Open limitations

- This review verifies the named claims against documentation available on 2026-12-12; Microsoft product status and preview flags can change.
- The arXiv article itself is v2 as of 2026-03-11; this review did not establish later peer review or independent empirical support.
- Official Microsoft product docs establish documented behavior, not that the features are available on this user's Windows build, edition, region, license, or tenant.

## Handoff

Coordinator: add the arXiv abstract and full text as one primary-preprint source record; add Microsoft Support for Windows agent workspace, Microsoft Learn ODR, MXC, Agent 365, and registry/identity distinction as official records. Claims should separately classify “exists,” “preview/conditional availability,” and “not evidence of a complete AgentOS.”
