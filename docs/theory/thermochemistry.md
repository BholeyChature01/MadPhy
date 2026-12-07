# Thermochemistry (NASA CEA)

Code: `plugins/rocket_engine/thermochem/cea_rocket.py`. Library choice: ADR-0004.

## Method

NASA CEA solves for the equilibrium composition by minimising Gibbs energy, then computes
rocket performance for an infinite-area combustor (IAC) followed by a one-dimensional
isentropic expansion. See Gordon & McBride, NASA RP-1311 Part I (1994), chapters 2 and 6;
the performance definitions are those in `docs/theory/gasdynamics.md`. Species
thermodynamic data come from the database shipped with `cea`, which follows NASA
TP-2002-211556.

**Chemistry options:**

| Option | Meaning |
|---|---|
| `equilibrium` | Composition shifts to equilibrium at every station. |
| `frozen_chamber` | Composition is frozen at the chamber (CEA `nfz = 1`). |
| `frozen_throat` | Composition is frozen at the throat (CEA `nfz = 2`). |

**Fidelity L1:** numerical chemical equilibrium along a 1D isentropic expansion.

**Not modelled:**
- finite-rate kinetics;
- combustion efficiency;
- divergence and boundary-layer losses;
- a finite-area combustor.

These are ideal-performance values. Uncertainty is unquantified.

## Outputs

Each output is a `@model` with a LIBRARY source, so the installed `cea` version is recorded
in the provenance. There are two variants, one per way of fixing the nozzle exit:
`at_area_ratio` (CEA `supar`) and `at_exit_pressure` (CEA `pi/p`).

| Output | Station |
|---|---|
| Temperature, γ_s, molecular weight | chamber |
| c\* | throat |
| I_vac, A_e/A_t, p_e, Mach | exit |

## Verification

The benchmark is RP-1311 Part II, Example 8, pp. 145–146: H2(L)/O2(L), O/F = 5.55157,
p_c = 53.3172 bar, IAC, equilibrium. Our wrapper reproduces the published values within these
tolerances:

| Quantity | Tolerance |
|---|---|
| Temperatures | 0.25 % |
| Area ratios and pressures | 0.2 % |
| Everything else | 0.1 % |

The remaining differences are consistent with the database having been updated since the
1996 run. See `tests/benchmarks/test_cea_rp1311.py`.

**Consistency check:** CEA's c\* agrees with the ideal-gas c\* computed from CEA's own chamber
γ_s, molecular weight and T_c to within 1 % for LOX/RP-1 at the example conditions.

**Failures are loud:**
- an unknown species name, or a problem that does not converge, raises
  `ThermochemistryError`;
- an unknown chemistry option raises `ValueError`.
