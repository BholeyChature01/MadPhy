# Feed pressure budget (Phase 5, pressure-fed)

Code: `plugins/rocket_engine/feed/`. Runs when the spec has `feed` and the injector was sized.

A pressure schedule is a sum of losses from the chamber back to the source. SP-125 Table 3-3
(p. 70) lists the A-2 engine this way:

    875 + 160 + 40 + 20 + 20 + 60 = 1175 psia   (oxidizer pump discharge)
    875 + 100 + 325 + 20 + 20 + 60 = 1400 psia  (fuel pump discharge)

MadPhy rebuilds both sums exactly as a benchmark. For a tank-fed engine:

- oxidizer: p_tank = p_m,o + Δp_line,o
- fuel, cooled: p_tank = p_jacket,in + Δp_line,f. The jacket's own drop comes from the
  Phase 4 march, and the injector side is checked by `fuel_injection_pressure_available`.
- fuel, uncooled: p_tank = p_m,f + Δp_line,f

Line and valve losses are lumped, user-supplied values. Check `tank_pressure_budget` (ERROR)
requires each required tank pressure to be at or below the user's limit.

**Not modelled:** pressurant, tank sizing, line friction from geometry, valve characteristics
and start transients. Turbopumps are out of scope (docs/principles.md §7.7).
