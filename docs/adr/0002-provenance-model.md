# ADR-0002: Provenance model (hybrid)

- **Status:** Accepted (chosen by the project owner, 2026-12-07)
- **Code:** `src/madphy/core/provenance.py`

## Context

docs/principles.md §4–§5 require every computed number to record its source (equation or library plus
version), inputs, fidelity, assumptions and uncertainty. Three ways of attaching that record
were considered:

| Option | Trade-off |
|---|---|
| A. Wrapper everywhere: every result is a `Value(quantity, provenance)` | Provenance can never get lost, but physics code becomes verbose and arithmetic needs unwrapping. |
| B. Decorator plus log: plain pint quantities, and calls are written to a run log | Clean physics code, but a value that is passed around has no link to its record. |
| **C. Hybrid** | Pure physics functions; provenance is attached when values enter the design. |

## Decision

Option C.

- Physics functions take and return `pint` quantities and are declared with `@model(...)`.
  The declaration covers: source (an EQUATION needs at least one citation; a LIBRARY records
  its installed version automatically), fidelity, the dimensionality of every input and of the
  output, non-physical options, assumptions, validity ranges and uncertainty (explicitly
  "unquantified" by default).
- Even a direct call checks dimensions and raises `OutOfRangeError` outside the declared
  validity ranges. Every parameter must be declared, so nothing slips through as a bare float.
- `ProvenanceGraph.evaluate(model, **values)` takes `Value` inputs from the same graph and
  returns a `Value` linked to its parents. The result is a DAG. With `RangePolicy.FLAG`, an
  out-of-range input becomes a prominent WARNING flag instead of an error, and the report
  shows it.
- Spec inputs enter as `SPEC_INPUT` values. Schema defaults enter as `DEFAULT` values and are
  always flagged. Constants enter as `CONSTANT` values with a source note.
- A value's id is a SHA-256 content hash of the quantity and its provenance, including its
  parents' ids, and never the run time. Identical specs reproduce identical ids, and edited
  provenance files fail to load.
- `NotComputed(reason, missing)` is the only acceptable stand-in for a number that cannot be
  computed.

## Consequences

- Physics modules stay easy to unit-test against known answers.
- Design code must go through the graph, which it does by construction: `Design` refuses card
  entries that are not in its graph.
- Values are scalar for now. Array-valued quantities (contours, axial profiles) need an
  extension to serialization and hashing in Phase 2.
