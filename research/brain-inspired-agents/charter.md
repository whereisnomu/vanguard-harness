# Research charter

## Primary question

Какие проверенные механизмы нейробиологии, нейрофизики и нейрохимии можно безопасно перенести в архитектуру агентного harness для лучшей памяти, планирования, контроля, неопределённости, обучения и восстановления, и что из этого следует интегрировать в Vanguard?

## Scope and exclusions

- Scope: experimentally supported mechanisms from neuroscience, neurobiology, neurophysics and neurochemistry that can be translated into software behaviors for an agent harness: episodic/semantic memory and consolidation, working-memory limits, attention and gating, neuromodulatory control of exploration/exploitation and uncertainty, hierarchical planning, prediction/error monitoring, replay, metacognition, and recovery.
- Scope includes: primary/official evidence from NIH/NINDS/PubMed and international research institutions, peer-reviewed or clearly marked preprints in Nature/Science/eLife/arXiv and open research repositories, existing brain-inspired AI systems, and a repository-specific integration/test plan for Vanguard.
- Exclusions: medical diagnosis or treatment, claims that the brain is literally an algorithm, speculative quantum/consciousness explanations, unbounded autonomous self-modification, and importing a biological metaphor without a measurable software hypothesis.

## Subquestions and observable outputs

1. What memory mechanisms are sufficiently supported to inform agent memory? Output: a memory/consolidation note covering episodic traces, semanticization, replay, retrieval cues, interference, forgetting and sleep/offline consolidation, with transfer risks.
2. What control and neuromodulatory mechanisms matter for agents? Output: an attention/gating/uncertainty note covering prefrontal control, basal-ganglia-like action gating, dopamine/NE/ACh roles, arousal, exploration/exploitation and error monitoring without treating neurotransmitters as literal knobs.
3. What planning/learning mechanisms transfer? Output: a planning/error/metacognition note covering hierarchical decomposition, predictive models, model-based/model-free tradeoffs, confidence, active information gathering and safe stopping.
4. What brain-inspired AI and agent-harness evidence exists? Output: an engineering note mapping neuroscience mechanisms to tested AI architectures, continual-learning/replay methods and agent workflow patterns.
5. What should change in Vanguard? Output: a reversible implementation spec with explicit non-goals, tests, telemetry, rollback and a before/after evaluation plan.

## Completion criteria

- Each substantive conclusion is linked to one or more source records and a specific locator.
- Contradictory or missing evidence and unresolved questions are made explicit.
- A reviewer can trace the synthesis back through claims to sources.
- Every proposed integration states the biological observation, engineering hypothesis, expected benefit, failure mode, measurable test, and owner (code, workflow, memory or documentation).
- No proposed change is accepted solely because it is biologically plausible; it must improve a Vanguard-relevant outcome in a matched test or remain a documented experiment.

## Research owner and start date

- Owner: user
- Started: 2026-11-28T10:37:44.420550+00:00
