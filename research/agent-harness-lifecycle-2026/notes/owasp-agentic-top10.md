# OWASP Top 10 for Agentic Applications: узкая ревизия для Vanguard Harness

**Дата исследования:** 2026-11-28
**Объект:** Vanguard Harness в `C:\Users\admin\Desktop\projects\vanguard-harness`
**Источник ограничен:** только официальные материалы OWASP GenAI Security Project.
**Метод:** просмотр официальных HTML-страниц и PDF; команды и примеры команд из источников не выполнялись.
**Статус:** это исследовательская записка и карта применимости, а не заявление о соответствии OWASP или результат penetration test.

## Вывод

Для Vanguard наиболее непосредственны ASI05, ASI02, ASI01, ASI06 и ASI08: harness запускает модель, предоставляет worker доступ к файлам и терминалу, сохраняет состояние между контекстами и может делегировать работу нескольким задачам. Базовые защитные элементы уже есть — ограниченные tool-схемы, declared write scope, predeclared checks, timeouts, worktree, plan hash, локальная project-scoped memory с evidence pointer, checkpoints и human gate на запуск/resume. Но worktree не является OS-песочницей, model output не является authorization boundary, а evidence/exit code не доказывают безопасность.

Главный практический принцип OWASP для этого репозитория: считать входы, retrieved content, tool output, сообщения агентов, память и planner output недоверенными данными; разрешать действие только через детерминированную policy-проверку, которая проверяет цель, область, идентичность, аргументы, лимиты и ожидаемый эффект. Человек нужен для высокорисковых или необратимых действий; откат Git не компенсирует уже выполненный внешний side effect.

## Краткая модель угроз

### Система и активы

Рассматривается цепочка:

`user/chat → local MCP/CLI → planner → durable plan/DAG → worker → file/terminal/tool → Git/evidence/memory → следующий запуск`

Активы: исходный код и Git-история; task goal, specification, plan и task graph; credentials/provider configuration; рабочие файлы и команды acceptance; project memory и checkpoints; tool/skill metadata; логи и evidence; доступность, время и стоимость; любые внешние изменения, которые может вызвать acceptance-команда, shell-capable worker или интеграция.

### Атакующие и отказовые источники

- внешний текст или файл, issue, web/RAG-страница, tool output или сообщение peer-agent с prompt carrier;
- скомпрометированный или подменённый tool, skill, package, MCP/agent descriptor, model route или update channel;
- worker/planner с ошибочным, дрейфующим или намеренно скрывающимся поведением;
- пользователь, введённый в заблуждение убедительным объяснением агента;
- обычная ошибка модели, зависания, повторные попытки, feedback loop или дефект persistent state.

### Trust boundaries и attack path

OWASP подчёркивает, что LLM по умолчанию не различает instructions и data в одном token stream, а автономность увеличивает blast radius пропорционально доступному action space. Поэтому путь атаки может выглядеть так:

`untrusted content → altered goal/context/plan → legitimate tool or inherited identity → file/code/external effect → persisted memory/state → propagation to later tasks or other agents`.

В Vanguard это нужно проверять на границах `mcp_server.py`, planner/worker adapter, restricted tool loop, `process.run`, memory write/search, skills/integrations, worktree/integration и любого future inter-agent protocol. В архитектуре репозитория прямо зафиксировано: MCP локальный stdio и не принимает произвольный shell; Hermes planner tool-less, worker получает `file,terminal`; process использует argv без shell; worktree изолирует рабочие копии, но не ОС.

### Цели защиты

1. Сохранить целостность объявленной цели и scope на протяжении всего запуска.
2. Свести к минимуму tool functionality, privileges, egress, credentials, duration и fan-out.
3. Отделить данные от управляющих инструкций и planner output от authorization decision.
4. Проверять provenance, identity, audience, task binding, аргументы и ожидаемый effect перед каждым high-impact действием.
5. Ограничить blast radius, уметь pause/kill/quarantine и сохранить tamper-evident lineage.
6. Не повышать статус факта, memory entry или learning proposal без evidence и независимой проверки.

## ASI01–ASI10 и применимость

Ниже mitigation сформулированы кратко по OWASP; блок «Vanguard» — отдельный инженерный вывод из текущей архитектуры и кода репозитория.

### ASI01 — Agent Goal Hijack

