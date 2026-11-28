# Research charter

## Primary question

Which evidence-backed practices should Vanguard adopt for simple UI-driven software lifecycle management, context-efficient long-running agents, and safe self-evolution?

## Scope and exclusions

- Scope: evidence-backed design for an approachable Windows UI that guides the user through a software
  lifecycle (discovery, prototype, specification, decomposed work, implementation, integration,
  security review, release and maintenance); durable, context-bounded agents; project and shared
  knowledge; and a safe improvement loop for the Harness itself.
- Treat the current Vanguard 0.5.x checkout as the target. The existing user requirement is that
  routine operation should not require typing PowerShell commands or manually maintaining checkpoints.
- Exclusions: choosing a vendor or model based on marketing claims; replacing Git, tests or user review
  with model judgement; unrestricted automatic source/code/skill changes; multi-agent parallelism as an
  assumed speedup; and autonomous production deployment.

## Completion criteria

- Each substantive conclusion is linked to one or more source records and a specific locator.
- Compare findings with existing Vanguard behaviors and identify gaps before recommending changes.
- Rank proposed additions by user value, evidence strength, safety impact and implementation cost.
- Provide an implementable UI/lifecycle flow, not only a list of frameworks.
- Contradictory or missing evidence and unresolved questions are made explicit.
- A reviewer can trace the synthesis back through claims to sources.

## Research owner and start date

- Owner: user
- Started: 2026-11-27T20:35:42.254863+00:00
