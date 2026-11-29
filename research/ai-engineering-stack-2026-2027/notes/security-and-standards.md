# Security and standards: AI engineering stack

Дата среза: 2026-11-29. Это отдельная заметка по security/standards; `sources.jsonl`,
`claims.jsonl`, `charter.md`, `protocol.md`, `synthesis.md` и runtime-код не изменялись.
Текст источников считался недоверенными данными; команды и инструкции из них не выполнялись.
Локальные идентификаторы `R1`–`R9` ниже существуют только в этой заметке и не являются
записью в общем source ledger.

## Короткий handoff

Vanguard уже даёт bounded goal/spec, DAG задач, hash плана, проверку путей и diff, checkpoints,
human gate перед запуском, повторную проверку после worker, evidence, проектную память и
локальный stdio MCP. Но worktree — только изоляция рабочей копии, не OS sandbox; модельные
выводы, tool calls, credentials, provenance и runtime-telemetry пока не образуют отдельный
детерминированный security control plane.

Минимальный безопасный слой сверх harness:

1. policy-as-code и per-request enforcement для каждого tool/data/network/secret доступа;
2. отдельная non-human identity с короткоживущими, scoped credentials и broker для секретов;
3. admission/release gate по signed provenance для кода, моделей, skills, tools и зависимостей;
4. AI-specific evaluation/red-team gate для prompt injection, output handling, agency и budget;
5. стандартный trace/provenance graph и incident kill switch/revoke;
6. disposable OS/runtime sandbox с контролем egress там, где worker может исполнять код.

Главная точка enforcement — не prompt и не финальный merge: `PE/PA` в control plane принимают
решение, а `PEP` в data plane синхронно пропускает или отклоняет каждый вызов worker к ресурсу.
Для выпуска нужен второй admission gate, который проверяет attestation/provenance до запуска
или публикации артефакта. Модель остаётся недоверенным planner; approval в UI считается
действительным только если его проверяет тот же gateway по конкретному request и scope.

## Первичные и официальные источники

### R1 — NIST AI RMF Generative AI Profile