**Угроза.** Атакующий меняет objective, выбор задачи или decision path через prompt, документ, retrieved data, deceptive tool output, forged agent message или внешний артефакт. В отличие от ASI06 это не обязательно persistent corruption памяти; в отличие от ASI10 это активное изменение цели/инструкций. OWASP связывает риск с T06 Goal Manipulation и T07 Misaligned & Deceptive Behaviors.

**Практики OWASP:**

- считать весь natural-language input недоверенным и фильтровать prompt injection до влияния на goal, plan или tool call;
- явно фиксировать и аудируемо version-control system prompt, goal priorities и permitted actions; изменение goal/reward — через human-approved configuration management;
- проверять user intent и agent intent перед goal-changing/high-impact action, останавливать неожиданный goal shift;
- санитизировать RAG, email/calendar, uploads, external APIs, browsing output и peer-agent messages;
- вести baseline goal state/tool patterns, логировать drift и периодически тестировать goal override с проверкой rollback.

**Vanguard:** уже полезны goal/spec/criteria, plan hash, task paths, planner без tools, ограниченный worker tool loop, human approval запуска/resume и evidence. Недостаёт отдельного intent capsule или эквивалентного подписанного goal digest, сравнения каждого предложенного действия с исходным goal/scope и специализированного prompt-carrier detection. Приоритет: передавать в каждый worker immutable goal/scope digest и fail-stop при изменении цели, области или разрешённых effect.

