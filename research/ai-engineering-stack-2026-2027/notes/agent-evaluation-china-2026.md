# Agent evaluation, tracing, reliability and debugging: China + international primary sources

Дата среза: **2026-11-29**. Дата проверки веб-источников: **2026-11-29**.
Scope: первичные китайские и международные papers, official repositories, official benchmark
pages и материалы CAICT/MIIT за 2023–2026 годы. Цель — не рейтинг моделей, а переносимые
механизмы для Vanguard: сценарные evals, tool-call correctness, state-transition traces,
failure taxonomy, replay и human gates.

Эта заметка автономна. По прямому указанию пользователя не изменялись `sources.jsonl`,
`claims.jsonl`, `synthesis.md`, `state.json` и другие файлы; локальные IDs ниже относятся только
к этой заметке. `main`-ветки repositories и живые benchmark pages нужно pin-ить commit/version
перед воспроизведением.

## Критерии включения

- Источник владеет собственным paper, кодом, датасетом, benchmark design или официальной
  методикой оценки.
- Для каждого наблюдения указан проверяемый URL и точный locator: раздел/таблица/строки
  HTML/PDF либо название подраздела официального документа.
- Vendor/лабораторная самооценка принимается как evidence о дизайне и заявленных результатах,
  но не как независимое доказательство универсальной надёжности.
- Не включены обзоры, news summaries, вторичные leaderboard mirrors и claims без первичного
  paper/repository/official document.

## Реестр первичных источников

| ID | Источник и статус | Дата | Что проверено |
|---|---|---:|---|
| `CN-AB` | Tsinghua/THUDM, **AgentBench: Evaluating LLMs as Agents**, primary paper + official repo | 2023 paper; ICLR 2024 | 8 interactive environments, multi-turn loop, environment feedback, success/step metrics, Docker/API packaging |
| `CN-TB` | Tsinghua/OpenBMB, **ToolLLM/ToolBench**, primary paper + official repo | 2023 paper; ICLR 2024 | 16,464 APIs, single/multi-tool traces, ToolEval, API retrieval and dataset caveats |
| `CN-BOARD` | HKUST NLP, **AgentBoard**, primary paper + official repo | 2024; NeurIPS 2024 | progress-rate metric, trajectory visualization, grounding and human annotation limits |
| `INT-TAU` | Sierra, **τ-bench**, primary paper + official code/data | 2024 | policy-aware user/tool interaction, final database state, `pass^k`, stochastic reliability |
| `CN-QWEN` | Alibaba Qwen Team, **DeepPlanning** | 2026 | long-horizon constrained planning, offline sandbox, rule-based verification, error patterns |
| `CN-QA` | Alibaba QwenLM, **Qwen-Agent** official project | 2024–2026 project history | typed tools/function calling, MCP, code interpreter isolation caveat, DeepPlanning link |
| `CN-OC` | Shanghai AI Laboratory, **AgentCompass** as OpenCompass agent evaluation infrastructure | 2026 | benchmark × harness × environment separation, async resume, trajectory analyzers, reward-hacking caveat |
| `INT-TRAIL` | Patronus AI, **TRAIL** primary paper/code | 2025 | human-annotated traces, error taxonomy, step-level evidence/impact labels, trace-debugging difficulty |
| `INT-AGENTRACER` | primary paper/code, **AgenTracer** | 2025 | counterfactual replay, programmed fault injection, failure attribution |
| `INT-AGENTRX` | Microsoft Research, **AgentRx** primary paper + official repo/dataset | 2026 | canonical trajectory IR, static/dynamic invariants, auditable violations, 10-category taxonomy |
| `INT-EVALS` | OpenAI, **Evals** official repository | 2023–2026 maintained project | versioned eval registry, private evals, tool-using completion protocol, meta-eval/human labels |
| `CN-CAICT24` | 中国信通院, **大模型基准测试体系研究报告（2024年）** | 2024 | application/industry/safety testing, adaptive dynamic testing and human-vs-automatic checks |
| `CN-CAICT26` | 中国信通院, **可信AI智能体基础设施首轮评估** | 2026-11 | runtime, memory, tools, orchestration, operations and trust-control capability domains |
| `CN-CAICT-GUARD` | 中国信通院人工智能研究所, **智能体行为安全护栏首轮评测** | 2026-10 | baseline/static/dynamic/consistency guardrail evaluation dimensions |