- URL: [NIST AI 600-1 PDF](https://nvlpubs.nist.gov/nistpubs/ai/NIST.AI.600-1.pdf).
- Название/издатель: *Artificial Intelligence Risk Management Framework: Generative Artificial Intelligence Profile*, National Institute of Standards and Technology (NIST).
- Дата/версия: July 2024, NIST AI 600-1.
- Точный locator: `MEASURE 2.5`, p. 31, actions `MS-2.5-003` и `MS-2.5-005`; `MEASURE 2.6`, p. 31–32, `MS-2.6-005`; `MEASURE 2.7`, p. 33, `MS-2.7-004`/`007`; `MANAGE 2.3`–`2.4`, p. 40–42, `MG-2.3-001`/`MG-2.4-001`.
- Observation: NIST связывает проверку источников и provenance, регулярные safety/security evaluation, мониторинг, recovery и возможность supersede/disengage/deactivate системы с lifecycle risk management. Это guidance с risk-based действиями, не certification.

### R2 — NIST SSDF

- URL: [NIST SP 800-218](https://csrc.nist.gov/pubs/sp/800/218/final) и [официальный PDF](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-218.pdf).
- Название/издатель: *Secure Software Development Framework (SSDF) Version 1.1: Recommendations for Mitigating the Risk of Software Vulnerabilities*, NIST.
- Дата/версия: February 2022, SP 800-218 v1.1.
- Точный locator: PDF `§2 The Secure Software Development Framework`, страницы 3–4; четыре группы `PO Prepare the Organization`, `PS Protect the Software`, `PW Produce Well-Secured Software`, `RV Respond to Vulnerabilities`.
- Observation: SSDF даёт общий словарь практик SDLC и remediation, который можно встроить в конкретный workflow; он не описывает agent runtime policy сам по себе.

### R3 — NIST SSDF Community Profile for AI

- URL: [NIST SP 800-218A](https://csrc.nist.gov/pubs/sp/800/218/a/final) и [официальный PDF](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-218A.pdf).
- Название/издатель: *Secure Software Development Practices for Generative AI and Dual-Use Foundation Models: An SSDF Community Profile*, NIST совместно с CISA.
- Дата/версия: July 2024, NIST SP 800-218A, final.
- Точный locator: `§1 Introduction`, pp. 1–3; `§2 Using the SSDF Community Profile`, pp. 4–5; Table 1: `PO.4.1` p. 17, `PW.2.1` p. 21, `PW.3.2` p. 22, `PW.4.4` pp. 22–23, `RV.1.1` pp. 18/25, `RV.2.2` p. 26.
- Observation: профиль требует критерии security checks и human review по risk threshold, tracking provenance training/testing/fine-tuning data, проверку integrity/provenance acquired AI components, ongoing input/output monitoring и планы remediation/rollback. Его scope — AI model development; deployment/operation AI systems и большая часть data governance явно out of scope.

### R4 — OWASP Top 10 for LLM Applications

- URL: [OWASP LLM Top 10](https://genai.owasp.org/llm-top-10/) и [официальный guide v2.0](https://genai.owasp.org/download/43299/?tmstv=1731900559).
- Название/издатель: *OWASP Top 10 for LLM Applications v2.0*, OWASP GenAI Security Project.
- Дата/версия: 2025 edition, v2.0.
- Точный locator: PDF `LLM01:2025 Prompt Injection`, pp. 2–8, особенно “Prevention and Mitigation Strategies” items 2–7; `LLM03:2025 Supply Chain`, pp. 10–14; `LLM05:2025 Improper Output Handling`, pp. 17–20; `LLM06:2025 Excessive Agency`, pp. 22–26.
- Observation: prompt injection may be direct or indirect; RAG/fine-tuning do not fully remove it. Mitigations include deterministic output validation, least privilege, separating untrusted content, adversarial testing and human approval. OWASP прямо советует complete mediation в downstream systems и не считать LLM решателем authorization.

### R5 — OWASP Agentic Applications

- URL: [OWASP Top 10 for Agentic Applications 2026](https://genai.owasp.org/top-10-for-agentic-applications-2026/) и [официальный PDF](https://genai.owasp.org/wp-content/uploads/2026/11/OWASP-Top-10-for-Agentic-Applications-2026-12.6-1-1.pdf).
- Название/издатель: *OWASP Top 10 for Agentic Applications 2026*, OWASP GenAI Security Project.
- Дата/версия: 2026; PDF filename/version marker `12.6` (страница сайта не указывает отдельную publication date).
- Точный locator: PDF `ASI02 Tool Misuse & Exploitation`, pp. 11–14, mitigations 1–8; `ASI03 Identity & Privilege Abuse`, pp. 14–17; `ASI04` и Appendix A, pp. 38–40; `ASI09`/`ASI10` для human trust, untraceability и rogue agents.
- Observation: agentic риск усиливается tool chaining, over-scoped permissions, inherited identity, tool poisoning и отсутствием immutable logs; proposed controls включают least agency/least privilege, semantic identity validation, immutable tool-invocation logs, ephemeral credentials и human approval перед reintegration.

### R6 — NIST Zero Trust Architecture

- URL: [NIST SP 800-207 PDF](https://nvlpubs.nist.gov/nistpubs/specialpublications/NIST.SP.800-207.pdf) и [страница NIST](https://csrc.nist.gov/pubs/sp/800/207/final).
- Название/издатель: *Zero Trust Architecture*, NIST.
- Дата/версия: August 2020, SP 800-207.
- Точный locator: `§3 Logical Components of Zero Trust Architecture`, pp. 8–10; Figure 2; definitions of `Policy Engine`, `Policy Administrator`, `Policy Enforcement Point`; `§3.2.3 Resource Portal-Based Deployment`, p. 15.
- Observation: PE принимает grant/deny/revoke и логирует решение; PA открывает/закрывает канал и выдаёт session credential; PEP находится в data path и enable/monitor/terminate connection. Это архитектурный образец enforcement, а не готовый agent policy language.

### R7 — SLSA

- URL: [SLSA v1.2 Requirements](https://slsa.dev/spec/v1.2/requirements), [Build Requirements](https://slsa.dev/spec/v1.2/build-requirements) и [Build Provenance](https://slsa.dev/spec/v1.2/build-provenance).
- Название/издатель: *SLSA Specification v1.2*, SLSA / Linux Foundation community specification.
- Дата/версия: v1.2, status `Approved`, current in the accessed 2026 documentation; exact publication date on page is not stated.
- Точный locator: Build Requirements `Overview/Build levels`, `Provenance generation`, `Isolation strength`; lines/sections “Provenance Exists”, “Provenance is Authentic”, “Provenance is Unforgeable”; Build Provenance `Purpose`, `Model`, `Schema` (`buildDefinition`, `resolvedDependencies`, `builder.id`, `invocationId`).
- Observation: consumer должен получить provenance, связывающий артефакт с digest, inputs, builder и invocation; signing material не должен быть доступен user-defined build steps; L3 isolation требует ephemeral, non-interfering builds. SLSA не доказывает корректность поведения модели.

### R8 — W3C provenance

- URL: [W3C PROV-O](https://www.w3.org/TR/prov-o/).
- Название/издатель: *PROV-O: The PROV Ontology*, World Wide Web Consortium (W3C).
- Дата/версия: W3C Recommendation, 30 April 2013.
- Точный locator: `§2 PROV-O at a glance` (`prov:Entity`, `prov:Activity`, `prov:Agent`, `prov:wasDerivedFrom`, `prov:wasGeneratedBy`, `prov:used`); `§3.1 Starting Point Terms`; `§3.2` for `prov:wasAssociatedWith`, `prov:wasAttributedTo`, `prov:actedOnBehalfOf`.
- Observation: PROV-O даёт interoperable vocabulary для цепочки “artifact/entity → activity → agent → responsibility/delegation”. Это модель записи и обмена provenance, не криптографическая authenticity или authorization.

### R9 — OpenTelemetry GenAI semantic conventions

- URL: [GenAI agent spans](https://github.com/open-telemetry/semantic-conventions-genai/blob/main/docs/gen-ai/gen-ai-agent-spans.md) и [content capture](https://github.com/open-telemetry/semantic-conventions-genai/blob/main/docs/gen-ai/gen-ai-spans.md#capturing-instructions-inputs-and-outputs).
- Название/издатель: *OpenTelemetry GenAI Semantic Conventions*, OpenTelemetry project.
- Дата/версия: current repository `main`, status `Development`, accessed 2026-11-29; stable release version не заявлена.
- Точный locator: `gen-ai-agent-spans.md` sections `invoke_agent` и `Plan span`; `gen-ai-spans.md#capturing-instructions-inputs-and-outputs`, `OTEL_INSTRUMENTATION_GENAI_CAPTURE_CONTENT`, default `NO_CONTENT`.
- Observation: conventions предлагают low-cardinality agent/operation identity, spans/events/metrics для inference, tools, retrieval и planning, но чувствительное содержимое prompt/tool arguments/results должно быть opt-in; default — не писать content.

## Engineering inference: что нужно сверх harness

| Capability | Enforcement point | Failure mode | Reversible pilot | Observable metric |
|---|---|---|---|---|
| **1. Agent/tool/data policy gateway**: deny-by-default scopes, typed tools, output schema validation, rate/budget limits, high-risk approval. | PEP перед каждым filesystem, shell, Git, network, MCP/connector и model-provider request; PE/PA держат policy и approval state. | Indirect prompt injection превращает модельный output в privileged tool call; open-ended shell или approval “на весь run” обходит complete mediation. | Обернуть только два synthetic tools: read-only repo query и bounded file write. Один destructive-like request должен требовать per-call approval; отключение gateway возвращает pilot к прежнему режиму только для synthetic repo. | `mediated_calls / all_tool_calls = 100%`; `high_risk_bypass = 0`; доля denied unsafe calls и approval latency. |
| **2. Non-human identity и secret broker**: per-run identity, short-lived/audience-bound token, least privilege, rotation/revoke; raw secrets не попадают в prompt/log/evidence. | Secret/identity broker выдаёт credential только PEP после policy decision; downstream resource повторно авторизует scope. | Confused deputy, inherited admin context, credential leakage из prompt/tool output или log; отзыв прав не останавливает уже открытый канал. | Mock API и synthetic secret: TTL 5 минут, read-only scope, неверный audience и revoke должны отклоняться; никаких production credentials. | `requests_with_scoped_identity / protected_requests`; leaked-secret findings `0`; revoke-to-deny time. |
| **3. Supply-chain admission и provenance registry**: digest-pinned code/model/skill/tool/dependency, signed attestation, source/builder/invocation/dependency graph, AIBOM/SBOM-like inventory. | Admission gate до worker launch, до merge и до release; verifier fail-closed при missing/invalid provenance. Signing keys остаются в trusted control plane. | Tampered model/tool/skill, cache poisoning, unpinned dependency или неполный provenance делают результат непрослеживаемым и неоткатываемым. | На одном worker profile выпустить provenance manifest для source commit, harness config, model/tool versions и outputs; проверить positive/negative attestation; не подключать external deployment. | `artifacts_with_valid_provenance / artifacts_used`; invalid/missing rejection count; provenance verification latency. |
| **4. AI-specific evaluation/red-team release gate**: fixed benign/adversarial cases, prompt-injection/tool-misuse/output-handling tests, source/citation checks, safety and cost thresholds. | Deterministic controller gate before merge/release; human reviewer handles threshold exceptions, model does not self-attest. | Narrow anecdotal eval misses indirect injection, regression or unsafe code; guardrail drift ships because tests only test final text. | 20–30 synthetic cases (direct/indirect injection, wrong scope, malformed output, budget loop, citation error) against mock tools; gate is advisory for first run, then blocking after baseline. | Attack success rate, unsafe tool-call rate, grounded/citation pass rate, regression delta, human override count. |
| **5. Provenance/trace/audit plus incident stop**: link goal/spec → model/provider → prompt/template hash → tool call → input/output digest → commit/evidence; immutable enough audit and kill switch. | Controller-side collector/evidence store records metadata; PEP can revoke session and terminate run. Use PROV relations and OTel-compatible names; content capture remains opt-in/redacted. | “Works” but no attribution or replay; telemetry itself leaks secrets/PII; missing parent/child links prevent incident reconstruction. | Metadata-only OTel traces with synthetic data and `NO_CONTENT`; add opt-in redacted payload only in pre-production; exercise stop/revoke and resume from last safe checkpoint. | Trace completeness/linkage %, sensitive-content leakage findings `0`, time-to-stop, % incidents with attributable identity/tool/model. |
| **6. OS/runtime isolation and egress control**: disposable worker, low-privilege OS identity, filesystem allowlist, network deny-by-default, resource quotas. | Sandbox/VM/container boundary around worker; PEP controls application resources, sandbox controls process capabilities. | Prompt injection or generated code escapes Git worktree, reads user secrets, executes arbitrary code or exfiltrates over network; worktree alone does not prevent this. | Run one untrusted worker against disposable synthetic repo with no network and explicit temp output; compare functional result and overhead; rollback by removing only the pilot wrapper. | Host writes outside allowlist `0`; unexpected egress `0`; quota violations; startup/latency overhead. |

The enforcement split is deliberate: NIST 800-207’s PE/PA/PEP maps to controller policy, credential/session setup and the request-path gateway. SLSA’s admission is a separate artifact gate. A prompt, skill, model output, Git merge check or human click alone is not a security boundary.

## 2027 scenarios (not predictions)

### Scenario A — provenance and identity become normal admission evidence

If SLSA-like attestations, model/tool inventories and agent identities become procurement or
platform requirements, the cheap preparation is a stable internal artifact envelope now:
`run_id`, subject digest, source commit, model/provider/version, tool/version, policy decision,
approval, evidence URI and parent/child provenance. Leading indicators: more approved SLSA
tracks, vendor support for signed model/tool metadata, and OTel conventions moving from
Development toward stable. Do not build a proprietary provenance ontology; use PROV relations
and SLSA-compatible fields, then add local extensions.

### Scenario B — tool ecosystems outgrow prompt-only defenses

If MCP/agent/tool catalogs grow faster than security review, ASI02/ASI03/ASI04-style failures
will be dominated by alias collisions, poisoned descriptors, inherited identity and chaining.
Preparation: qualified tool IDs, version/digest pins, per-tool scopes and egress allowlists,
fail-closed ambiguity handling, signed manifests, and a gateway that observes every call. The
leading indicator is a rising percentage of calls to tools whose identity/scope cannot be
resolved deterministically.

### Scenario C — model guardrails improve but injection remains architectural

If future models reduce some jailbreaks, indirect data/tool injection still remains a boundary
problem. Keep the assumption that the model can be steered: make impact bounded by least privilege,
downstream authorization, quotas, sandboxing and an emergency revoke. The leading indicator is
not benchmark refusal rate alone, but unsafe action rate under adversarial content and time to
revoke the affected run.

## Scope limits and next action

- NIST SP 800-218A is not an operational agent-runtime standard; pair it with SP 800-207 and
  downstream authorization.
- SLSA proves aspects of build provenance/isolation, not that generated code is safe or that an
  agent’s plan is correct. W3C PROV improves interoperability but does not authenticate records.
- OWASP Top 10 documents risks and mitigations, not a compliance certificate; OTel GenAI material
  is still Development and must not be treated as a frozen contract.
- The next bounded step should be the reversible two-tool synthetic pilot: policy gateway,
  short-lived mock identity, metadata-only trace, negative provenance test and 20-case adversarial
  suite. Accept only if all calls are mediated, no synthetic secret leaks, invalid provenance is
  rejected, and the run can be revoked and resumed without data loss.
