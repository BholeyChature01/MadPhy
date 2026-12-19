# Theory and citations

Every equation, correlation and property in MadPhy carries a citation (docs/principles.md §3).

## Conventions

- **In code:** each `@model` declares a `Source` with at least one `Citation`. The `locator`
  field names the exact equation, section or table, for example `"Eq. 3-25"`.
- **In docs:** each physics topic gets a page in this folder, listing the equations as
  implemented, their assumptions, validity ranges and sources.
- **Datasets** (property tables, benchmark data) are listed in `../data_sources.md` with their
  licenses.
- Anything that cannot be cited is flagged as unverified, and the project owner is asked
  before it is used.

## Pages

- [fidelity_levels.md](fidelity_levels.md): the meaning of fidelity levels L0–L3.
- [gasdynamics.md](gasdynamics.md), [thermochemistry.md](thermochemistry.md): Phase 1.
- [nozzle_moc.md](nozzle_moc.md), [chamber.md](chamber.md): Phases 2–3.
- [cooling.md](cooling.md): Phase 4 regenerative cooling.
- [injector.md](injector.md), [feed.md](feed.md), [structure.md](structure.md): Phase 5.
- [assembly.md](assembly.md), [manufacturing.md](manufacturing.md): Phase 6.
- [cfd.md](cfd.md): Phase 7 SU2 case export and exit-plane comparison.
