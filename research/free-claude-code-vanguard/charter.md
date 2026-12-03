# Research charter

## Primary question

Проверяемое практическое сравнение локального Vanguard Harness с публичным Free Claude Code (Alishahryar1/free-claude-code): разные уровни задачи, архитектура, durable orchestration, провайдеры/модели, Git/integration, evidence/acceptance, memory/research, безопасность, интерфейсы, зрелость, лицензии и приоритеты улучшений Vanguard.

## Durable goal

- Objective: дать пользователю проверяемое русскоязычное сравнение FCC и Vanguard с практическим выбором по сценариям.
- Success criteria: зафиксировать точные снимки; сопоставить продуктовые границы по реализации и официальной документации; связать выводы с источниками/claims; перечислить ограничения и приоритетные улучшения; пройти Vanguard provenance validation.
- Status: complete.
- Source: user-request.
- Next action: если пользователь имел в виду другой проект, заменить FCC target и повторить сравнение.

## Scope and exclusions

- Scope: compare the product boundary, architecture, model/provider routing, orchestration, Git workflow, acceptance evidence, memory/research, trust boundaries, installation/configuration, maturity and license of this checkout against the public upstream `Alishahryar1/free-claude-code` (FCC). Inspect implementation and official docs; separate stated features from code-verified behavior. Report best-fit use cases and 3–5 prioritized, costed improvements for Vanguard.
- Exclusions: no performance/model-quality benchmark, no installation or execution of FCC, no claims about provider quotas beyond current upstream descriptions, no review of every FCC integration, no security audit, no edits to existing Vanguard files, no tests, no Git mutation, and no broad claim that one project is universally better. The research folder is the only allowed write area.

## Subquestions

1. What user problem and product boundary does FCC cover, and how does its request path differ from Vanguard's orchestration path?
2. Which features are evidenced in each implementation for provider/harness support, durable work, Git isolation/integration and verification?
3. What do the two projects expose for memory/research, permissions and trust boundaries, interfaces and operations?
4. Which project fits which workflows, and what small improvements would materially close Vanguard's relevant gaps?

## Inclusion and completion criteria

- Include current local Vanguard README/docs/source and the official FCC repository README, license, project metadata and source files.
- Use source-level evidence for implementation comparisons; README-only claims must be labeled as claims.
- Record access date and an upstream commit snapshot where available. Each comparison conclusion links through claims to a source and exact section/file locator.
- Finish with a concise Russian synthesis, bounded recommendations with rough implementation cost, unresolved evidence, and a successful Vanguard research validation.

## Completion criteria

- Each substantive conclusion is linked to one or more source records and a specific locator.
- Contradictory or missing evidence and unresolved questions are made explicit.
- A reviewer can trace the synthesis back through claims to sources.

## Research owner and start date

- Owner: user
- Started: 2026-12-02T21:41:18.476130+00:00
