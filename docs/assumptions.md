# Framework assumptions and current limitations

These apply to the core. Domain-specific assumptions are recorded per model (`@model(...,
assumptions=...)`) and appear in every report.

1. **Specs are JSON only.** YAML would need PyYAML, which has not been approved as a dependency.
2. **Card values are scalars.** Array-valued quantities (contours, axial profiles) need a
   serialization and hashing extension (Phase 2).
3. **Reproducibility means byte-identical output on the same platform and package versions.**
   Different floating-point libraries or dependency versions may change the last digits, and
   `madphy verify` then reports the run as not reproducible rather than hiding the difference.
4. **No tier is claimed.** `Design.tier_claim` can only be `none` until a gate-evidence
   mechanism exists (it is planned together with the Phase 1 benchmarks).
5. **The verification layers stay separate.** Code verification is the pytest suite and is
   not part of a design run. Model and hardware validation appear in reports only as checks of
   those categories.
6. **Integer magnitudes are stored as floats**, so `7 MPa` and `7.0 MPa` serialize identically.
