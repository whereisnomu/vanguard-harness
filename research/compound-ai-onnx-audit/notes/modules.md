# Инвентаризация модулей

Файлы src/vanguard/*.py перечислены по состоянию рабочей копии. Описания получены из docstring и функций, рекомендации сгруппированы по назначению.

| Файл | Назначение по коду | Решение |
|---|---|---|
| src/vanguard/__init__.py | Vanguard: explicit task contracts and verifiable integration. | Оставить адаптеры и внешний LLM по назначению |
| src/vanguard/__main__.py | ``python -m vanguard`` is equivalent to the ``vanguard`` console script. | Оставить адаптеры и внешний LLM по назначению |
| src/vanguard/agents.py | OpenAI-compatible tool loop and isolated Hermes CLI adapter. | LLM и маршрутизация — только подсказки |
| src/vanguard/analyzer.py | Local static Analyzer v1: guarded scanner -> pure rubric -> two report renderers. | Оставить локальные проверки и отчеты; семантическая оценка лишь дополнительный эксперимент |
| src/vanguard/approvals.py | Short-lived approval tokens issued by the CLI, outside the model channel. | Оставить правила, проверяемый контракт |
| src/vanguard/auto_context.py | Manage explicit, project-local context adapters without touching client-wide setup. | Оставить точную обработку контекста и файлов |
| src/vanguard/budget.py | Durable, cooperative run limits and stop requests. | Оставить правила, проверяемый контракт |
| src/vanguard/check_logs.py | Bounded, redacted check diagnostics stored outside model context. | Оставить локальные проверки и отчеты; семантическая оценка лишь дополнительный эксперимент |
| src/vanguard/check_runtime.py | Optional offline container execution for controller-owned checks. | Оставить локальные проверки и отчеты; семантическая оценка лишь дополнительный эксперимент |
| src/vanguard/citations.py | Verify code locations against immutable Git blobs without executing project code. | Оставить локальные проверки и отчеты; семантическая оценка лишь дополнительный эксперимент |
| src/vanguard/cli.py | Small CLI: configuration, model planning, execution, evidence and memory. | Оставить адаптеры и внешний LLM по назначению |
| src/vanguard/cli_anything.py | Project-scoped CLI-Hub adapter for CLI-Anything. | Оставить проверяемый сбор и транспорт; реранкинг лишь при больших выдачах |
| src/vanguard/client_identity.py | Best-effort client identification without inspecting credentials or chat history. | Оставить точную обработку контекста и файлов |
| src/vanguard/client_sessions.py | Bounded, read-only views of Vanguard and documented local agent histories. | Оставить проверяемый сбор и транспорт; реранкинг лишь при больших выдачах |
| src/vanguard/client_setup.py | Connect supported chat clients to the local, persistent Vanguard runtime. | Оставить адаптеры и внешний LLM по назначению |
| src/vanguard/code_search.py | Bounded literal search in the intersection of a request and task ownership. | Кандидат: семантический поиск только после точного поиска и проверки границ |
| src/vanguard/comparison_view.py | Render a self-contained, accessible comparison of saved run summaries. | Оставить локальные проверки и отчеты; семантическая оценка лишь дополнительный эксперимент |
| src/vanguard/contracts.py | Validate untrusted model output before creating any process or worktree. | Оставить правила, проверяемый контракт |
| src/vanguard/control_plane.py | Small, fail-closed control-plane contracts for durable Vanguard runs. | Оставить правила, проверяемый контракт |
| src/vanguard/conversations.py | Read the durable job artifacts as a compact, project-scoped chat history. | Оставить проверяемый сбор и транспорт; реранкинг лишь при больших выдачах |
| src/vanguard/coordination.py | Project-scoped leases that coordinate independent Vanguard runs. | Оставить детерминированное состояние и интеграцию |
| src/vanguard/data_policy.py | Explain configured worker data boundaries without contacting providers. | Оставить правила, проверяемый контракт |
| src/vanguard/desktop.py | Small local desktop shell for Vanguard; all project state remains in files and Git. | Оставить адаптеры и внешний LLM по назначению |
| src/vanguard/diff_review.py | Advisory, local review of changed lines. Findings never approve or reject a patch. | Оставить локальные проверки и отчеты; семантическая оценка лишь дополнительный эксперимент |
| src/vanguard/dispatch_evidence.py | Append-only policy decisions, dispatch outcomes and observed spend. | Оставить детерминированное состояние и интеграцию |
| src/vanguard/documents.py | Render bounded, structured documents with local tools. | Оставить детерминированную верстку и геометрию; OCR лишь для растрового ввода при необходимости |
| src/vanguard/eval_set.py | Deterministic controller regression eval set. | Оставить локальные проверки и отчеты; семантическая оценка лишь дополнительный эксперимент |
| src/vanguard/evaluation.py | Metadata-only evaluation records for controller observations. | Оставить детерминированное состояние и интеграцию |
| src/vanguard/evaluation_replay.py | Read-only summaries and safe diagnostic checks for a Vanguard run. | Оставить детерминированное состояние и интеграцию |
| src/vanguard/gate.py | Derive the human approval gate from what a plan actually does. | Оставить правила, проверяемый контракт |
| src/vanguard/glyphs.py | Convert isolated handwriting images to a reusable SVG glyph bank. | Оставить детерминированную верстку и геометрию; OCR лишь для растрового ввода при необходимости |
| src/vanguard/handwriting.py | Lay out a document using digitized SVG glyphs and local vector math. | Оставить детерминированную верстку и геометрию; OCR лишь для растрового ввода при необходимости |
| src/vanguard/honcho_memory.py | Transport for project-scoped Honcho memory. | Оставить проверяемый сбор и транспорт; реранкинг лишь при больших выдачах |
| src/vanguard/ink_augment.py | Generate a local, reproducible bank of synthetic handwriting variants. | Оставить детерминированную верстку и геометрию; OCR лишь для растрового ввода при необходимости |
| src/vanguard/ink_carnot.py | Handwritten p-V diagrams for ideal-gas Carnot cycles. | Оставить детерминированную верстку и геометрию; OCR лишь для растрового ввода при необходимости |
| src/vanguard/ink_connections.py | Estimate cursive connections from annotated word images. | Оставить детерминированную верстку и геометрию; OCR лишь для растрового ввода при необходимости |
| src/vanguard/ink_contacts.py | Choose nearby outline contacts when a single extreme gives a poor join. | Оставить детерминированную верстку и геометрию; OCR лишь для растрового ввода при необходимости |
| src/vanguard/ink_cross_section.py | Measure grayscale cross sections of an annotated pen line. | Оставить детерминированную верстку и геометрию; OCR лишь для растрового ввода при необходимости |
| src/vanguard/ink_flow.py | Slowly varying pen motion and ink tone for optional handwritten rendering. | Оставить детерминированную верстку и геометрию; OCR лишь для растрового ввода при необходимости |
| src/vanguard/ink_fragments.py | Extract cautiously aligned short groups from labeled cursive word crops. | Оставить детерминированную верстку и геометрию; OCR лишь для растрового ввода при необходимости |
| src/vanguard/ink_geometry.py | Small vector geometry helpers for safe handwritten joins. | Оставить детерминированную верстку и геометрию; OCR лишь для растрового ввода при необходимости |
| src/vanguard/ink_legibility_audit.py | Audit rendered handwritten page PNGs for places that need human review. | Оставить детерминированную верстку и геометрию; OCR лишь для растрового ввода при необходимости |
| src/vanguard/ink_letters.py | Generate and load bounded synthetic Cyrillic letter variants. | Оставить детерминированную верстку и геометрию; OCR лишь для растрового ввода при необходимости |
| src/vanguard/ink_math_forms.py | Conservative checks for easily confused handwritten math forms. | Оставить детерминированную верстку и геометрию; OCR лишь для растрового ввода при необходимости |
| src/vanguard/ink_pace.py | A bounded simulation of changing writing pace across lines. | Оставить детерминированную верстку и геометрию; OCR лишь для растрового ввода при необходимости |
| src/vanguard/ink_pairs.py | Build joined and separate letter pairs from local handwriting outlines. | Оставить детерминированную верстку и геометрию; OCR лишь для растрового ввода при необходимости |
| src/vanguard/ink_phrases.py | Preserve observed spacing and rhythm across adjacent handwritten words. | Оставить детерминированную верстку и геометрию; OCR лишь для растрового ввода при необходимости |
| src/vanguard/ink_phrases_generate.py | Generate shifted phrase outlines for the text of a local document. | Оставить детерминированную верстку и геометрию; OCR лишь для растрового ввода при необходимости |
| src/vanguard/ink_plot.py | Handwritten coordinate plots with exact mathematical anchors. | Оставить детерминированную верстку и геометрию; OCR лишь для растрового ввода при необходимости |
| src/vanguard/ink_png.py | Rasterize the same vector paths used by handwriting PDF and SVG output. | Оставить детерминированную верстку и геометрию; OCR лишь для растрового ввода при необходимости |
| src/vanguard/ink_profile.py | Measure restrained line variation from labeled horizontal pen marks. | Оставить детерминированную верстку и геометрию; OCR лишь для растрового ввода при необходимости |
| src/vanguard/ink_proportions.py | Bounded word-level proportions learned from annotated Cyrillic samples. | Оставить детерминированную верстку и геометрию; OCR лишь для растрового ввода при необходимости |
| src/vanguard/ink_reference.py | Compare licensed reference outlines with observed handwriting locally. | Оставить детерминированную верстку и геометрию; OCR лишь для растрового ввода при необходимости |
| src/vanguard/ink_selection.py | Sample a coherent sequence of observed forms for one written word. | Оставить детерминированную верстку и геометрию; OCR лишь для растрового ввода при необходимости |
| src/vanguard/ink_sheet.py | Printable handwriting worksheet and normalized scan regions. | Оставить детерминированную верстку и геометрию; OCR лишь для растрового ввода при необходимости |
| src/vanguard/ink_spacing.py | Bounded placement of neighboring ink forms within a word. | Оставить детерминированную верстку и геометрию; OCR лишь для растрового ввода при необходимости |
| src/vanguard/ink_specimens.py | Load explicitly synthetic image-generated handwriting specimens. | Оставить детерминированную верстку и геометрию; OCR лишь для растрового ввода при необходимости |
| src/vanguard/ink_strokes.py | Restrained, continuous pen strokes for vector diagrams. | Оставить детерминированную верстку и геометрию; OCR лишь для растрового ввода при необходимости |
| src/vanguard/ink_style.py | Measure annotated lines and keep their original connected shapes. | Оставить детерминированную верстку и геометрию; OCR лишь для растрового ввода при необходимости |
| src/vanguard/ink_thinning.py | Limit ink thinning while retaining connected strokes and endpoints. | Оставить детерминированную верстку и геометрию; OCR лишь для растрового ввода при необходимости |
| src/vanguard/launcher.py | Human-facing local-agent launcher; existing CLI remains available for automation. | Оставить детерминированное состояние и интеграцию |
| src/vanguard/learning.py | Project-scoped, evidence-backed improvement proposals from durable runs. | Оставить локальные проверки и отчеты; семантическая оценка лишь дополнительный эксперимент |
| src/vanguard/mcp_server.py | Local stdio MCP adapter for client-agnostic Vanguard workflows. | Оставить адаптеры и внешний LLM по назначению |
| src/vanguard/memory.py | Local verified-result memory; Honcho synchronization is an explicit operation. | Кандидат: поиск по смыслу поверх SQLite; точные ссылки и изоляция обязательны |
| src/vanguard/migration_rehearsal.py | Rehearse SQLite SQL migrations on an in-memory copy of a read-only database. | Оставить проверку миграций на копии базы |
| src/vanguard/monitor.py | Project-scoped polling for run status and review-only learning. | Оставить локальные проверки и отчеты; семантическая оценка лишь дополнительный эксперимент |
| src/vanguard/obscura_search.py | Search-only Obscura CDP client. Engine documents stay paused in the network stack. | Оставить проверяемый сбор и транспорт; реранкинг лишь при больших выдачах |
| src/vanguard/opencode_adapter.py | Use an explicitly selected OpenCode provider/model through its installed CLI. | Оставить адаптеры и внешний LLM по назначению |
| src/vanguard/paths.py | Resolve configuration, data and asset paths for every entry point. | Оставить точную обработку контекста и файлов |
| src/vanguard/plan_revision.py | Create a separately reviewed plan revision without modifying the original. | Оставить детерминированное состояние и интеграцию |
| src/vanguard/process.py | Bounded, shell-free subprocess execution; terminate descendants on timeout. | Оставить детерминированное состояние и интеграцию |
| src/vanguard/profiles.py | Resolve configured profiles and recover the saved selection for a continuation. | Оставить адаптеры и внешний LLM по назначению |
| src/vanguard/project_inspection.py | Read-only project inspections and loopback service health checks. | Оставить локальные проверки и отчеты; семантическая оценка лишь дополнительный эксперимент |
| src/vanguard/prompt_context.py | Read project context; run the Codex protocol via trusted Python -I -m vanguard.prompt_context. | Оставить точную обработку контекста и файлов |
| src/vanguard/provenance.py | Report bounded model and environment provenance without prompts or credentials. | Оставить точную обработку контекста и файлов |
| src/vanguard/quality.py | Project-configured quality checks, changed-line coverage and benchmark comparisons. | Оставить локальные проверки и отчеты; семантическая оценка лишь дополнительный эксперимент |
| src/vanguard/read_cache.py | Deduplicate file windows already visible in the current worker context. | Оставить детерминированное состояние и интеграцию |
| src/vanguard/reconciliation.py | Read-only reconciliation of a saved Vanguard run. | Оставить детерминированное состояние и интеграцию |
| src/vanguard/red_team.py | Offline adversarial fixtures for the built-in worker's scope boundaries. | Оставить локальные проверки и отчеты; семантическая оценка лишь дополнительный эксперимент |
| src/vanguard/redact.py | Redact credential-shaped text before it is persisted or shown to a model. | Оставить точную обработку контекста и файлов |
| src/vanguard/requirements_formalizer.py | Local requirements intake, independent of transport and job storage. | Оставить правила, проверяемый контракт |
| src/vanguard/requirements_intake.py | Durable local checkpoints for user requests that have not been planned yet. | Оставить правила, проверяемый контракт |
| src/vanguard/research.py | Versioned, project-local research workspaces and provenance checks. | Оставить проверяемый сбор и транспорт; реранкинг лишь при больших выдачах |
| src/vanguard/review_feedback.py | Explicit, local promotion of reviewed dispatch comments into project memory. | Оставить локальные проверки и отчеты; семантическая оценка лишь дополнительный эксперимент |
| src/vanguard/run_comparison.py | Compare saved run outcomes without invoking a model or executing checks. | Оставить локальные проверки и отчеты; семантическая оценка лишь дополнительный эксперимент |
| src/vanguard/runner.py | Task DAG -> isolated workers -> serialized, checked Git integration. | Оставить детерминированное состояние и интеграцию |
| src/vanguard/session_bundle.py | Portable, explicitly exported session handoffs. Bundles are untrusted evidence. | Оставить проверяемый импорт и экспорт сессий |
| src/vanguard/sessions.py | Durable tool boundaries and bounded handoffs between fresh model contexts. | Оставить детерминированное состояние и интеграцию |
| src/vanguard/skills.py | Portable agent skills: catalog, validation and client installation. | Оставить точную обработку контекста и файлов |
| src/vanguard/source_monitor.py | Bounded, provenance-preserving parsing for allowlisted research feeds. | Оставить проверяемый сбор и транспорт; реранкинг лишь при больших выдачах |
| src/vanguard/steering.py | Durable, attempt-scoped instructions for a running built-in worker. | Оставить детерминированное состояние и интеграцию |
| src/vanguard/step_review.py | Local review notes bound to the exact recorded dispatch step. | Оставить локальные проверки и отчеты; семантическая оценка лишь дополнительный эксперимент |
| src/vanguard/storage.py | Atomic local snapshots. Temporary files stay beside their destination. | Оставить детерминированное состояние и интеграцию |
| src/vanguard/task_templates.py | Read bundled task request templates. | Кандидат: подсказки выбора скилла через планировщик, правила и подтверждение сохраняются |
| src/vanguard/traces.py | Local, payload-free OTLP JSON and cost summaries from validated dispatch evidence. | Оставить локальные проверки и отчеты; семантическая оценка лишь дополнительный эксперимент |
| src/vanguard/update.py | Check the upstream Vanguard repository for a newer release and update this install. | Оставить проверяемый сбор и транспорт; реранкинг лишь при больших выдачах |
| src/vanguard/voice_input.py | Local voice-input primitives for the Vanguard desktop composer. | Кандидат: локальная транскрипция GGUF, отдельный ONNX backend условно |
| src/vanguard/web_guidance.py | Narrow, privacy-conscious adapter for Google's Modern Web Guidance CLI. | Оставить проверяемый сбор и транспорт; реранкинг лишь при больших выдачах |

