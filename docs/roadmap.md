# Roadmap status

Phases and gates follow docs/principles.md §12. A phase starts only after the previous gate passes.

| Phase | Deliverable | Status |
|---|---|---|
| 0 | Skeleton, core (units, specs, provenance, verification engine), geometry-kernel ADR | **Done.** Core is done and tested (2026-12-07). Kernel prototypes done; ADR-0003 accepted (PicoGK first, CadQuery fallback and STEP). **Gate passed.** |
| 1 | Gas dynamics L0 + thermochemistry wrappers | **Gate criteria met** (2026-12-07): NACA 1135 known answers and the RP-1311 Example 8 CEA benchmark pass; `madphy design examples/kerolox_5kN_bell/spec.json` gives ideal (L0/L1) LOX/RP-1 performance and sizing, reproducible with `madphy verify`. |
| 2 | Nozzle design: bell, aerospike, truncation, channel option | **Bell gate met; aerospike: published case reproduced, gate waived by the owner (judgement deferred to faculty review)** (2026-12-09). Built:<br>• spec v2 with a `nozzle` section whose `type` picks the designer;<br>• the method-of-characteristics engine (planar known answers, axisymmetric convergence study);<br>• the ideal minimum-length bell, with its C_F-versus-ambient curve;<br>• the ideal full-length annular aerospike (plug) by MOC, with optional truncation (flat base; base pressure not estimated);<br>• published benchmark: NASA RP-1104 Fig. 2 untruncated perfect-bell lengths (γ 1.2, corner expansion), MadPhy 0.7–3.2 % longer (`docs/theory/nozzle_moc.md`).<br>• rounded throat (2026-12-09): optional `nozzle.throat_curvature_ratio`, circular arc plus Sauer's transonic start line (NACA TM 1147, known answers from its p. 18 table); converged, mass-conserving; a warning below R = 10/3 where TM 1147 did not compare Sauer; both bell examples use R 1.5 (nozzle about 9 % longer).<br>• published plug benchmark (2026-12-09): Mueller, Sule & Hall (1971, NASA NSR 15-004-029) Table II, a planar M 2 plug truncated at 16 %; the ideal planar plug matches the tabulated expansion surface within 0.001 in (0.13 % of the 0.74 in throat gap) with no fitted parameter, and puts the base at 16.1 % of the ideal length (`plugins/rocket_engine/benchmarks/annular_aerospike/README.md`).<br>Open: an axisymmetric plug case, Angelino (paywalled), the aerospike performance curve and the base-flow channels (docs/principles.md §17 #7 undecided). The plug designer fails loudly below about M_e 2.4: its backward-marched net is unstable there (error grows with refinement; diagnosed 2026-12-09). No claim beyond T0. |
| 3 | Nozzle and chamber solids with the chosen kernel | **Gate met** (2026-12-08): watertight, valid solids with STEP/STL export from CadQuery for the bell, the aerospike and a truncated aerospike (`tests/unit/rocket_engine/test_engine_geometry_slow.py`, 5 slow builds pass); PicoGK checked at 0.2 mm. Built 2026-12-07; started before Phase 2's gate passed, by the owner's explicit waiver ("start phase 3 with benchmarks pending"). Built:<br>• spec v3: chamber from user-supplied L\*, contraction ratio and convergent angle (NASA SP-125), plus wall and cowl inputs;<br>• `madphy geometry build <run_dir>`, which builds the solids of a reproducible design run;<br>• bell: a single wall; aerospike: plug + cowl ring;<br>• watertight, valid and STEP/STL exports from CadQuery; PicoGK checked at 0.2 mm (`docs/theory/chamber.md`);<br>• the desktop window, routed by spec `domain` (Design, then Build geometry).<br>No claim beyond T0. |
| 4 | Regenerative cooling model + channel generator | **Built; gate waived by the owner, judgement deferred to faculty review (2026-12-09)** (built 2026-12-07). Started before the Phase 2 and 3 gates passed, by the owner's explicit waiver ("start phase 4 with benchmarks pending"). Built:<br>• optional `nozzle.cooling` spec section (bell): straight axial channels, user-supplied dimensions, roughness, throat curvature, inlet pressure and wall temperature limits;<br>• 1D counter-flow march: Bartz gas side with CEA transport properties, CuCrZr k(T) liner, Gnielinski (replaced Dittus-Boelter 2026-12-08) + rib fins, Colebrook pressure drop, CoolProp coolant (methane; n-dodecane stand-in for RP-1 with its error reported);<br>• margin checks (hot wall, coolant wall and boiling, outlet pressure, channel width and fit, correlation ranges);<br>• `examples/methalox_5kN_bell` and cooling on `kerolox_5kN_bell`;<br>• gas-side benchmark vs NASA TP-2862 (`docs/theory/cooling.md`).<br>2026-12-09: channel station tables (varying and bifurcating channels), LH2 coolant, Taylor's hydrogen correlation (opt-in) and an AISI 304 conductivity table added; **coolant-side benchmark run** against NASA TN D-7207 (LH2-cooled tube chamber, six runs, `plugins/rocket_engine/benchmarks/cooling/README.md`). The benchmark showed the march lacked the momentum pressure term (friction alone gave about a quarter of the measured drop); it was added, and the examples' coolant inlet pressures raised for it. Errors now (Gnielinski): outlet pressure drop 0.50-0.68 x measured (manifold losses not modelled), coolant temperature rise 8-53 % high. **Gate pending the owner's judgement on the reported errors.** No claim beyond T0. |
| 5 | Injector, feed budget, structure checks | **Gate met** (2026-12-08): each subsystem benchmarked against published worked examples (code and model verification, docs/principles.md §9 layers 1–2); comparison with hardware is deferred to Phase 8 / T3. The owner judged the gate on these examples (2026-12-08). Started before the Phase 2, 3 and 4 gates passed, by the owner's explicit waiver ("start phase 5"). Built:<br>• optional `injector` (O-F-O triplet), `feed` and `nozzle.cooling.structure` spec sections (schema stays "3");<br>• injector-end pressure from CEA's finite-area combustor;<br>• isentropic real-fluid (CoolProp) orifice sizing with choking; hole sizes, velocities, momentum ratio (SP-125 eqs. 4-39 to 4-44);<br>• pressure-fed tank budget;<br>• liner stress from rib-span bending (Roark fixed-fixed strip) plus the SP-125 eq. (4-31) thermal term, and closeout hoop stress from half-ring equilibrium through a channel ((p_g r + p_co h)/t_o), per cooling segment, against user-supplied allowables;<br>• ten new checks (`docs/theory/injector.md`, `feed.md`, `structure.md`).<br>Benchmarks: SP-125 Sample Calcs 4-8 and 4-4 and Table 3-3 reproduced (known answers); CEA FAC vs Table 3-3 −1.0 %. No measured injector pressure drop or structural test case was found (Cd is an input, so a measured Δp would only test the Cd chosen). Since 2026-12-09 yield and thermal expansion come from a sourced material table at each segment's temperature (GRCop-42, NASA public papers; overrides optional), and both bell examples pass every structure check. The kerolox wall was raised from 2 to 3 mm (owner, 2026-12-08): its 0.4 mm closeout failed the closeout check in the chamber (242 MPa vs 179 MPa; at least 2.14 mm wall needed at safety factor 1). No claim beyond T0. |
| 6 | Full engine assembly + AM rule checker (T1, then T2) | **Built; gate not met, waived by the owner (2026-12-09) until the external review** (built 2026-12-08). Started before the Phase 2 and 4 gates passed, by the owner's explicit waiver ("build phase 6"). Built:<br>• optional `assembly` spec section (bell with cooling and injector; schema stays "3");<br>• one printed body: wall, cooling channels (121 kerolox, 80 methalox since 2026-12-09), coolant rings in bosses with ports, injector body with O-F-O holes, fuel groove, oxidizer dome, ports, pressure tap, flange (`docs/theory/assembly.md`);<br>• cut features (channel arrays, holes, revolved rings) on both kernels, chosen at build time; kerolox engine: CadQuery 295 s / 4.3 GB with STEP, PicoGK 0.2 mm 197 s / 5.0 GB, both one watertight body (ADR-0003 addendum);<br>• required `assembly.manufacturing_rules` naming the rules file (2026-12-09); checks `assembly_features_fit`, `am_min_feature` (L-PBF 0.2 mm, Gradl 2022, Inconel 718 basis), `am_powder_removal`, and "not checked" warnings for overhang, build volume and powder-removal hole size (`docs/theory/manufacturing.md`).<br>Both bell examples pass every ERROR check (2026-12-09: GRCop-42 material, walls re-sized, coolant rings sized to half the channel flow area), so they build without `--allow-failed-checks`. Review package ready (2026-12-09): `madphy review-package <run>` gathers the card, checks, report, STEP/STL and the reviewer's questions (`docs/review/printability_checklist.md`). Gate not met: no external printability review has been done; the owner must find the reviewer. No claim beyond T0. |
| 7 | CFD-ready exports and result import | **Built, gate pending a user-run SU2 case** (2026-12-09). Started by the owner's waiver of the Phase 2, 4 and 6 gates ("pass the phase 2 and 4 and 6 ... i'll consult my professor after you build everything"): those gates are *waived, judgement deferred*, not passed. Built:<br>• `madphy cfd export <run>`: axisymmetric Euler, perfect-gas SU2 case of a bell (structured mesh, config, predictions with the same gas model, README);<br>• `madphy cfd compare <case> surface_flow.csv [--tolerance %]`: mass flow, thrust, exit Mach and flow angle at the exit plane vs prediction (`docs/theory/cfd.md`).<br>Gate not met: no SU2 run yet (SU2 is the user's to run; the axis convention and SU2's CSV column names are unconfirmed until then). No claim beyond T0. |
| 8 | Hardware test data loop (T3) | **Tooling built, gate not met: no test data** (2026-12-09). `madphy hardware compare <run> <record.json>`: schema-checked test records (cold flow, hot fire) compared with the design run, error and measurement uncertainty per quantity, off-design-point flag, records never overwritten, nothing calibrated (`docs/hardware_data.md`). Tests need a proper facility, supervision and approvals (docs/principles.md §14, §17 #6). No T3 claim. |
| 9 | Optional LLM spec parser, MCP server, report writer | **AI assistant built** (2026-12-09, owner's request; optional extra `madphy[ai]`, Claude API). In the desktop window: *Suggest a change* (spec edits shown with old and new values and a reason; applied only on *Apply change*, written as `<runs>/ai_specs/<name>-ai<N>.json`, refused unless the spec validates, then designed by the solver), *AI's answer* (the AI's own hand calculation from the spec inputs and the CEA givens, with the solver's value and the difference beside it) and *Explain CFD*, all in a separate window titled "AI's answer (not from the solver, not verified)" (ADR-0005). Nothing the AI writes reaches a run, card, check or report. Not built: text-to-spec parser, MCP server. |
| 10+ | Second domain plugin | Not started |

## Phase 0 gate checklist

- [x] Tests pass (`uv run pytest`); `ruff` and `mypy --strict` are clean
- [x] ADR-0001 name and license
- [x] ADR-0002 provenance model
- [x] ADR-0003 prototypes built (`tools/kernel_eval/`)
- [x] ADR-0003 accepted by the project owner (2026-12-07)

## Started early at the owner's request

- **Geometry kernel switch and desktop window** (Phase 3 scope, 2026-12-07; the tkinter `madphy gui` was replaced by `madphy app` on 2026-12-09). `madphy gui` and
  `madphy geometry build` build the ADR-0003 benchmark section, which is test geometry, not a
  design. PicoGK is used by default at 0.1 mm voxels. CadQuery is used when it is requested,
  when PicoGK's predicted peak exceeds the memory budget (default 60 % of physical RAM), or
  when the memory watchdog kills PicoGK. Real nozzle geometry plugs in after Phases 1–2. The
  Phase 3 gate is not claimed.

## Known follow-ups

- Resolved: `plugins/rocket_engine` ships in the same wheel (hatch `packages`) and registers
  through the `madphy.plugins` entry point.
- First propellant combination (docs/principles.md §17 #3): LOX/RP-1, chosen 2026-12-07. RP-1 has no
  CoolProp model, so the Phase 4 coolant needs a flagged surrogate.
- Resolved: the design report lists each model assumption once, with every model that uses it.
- Resolved: list-valued `Value`s (contours and curves) are in the core. The `SETTING` source kind records evaluation grids.
- Phase 2 benchmarks: bell done (RP-1104, `benchmarks/nozzle_moc/`); planar plug done (Mueller 1971, same folder). Still open: an axisymmetric plug case, and the axisymmetric designer below about M_e 2.4 (unstable backward net; needs a forward march from an annular-throat start line). Candidates and why Elhirtsi & Zebbiche failed are in `benchmarks/annular_aerospike/README.md`.
- Plug designer below about M_e 2.4: the net marched back from the exit characteristic is unstable (error grows with n; fan spacing does not help). Sauer's symmetric-throat solution does not fit the lip-to-plug throat; a forward march from an annular-throat start line is needed.
- Rounded throat: Sauer is first order and compared by TM 1147 only for R >= 10/3; a better transonic solution (e.g. Kliegel & Levine 1969, paywalled) would firm up R ~ 1-2. The sizing does not include the start line's discharge coefficient (~0.985 at R 1.5). The convergent side still meets the throat in a corner.
- Aerospike: the owner chose MOC now and Angelino later (2026-12-07). Angelino (AIAA J. 2(10), 1964) needs a readable copy (paywalled), or the UBI thesis, which blocks automated download.
- The aerospike altitude-compensation C_F curve is `not_computed` until a cited public model is available.
- PicoGK memory predictor: calibrated only on the benchmark section, it under-predicts engine
  solids. The bell at 0.2 mm peaked at 3.6 GB against a predicted 1.0 GB. At 0.1 mm this
  extrapolates above the 14 GB budget, and the watchdog would kill the build. Recalibrate
  from logged builds, for example by scaling with surface area. Until then, use CadQuery or
  0.2 mm for engine solids. Not yet run at 0.1 mm.
- Phase 3 geometry gaps: fillet radii and the upstream throat arc (the downstream arc is built when `throat_curvature_ratio` is set); the injector face (Phase 6); the
  aerospike subsonic feed passage and supports; mounting and instrument ports.
- The bell C_F curve has no flow-separation model. A separation criterion is empirical and needs the owner's approval.
- Phase 4 gaps:
  - the TN D-7207 errors (pressure drop, heat load) await the owner's judgement; the march has
    no manifold entry or exit losses (empirical loss coefficients, owner's call) and no
    coolant-side curvature or entrance factors;
  - the Anderson (Modern Compressible Flow, ch. 5) locator for the momentum term is unchecked
    against a copy;
  - cited allowables for printed CuCrZr wall temperature and for RP-1 coking and methane
    decomposition, which are user-supplied for now;
  - three locators are unchecked against a copy: Incropera (Gnielinski and Petukhov ranges,
    fin efficiency, Re 2300) and Kays & Crawford (turbulent recovery factor);
  - the RP-1 stand-in error is known only at 288.7 K and 1 atm (Huber et al. 2009 Table 3);
  - geometry for varying channel stations (the march and checks take them; the solid builder
    refuses); film cooling and soot models; aerospike cooling.
- Phase 6 gaps:
  - the external printability review itself (package and checklist ready, reviewer not found);
  - a cited overhang limit, build volume and powder-removal hole size for the chosen printer
    and GRCop-42 (the 0.2 mm minimum feature is Inconel 718 data);
  - coolant ring sizing is a design choice (ring area >= half the channel area), not a cited
    criterion; manifold flow distribution, bosses and injector body are not checked;
  - PicoGK crashed once (native access violation) on the full engine; the build now retries
    once after that crash, but the cause is unknown;
  - the PicoGK memory prediction is a fit to four builds (-17 % to +40 %);
  - PicoGK at 0.1 mm on the full engine is past this laptop's memory budget;
  - threads, fittings, seals, fillets, igniter; aerospike assembly.
- Phase 5 gaps:
  - a published injector case with hole geometry, flows and measured pressure drops (TP-2862
    gives geometry only); a structural test case;
  - modulus and Poisson's ratio are uncited user inputs (no public GRCop-42 values found);
    GRCop-42 thermal expansion is wrought data, assumed for the printed part; creep is not
    checked (the source gives about 800 degC as GRCop's use limit, depending on creep);
  - no elevated-temperature yield for printed C-18150 (CuCrZr) was reachable (Springer
    s12540-021-01052-0 and ScienceDirect S2352179115300089 block automated access), so a
    CuCrZr spec needs the yield override;
  - the kerolox example is close to its edges: hot wall 995 K against its 1000 K limit, up to 17 K
    past the end of the GRCop-42 conductivity data in 8 segments (warned), and a 44 bar
    coolant pressure drop (since the rounded throat lengthened the nozzle, 2026-12-09);
  - low-cycle fatigue, creep, buckling, rib stresses and the rib-fillet stress concentration;
  - injector geometry, manifolds and other element types; start transients; pressurant and
    tank sizing;
  - liner-closeout thermal mismatch hoop stress is not computed (the closeout check covers
    pressure only);
  - the Gradl et al. 2022 review (J. Mater. Eng. Perform., a local copy was read) cites the
    C-18150 tensile paper (its ref. 63) but gives no elevated-temperature values;
  - the Roark Table 8.1 and Table 13.1 locators are unchecked against a copy.
