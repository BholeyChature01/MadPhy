# ADR-0006: Aerospace propulsion only; engine families added in a fixed order

Status: accepted by the project owner, 2026-12-09.

## Context
docs/principles.md made MadPhy a general framework (rocket engines first, other domains such as heat
exchangers later), required one engine type to be validated end to end before the next
(§4.6, §12), and kept turbomachinery out until the rocket core was validated (§7.7).
The owner asked for MadPhy to cover aerospace engines only: bell and aerospike rockets,
turbopumps, turbojets, turbofans, turboshafts, ramjets and scramjets, with internal and external
hardware and their calculations, and to start from a written problem statement that the AI
and the solver work on together.

## Decision
- **Scope.** MadPhy is a computational design tool for aerospace propulsion only. Other
  domains (heat exchangers, actuators, pressure vessels) are dropped. The plugin structure
  stays: each engine family is a plugin or a module of one.
- **Order.** Families are added in this order. Each step ends with a check against published
  engine data, and each gets its own short written plan, approved before coding:
  1. Problem statement → AI + solver loop (rocket engines first).
  2. Full rocket hardware: regen crossover into the injector, inlets and fittings, igniter and
     sensor ports, mounts; exact STEP.
  3. Turbopump and gas-generator cycle (pump-fed rockets).
  4. Shared air-breathing cycle core: turbojet, turbofan, turboshaft, ramjet.
  5. Turbomachinery stages, plus blade and disk geometry, for steps 3 and 4.
  6. Combustors, inlets, casings and a full assembly for each air-breathing engine.
  7. Scramjet, labelled as the lowest-confidence models.
- **Gates.** A family may start before the previous one is benchmarked (this replaces the
  "narrow first" rule of §4.6 and the gate rule of §12 for the order above). Every family
  still carries honest tier labels: T0/T1/T2 until its own benchmark passes, never
  "validated".
- **Unchanged.** Clean-room sourcing, citations, no invented numbers, "not computed" for what
  cannot be sized from a cited method (for example bearings, seals, gearboxes), ADR-0005 (AI
  numbers only in the labelled window; AI-chosen inputs take effect only on the owner's press),
  design aids only.

## Consequences
- docs/principles.md §1, §4.6, §7.7 and §12 point to this ADR.
- Export control: small turbojets and turbofans, ramjets, scramjets and combined-cycle engines
  are on the MTCR Annex (Category II, Item 3), and detailed rocket designs can be controlled
  too. The project stays civilian and educational and uses public textbooks. The owner checks
  with the university export-control office before publishing designs or sharing them abroad.
