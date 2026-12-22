# Coding-agent and parallel-development evidence

## Search and evidence boundary

Search batch completed 2026-12-20 using official proceedings, PMLR, arXiv, paper pages and the official Git manual. This note covers software repository work, task decomposition, concurrent changes, integration and stale-state recovery. The three 2026 benchmark papers below were preprints at access time. They are promising and directly relevant, with less independent scrutiny than the peer-reviewed studies.

## Cross-source observations

- Adding a second coding agent does not guarantee a throughput or success gain. CooperBench and ParallACT compare teams with a single-agent condition handling the same combined workload. Their benchmark settings find meaningful coordination losses, especially when requirements conflict.
- A communication channel is an enabling primitive. The direct coding-team results show that message availability alone does not ensure shared intent, reliable commitments or compatible interfaces. Visibility must be actionable and coupled to ownership, explicit contracts, integration checks and recovery behavior.
- A final repository test result can hide unresolved cross-agent dependencies. AsynCodeBench separates task-level test pass from dependency closure and records when dependencies become valid. SyncMind isolates stale-belief recovery when the repository changes during an agent's work.
- Several earlier multi-agent software systems use clear roles, sequential handoffs, structured artifacts or a shared message pool. Their evidence concerns greenfield project generation or one repository issue pipeline. It does not establish that independent client chats can safely edit a shared project in parallel.
- Git worktrees support concurrent working copies and branches. They do not provide agent identity, task ownership, peer updates, lease expiry, requirement compatibility or semantic integration checks.
- None of the reviewed papers directly tests two independently operated ChatGPT and DeepSeek chats coordinated through Vanguard. The evidence supports design hypotheses and local acceptance scenarios, not a local performance claim.

## Sources and findings

### S1. CooperBench

**Publication** Arpandeep Khatua et al., *CooperBench: Why Coding Agents Cannot be Your Teammates Yet*, arXiv preprint arXiv:2601.13295, submitted 2026-01-19. No peer-reviewed venue is listed on the arXiv record as of 2026-12-20.

