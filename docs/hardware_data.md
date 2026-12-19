# Hardware test records (Phase 8, T3 evidence)

Cold-flow and hot-fire results enter MadPhy as one JSON record per test, compared with the
design run the hardware was built from:

```bash
uv run madphy hardware compare runs/<run_dir> tests/hardware_data/<test_id>.json
```

The run must reproduce (`madphy verify`), the record's `design_run` must name that run, and
the result goes to `runs/<run_dir>/hardware/<test_id>/` (record copy, `comparison.json`,
`comparison.md`). A test already compared is not overwritten: records are kept as written.

## Schema (version 1, `madphy.validation.hardware.TestRecord`)

| Field | Meaning |
|---|---|
| `schema_version` | `"1"` |
| `test_id` | letters, digits, `_ . -`; also the output folder name |
| `kind` | `cold_flow` or `hot_fire` |
| `date`, `facility`, `hardware` | when, where, which unit (serial) |
| `design_run` | the run directory name the hardware was built from |
| `operating_point` | measured spec inputs (for example `chamber_pressure`, `mixture_ratio`) |
| `measurements` | measured outputs by design card key (for example `mass_flow`, `thrust`) |
| `raw_data` | references to the raw files (paths or archive ids) |
| `notes` | free text |

Each operating-point or measurement entry: `quantity` (design card key), `value` (with unit,
for example `"1.83 kg/s"`), `uncertainty` (same dimension; leave it out when unknown and the
report says "unquantified"; state the coverage, for example k = 2, in `note`), `method`
(instrument or method), `note`.

## What the comparison does

- For each measurement: predicted (the card value), measured, error = predicted / measured - 1,
  and whether |predicted - measured| is within the stated uncertainty.
- Operating point: if any measured input differs from the design value by more than its
  uncertainty, the report is headed **OFF THE DESIGN POINT**: the predictions are for the
  design point, so that comparison is not like for like. MadPhy does not re-predict at the
  measured point.
- Nothing is calibrated or tuned. Calibration factors, when they come, are separate,
  versioned files with provenance (docs/principles.md §9); none exist yet.

Cold-flow tests usually use water or inert gas, so most design card values (hot-gas flows,
thrust) do not apply to them: compare only quantities the card predicts for the tested fluid.

## Example

```json
{
  "schema_version": "1",
  "test_id": "hf-001",
  "kind": "hot_fire",
  "date": "2027-03-01",
  "facility": "<facility>",
  "hardware": "<serial>",
  "design_run": "<run directory name>",
  "operating_point": [
    {"quantity": "chamber_pressure", "value": "19.6 bar", "uncertainty": "0.2 bar", "method": "<transducer>"}
  ],
  "measurements": [
    {"quantity": "thrust", "value": "4.71 kN", "uncertainty": "0.05 kN", "method": "<load cell>", "note": "k = 2"}
  ],
  "raw_data": ["<archive id>"]
}
```

The values above are placeholders showing the format, not test data.