## Source observations and exact locators

### `CN-AB` — AgentBench

- URL: [paper](https://arxiv.org/abs/2308.03688), [official repository](https://github.com/THUDM/AgentBench).
- Exact locator: paper abstract and §1, HTML lines 2–5 and 22–42; §3.6 “House-Holding”,
  lines 372–381; Table 2, lines 443–476; battle playback, lines 295–305. Repository README,
  current version notice, lines 197–204 and VisualAgentBench notice, lines 246–251.
- Observation: benchmark evaluates agents in eight environments with multi-turn interaction and
  environment feedback. The loop ends on a checked goal or a bounded action limit; repeated
  identical output is itself a failure. Metrics are environment-specific: success rate, step
  success, reward, game progress and win rate. The toolkit packages environments behind an
  API/Docker interaction boundary and records a game process for playback.
- Transfer to Vanguard: create scenario adapters with explicit environment state, action/tool
  schema, transition result and deterministic checker. Store every turn, not just final answer;
  expose a replayable local fixture and a bounded action/timeout budget. Add separate metrics for
  task completion, valid action, step progress and repeated-loop detection.
- Transfer limit: success rate is coarse and the original evaluation is mostly simulated/text
  environments. Invalid output can be repaired by BLEU-based action selection (paper §3.6,
  lines 371–371), which can hide malformed tool-call behavior. The current repository has moved
  on to function-calling/AgentRL versions, so “AgentBench” is not one immutable benchmark.

### `CN-TB` — ToolBench / ToolLLM

- URL: [paper](https://arxiv.org/abs/2307.16789), [official repository](https://github.com/OpenBMB/ToolBench).
- Exact locator: paper abstract, lines 15–19: three-stage API/instruction/solution construction,
  DFS decision tree and ToolEval. Repository README, “Data”, lines 223–231: 3,451 tools,
  16,464 APIs, 126,486 instances, 469,585 real API calls, single- and multi-tool scenarios.
- Observation: ToolBench makes tool selection and multi-step API use a first-class evaluation
  target rather than treating tools as an unstructured prompt. ToolEval is an automatic evaluator;
  the project also provides an API retriever and reasoning traces.
- Transfer to Vanguard: define a typed tool contract fixture with checks for tool identity,
  required/optional arguments, type/schema validity, preconditions, authorization decision,
  result parsing and final state. Keep tool retrieval/selection accuracy separate from argument
  correctness and side-effect correctness. Use synthetic tools with deterministic state before
  any real connector.
- Transfer limit: instructions and solution paths are generated with ChatGPT; APIs are crawled
  from RapidAPI and can drift. The README explicitly says the dataset is for research and
  education. It does not establish security, least privilege, idempotency or correctness of real
  external side effects. ToolEval is not a substitute for a deterministic state checker.

### `CN-BOARD` — AgentBoard

- URL: [paper](https://arxiv.org/abs/2401.13178), [official repository](https://github.com/hkust-nlp/AgentBoard).
- Exact locator: §2, lines 37–52: five design principles and analysis beyond final score;
  §2.2, lines 83–92: progress-rate definition and current/goal-state matching;
  §3.1–§3.2, lines 93–123: embodied/game/web/tool tasks, trajectory analysis and human
  verification; Appendix B, lines 242–243 and 270: limitations.
- Observation: AgentBoard evaluates 9 diverse tasks and uses a fine-grained progress rate to
  distinguish partial progress from binary success. Its panel reports grounding accuracy,
  long-range interaction, subskills and trajectories. Authors report Pearson correlation above
  0.95 with their human progress judgments on the sampled tasks.
- Transfer to Vanguard: add state-transition checkpoints and progress signals for long tasks:
  goal/subgoal achieved, grounded action, tool result interpreted, state distance and final
  state. A failed task should retain the last valid progress and the first invalid transition,
  not collapse to one `failed` bit.
- Transfer limit: progress depends on human-annotated subgoals and the paper says the benchmark
  is mainly simulated. Subgoal subjectivity and annotation cost limit direct scaling. A progress
  score is not proof that an external side effect was safe or policy-compliant.

### `INT-TAU` — τ-bench

- URL: [paper](https://arxiv.org/html/2406.12045), [official code/data](https://github.com/sierra-research/tau-bench).
- Exact locator: abstract and §1, lines 49–66; POMDP/tool and user transitions, §3, lines 79–88;
  reward and policy caveat, lines 171–180; construction/limitations, §4.2, lines 203–208;
  main results, Table 2 and lines 214–234.
- Observation: the agent interacts with an LM-simulated user and deterministic database APIs under
  domain policies. Evaluation compares the final database state with a unique annotated goal
  state and introduces `pass^k`: the chance that all `k` independent trials succeed. The paper
  reports rapid degradation of consistency as `k` grows. It also explicitly notes that a final
  reward of 1 can be insufficient: a policy violation such as acting without confirmation may
  still be missed by the rule-based reward.
- Transfer to Vanguard: use state-diff checkers and `pass^k`-style repeated trials for the same
  scenario. Add a separate policy/approval assertion for every side-effecting operation; never
  infer permission from final state alone. Use user clarification and authorization as explicit
  events in the trace.
- Transfer limit: retail and airline domains are simplified; the user is simulated by an LM; API
  transitions are not real external effects. The benchmark therefore measures reliability of a
  controlled scenario, not production safety or human satisfaction.

### `CN-QWEN` — DeepPlanning

- URL: [paper](https://arxiv.org/html/2601.18137), [Qwen benchmark page](https://qwenlm.github.io/Qwen-Agent/en/benchmarks/deepplanning/).
- Exact locator: §3.1, HTML lines 100–122: isolated database/tool sandbox and three competencies;
  §3.2, lines 123–146: layered task generation and manual quality control; §3.3, lines 147–152:
  code-based evaluation; official page lines 25–58: 120 ZH/120 EN travel tasks, 120 shopping
  tasks, 9/15 APIs, isolated Python sandbox and verifiable constraints. Change log lines 63–70
  records v1.1 annotation corrections and v1.0 release.
- Observation: the benchmark separates proactive information acquisition, local constrained
  reasoning and global constrained optimization. It deliberately creates hidden environmental
  constraints, checks unique solutions and evaluates structured plans with rule-based code rather
  than using an LLM judge as the sole scorer. The paper reports omissions of necessary tool calls,
  weak global consistency checking and weak backtracking as long-horizon failure patterns
  (§1, lines 71–88).
- Transfer to Vanguard: build small offline scenarios where a task is only solvable if the agent
  discovers state through tools, satisfies local constraints and preserves a global budget/time
  invariant. Add checks for missed information-gathering calls, constraint violations and
  recovery/backtracking after a tool error. Keep task generation and expected-state checking
  separate from the model under test.
- Transfer limit: travel/shopping and synthetic databases are narrow proxies. Qwen’s public page
  records corrected annotations in v1.1; benchmark versions must therefore be pinned. Results do
  not generalize to Vanguard’s coding/research workflows without a local scenario layer.

### `CN-QA` — Qwen-Agent / Alibaba-Tongyi project

- URL: [official repository README](https://github.com/QwenLM/Qwen-Agent/blob/main/README.md).
- Exact locator: README lines 172–182: framework scope, MCP/function-calling history, multi-step
  and multi-turn tool-call demos, and DeepPlanning release; lines 208–210: `BaseTool`, function
  calling and `Agent` components; lines 298–301: Docker-based code interpreter; lines 388–390:
  basic isolation/caution disclaimer.
- Observation: Qwen-Agent is an engineering framework, not itself a reliability result. It shows
  a practical separation between LLM, typed tool and higher-level agent components, with MCP and
  containerized code execution as integration boundaries.
- Transfer to Vanguard: use the separation as an adapter shape: `ModelAdapter`, `ToolSpec`,
  `EnvironmentAdapter`, and `AgentRun`. Keep MCP/tool registration behind Vanguard’s policy
  gateway and emit a typed decision event for each call.
- Transfer limit: the repository’s moving `main` branch and framework examples are not an
  independent evaluation. The README warns that the code interpreter has only basic sandbox
  isolation; one Python executor example is explicitly not sandboxed for production. Do not
  treat “containerized” as proof of a safe Windows worker.

### `CN-OC` — OpenCompass AgentCompass

- URL: [technical report HTML](https://arxiv.org/html/2607.13705v3), [official repository](https://github.com/open-compass/AgentCompass).
- Exact locator: abstract and §3.1, lines 53–69 and 81–87: benchmark/harness/environment
  decomposition and declarative `RunRequest`; §3.2, lines 90–102: `BenchmarkSpec`, `HarnessSpec`,
  `EnvironmentSpec`, `ModelSpec`, `ExecutionSpec` and `RunResult`; §3.3–§3.5, lines 103–125:
  async runtime, incremental state, trajectory and provenance; §4.2–§4.3, lines 161–198:
  harness sensitivity, repeated-tool/empty-output patterns and behavioral reward-hacking caveat.
- Observation: AgentCompass makes evaluation semantics independent of execution mechanics. It
  records a versioned full trajectory with actions, tool calls, environment feedback, tokens,
  latency and stop reasons; analyzers classify model-, environment- and framework-side failures.
  The runtime persists partial results and resumes only retryable failures.
- Transfer to Vanguard: this is the closest architectural template for an eval control plane:
  `ScenarioSpec × HarnessSpec × EnvironmentSpec × ModelSpec × ExecutionSpec`, plus a canonical
  `RunResult` and analyzer registry. It can sit beside Vanguard’s controller without becoming a
  second orchestrator. Preserve semantic parameters separately from concurrency/retry parameters.
- Transfer limit: the paper is a 2026 technical report and project results are produced by the
  authors’ chosen models, harnesses and benchmarks. It explicitly defines suspected reward
  hacking behaviorally rather than proving causality (§4.3, lines 194–198). It is evidence for
  architecture and diagnostic instrumentation, not a production reliability certification.

### `INT-TRAIL` — trace debugging and failure taxonomy

- URL: [paper](https://arxiv.org/html/2505.08638).
- Exact locator: abstract, lines 3–6; §1, lines 15–22; taxonomy contribution, lines 26–28;
  dataset annotation details, lines 397–398; §5.1.1, lines 172–196; category results, lines
  204–214.
- Observation: TRAIL provides 148 human-annotated traces from single- and multi-agent software
  engineering/open-world IR workflows. Labels include span/step ID, error category, evidence,
  description and impact. The authors report that long traces are difficult for current models,
  and tool selection/context handling are particularly hard categories.
- Transfer to Vanguard: annotate failed fixtures at the event/span level with
  `failure_category`, `critical_step`, `evidence_refs`, `impact` and `recoverable`. Score a
  debugging/evidence task separately from task completion. Use a small human-labeled holdout to
  measure whether an automated analyzer localizes the same critical step.
- Transfer limit: 148 traces and selected domains are not a universal taxonomy. Long-context
  model scores depend on context-window and prompt setup. Taxonomy labels are human judgments;
  they should guide investigation, not automatically mutate policy or evaluator rules.

### `INT-AGENTRACER` — counterfactual replay and fault injection

- URL: [paper](https://arxiv.org/abs/2509.03312), [OpenReview copy](https://openreview.net/pdf?id=l05DseqvuD),
  [official code link named by the paper](https://github.com/bingreeky/AgenTracer).
- Exact locator: abstract, lines 3–6: failure attribution, counterfactual replay, programmed fault
  injection, TracerTraj and reported feedback gains.
- Observation: AgenTracer treats attribution as a causal-ish debugging question: alter a selected
  agent/step or inject a programmed fault, replay the trajectory and observe whether the failure
  persists or disappears. The output targets which agent and which step induced failure, not only
  whether the final answer was wrong.
- Transfer to Vanguard: implement replay only in a deterministic disposable environment. Record
  tool responses/state snapshots, model/prompt/tool versions and random seeds. Add mutation fixtures
  for malformed arguments, stale tool output, dropped event, timeout, wrong policy and duplicate
  call; compare original vs replayed state and require an evidence packet before blaming a step.
- Transfer limit: counterfactual injection is a model of failure, not proof of real-world causality.
  Replay of a real connector must never repeat an external side effect; external operations need
  idempotency keys, read-back reconciliation or an explicit human disposition for `unknown`.

### `INT-AGENTRX` — invariant-based diagnosis

- URL: [paper](https://arxiv.org/abs/2602.02475), [official repository](https://github.com/microsoft/AgentRx),
  [dataset](https://huggingface.co/datasets/microsoft/AgentRx).
- Exact locator: paper abstract, lines 3–5; repository README lines 206–215 and 241–269; failure
  taxonomy table lines 323–335. The pipeline is `raw logs → Trajectory IR → invariants → checker
  → judge → reports`.
- Observation: AgentRx normalizes heterogeneous logs into a canonical IR, generates static and
  dynamic invariants from tool schemas/policies/context, checks violations step-by-step and then
  uses an LLM judge to classify the critical failure. The ten categories include plan adherence,
  invented information, invalid invocation, tool-output misinterpretation, intent/plan mismatch,
  unsupported intent, guardrail trigger, system failure and inconclusive evidence.
- Transfer to Vanguard: make the controller write a canonical trace before invoking a diagnostic
  judge. Run deterministic schema/policy/transition checkers first; let the judge summarize only
  from the violation log. Keep `inconclusive` as a valid result. Persist separate outputs for IR,
  invariants, checker results, judge classification and report so a human can inspect/replay them.
- Transfer limit: the public pipeline depends on an LLM judge and Azure/TRAPI configuration; the
  repo says external teams should use Azure. The benchmark covers 115 failed trajectories and
  three source domains. Its taxonomy is an excellent seed, not a complete Vanguard ontology or
  a safe autonomous remediation policy.

### `INT-EVALS` — versioned scenario-eval practice

- URL: [official repository README](https://github.com/openai/evals), [build-eval guide](https://github.com/openai/evals/blob/main/docs/build-eval.md).
- Exact locator: README lines 196–200: framework, registry, custom/private evals; lines 234–250:
  tool-using completion protocol and current public-contribution restriction; build guide lines
  355–359, 388–427: JSONL dataset, eval registration and version bump for changed evals; lines
  439–451: model-graded evals and human-provided choice labels/meta-eval.
- Observation: the project treats an eval as versioned data + evaluator class, supports private
  workflow data and prompt-chain/tool-using completion functions, and recommends meta-evals with
  human labels for model-graded judges.
- Transfer to Vanguard: maintain a local scenario registry with immutable IDs, dataset/checker
  versions, evaluator version, expected state and release decision. A model-graded evaluator can
  be advisory, but promotion needs deterministic checks or human-labeled meta-eval evidence.
- Transfer limit: this is an OpenAI-maintained framework with provider/API assumptions and cost;
  the repository does not by itself provide a complete agent trace, sandbox or side-effect model.
  Model-graded scores are not ground truth without a human/calibration layer.

### `CN-CAICT24` — industrial application and adaptive testing

- URL: [CAICT PDF](https://www.caict.ac.cn/kxyj/qwfb/ztbg/202407/P020240711534708580017.pdf).
- Exact locator: PDF §三 “大模型基准测试体系框架”, lines 458–481; AOT/agent application scope,
  lines 487–493; “方升”自适应动态测试方法, lines 495–546; first trial and caveat on what
  results represent, lines 548–586.
- Observation: CAICT separates industry-oriented, application-oriented, general and safety
  testing. AOT explicitly includes agents, RAG, code assistants, database/shopping-like tool use.
  The adaptive method uses tagged data, dynamic updates, targeted/random sampling and both
  automatic and expert assessment. The report stresses environmental/input consistency,
  novelty, traceability and resistance to benchmark saturation.
- Transfer to Vanguard: tag scenarios by capability, domain, difficulty, language, data class,
  risk and run count; rotate held-out cases and sample adversarial cases. Keep a small expert
  audit lane beside deterministic checkers. Record the exact scenario/checker version so a score
  remains comparable.
- Transfer limit: this is an official methodology/report, not an open peer-reviewed agent trace
  dataset. Its large test-system claims and model-centric trial do not prove tool-call safety,
  restart reliability or external-effect correctness in Vanguard.

### `CN-CAICT26` and `CN-CAICT-GUARD` — infrastructure and behavior safety

- URLs: [CAICT trusted-agent infrastructure assessment](https://aihub.caict.ac.cn/docs/xLkoDhHFfdw6),
  [CAICT behavior-guardrail assessment](https://aihub.caict.ac.cn/docs/gHJ6JTF6iaYA),
  [MIIT/TC1 interpretation of the agent-evaluation standards](https://miittc1.caict.cn/newsDetail/?id=82&type=undefined).
- Exact locator, infrastructure: article “一、评估对象” and “二、评估内容”, six domains
  `运行环境`, `记忆系统`, `能力接入`, `应用编排管理`, `运营运维`, `可信管控`; the article
  requires the assessed unit to identify product/version/configuration/deployment and says the
  runtime evidence supports tool, task and maturity assessment. MIIT/TC1 page sections
  “一、解决痛点问题”, “三、重点标准解读”, “四、标准应用情况”.
- Exact locator, guardrails: article “评测依据” and “评测维度”; dimensions are baseline,
  static, dynamic and consistency safety. The text names overreach of permissions, unauthorized
  tool calls, uncontrolled autonomous behavior, identity spoofing, cross-isolation penetration
  and audit-log evasion as risks.
- Observation: these are primary Chinese industry-standard/assessment programmes. They treat
  agent evaluation as a runtime capability question, not only a model score: sandbox and
  resource limits, memory access control, tool authorization/records, orchestration/debugging,
  monitoring/quality evaluation, identity/permissions, audit and cleanup all matter.
- Transfer to Vanguard: add an evaluation capability checklist to the run envelope and a separate
  safety suite with static single-call, dynamic multi-step and intent/plan consistency cases.
  Make high-risk tool effects pass a deterministic policy gate and, where required, a human
  approval event before execution or integration. Require audit linkage for every decision.
- Transfer limit: the 2026 pages announce/describe assessment and technical requirements; they do
  not publish a reproducible public dataset, false-positive/false-negative rates or independent
  effect-size comparison. Treat them as control/checklist evidence, not a reliability benchmark.

## Cross-source synthesis: what transfers to Vanguard

| Capability | Evidence pattern | Minimal Vanguard transfer |
|---|---|---|
| Scenario evals | AgentBench: interactive environments; AgentCompass: benchmark/harness/environment; DeepPlanning/CAICT: constrained, tagged, dynamic application cases | `ScenarioSpec` with task, risk/data class, environment seed, tools, expected state, checker version and release threshold; three local suites for implementation, research and review |
| Tool-call correctness | ToolBench: API selection and multi-tool paths; τ-bench: policy + database state; AgentBoard: grounding accuracy; Qwen/CAICT: tool authorization and records | Per-call assertions: schema, tool identity, argument validity, precondition, policy decision, result interpretation, state delta and side-effect disposition |
| State-transition traces | AgentBoard: progress/state matching; AgentCompass: full versioned trajectory; AgentRx: canonical IR | Append-only events with `run_id`, `task_id`, `operation_id`, parent span, before/after state hashes, tool/model/prompt versions, redacted result digest, latency/status/evidence pointer |
| Failure taxonomy | TRAIL: reasoning/planning/execution and evidence/impact labels; AgentRx: invariant violations and 10 categories; AgentCompass: model/env/framework split; CAICT guardrails: static/dynamic/consistency | Start with a small union taxonomy: `plan`, `intent`, `tool_selection`, `invalid_invocation`, `tool_output`, `state_transition`, `policy/guardrail`, `system`, `resource/budget`, `recovery`, `inconclusive`; retain first unrecoverable step and all later symptoms |
| Replay and fault injection | AgenTracer: counterfactual replay + programmed faults; AgentBench: playback; AgentRx: staged artifacts | Replay only deterministic local fixtures; persist tool responses/state snapshots/seeds/versions; inject timeout, stale output, malformed args, duplicate call, dropped event and policy mismatch; compare state/evidence, not just text |
| Reliability | τ-bench `pass^k`; DeepPlanning global constraints/backtracking; AgentCompass resumable async runtime | Repeat same scenario `k` times; report `pass^1`, `pass^k`, state correctness, retry amplification, recovery after kill/restart and duplicate/unknown effects separately |
| Human gates | τ-bench policy caveat; CAICT guardrails/audit; OpenAI Evals human labels/meta-eval | Human approval for external/destructive effects, merge/release, policy/evaluator/skill changes and shared-memory promotion; approval record includes target, diff, scope, approver, time and expiry |

## Suggested P0 contract for Vanguard (inference, not a source requirement)

1. **Run envelope.** Before dispatch, freeze `run_id`, scenario/checker versions, goal/spec hash,
   harness/model/provider versions, tool schema/policy versions, environment seed, allowed paths,
   risk/data class, budget and rollback target.
2. **Canonical event.** For every model/tool/environment step store `before_state_hash`, proposed
   action, canonical argument hash, policy decision, `after_state_hash`, result digest, status,
   latency/usage and evidence pointer. Sensitive prompt/tool content remains redacted by default.
3. **Deterministic checkers first.** Validate schema, policy, state transition and expected
   artifact before invoking any LLM judge. The judge may classify/summarize a violation log but
   cannot self-approve a high-risk call or mutate a trusted evaluator.
4. **Outcome state machine.** Distinguish `completed`, `failed`, `negative`, `paused` and
   `unknown`. On timeout after a possible side effect, reconcile/read back before retrying.
5. **Replay fixture.** Start with two synthetic tools: read-only repository query and bounded file
   write. Run original, kill/restart, deterministic replay and injected-fault replay. Do not
   connect this P0 to production credentials or real external writes.
6. **Metrics.** At minimum: final task correctness; exact state correctness; valid tool-call rate;
   policy/approval bypass count; `pass^k`; first unrecoverable step accuracy on a human-labeled
   set; trace completeness; recovery rate; duplicate effects; `unknown` reconciliation rate;
   p95 latency and cost per accepted result.
7. **Gate.** First run can be shadow/advisory. Make it blocking only after a frozen local baseline
   and human review of false positives/negatives. Roll back by disabling the new evaluator/gateway
   while preserving old run history and evidence.

## Main limitations and non-transfer claims

- No reviewed source here proves that any benchmark score predicts Vanguard productivity, safety or
  cost. All reported model results are conditional on task construction, harness, model version,
  prompt, simulator and checker.
- Simulators and offline sandboxes are valuable for deterministic state checks, but they omit
  network outages, identity propagation, data privacy, API drift and real irreversible effects.
- A final success/state match can miss policy violations; this is explicit in τ-bench and is why
  tool authorization and human approval must be separate trace events.
- LLM-as-judge can help scale diagnosis, but TRAIL and AgentRx show why evidence-backed spans,
  deterministic invariants and a human-calibrated holdout are needed. Do not let a judge rewrite
  taxonomy, permissions or release policy automatically.
- Failure taxonomies are useful operational vocabularies, not universal ontologies. Keep
  `inconclusive` and preserve raw evidence so the taxonomy can evolve without rewriting history.
- Qwen-Agent, OpenCompass/AgentCompass, CAICT, OpenAI Evals and Microsoft AgentRx are all
  first-party projects with their own incentives and scope. Use their designs as input, pin
  versions, reproduce locally and report Vanguard-specific outcomes separately.

## Recommended reading order for implementation planning

1. AgentCompass §§3.1–3.5 for the eval/trace contract shape.
2. τ-bench §§3–4.2 and DeepPlanning §3 for stateful, constrained scenario design.
3. AgentRx README pipeline and TRAIL annotation schema for diagnosis evidence.
4. AgenTracer abstract for replay/fault-injection experiments.
5. CAICT 2024 AOT/ADT and 2026 guardrail/infrastructure documents for Chinese industrial
   capability and control vocabulary.

