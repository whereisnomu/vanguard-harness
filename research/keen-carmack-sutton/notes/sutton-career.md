# Richard S. Sutton: career trajectory memo

**Cutoff:** 2026-12-03. This is a career-map of major methods and research direction, not an item-by-item summary of every paper.

## Findings and interpretation

### Public corpus and affiliation

Amii's current official profile identifies Sutton as a University of Alberta professor, Amii Chief Scientific Advisor, and **Research Scientist at Keen Technologies**. It summarizes his established contributions as temporal-difference (TD) learning, actor-critic/policy-gradient algorithms, Dyna, Horde, and gradient/emphatic TD, and says that the present extension of his work is prediction-based knowledge representation. The same profile says he and John Carmack teamed up in 2023 to advance AGI and describes their objective as long-lived agents that predict and control sensory inputs. This is institutional evidence of the collaboration, not a complete Keen publication catalogue.

The MIT Press book page links to Sutton and Barto's author site, while Amii's “Latest Research” list currently stops at October 2024. Neither page alone establishes a complete 2026 bibliography. I found recent primary records outside that short Amii list; therefore “career-wide” below means a selected, source-checked trajectory, not a claim that every Sutton publication has been screened.

### Methodological trajectory

1. **Learning to act from sparse evaluative feedback (early 1980s).** In the pole-balancing paper, Barto, Sutton, and Anderson use an associative search element for action selection and an adaptive critic that turns a sparse failure signal into a more informative evaluation. The problem assumes unknown system dynamics and only gives failure when the pole falls or cart reaches the track end. This is an early form of learning a policy and its evaluator together from interaction; the work is closely connected to psychology-inspired reinforcement/conditioning ideas. (IEEE paper, p. 834, abstract.)

2. **Temporal-difference prediction (1988).** Sutton's paper formalizes incremental prediction from the difference between *successive predictions*, rather than waiting for the final outcome. It proves convergence/optimality for important cases and relates TD to supervised learning. This is the central computational move: learn online from incomplete experience by bootstrapping from a later estimate. (Machine Learning 3, pp. 9–44; abstract and opening section.)

3. **Unifying experience and model-based planning (1990), then temporal hierarchy (1999).** Dyna alternates interaction with the real environment and simulated updates through a learned forward model; its aim is to integrate learning, planning, and reacting in a single continual loop. The later options framework extends the unit of choice beyond primitive actions to temporally extended actions with initiation, internal policy, and termination rules. Together these works show the program moving from a local update rule toward an agent architecture that learns models and reusable behavior at multiple time scales. (NeurIPS 1990 paper abstract; *Artificial Intelligence* 112 (1999), §§2–3.)

4. **Knowledge as many learned predictions, not a hand-built symbolic world model (2011).** Horde represents knowledge as generalized value functions (GVFs): many concurrent learners each predict a particular future quantity or learn a goal policy. It uses gradient TD methods for off-policy experience and demonstrates prediction/control on a physical mobile robot. The authors describe this as an incremental step toward real-time, general knowledge learned from unsupervised sensorimotor interaction. Interpretation: the semantic grounding comes from what an agent can predict or control through experience, rather than from manually supplied descriptions. (AAMAS 2011, pp. 761–768; §§1, 4, 6.)

5. **Make continual/off-policy learning stable.** A persistent technical problem is that agents often learn about policies different from the one generating their data. Sutton's emphatic TD work addresses instability in off-policy learning by changing the weighting of updates over time; the paper positions this alongside gradient-TD methods and provides a stable linear TD(λ) update in the off-policy setting. The emphasis is on online learning that can use mixed behavior data reliably, not only on-policy demonstrations. (JMLR 17 (2016), pp. 1–29; abstract and §§1, 3.)

6. **From RL methods to a broad theory of intelligence (2019–2022).** Sutton's 2019 essay “The Bitter Lesson” generalizes a historical argument: broadly applicable methods that exploit computation, especially search and learning, tend to outperform domain knowledge built into systems over longer horizons. In *Reward is Enough* (coauthored), the authors hypothesize that reward maximization in sufficiently complex environments can induce a wide range of intelligent abilities; this is a research hypothesis, not a demonstrated theorem that scalar reward suffices in every setting. The 2022 *Alberta Plan* makes the intended agent more specific: long-lived, initially simple agents in a complex world, continually learning, acting to control sensory input, and planning with a learned model under limited computation. (The Alberta Plan, arXiv:2208.11173, “Research Vision” and “Research Plan”; *Reward is Enough*, abstract.)