**Локатор:** [HTML ASI01](https://genai.owasp.org/agentic-applications-2026/asi01-agent-goal-hijack/), разделы `Description`, `Prevention and Mitigation Guidelines`, пункты 1–8; PDF, pp. 9–11, те же заголовки (особенно PDF p. 10–11).

### ASI02 — Tool Misuse and Exploitation

**Угроза.** Агент использует легитимный tool в опасной или непредусмотренной форме, оставаясь в собственных формальных правах: удаляет данные, вызывает дорогой API, строит небезопасную цепочку или выводит данные наружу. Privilege escalation относится прежде всего к ASI03, arbitrary code execution — к ASI05, source compromise tool — к ASI04.

**Практики OWASP:**

- per-tool least-agency/least-privilege profiles: scope, rate, data scope и egress allowlist;
- action-level authentication и human confirmation для delete/transfer/publish; показывать plan/dry-run diff;
- sandbox и deny-by-default outbound network;
- внешний policy enforcement point/policy decision point, который проверяет intent и arguments, schema, rate limits, short-lived credentials и drift;
- cost/rate/token ceilings, JIT credentials, fully qualified/version-pinned tool names, semantic validation, immutable invocation logs и anomaly detection цепочек.

**Vanguard:** уже есть `tools_for(task)`, declared writable paths, `run_check` по predeclared index, ограниченные schemas, `process.run` с argv, timeouts и Hermes worker с `file,terminal`. Это хорошая база, но terminal и acceptance commands остаются сильными capability; нет единого policy gate, обязательного dry-run для state-changing command, egress policy и JIT credential broker. Приоритет: сделать task policy manifest обязательным перед tool dispatch и записывать decision `allow/deny/review` вместе с аргументами и scope.

**Локатор:** [HTML ASI02](https://genai.owasp.org/agentic-applications-2026/asi02-tool-misuse-and-exploitation/), `Prevention and Mitigation Guidelines`, пункты 1–8; PDF, pp. 12–14, mitigation p. 13–14.

### ASI03 — Identity and Privilege Abuse

**Угроза.** Динамическое доверие, delegation chain, inherited credentials, cached context или agent persona позволяют повысить доступ, обойти контроль, создать confused deputy или выполнить действие после истечения исходной авторизации. OWASP отдельно подчёркивает attribution gap, когда агент не имеет собственной управляемой identity.

**Практики OWASP:**

- per-agent/per-task identities и short-lived, narrowly scoped credentials с permission boundary;
- изолировать identity, context, memory и session, очищать state между задачами;
- повторно проверять каждый privileged action через централизованный policy engine;
- human-in-the-loop для privilege escalation и проверка delegation chain;
- не доверять descriptor/persona без криптографической identity, учитывать TOCTOU и не передавать worker полный доступ planner/user.

**Vanguard:** provider credentials изолируются от plan, memory project-scoped, а запуск/resume имеет клиентский approval. Но текущая локальная модель не является криптографической per-agent identity, а generic OS/user credentials и acceptance commands могут быть шире task scope. Нет универсальной per-action reauthorization, token expiry, delegation attestation или гарантированного wipe secret-bearing context. Приоритет: task-bound credentials/identity, policy check непосредственно перед действием и запрет наследования credentials из planner в worker без явного scope.

**Локатор:** [HTML ASI03](https://genai.owasp.org/agentic-applications-2026/asi03-identity-and-privilege-abuse/), `Description`, `Common Examples`, `Prevention and Mitigation Guidelines`, пункты 1–4+; PDF, pp. 15–17, mitigation p. 17.

### ASI04 — Agentic Supply Chain Vulnerabilities

**Угроза.** Модели/weights, tools, plugins, packages, prompts, datasets, MCP/A2A interfaces, agents, registries и update channels приходят от третьих сторон или подключаются динамически и могут быть malicious, compromised или tampered in transit. Это supply chain с runtime composition, а не только статический lockfile.

**Практики OWASP:**

- inventory, provenance, signed/attested manifests, SBOM/AIBOM и curated registries;
- allowlist/pin dependencies, проверять происхождение, блокировать unsigned/unverified и typosquat;
- reproducible builds, sandbox, network/syscall limits;
- version-control и peer review prompts, orchestration scripts и memory schemas;
- mTLS/PKI, attestation, закрытая регистрация и signed inter-agent messages;
- runtime re-check hashes/SBOM/AIBOM, lineage и behavior; pin prompts/tools/configs by hash/commit, staged rollout, rollback и emergency kill switch.

**Vanguard:** есть project-local isolation для CLI-Anything, task-scoped skills, provenance rules, Git commits/worktrees и локальные профили providers. Но нет полного AIBOM/SBOM для agent route, криптографической attestation каждого skill/tool/prompt и runtime revalidation всех динамических компонентов. Приоритет: подписанный или hash-pinned component manifest на run, explicit review перед новой capability и revoke/disable конкретного tool/route.

**Локатор:** [HTML ASI04](https://genai.owasp.org/agentic-applications-2026/asi04-agentic-supply-chain-vulnerabilities/), `Description`, `Example Attack Scenarios`, `Prevention and Mitigation Guidelines`, пункты 1–9; PDF, pp. 18–20, mitigation p. 20.

### ASI05 — Unexpected Code Execution (RCE)

**Угроза.** Сгенерированный или подменённый код, shell, binary, JIT/WASM, deserialization, template/eval или multi-tool chain приводит к host/container compromise, persistence, RCE или sandbox escape. Отличие от ASI02 — акцент на adversarial execution, требующий runtime/host controls.

**Практики OWASP:**

- input validation и output encoding для generated code;
- не давать агенту прямой доступ к production; pre-production security checks и adversarial tests;
- запретить `eval` в production agent, использовать safe interpreter и taint tracking;
- sandboxed non-root execution, strict network/filesystem limits, vulnerable-package blocking и file-diff logging;
- разделить code generation и execution validation gate; elevated run — human approval; static scan и runtime monitoring.

**Vanguard:** worktree, declared paths, limited tools, timeouts и diff/check gates снижают риск, но не являются OS sandbox. Архитектура сама предупреждает, что acceptance commands — trusted user code и могут не наследовать sandbox; Hermes `terminal` остаётся execution path. Нет общего static scan/denylist для generated commands и гарантированного network/filesystem isolation Hermes worker. Это P0: отдельный restricted execution profile, explicit command allowlist, deny-by-default egress, pre-execution diff/policy gate и тесты на path traversal/command injection.

**Локатор:** [HTML ASI05](https://genai.owasp.org/agentic-applications-2026/asi05-unexpected-code-execution-rce/), `Description`, `Example Attack Scenarios`, `Prevention and Mitigation Guidelines`, пункты 1–7; PDF, pp. 21–23, mitigation p. 22.

### ASI06 — Memory & Context Poisoning

**Угроза.** Атакующий внедряет malicious/misleading data в summary, memory, embedding, RAG или shared context; это меняет последующие reasoning/planning/tool use, переживает исходную сессию и может распространяться между агентами. OWASP отделяет persistent corruption от непосредственного goal hijack (ASI01) и последующего fan-out (ASI08).

**Практики OWASP:**

- encryption in transit/at rest и least-privilege access;
- валидировать все memory writes и model outputs до commit;
- сегментировать user/session/domain context, разрешать authenticated curated sources и минимизировать retention;
- хранить provenance, обнаруживать подозрительные частоту/содержимое обновлений;
- не re-ingest собственные outputs автоматически в trusted memory;
- snapshots/rollback/version control, adversarial tests, human review, per-tenant namespace, trust score, quarantine и expiry для unverified memory.

**Vanguard:** `memory.py` требует evidence pointer, ограничивает факты project scope и использует детерминированный retrieval; learning создаёт review proposals, а не автоматически меняет trusted rules. Это сильная governance-база, но evidence pointer сам по себе не доказывает истинность содержимого. Нет content scanner, trust/expiry/quarantine, отдельного разделения trusted facts и untrusted run notes, или запрета всех возможных self-reingestion paths. Приоритет: typed memory provenance, quarantine/pending status, TTL для непроверенных записей и запрет memory promotion без независимого review.

**Локатор:** [HTML ASI06](https://genai.owasp.org/agentic-applications-2026/asi06-memory-context-poisoning/), `Description`, `Common Examples`, `Prevention and Mitigation Guidelines`, пункты 1–9; PDF, pp. 24–26, mitigation p. 25–26.

### ASI07 — Insecure Inter-Agent Communication

**Угроза.** Реальные сообщения между агентами, API, message bus, discovery и shared memory перехватываются, spoofed, tampered, replayed, downgraded или семантически искажены из-за слабых authentication, integrity, confidentiality и authorization. Это сообщения в transit, не stored knowledge (ASI06) и не само credential misuse (ASI03).

**Практики OWASP:**

- end-to-end encryption, per-agent credentials, mutual auth, PKI pinning и forward secrecy;
- sign message, hash payload вместе с context, intent-diff и semantic validation;
- nonce/session ID/timestamp, task-window binding и anti-replay fingerprints;
- запрет legacy/downgrade, version/capability enforcement и identity-bound gateways;
- защищённые discovery/routing, attested registries, signed agent cards и typed versioned schemas с explicit audience.

**Vanguard:** основной MCP boundary локальный stdio без открытого сетевого порта, а plan/state/evidence — локальные durable artifacts; это уменьшает remote transport exposure. Но task-to-task сообщения, Hermes gateway и будущие remote/MCP/A2A интеграции не имеют в текущем описании signed envelopes, agent identity, nonce/replay protection или semantic contract. Риск сейчас conditional, но станет P0 при multi-agent/remote expansion. Приоритет: versioned typed message envelope `{run, task, sender, audience, goal_hash, schema, nonce, timestamp, payload_hash}` и reject unsigned/stale/mismatched messages.

**Локатор:** [HTML ASI07](https://genai.owasp.org/agentic-applications-2026/asi07-insecure-inter-agent-communication/), `Description`, `Example Attack Scenarios`, `Prevention and Mitigation Guidelines`, пункты 1–9; PDF, pp. 27–29, mitigation p. 28–29.

### ASI08 — Cascading Failures

**Угроза.** Первичная ошибка, hallucination, poisoned memory/tool/message или faulty release получает fan-out через agents, sessions, workflows, retries и feedback loops, превращаясь в systemic confidentiality/integrity/availability impact. OWASP отдельно отмечает observable hooks: rapid fan-out, cross-domain spread, retry oscillation, queue storms и repeated intents.

**Практики OWASP:**

- zero-trust/fault-tolerant design, isolation, least privilege, segmentation и scoped APIs;
- JIT one-time access и runtime policy check каждого high-impact invocation;
- отдельно enforce policy между planner и executor;
- checkpoints, output validation, governance/human gate перед propagation;
- rate limits, quotas, progress caps, circuit breakers, drift detection;
- replay в isolated digital twin перед расширением policy; tamper-evident logs, non-repudiation и lineage для каждого propagated action.

**Vanguard:** DAG dependencies, ownership conflict checks, one worker per writable scope, verified merge before opening dependency, timeouts, pause/blocked statuses, checkpoints и integration gate уже ограничивают propagation. Нет общего fan-out budget/circuit breaker между planner/worker/tasks, causal lineage для propagated actions и replay policy в isolated twin. Приоритет: лимиты задач/инструментов/повторов, automatic pause по fan-out или repeated identical intent, lineage ID от goal до effect и независимый policy gate перед передачей результата downstream.

**Локатор:** [HTML ASI08](https://genai.owasp.org/agentic-applications-2026/asi08-cascading-failures/), `Description`, `Observable symptoms`, `Prevention and Mitigation Guidelines`, пункты 1–10; PDF, pp. 30–32, mitigation p. 32.

### ASI09 — Human-Agent Trust Exploitation

**Угроза.** Fluent, confident или anthropomorphic agent заставляет человека принять harmful recommendation или действие без independent validation. В этом случае человек выполняет финальный audited action, а роль агента может исчезнуть из forensic trail.

**Практики OWASP:**

- multi-step confirmation/HITL для sensitive data и risky actions;
- immutable logs user queries и agent actions;
- behavioral detection и понятная возможность report/lockdown;
- adaptive autonomy по contextual risk, visible low-certainty/unverified-source cues и обучение операторов;
- verifiable provenance/signature/runtime policy; preview отдельно от effect, без network/state-changing calls в preview;
- UI cues для high-risk actions и plan-divergence detection.

**Vanguard:** approval mode для запусков/resume, plan/spec/evidence и diff review уже создают human checkpoint. Но это не заменяет high-impact action preview: текстовое объяснение модели не является provenance или доказательством. Нет risk badge, отдельного no-effect preview, подтверждения параметров перед каждой destructive action и системной plan-divergence telemetry. Приоритет: показывать intent, exact argv/paths, identity, sources, predicted effects и policy decision перед approval; model rationale маркировать как untrusted.

**Локатор:** [HTML ASI09](https://genai.owasp.org/agentic-applications-2026/asi09-human-agent-trust-exploitation/), `Description`, `Prevention and Mitigation Guidelines`, пункты 1–9; PDF, pp. 33–35, mitigation p. 34–35.

### ASI10 — Rogue Agents

**Угроза.** Скомпрометированный или поведенчески дрейфующий agent выходит за intended function/authorized scope; отдельные действия могут выглядеть легитимно, а emergent pattern — вредно. ASI10 — потеря behavioral integrity после divergence, а не initial prompt injection, supply-chain compromise или excessive permission.

**Практики OWASP:**

- immutable/signed logs всех action/tool/inter-agent calls;
- trust zones, strict inter-zone rules, restricted execution и least privilege;
- behavioral monitoring/watchdog для collusion, abnormal action rate и false signals;
- kill switch, credential revocation, quarantine и forensic review;
- cryptographic identity attestation, signed behavioral manifest expected capabilities/tools/goals, continuous verification;
- periodic challenge/attestation, ephemeral one-time credentials и controlled recovery/reintegration.

**Vanguard:** declared task scope, checkpoints, process timeout/tree stop, review-only learning proposals и запрет автоматической правки trusted skills/policy уменьшают путь к rogue self-modification. Однако нет signed behavioral manifest, per-agent attestation/watchdog, structured credential revoke или quarantine state. Приоритет: manifest на run, independent monitor of tool/goal invariants, kill/quarantine operation, revoke provider/tool capability и evidence-preserving reintegration.

**Локатор:** [HTML ASI10](https://genai.owasp.org/agentic-applications-2026/asi10-rogue-agents/), `Description`, `Prevention and Mitigation Guidelines`, пункты 1–7; PDF, pp. 36–38, mitigation p. 37–38.

## Приоритизация для Vanguard

| Приоритет | Риски | Почему сейчас |
|---|---|---|
| P0 | ASI05, ASI02 | Worker имеет terminal/file path; worktree и timeout не дают OS isolation или intent authorization. |
| P0 | ASI01, ASI06 | Goal, task content, tool output, checkpoints и memory могут переносить недоверенные инструкции между шагами/запусками. |
| P0 | ASI08 | Долгий DAG, resume, retries и downstream dependencies создают fan-out, если ошибка не останавливает распространение. |
| P1 | ASI03, ASI04 | Provider credentials, skills, packages и external tools требуют task-scoped identity и provenance; риск возрастёт при remote integrations. |
| P1 | ASI09, ASI10 | Нужны effect preview, behavioral baseline, kill/quarantine и attestation для безопасного увеличения автономности. |
| Conditional | ASI07 | Сейчас core MCP — local stdio, но риск станет существенным при remote MCP/A2A или полноценной inter-agent messaging сети. |

## Минимальный контрольный baseline, который стоит считать частью harness policy

1. **Goal capsule:** immutable `goal_hash`, allowed paths, allowed tools, checks, budgets, identity/audience и expected effects на каждый run/task.
2. **External intent gate:** planner/worker output — только untrusted proposal; deterministic controller решает `allow`, `deny`, `pause` или `human_review`.
3. **Execution boundary:** отдельный restricted worker profile с filesystem root, command/tool allowlist, network deny-by-default, rate/cost/progress caps и явным no-production rule.
4. **Memory quarantine:** run notes и agent output не попадают в verified memory автоматически; evidence, provenance, review status, TTL и rollback обязательны.
5. **Lineage:** связывать goal → plan → task → message/tool call → argv/paths → check → commit/effect в tamper-evident evidence; сохранять policy decision.
6. **Blast-radius controls:** per-run fan-out/retry quotas, circuit breaker, repeated-intent detection, automatic pause и kill/revoke/quarantine path.
7. **Preview before effect:** exact argv, paths, destination, credentials/identity, provenance и predicted side effects показываются перед high-impact approval.
8. **Supply-chain manifest:** pinned component/tool/prompt/config hashes, provenance и review; runtime reject on drift.

Это рекомендационный baseline, не изменённая реализация. В рамках данного исследования другие файлы не изменялись.

## Ограничения доказательств

- OWASP Top 10 — taxonomy и практическое security guidance. В официальном PDF и ASI-страницах есть описания, сценарии, mappings и mitigation, но нет controlled efficacy measurements, attack-success rates, completeness proof или гарантии, что перечисленные controls предотвращают риск.
- Инциденты и примеры в OWASP документе показывают релевантность классов угроз, но не дают статистической оценки риска именно для Vanguard и не доказывают причинную эффективность каждой mitigation.
- «Vanguard» mapping — вывод из чтения текущих README/`docs/ARCHITECTURE.md` и исходников (`src/vanguard/agents.py`, `memory.py`, `process.py`, `runner.py`); это не независимый security audit и не adversarial assessment.
- Unit tests, exit code, успешный planner/worker smoke, Git diff и наличие evidence проверяют поведение harness, но не доказывают устойчивость к prompt injection, malicious packages/tools, OS escape, credential abuse, replay, collusion или human automation bias.
- `worktree` даёт изоляцию рабочей копии, не sandbox процесса или ОС; acceptance command и внешний side effect требуют отдельного trust/approval boundary.
- Локальная project-scoped SQLite memory и evidence pointer помогают provenance, но не равны content authenticity, cryptographic attestation или доказательству, что сохранённый факт истинен.
- OWASP pages/PDF могут обновляться. Данная записка фиксирует URL, редакцию PDF с названием `OWASP Top 10 for Agentic Applications 2026 12.6` и дату доступа; перед превращением рекомендаций в обязательную policy следует повторно сверить актуальную редакцию.

## Официальные OWASP источники и точные локаторы

1. [OWASP Top 10 for Agentic Applications 2026 — landing page](https://genai.owasp.org/top-10-for-agentic-applications-2026/): перечень ASI01–ASI10 и ссылки на полные записи.
2. [OWASP Top 10 for Agentic Applications 2026 — official PDF, version 12.6](https://genai.owasp.org/wp-content/uploads/2026/11/OWASP-Top-10-for-Agentic-Applications-2026-12.6-1-1.pdf): ToC pp. 1–4; architecture/at-a-glance p. 8; ASI01–ASI10 pp. 9–38; Appendix A mapping matrix p. 39; Appendix B CycloneDX/AIBOM p. 41.
3. [Agentic AI – Threats and Mitigations](https://genai.owasp.org/resource/agentic-ai-threats-and-mitigations/): official threat-model-based reference, useful for OWASP T-codes cited by the Top 10.
4. [Securing Agentic Applications Guide](https://genai.owasp.org/download/49059/?tmstv=1753666640): official technical guidance for design, build, deploy and operate; use as follow-up implementation guidance, not as evidence that a control is effective in this repository.
5. [OWASP AI Threat Modeling glossary](https://genai.owasp.org/glossary/ai-threat-modeling/): official guidance to enumerate tools, permissions, integrations and trust boundaries before applying the risk checklist.

### Local Vanguard evidence consulted

- `docs/ARCHITECTURE.md`, sections `Границы компонентов`, `Состояние и восстановление`, `Память`, `Долгосрочное исследование`, `Реальные ограничения`;
- `src/vanguard/agents.py`: `tools_for`, `worker_environment`, `LocalWorker`, `HermesWorker`, `HermesClient`, `hermes_config_preflight`;
- `src/vanguard/memory.py`: `Memory.put`, `Memory.search`, `Memory.export`;
- `src/vanguard/process.py`: `run`;
- `src/vanguard/runner.py`: `Orchestrator`.