**Source** [arXiv record and paper](https://arxiv.org/abs/2601.13295). Relevant locators are §§2.1–2.3 for task construction, §3 for experiment settings, §4 and Figure 3 for success, §5 and Figure 4 for communication, §6 for failure analysis, and Appendix C for difficulty-stratified confidence intervals.

**Task and comparison** CooperBench has 652 paired feature tasks based on 12 open-source libraries in Python, TypeScript, Go and Rust. Each pair gets separate agent environments, real-time message passing and a patch merge. Success requires that both feature requirements pass their separately authored unit tests after integration. The Solo condition assigns both features to one agent. The experiment evaluates GPT-5, Claude Sonnet 4.5, MiniMax M2, Qwen3-Coder-30B-A3B and Qwen3-30B-A3B-Instruct-2507.

**Result** Two-agent cooperation averages roughly 30% lower success than one agent assigned the same two features. GPT-5 and Claude Sonnet 4.5 are reported at about 25% cooperation success, roughly half their Solo results. Results use 95% Wilson intervals over task sets. Adding communication does not significantly improve end-to-end success in the reported comparison, although it reduces merge conflicts for several models and consumes up to 20% of action steps.

**Failure modes and limits** Authors identify communication failures, broken commitments and incorrect expectations about peer state. A clean textual update can coexist with incompatible semantic assumptions. The task pairs are compact, manually curated, two-agent tests. The authors explicitly say the work focuses on model cooperation and does not compare agent frameworks or propose a validated coordination architecture. It is an arXiv preprint. Transfer to independent chats, longer work, differing permissions and persistent task state remains untested.

### S2. ParallACT

**Publication** Rishabh Mediratta, Lingyun Xiao, Peter Stone, Joydeep Biswas and Elias Stengel-Eskin, *Decentralized Multi-Agent Coordination and Communication in Shared Codebases*, arXiv:2611.00314, submitted 2026-10-30. It is a preprint at access time.

**Source** [arXiv record and paper](https://arxiv.org/abs/2611.00314). Relevant locators are §1 for the research question, §§3.1–3.3 for dataset and coordination conditions, §4.1 for results, §4.2 for communication analysis, Table 1 for the primary comparison, Appendix I for merge policies and Appendix L for paired tests.

**Task and comparison** ParallACT has 155 repository-grounded two-agent instances from 11 repositories. It includes 85 contradictory and 70 complementary task pairs. One requirement comes from SWE-Bench Pro. The companion requirement is authored or model-generated and screened with tests. The paper varies execution schedule, visibility, peer awareness and communication. It compares a single-agent combined-task oracle, sequential handoffs and parallel variants with shared-file or Redis communication and synchronization. Evaluations use Claude Code with Claude Opus 4.8 plus six open-weight harness/model configurations.

**Result** For Claude Opus 4.8, joint pass rates fall from 62% to 16% on contradictory tasks and from 86% to 57% on complementary tasks when moving from the single-agent oracle to parallel-unaware work. The six open-weight configurations show the same direction. Simply notifying an agent that a peer exists adds little. Messaging and synchronization improve some cases with more token cost, while a sizeable gap to the single-agent oracle remains. The communication oracle, which supplies the information agents should exchange, still trails the oracle on contradictory tasks.

**Failure modes and limits** Separate patches can each pass local tests and still fail the combined specifications. Conflict-free Git merges can retain contradictory semantics. Communication can reduce missed information while leaving commitment and integration reasoning unresolved. The controlled two-agent setting is designed to isolate coordination, not represent full client operations. Some task pairs are generated with LLM assistance. The preprint does not measure work over days, client-specific approvals or cross-installation registries.

### S3. AsynCodeBench

**Publication** Kaituo Zhang et al., *AsynCodeBench: Benchmarking Collaboration of Asynchronous Multi-Agent Systems in Software Engineering*, arXiv:2609.32662, submitted 2026-09-26. It is a preprint at access time.

**Source** [arXiv record and paper](https://arxiv.org/abs/2609.32662). Relevant locators are §§3.3–3.4 for metrics and curation, §4 for execution protocols, §§5.2–5.5 for outcomes and trade-offs, Figure 14 in Appendix H for hidden dependency failure, and Appendix A.3 for human dependency review.

**Task and comparison** The benchmark includes 19 tasks from 16 repositories, 64 implementation units and 52 directed dependencies. It evaluates ten open-weight models under five protocols. Single-agent, serial specialists, asynchronous private workspaces, read-only manager and bounded-repair manager use the same OpenHands harness, Docker environment and task package. Three human reviewers validate dependency edges. Measures include repository Test Pass Rate, Asynchronous Dependency Pass Rate and Dependency Resolution Step across logical integration checkpoints.

**Result** Collaborative protocol effects vary by model. No collaboration protocol consistently improves dependency resolution across models. A case study has 85.7% Test Pass Rate with 0% dependency pass, showing that task-level tests can miss a cross-agent dependency failure. The reported frontier also changes depending on whether the objective is test quality, dependency resolution or token cost.

**Failure modes and limits** Specialists may implement locally passing work against assumptions that do not match an upstream or downstream artifact. A manager can improve some model/protocol conditions, but the result is not uniform. The tasks and dependency graphs are small, pre-curated, and validated for this benchmark. All protocols use one harness with explicit decompositions. Dependency Resolution Step is a logical checkpoint measure, not wall-clock latency. Evidence is preprint-level.

### S4. SyncMind and SyncBench

**Publication** Xuehang Guo et al., *SyncMind: Measuring Agent Out-of-Sync Recovery in Collaborative Software Engineering*, Proceedings of the 42nd International Conference on Machine Learning, PMLR 267, 2025, pp. 20993–21066.

**Source** [PMLR conference paper](https://proceedings.mlr.press/v267/guo25l.html). Relevant locators are §§2–3 for definitions and benchmark construction, §4.2 for baseline recovery, §4.5–4.6 for collaboration and communication, Table 1, and Appendix A for limitations.

**Task and comparison** SyncMind defines an agent as out of sync when its belief about code differs from the current repository. SyncBench derives 24,332 candidates from 21 GitHub repositories and filters a final 300-instance evaluation set. It simulates caller and dependency changes using Git histories and executable checks. The experiments compare independent recovery with collaborative settings across seven LLMs. This is primarily recovery from stale repository state, not simultaneous feature development.

**Result** Independent recovery success varies strongly by model, from about 2.67% for Llama-3.1 agents to 28.18% for Claude-3.5-Sonnet in the reported baseline. Assistance-seeking is low, at or below 4.86%. When assistance is used, it improves recovery by 0.33 to 5.52 percentage points depending on model and measure. The paper also distinguishes finding the stale location from technically fixing it.

**Failure modes and limits** An agent can possess code-fix capability and still fail to recognize that its repository belief is stale, localize the changed dependency or request useful help. The benchmark focuses on Python functions and methods with simulated out-of-sync conditions, not cross-model chat visibility or durable task leases. Its collaborator is modeled within the experiment rather than a separately operated client with independent access control.

### S5. MAGIS

**Publication** Wei Tao et al., *MAGIS: LLM-Based Multi-Agent Framework for GitHub Issue Resolution*, NeurIPS 2024, main conference track, DOI [10.52202/079017-1647](https://doi.org/10.52202/079017-1647).

**Source** [NeurIPS paper](https://papers.neurips.cc/paper_files/paper/2024/hash/5d1f02132ef51602adf07000ca5b6138-Abstract-Conference.html) and [PDF](https://papers.neurips.cc/paper_files/paper/2024/file/5d1f02132ef51602adf07000ca5b6138-Paper-Conference.pdf). Relevant locators are §§3–4.1 for architecture and evaluation setup, Table 2 for SWE-bench results, Table 4 for SWE-bench Lite, and Appendix K for limitations.

**Task and comparison** MAGIS assigns Manager, Repository Custodian, Developer and QA Engineer roles to a repository-level issue-resolution pipeline. Its evaluation uses a 25% SWE-bench subset and compares the multi-agent GPT-4-based framework with published direct-model baselines. This is a staged multi-role pipeline rather than independent LLM clients editing concurrently.

**Result** Table 2 reports 13.94% resolved for MAGIS and 1.74% for GPT-4 on the selected subset. Removing QA reduces the reported resolution rate to 10.63%. The paper also reports 25.33% for MAGIS Full on SWE-bench Lite in Table 4, with the included baselines evaluated on that subset. The figures indicate that repository localization, role design and QA may matter in the pipeline used by the paper.

**Failure modes and limits** The benchmark is repository issue resolution rather than task-team integration. A single issue is processed by a role pipeline. The comparison combines experiments with published baseline scores and depends on a selected subset. The paper says applying findings to other repositories requires further validation. The result does not establish a general multi-model collaboration gain.

### S6. MetaGPT

**Publication** Sirui Hong et al., *MetaGPT: Meta Programming for a Multi-Agent Collaborative Framework*, ICLR 2024. The arXiv record used for detailed inspection is version 7 dated 2024-11-01.

**Source** [ICLR conference record](https://proceedings.iclr.cc/paper_files/paper/2024/hash/6507b115562bb0a305f1958ccc87355a-Abstract-Conference.html) and [arXiv HTML](https://arxiv.org/html/2308.00352). Relevant locators are §§3.1–3.3 for role workflow, shared message pool and executable feedback, §4.1 for experiments, Table 1, §4.4 for ablations, Appendix A.1 for cross-project limitations and Appendix C.1 for dataset scope.

**Task and comparison** MetaGPT encodes a sequential software-development process with Product Manager, Architect, Project Manager, Engineer and QA roles. Agents publish structured messages into a shared pool and subscribe to role-relevant messages. Artifacts include requirements and design documents, file lists and interfaces. Its SoftwareDev dataset contains 70 tasks, with the paper noting that the first seven are used in the main experiments.

**Result** Table 1 reports MetaGPT executability 3.75 versus ChatDev 2.25 on a 4-point scale, human revision cost 0.83 versus 2.5, runtime 541 versus 762 seconds and token usage 31,255 versus 19,292. These results concern generated software projects, with the structured role pipeline and feedback mechanism bundled into the system.

**Failure modes and limits** The main version executes each software project independently. Agents work sequentially through a standard operating procedure. The results therefore support structured intermediate artifacts and scoped message subscriptions as candidate information-management patterns. They do not demonstrate concurrent work, a live multi-client task board or integration across independent installations. The seven-task main experiment is a small basis for the reported generation results.

### S7. ChatDev

**Publication** Chen Qian et al., *ChatDev: Communicative Agents for Software Development*, Proceedings of ACL 2024, pp. 15174–15186, DOI [10.18653/v1/2024.acl-long.810](https://doi.org/10.18653/v1/2024.acl-long.810).

**Source** [ACL Anthology paper](https://aclanthology.org/2024.acl-long.810/). Relevant locators are §3.1 for chat-chain and subtask handoff, Table 1 for generated-software scores, Table 3 for time/tokens and §6 for limitations.

**Task and comparison** ChatDev assigns roles through a chat chain across design, coding and testing phases. It passes subtask solutions between phases instead of exposing each phase to the entire communication history. The paper compares generated software with single-agent GPT-Engineer and multi-agent MetaGPT.

**Result** Table 1 reports completeness 0.5600, executability 0.8800, consistency 0.8021 and quality 0.3953 for ChatDev. GPT-Engineer has executability 0.3583 and quality 0.1419. Table 3 reports ChatDev at 148.2 seconds and about 22,949 tokens versus GPT-Engineer at 15.6 seconds and about 7,183 tokens. Performance and resource cost both need to be considered.

**Failure modes and limits** The authors state that benchmark data for textual software requirements were not publicly available at the time and that their generation systems are presently more suitable for prototypes than complex real-world applications. The evaluation does not cover robustness, safety or user-friendliness. A chat chain provides scripted sequential handoffs, not concurrent editing or recovery across independent client sessions.

### S8. Git worktree documentation

**Publication** Git project, rolling official manual, `git-worktree`, accessed 2026-12-20. No fixed publication date is stated on the live manual.

**Source** [Official Git worktree manual](https://git-scm.com/docs/git-worktree). Relevant locators are `DESCRIPTION`, `add`, `list`, `OPTIONS -f`, and `DETAILS`.

**Behavior** A repository can have a main working tree and multiple linked worktrees. `worktree add` associates each with the repository and keeps per-worktree files such as `HEAD` and index distinct. `worktree list` reports checked-out revision and branch. Git refuses by default to check out a branch already checked out in another worktree.

**Limits and transfer** Worktrees are a strong base primitive for concurrent branch work and recoverable Git administration. The manual provides no task board, actor identity, write authorization, path-level lease, semantic dependency check, cross-client event stream or automatic integration policy. Those functions belong to the controller and application contract.

## Implications for Vanguard's eventual synthesis

1. Keep isolated workspaces and declared file ownership. Add state freshness and explicit interfaces to task contracts where tasks can share behavior across files.
2. Make cross-agent status concise and checkable. A useful event should identify a task, owner, paths, base revision, changed artifact, dependency or blocking question, and verified state. A free-form progress message is insufficient when other agents must act on it.
3. Gate integration on both repository-level acceptance and cross-task dependency checks. Surface merge conflicts and semantic contract failures as separate outcomes.
4. Measure coordination directly. Keep completion without conflict, duplicate/re-integration count, time to verified merge, lease wait and recovery after interruption alongside code-test pass rate and cost.
5. Treat message awareness, semantic coordination and concurrency safety as separate capabilities. The reviewed evidence does not justify increasing parallelism as a default speed optimization.

## Search query provenance

- 2026-12-20: `MAGIS multi-agent framework GitHub issue resolution NeurIPS 2024 SWE-bench`
- 2026-12-20: `ChatDev Communicative Agents for Software Development ACL 2024 Table 1 limitations`
- 2026-12-20: `MetaGPT multi-agent collaborative framework ICLR 2024 message pool SoftwareDev`
- 2026-12-20: `CooperBench Why Coding Agents Cannot Be Your Teammates Yet arXiv`
- 2026-12-20: `SyncMind Measuring Agent Out-of-Sync Recovery collaborative software engineering ICML 2025`
- 2026-12-20: `AsynCodeBench asynchronous multi-agent software engineering benchmark 2026`
- 2026-12-20: `Decentralized Multi-Agent Coordination Communication Shared Codebases ParallACT arXiv 2026`
- 2026-12-20: `Git official git-worktree documentation linked worktrees`
