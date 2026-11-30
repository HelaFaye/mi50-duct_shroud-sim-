# ARCTIC P8 / P12 / P14 Max CFD-workbook curves

Source: ARCTIC's manufacturer-published "PQ Curve for CFD" workbooks, the same
document type as the P9 Max curve (see `ARCTIC_P9_MAX_CURVE_PROVENANCE.md`).
The workbooks are not redistributed. `scripts/extract_arctic_cfd_workbooks.py`
pins each workbook's SHA-256 and extracts the cached cell values verbatim.

| Fan | Frame | Workbook RPM | Workbook (SHA-256) | Rows | Shutoff (mmH₂O) | Free air (CFM) |
|---|---|---|---|---|---|---|
| P8 Max | 80 mm | 3000 | [`P8 Max-PQ Curve for CFD.xlsx`](https://support.arctic.de/products/p8max/techdocs/P8%20Max-PQ%20Curve%20for%20CFD.xlsx) `de8c7c52…a5e02d` | 15 | 5.71 | 50.31 |
| P12 Max | 120 mm | 3300 | [`P12 MAX - PQ Curve for CFD.XLSX`](https://support.arctic.de/products/p12-max/techdocs/P12%20MAX%20-%20PQ%20Curve%20for%20CFD.XLSX) `6f16b0ff…b2504e` | 8 | 5.31 | 83.84 |
| P14 Max | 140 mm | 2800 | [`P14 Max - PQ Curve for CFD.XLSX`](https://support.arctic.de/products/p14-max/techdocs/P14%20Max%20-%20PQ%20Curve%20for%20CFD.XLSX) `bad2a633…a7e86326`* | 14 | 4.487 | 109.85 |

\*Full hashes are in the extractor and `tests/test_arctic_cfd_workbook_data.py`.
All three were downloaded on 2026-11-24.

## Files

Each fan has two files in `data/fan_curves/`:

- `<id>_source.csv`: every table row, verbatim, with its worksheet row number.
- `<id>.csv`: the solver-ready curve.

The solver curve equals the source table except for the transformations
declared in the extractor. A test re-derives every solver CSV from its source
CSV and fails on any undeclared difference.

## Declared transformations (review these)

- **P8 Max, worksheet row 18 dropped.** It is an exact duplicate of row 17
  (6.51 CFM, 4.73 mmH₂O), and the solver needs strictly increasing flow. No
  information is lost.
- **P12 Max, worksheet row 21 pressure set from 0.02 to 0 mmH₂O.** The row is
  at 83.84 CFM, and the solver needs a zero-pressure free-air endpoint. Only
  the last segment (71.25–83.84 CFM, below 1.46 mmH₂O) changes, and by at most
  0.02 mmH₂O (0.2 Pa). An operating point in that segment means the system
  resistance is so low that the cooler is barely loaded. Delete this
  transformation if you prefer the P12 Max to stay unusable by the solver.
- **P14 Max:** no transformations.

## Discrepancies and open questions

- **The P12 Max workbook disagrees with ARCTIC's own P12 Max chart**
  (`P12 MAX - PQ Curve.pdf`, "P12 MAX 3300RPM").
  - Chart: about 4.35 mmH₂O shutoff and about 81 CFM free air.
  - Workbook: 5.31 mmH₂O and 83.84 CFM.

  The two are kept separate and not reconciled. The workbook is used because
  it is numeric; treat P12 Max results as manufacturer-claim-level, with a
  documented disagreement between ARCTIC's own documents.
- **The P8 Max chart** (`P8 MAX PQ curve.pdf`) visibly matches the workbook
  (5.71 mmH₂O shutoff, about 50 CFM free air, plateau near 3.3 mmH₂O between
  17 and 25 CFM). This was checked by eye only.
- **The P8 Max workbook has two sheets.** `PQ Curve` duplicates the CFD
  template in `Sheet1` (worksheet 2), which is the one extracted. The two
  sheets agree.
- **The flow columns are headed `Flow rate (ft^3/min) C=0.95`,** as in the P9
  Max workbook. The notation is unexplained, and no factor is applied.
- **No pointwise uncertainty is published.** These are manufacturer tables, not
  independent measurements. Do not build M2 uncertainty sidecars from them
  without a defensible source.
- **Each curve is valid only at its workbook RPM.** Affinity-law scaling to
  other speeds is an explicit, labelled model assumption.
