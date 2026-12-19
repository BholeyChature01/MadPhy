# Fidelity levels

Every model declares one level (`madphy.core.provenance.Fidelity`). Every value on a design
card shows the level of the model that produced it, and spec inputs show "n/a (input)".
These levels are a **project convention** for labelling results (docs/principles.md §4.3). They are not
an external standard.

| Level | Meaning | Typical examples |
|---|---|---|
| **L0** | Analytical or closed-form relations | Isentropic flow relations, thin-wall hoop stress, ideal thrust coefficient |
| **L1** | Quasi-1D numerical models | Axial marching regen-cooling model, 1D Fanno/Rayleigh channel flow |
| **L2** | Reduced multi-dimensional numerical models | Method of characteristics, axisymmetric solvers |
| **L3** | Full 3D simulation, usually user-run and imported | CFD (SU2/OpenFOAM), FEA (CalculiX) |

A library result (for example NASA CEA via `cea`, labelled L1: numerical equilibrium along a
1D isentropic expansion) takes the level of the underlying
model. Its source records the library name and version.

Fidelity says how a number was computed, not how accurate it is. Accuracy is stated
separately as uncertainty ("unquantified" unless a cited bound exists) and is established by
validation (docs/principles.md §9).
