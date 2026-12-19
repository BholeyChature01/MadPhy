# CFD button and AI assistant: design (approved by the owner, 2026-12-09)

## Intent
The owner wants CFD to run only when they press a button, with mesh refinement under their
control, and an AI assistant that helps iterate on the design and the CFD, while the solver
stays the only answer that counts.

## What the owner decided
- **Run CFD button** in the desktop window: export the SU2 case, run SU2, compare. Nothing
  starts without the press; a stop button ends the run.
- **Mesh levels under the owner's control**: a finer mesh of the same design is a choice in
  the window. For testing the default is the processor-friendly coarsest level.
- **AI rounds with stops**: the AI proposes a spec change (fields and reason) -> the owner
  presses Apply or Skip -> the owner presses Run CFD -> the AI helps read the CFD result.
- **Answers come from the solver only.** An alternative AI answer (hand calculation, numbers
  with their steps, no geometry) is shown in a separate window titled "AI's answer (not from
  the solver, not verified)".
- **Rule change** (docs/principles.md §1, §18; ADR-0005): LLM numbers may appear only in that labelled
  window; never saved in a run, design card, check or report, never used as an input.

## Calls made by the builder (owner may correct)
- Mesh levels with refinement ratio 2: coarse 100 x 16 (default), medium 200 x 32, fine
  400 x 64, extra fine 800 x 128 cells (axial x radial).
- SU2 location: a path field, prefilled from `MADPHY_SU2_CFD` or `SU2_CFD` on PATH; not stored.
- AI: Claude through the `anthropic` SDK as the optional extra `madphy[ai]`, key from
  `ANTHROPIC_API_KEY`, model from `MADPHY_AI_MODEL` (default the latest Opus). Without the
  extra or the key the AI buttons explain what is missing.
- An applied AI change is a new spec file next to the old one (`<name>-ai<N>.json`); the new
  design run is the version record. The AI edit must validate as a spec or it is refused.
- Headless: `madphy cfd run <case_dir>` runs SU2 and compares (same code as the button).

## Not in scope
Automatic loops without stops, AI-chosen solver settings, AI edits to geometry, storing the
SU2 path, viscous CFD.
