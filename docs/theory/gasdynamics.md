# Gas dynamics, L0

Code: `plugins/rocket_engine/gasdyn/`. Each function is a `@model` that carries these
citations in its provenance.

**Assumptions throughout:**
- a calorically perfect gas (constant γ);
- steady, one-dimensional flow;
- isentropic flow (adiabatic, inviscid) unless stated otherwise.

**Valid range:** 1 < γ ≤ 5/3. Every model enforces this range, and calls outside it raise
`OutOfRangeError`.

## Isentropic relations

Source: NACA Report 1135 (Ames Research Staff, 1953).

| Quantity | Relation | NACA 1135 |
|---|---|---|
| T/Tt | (1 + (γ−1)/2 · M²)⁻¹ | eq. (43) |
| p/pt | (1 + (γ−1)/2 · M²)^(−γ/(γ−1)) | eq. (44) |
| ρ/ρt | (1 + (γ−1)/2 · M²)^(−1/(γ−1)) | eq. (45) |
| A/A\* | (1/M) · [2/(γ+1) · (1 + (γ−1)/2 · M²)]^((γ+1)/(2(γ−1))) | eq. (80) |
| ν(M) | √((γ+1)/(γ−1)) · atan √((γ−1)/(γ+1)·(M²−1)) − atan √(M²−1) | eq. (171) |
| ν_max | (√((γ+1)/(γ−1)) − 1) · 90° | eq. (172) |

The inverse functions, M from A/A\* (subsonic or supersonic branch) and M from ν, are
solved with `scipy.optimize.brentq`.

**Known answers** (NACA 1135 Table II, γ = 1.4):

| | p/pt | ρ/ρt | T/Tt | A/A\* | ν |
|---|---|---|---|---|---|
| M = 2.00 | 0.1278 | 0.2300 | 0.5556 | 1.688 | 26.380° |
| M = 3.00 | | | | 4.235 | 49.757° |

docs/principles.md §9 gives A/A\* = 1.6875 and 4.2346 to more digits. ν_max is 130.45°.

## Ideal rocket nozzle

The definitions come from NASA RP-1311 Part I (Gordon & McBride 1994), §6.2, pp. 26–27. In an
infinite-area combustor, p_inf = p_c.

| Quantity | Relation | Source |
|---|---|---|
| Impulse | I = F/ṁ = u_e + (p_e − p_a)·A_e/ṁ | RP-1311 eq. (6.7) |
| Vacuum impulse | I_vac = I_sp + p_e·A_e/ṁ | eq. (6.9) |
| Characteristic velocity | c\* = p_c·A_t/ṁ | eq. (6.11) |
| Thrust coefficient | C_F = u_e/c\* (with p_e = p_a) | eq. (6.13) |
| Thrust | F = C_F·p_c·A_t, so A_t = F/(C_F·p_c) | from (6.7), (6.11), (6.13) |
| Ambient thrust coefficient | C_F(p_a) = I_vac/c\* − (p_a/p_c)·ε | from (6.7), (6.9), (6.11) |
| Mass flow | ṁ = p_c·A_t/c\* | eq. (6.11) |

**Ideal-gas closed forms.** These add NACA 1135 eqs. (43)–(45) at a sonic throat and along an
isentropic expansion:
- c\* = √(R·T_c/(γ·𝓜)) · ((γ+1)/2)^((γ+1)/(2(γ−1)))
- C_F = √( 2γ²/(γ−1) · (2/(γ+1))^((γ+1)/(γ−1)) · (1 − (p_e/p_c)^((γ−1)/γ)) ) + (p_e/p_c − p_a/p_c)·ε
- C_F,max is the same expression with p_e = p_a = 0.

**Where each form is used.** The design takes c\*, I_vac and ε from CEA (ADR-0004). The
closed forms serve only for consistency checks and bounds:
- **c\* check.** The ideal c\* from CEA's chamber γ, 𝓜 and T_c must agree with CEA's c\*.
  For RP-1311 Example 8 they agree to 0.03 %.
- **C_F bound.** C_F must stay below C_F,max(γ).

**Not modelled at L0:**
- divergence and boundary-layer losses;
- finite-area combustor losses;
- flow separation;
- shocks.