7. **Current direction: embodied, online, real-world agents.** Two newer primary records make the research direction concrete. *Toward Enactive Artificial Intelligence* (May 2026) argues for active, embodied perception grounded in action and experience. *Physical Atari* (RLC 2026) is coauthored by Sutton and Carmack under Keen Technologies affiliation: it presents a physical-robot Atari setup for real-time RL, reports learning on-device, and studies how hardware distribution shifts hurt policy transfer. These sources support an interpretation that the latest Keen-linked work operationalizes the longer-running emphasis on experience, adaptation, and control in a changing physical world. They do **not** show that all Keen research is limited to this platform.

## Representative primary source set (10)

1. [Barto, Sutton & Anderson, “Neuronlike Adaptive Elements That Can Solve Difficult Learning Control Problems” (1983)](https://doi.org/10.1109/TSMC.1983.6313077) — IEEE, p. 834, abstract.
2. [Sutton, “Learning to Predict by the Methods of Temporal Differences” (1988)](https://doi.org/10.1007/BF00115009) — *Machine Learning* 3, pp. 9–44, abstract/opening.
3. [Sutton, “Integrated Modeling and Control Based on Reinforcement Learning and Dynamic Programming” (1990)](https://papers.nips.cc/paper/1990/hash/d9fc5b73a8d78fad3d6dffe419384e70-Abstract.html) — NeurIPS, abstract.
4. [Sutton, Precup & Singh, “Between MDPs and Semi-MDPs” (1999)](https://doi.org/10.1016/S0004-3702(99)00052-1) — *Artificial Intelligence* 112, pp. 181–211, §§2–3.
5. [Sutton et al., “Horde: A Scalable Real-time Architecture for Learning Knowledge from Unsupervised Sensorimotor Interaction” (2011)](https://people.bordeaux.inria.fr/degris/papers/Sutton_Horde_aamas_11.pdf) — AAMAS, pp. 761–768, §§1, 4, 6.
6. [Sutton, Mahmood & White, “An Emphatic Approach to the Problem of Off-policy Temporal-Difference Learning” (2016)](https://www.jmlr.org/papers/volume17/14-488/14-488.pdf) — JMLR 17, pp. 1–29, abstract and §§1, 3.
7. [Sutton, Bowling & Pilarski, “The Alberta Plan for AI Research” (2022)](https://arxiv.org/abs/2208.11173) — authors' preprint, “Research Vision” and “Research Plan”.
8. [Rafiee & Sutton, “Toward Enactive Artificial Intelligence” (2026)](https://arxiv.org/abs/2605.24238) — arXiv preprint, abstract and §1.
9. [Javed et al., “Physical Atari: A Robust and Accessible Platform for Real-time Reinforcement Learning on Robots” (2026)](https://rlj.cs.umass.edu/2026/papers/Paper102.pdf) — RLC proceedings, p. 1 abstract/§1 and results section; author affiliations on p. 1.
10. [Sutton, Amii official profile](https://www.amii.ca/people/richard-s-sutton) — lines/sections “Academic Affiliations,” “Focus,” “Learning from experience,” “Latest Research,” and the 2023 Carmack collaboration. Institutional biography, not a bibliography.

## Limits

- The bibliographic boundary remains open: the official author's website is linked by MIT Press, but the web reader could not fetch `incompleteideas.net` during this pass. Amii's surfaced “Latest Research” entries are dated 2024 and are visibly not a complete latest-work list. RLC 2026 and arXiv 2026 records establish that newer work exists.
- Selected landmarks do not represent every coauthored contribution or every subfield. Author-level views in commercial indexes are discovery tools only and can merge identities or omit records; they are not used to assert completeness.
- Claims about Sutton's broader philosophy are attributed to coauthored statements where relevant; they should not be read as positions held by every collaborator.
- For a literal all-publications inventory, the next step is to export Sutton's author-page bibliography and reconcile every entry against DOI/arXiv/publisher metadata, then classify by theme and Keen affiliation. This note does not claim that exhaustive reconciliation is complete.

## Ledger crosswalk

Primary references in the representative set map to: pole balancing S-012; TD S-013; Dyna S-014; Options S-015; Horde S-016; emphatic TD S-017; second-edition textbook S-018; Reward is Enough S-019; Alberta Plan S-020; Enactive AI S-024; Physical Atari S-006/S-007; Amii profile S-009. Additional career and recent-work sources used in the synthesis: gradient TD S-037; True Online TD(lambda) S-038; robot nexting S-039; Q(sigma) S-040; policy gradients S-032; Big World Hypothesis S-027; SIAM 2026 S-022; Intentional Updates S-023; MetaOptimize S-035; Era of Experience S-036; growing/elastic networks S-025; Oak Lab recent posts S-026/S-030; DBLP/OpenAlex bibliographic indexes S-021/S-034. Candidate export is `sutton-openalex-index.json`; it is not complete and is not item-by-item reviewed.
