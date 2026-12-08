# Injector sizing (Phase 5)

Code: `plugins/rocket_engine/injector/` (`orifice.py`, `__init__.py`). Runs for a bell spec
with an `injector` section; otherwise the card says `injector: not computed`. T0 foundations:
benchmarked against SP-125 worked examples only, with no measured injector data (see
`plugins/rocket_engine/benchmarks/injector/README.md`).

## Element: O-F-O triplet

Two oxidizer jets impinge on one fuel jet. This is the element NASA TP-2862 tested with
LOX/RP-1 (p. 6, Fig. 4). N elements have N fuel holes and 2N oxidizer holes. The resultant
(beta) angle of SP-125 eq. (4-41) is zero by symmetry, so it is not computed. Impingement
angle, spacing and face layout are Phase 6 geometry.

## Injector-end pressure (p_c)_i

SP-125 separates the chamber pressure at the injector end, (p_c)_i, from the nozzle stagnation
pressure, (p_c)_ns (Table 1-1, p. 5). The spec's `chamber_pressure` is (p_c)_ns, and all
performance stays on CEA's infinite-area model at that pressure.

(p_c)_i comes from CEA's finite-area combustor (NASA RP-1311 Part I, ch. 6, Fig. 6.1 and
sec. 6.4) at the spec contraction ratio. brentq finds the injector pressure whose FAC
"infinite-area" point (the pressure CEA uses for c*) equals (p_c)_ns. This adds the Rayleigh
loss of heat addition in a chamber of finite area.

Benchmark: SP-125 Table 3-3 (A-2, LOX/LH2, O/F 5.22, A_c/A_t 1.6) lists 875 / 800 psia = 1.094.
MadPhy gives 1.083 (−1.0 %).

## Orifice flow

Each side expands isentropically from its manifold, assumed at rest, to (p_c)_i (SP-125 eq.
(1-10), p. 5: in an adiabatic process the kinetic energy gained equals the enthalpy lost):

    s = s(p_m, h_m),   v_e = √(2 (h_m − h(p_e, s))),   G = C_d ρ(p_e, s) v_e,   V = C_d v_e

States come from CoolProp: Oxygen for LOX, Methane, and n-dodecane as the flagged RP-1
stand-in. If ρv peaks above (p_c)_i, the orifice is choked, and G and V are taken at that
peak. A two-phase (flashing) state at the exit raises an error.

For a liquid, ρ is nearly constant and this reduces to G = C_d √(2 ρ Δp), which is SP-125
eqs. (4-39) and (4-40), pp. 128 (unit test).

- Total hole area: A = ṁ / G. Hole diameter: d = √(4A / (π n)).
- Momentum ratio: R_m = ṁ_o V_o / (ṁ_f V_f), SP-125 eq. (4-42), p. 129.
- Manifold pressure: p_m = (p_c)_i + Δp, SP-125 eq. (4-44), p. 129. The face load
  (eq. 4-43) equals Δp.

**Inputs.** Δp per side (the sizing target) and C_d per side are user-supplied. SP-125 gives
C_d from 0.5 to 0.92, "determined accurately by experiment (water flow tests)".

**Fuel state.**
- Regeneratively cooled fuel reaches the manifold from the jacket outlet through a calibration
  orifice (SP-125 Table 3-3). Throttling is adiabatic, so the manifold enthalpy is the
  jacket-outlet enthalpy.
- `fuel_pressure_margin` = jacket outlet − p_m. It must be ≥ 0 (check
  `fuel_injection_pressure_available`).
- Uncooled propellants enter at their spec temperature.

## Checks

| Check | Severity | Rule |
|---|---|---|
| `injector_computed` | ERROR | fails if sizing raised (flashing, unsupported propellant) |
| `injector_pressure_drop_fraction` | WARNING | Δp/(p_c)_ns outside 15–20 % (SP-125 rule of thumb, p. 128) |
| `injector_discharge_coefficient_range` | WARNING | C_d outside 0.5–0.92 (SP-125 p. 128). The message adds that printed elements of one design measured 0.661–0.962 across ten vendors against a machined 0.941 (Venters et al. 2019, Table 4) |
| `injector_choked` | WARNING | either side choked |
| `fuel_injection_pressure_available` | ERROR | jacket outlet ≥ fuel manifold pressure |

## Not modelled

- Manifold distribution and face cooling.
- Start transients, including the hydraulic ram of SP-125 eq. (4-45).
- Other element types.
- C_d from a correlation.
- Stability (the momentum ratio is reported but not judged: SP-125 gives ranges only for
  O2/H2).
