# ADR-0004: Thermochemistry library (NASA CEA)

- **Status:** Accepted (chosen by the project owner, 2026-12-07)
- **Code:** `plugins/rocket_engine/thermochem/`

## Context

docs/principles.md §7.2: equilibrium and frozen rocket performance (Tc, γ, molar mass, c\*, Isp) must
come from NASA CEA, never hardcoded, cross-checked with Cantera where species data allow.
MadPhy is MIT-licensed (ADR-0001; Apache-2.0 when this ADR was written), so every dependency's license must be compatible (§13).

| Option | License | Notes |
|---|---|---|
| **`cea`** (NASA's modernized CEA, github.com/nasa/cea; PyPI `cea` 3.3.4) | Apache-2.0 | Published by NASA; Windows/Linux/macOS wheels (cp312 checked); Python API `RocketSolver`; ships NASA's Python reproductions of the RP-1311 example problems |
| `rocketcea` 1.2.3 | **GPL-3.0** | Named in docs/principles.md §10; importing it would pull distributions of MadPhy toward GPL terms |
| Cantera 3.2 | BSD-3-Clause | Independent equilibrium solver; its standard mechanisms lack RP-1 |

## Decision

- Use NASA's **`cea`** (`cea>=3.3.4,<4`) for rocket thermochemistry.
- Do not use `rocketcea` (license).
- Defer Cantera until a second opinion is needed. CoolProp (MIT) comes in Phase 4 for
  coolant properties.

## Evidence

RP-1311 Example 8 (H2/O2, infinite-area combustor, pc = 53.3172 bar, O/F = 5.55157), run with
`cea` 3.3.4 against the published 1996 output (Gordon & McBride, NASA RP-1311 Part II,
pp. 145–146): Tc −0.16 %, c\* −0.05 %, Isp at ε = 50 −0.02 %, C_F at ε = 50 +0.03 %,
chamber γ −0.02 %. These differences are consistent with the updated thermo database (NASA
TP-2002-211556) used since 1996. The benchmark tolerances are set accordingly
(`tests/benchmarks/test_cea_rp1311.py`).

## Consequences

- One compiled dependency with native wheels; numpy>=2 is required, which is already
  compatible.
- Results carry the `cea` version through the LIBRARY provenance source, so a database or
  solver update shows up in `madphy verify` as a reproducibility difference, not silently.
