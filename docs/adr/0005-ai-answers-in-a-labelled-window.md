# ADR-0005: AI answers only in a separate, labelled window

Status: accepted by the project owner, 2026-12-09.

## Context
docs/principles.md §1 and §18 said an LLM never produces physics or geometry numbers and that nothing
in any output comes from an LLM guess. The owner asked for an AI assistant that, next to the
solver's answer, shows its own hand calculation (numbers with their steps), clearly marked,
and that proposes design changes the owner accepts or rejects.

## Decision
- The solver (MadPhy's models, CEA, CoolProp, SU2) stays the only answer that counts.
- LLM numbers may appear only in a separate window titled "AI's answer (not from the solver,
  not verified)". They are never written to a run directory, design card, check, report or
  CFD comparison, and never used as an input to any calculation.
- The AI may propose spec edits. An edit takes effect only when the owner presses Apply; the
  edited spec must validate, and the design is then recomputed by the solver like any spec.
- The AI produces no geometry.

## Consequences
The "no LLM numbers" guarantee now holds for every saved output, not for the screen. The
labelled window is the boundary; tests check that AI text never reaches the run files.
