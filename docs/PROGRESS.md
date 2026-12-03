# MI50 cooling project progress

_Last updated: 2026-12-02_

## Current baseline

- Repository: `HelaFaye/mi50-duct_shroud-sim-`
- Stable branch: `main`
- Stable baseline commit: `eca4f4493e4df18843932a3e755299645ef1822f`
- Previous measured-fan implementation branch: `wip/uncertainty-aware-operating-point` (latest documentation commit `36df93c50260f1aeab1176a47c88c426fac64aed`).
- Physical metrology preparation branch: `wip/mi50-system-resistance-metrology` (latest commit `bf695375957115e95f33bfe34bff0ab46a3bbcfe`; CI run [46563794448](https://github.com/HelaFaye/mi50-duct_shroud-sim-/actions/runs/46563794448) passed).
- Measured-fan screening branch: `wip/measured-fan-resistance-sweep` (M8/M9 software complete; M7 physical system-resistance metrology remains open).
- Fan CAD source-catalog branch: `wip/fan-cad-model-catalog` (draft PR #2; manufacturer CAD/drawings and community MI50 shroud references catalogued; no fit validation).
- Active geometry branch: `wip/mi50-photogrammetry-reconstruction` (M10 tooling/procedure prepared; no real specimen photo set or reconstruction yet). Latest fully verified branch head before this progress update: `2cc5fefb9111d0e132e51b906bc2508a460e4d59`; later branch-head documentation is recorded below.
- Latest verified M2 implementation commit: `0f8e86976c7053c84b72bf3a4dfdcdf408f52e28`
- Latest measured-fan browser implementation: `c1bc31e1846d50b96f2c81e36025a57d80f52a21`; CI run [46562282300](https://github.com/HelaFaye/mi50-duct_shroud-sim-/actions/runs/46562282300) passed all three Python/browser matrix jobs.
- M1: **v1.0 accepted** on 2026-11-21 by instruction to proceed with the v0.2 recommendations without amendments.
- M2: **v1.1 DKW quantile-precision refinement committed, locally validated, and CI-verified; the overall M2 milestone remains in progress.**
- M3: **deterministic sensitivity prototype and scenario-failure-isolation hardening committed and CI-verified; physical input-data validation and full milestone acceptance remain open.**

## Verified baseline

### M0 — repository and deterministic solver

- The repository contains the deterministic fan/system operating-point solver, fan/system curve data and template, photogrammetry scale fitter, documentation, static site, tests, and Python CI workflow.
- Absent CAD/OpenSCAD sources, reference STL meshes, older duct-sizing/acoustic scripts, fan catalog, and CFD-ready assets are documented as absent.
- The solver supports the quadratic screening model and tabulated system curve, identical parallel fans, piecewise-linear interpolation, and no-extrapolation behavior.
- Original suite: 21/21 tests passed locally on Python 3.14 and on the original CI matrix.
- Main CI run [44953907969](https://github.com/HelaFaye/mi50-duct_shroud-sim-/actions/runs/44953907969): Python 3.10, 3.12, and 3.14 passed.

### WIP branch and M1 publication

- WIP branch: `wip/uncertainty-aware-operating-point`.
- Plan/progress tracking commit: `1a870566f3f412c79972589d93e16ca696a97ea8`.
- M1 specification and review commit: `3c300ee02a2fbb7da8ae05094239ec1e7dea341f`.
- Earlier progress-log correction commit: `857e6b91838268250352e44ec0a5ec90d97371b4`.
- M1 review CI run [44976693486](https://github.com/HelaFaye/mi50-duct_shroud-sim-/actions/runs/44976693486): Python 3.10, 3.12, and 3.14 passed.
- M1 v1.0 acceptance and implementation baseline are documented in [`UNCERTAINTY_MODEL_SPEC.md`](UNCERTAINTY_MODEL_SPEC.md).

### M2 v1 prototype committed and verified

- Implementation commit: [`f7f3b1fab65493cfc885befff4bee7c2dfe70a58`](https://github.com/HelaFaye/mi50-duct_shroud-sim-/commit/f7f3b1fab65493cfc885befff4bee7c2dfe70a58).
- The commit adds the opt-in `analysis/operating_point_uncertainty.py` engine, the v1 sidecar JSON Schema, 30 synthetic uncertainty-engine tests, usage/report documentation, and plan/progress updates.
- The deterministic solver `analysis/fan_operating_point.py` was not modified by this implementation commit.
- Local integration verification: `compileall` passed, all 51 tests passed (21 existing + 30 uncertainty tests), `git diff --check` passed, and `python3 -m json.tool` parsed the sidecar schema.
- GitHub Actions run [44986689330](https://github.com/HelaFaye/mi50-duct_shroud-sim-/actions/runs/44986689330): Python 3.10, 3.12, and 3.14 all passed compilation and the full unittest step.
- The GitHub WIP branch head was independently confirmed at `f7f3b1fab65493cfc885befff4bee7c2dfe70a58`.
- M2 remains **in progress**, not complete. Additional implementation review and acceptance work remain; synthetic tests and CI establish software verification, not hardware validation.

## Current engineering truth

- `data/system_curves/mi50_system_curve_template.csv` is header-only. No measured MI50 system curve is available.
- The `2.0 mmH2O at 50 CFM` quadratic reference remains a hypothetical screening input and is not supported by M2 v1, which requires tabulated curves.
- The canonical ARCTIC P9 Max 4300 RPM curve is a ten-point numerical table extracted from the manufacturer CFD workbook. It is not an in-house measurement and has no published pointwise uncertainty. The prior 19-point manual digitization remains unchanged for comparison; workbook flow notation `C=0.95` is unresolved and no additional factor is applied.
- The previous 60.52 CFM / 2.930 mmH2O operating point is a historical result conditional on the hypothetical system reference and the then-used digitized fan curve; it is not an installed MI50 performance measurement and must not be attributed to the new manufacturer-workbook curve.
- The previous 8.67 °C value is ideal bulk-air temperature rise at assumed 300 W and calculated airflow, not GPU junction, HBM, VRM, or heatsink temperature.
- No real MI50 probabilistic result is supported by the current inputs. Synthetic test fixtures are software verification only.

## Active milestone: M2 — uncertainty propagation

M1 is complete. Its accepted design baseline is [`UNCERTAINTY_MODEL_SPEC.md`](UNCERTAINTY_MODEL_SPEC.md). The v1 sidecar schema is [`../schemas/curve-uncertainty-v1.schema.json`](../schemas/curve-uncertainty-v1.schema.json), and engine behavior is documented in [`M2_UNCERTAINTY_ENGINE.md`](M2_UNCERTAINTY_ENGINE.md).

The committed M2 prototype provides:

- an opt-in analysis module without modifying the deterministic solver;
- strict sidecar validation and exact central-value CSV SHA-256 binding;
- shared source-ID sampling across fan and system curves;
- normal, Student-t, uniform, and triangular source distributions;
- physical-curve rejection sampling and fixed attempted-trial/failure accounting;
- no extrapolation and no silent curve repair;
- marginal output intervals plus joint covariance/correlation reporting;
- 35 uncertainty-engine tests (30 M2 v1 + 5 M2 v1.1), integrated into the 56-test repository suite.

`--minimum-valid-fraction` is optional and has no hidden default. Without it, the report exposes the valid fraction but does not apply a yield threshold; a run with at least two valid roots can still be marked `conditional_result` even when the valid fraction is small. For runs where yield is an acceptance criterion, supply an explicit threshold and inspect `minimum_valid_fraction_met`. At least two valid roots are required for sample standard uncertainties and covariance; that mathematical minimum is not a guarantee that empirical tail quantiles are statistically stable. M2 v1.1 adds distribution-free DKW confidence bounds for finite-Monte-Carlo quantile precision, with 95% default familywise confidence across the four marginal outputs. These bounds use accepted valid-root vectors, are distinct from predictive coverage intervals, and do not impose an automatic sample-size acceptance threshold.

Do not create sidecars with invented uncertainty values or use the engine to claim real MI50 performance. Before real-data use, the fan and system curves need compatible measurement definitions and defensible quantified uncertainty sources. The DKW diagnostic addresses finite Monte Carlo sampling error only; it does not validate the input PDFs, quantify measurement uncertainty, or establish physical performance.

### M2 v1.1 — DKW Monte Carlo quantile precision verified

- Implementation commit: [`0f8e86976c7053c84b72bf3a4dfdcdf408f52e28`](https://github.com/HelaFaye/mi50-duct_shroud-sim-/commit/0f8e86976c7053c84b72bf3a4dfdcdf408f52e28).
- Report format incremented to 1.1; each output now includes DKW order-statistic confidence bounds for both central empirical coverage endpoints.
- The default 95% quantile-precision confidence is familywise across all four marginal outputs, using a Bonferroni-adjusted DKW band that is simultaneous over quantile probabilities within each marginal.
- Conservative order-statistic inversion uses Decimal rank arithmetic and explicitly reports unbounded tail limits as JSON `null` with unbounded flags.
- Local verification: `compileall` passed, `git diff --check` passed, and all 56 tests passed (21 original + 30 M2 v1 + 5 M2 v1.1).
- GitHub Actions [run 44999641433](https://github.com/HelaFaye/mi50-duct_shroud-sim-/actions/runs/44999641433) passed compilation and the full unittest step on Python 3.10, 3.12, and 3.14.
- The v1.1 commit did not modify the deterministic solver, accepted M1 specification, or v1 sidecar schema.
- M2 remains in progress pending broader implementation review and eventual evidence-based input data; software tests do not constitute physical validation.

## M3 — deterministic operating-point sensitivity

- Initial implementation commit: [`5919163`](https://github.com/HelaFaye/mi50-duct_shroud-sim-/commit/5919163e348cb757293b92dd0d82eba5dd46c80d).
- The initial implementation added the opt-in deterministic RPM/fan-count/system-resistance sweep without modifying the deterministic solver API or CLI.
- Initial local verification: 85/85 tests passed on Python 3.14.7.
- GitHub Actions run [45011421134](https://github.com/HelaFaye/mi50-duct_shroud-sim-/actions/runs/45011421134): Python 3.10, 3.12, and 3.14 all passed.
- Follow-up hardening in commit [`ede1e38`](https://github.com/HelaFaye/mi50-duct_shroud-sim-/commit/ede1e38a70d1d0df93dcb663b57120f9b530a183) retains invalid per-scenario fan and tabulated-system curve transformations as categorized failed rows instead of aborting otherwise valid scenarios. The full suite passes 87/87 locally on Python 3.14.7; [CI run 45012233377](https://github.com/HelaFaye/mi50-duct_shroud-sim-/actions/runs/45012233377) passed all three Python versions.
- Affinity-law scaling remains explicit opt-in. Geometric, kinematic, and dynamic similarity, density/compressibility, Reynolds number, and tip-speed Mach number are applicability checks.
- The canonical P9 Max CSV is now extracted from the inspected ARCTIC `P9 Max - PQ Curve for CFD` workbook. Its source and output hashes, extraction, comparison with the old digitization, and unresolved `C=0.95` notation are recorded in `docs/ARCTIC_P9_MAX_CURVE_PROVENANCE.md`; equivalence of every workbook condition to the plotted PDF curve is not assumed.
- No measured MI50 system curve or physical MI50 performance validation is available. Quadratic reference scenarios remain hypothetical screening only.

## M7 — MI50 system-resistance metrology preparation

- Focused branch: `wip/mi50-system-resistance-metrology`, based on the measured-fan browser milestone at `36df93c50260f1aeab1176a47c88c426fac64aed`; latest documentation/test commit `bf695375957115e95f33bfe34bff0ab46a3bbcfe`.
- Added a measurement protocol defining the passive system boundary, pressure/flow reference conditions, external-flow-bench procedure, raw-to-derived reduction, shroud-loss accounting, and acceptance gate.
- Added a raw measurement log template and run-metadata JSON template. The existing solver CSV template remains header-only.
- Restored the missing `data/mi50_measurement_template.csv` referenced by the physical inspection guide.
- No hardware measurements, derived system curve, instrument uncertainty model, or M2 sidecar have been created. The new templates contain headers/placeholders only.
- CI run [46563794448](https://github.com/HelaFaye/mi50-duct_shroud-sim-/actions/runs/46563794448) passed on Python 3.10, 3.12, and 3.14. This verifies templates and documentation only; no physical readings or system curve were produced.

## M8 — Measured-fan parametric resistance screening

**Status: Complete — deterministic Python and browser screening; CI-verified.**

- Branch: `wip/measured-fan-resistance-sweep`.
- Python engine: `analysis/measured_fan_sensitivity.py`. Browser implementation: `site/js/measured_fan_sensitivity.js`. The browser panel exposes PWM, fan count, resistance multiplier, base reference, and per-dataset baseline inputs; it summarizes baseline airflow, grid-wide total-flow span, baseline-relative flow changes, intersection statuses, and exports the complete JSON report.
- Default reproducible screen: four raw Noctua Cybenetics datasets × 9 PWM settings (20–100%) × 4 fan counts (1–4) × 8 resistance multipliers = **1,152 scenarios**. The stalled NF-A12x25 10% table is preserved in source but deliberately excluded from this shared grid.
- Report workflow [46606563253](https://github.com/HelaFaye/mi50-duct_shroud-sim-/actions/runs/46606563253) passed and uploaded [`measured-fan-resistance-screening` artifact](https://github.com/HelaFaye/mi50-duct_shroud-sim-/actions/runs/46606563253/artifacts/15466011900), artifact ID `15466011900`, 226,231 bytes, expiry **2026-12-31**. It includes source hashes and all 1,152 scenario records. The run summary and logs include per-dataset baselines, flow ranges, and status counts.
- Latest regression workflow [46607656026](https://github.com/HelaFaye/mi50-duct_shroud-sim-/actions/runs/46607656026) passed Python 3.10, 3.12, and 3.14 after the browser flow-envelope summary was added. Each job passed compileall, generated-site-data freshness, all **193 Python tests**, `node --check site/js/app.js`, and all **24 browser tests**. The browser suite includes the full 1,152-case default-grid execution and regression checks for baseline, flow-span, and relative-change summaries.
- Under the explicitly hypothetical reference of **2 mmH₂O at 50 CFM**, with each dataset’s baseline set to 100% PWM / two fans / multiplier 1.0, all 1,152 cases had exactly one isolated mathematical intersection: 288 per dataset. No multiple intersections, no-root cases, coincident segments, or solver errors occurred in this selected grid.

| Dataset | Baseline total flow | Grid total-flow span | Δflow vs own baseline | Status counts (unique / multiple / no-root / coincident / error) |
|---|---:|---:|---:|---:|
| NF-A12x25 (25FN4A) | 44.232 CFM | 2.99–88.46 CFM | −93.2% to +100.0% | 288 / 0 / 0 / 0 / 0 |
| NF-A12x25 HS (25FN125A) | 50.159 CFM | 5.21–100.32 CFM | −89.6% to +100.0% | 288 / 0 / 0 / 0 / 0 |
| NF-A12x25 G2 (25FN195A) | 47.508 CFM | 4.16–95.02 CFM | −91.2% to +100.0% | 288 / 0 / 0 / 0 / 0 |
| NF-A14x25 G2 (25FN140A) | 44.454 CFM | 3.25–88.91 CFM | −92.7% to +100.0% | 288 / 0 / 0 / 0 / 0 |

**Interpretation boundary:** the table is a deterministic design-space screen, not a prediction of installed MI50 airflow or a fan-product performance ranking. Flow spans cover deliberately wide hypothetical resistance/PWM/fan-count choices. The Cybenetics-to-MI50 pressure reference planes have not been shown compatible; array electrical values are estimates; multiple mathematical roots would not establish multiple stable physical states. No uncertainty distribution, thermal prediction, or physical MI50 validation is inferred. M7 physical system-resistance acquisition remains open and is not a dependency for completing this software milestone.

## M9 — Interactive fan resistance-response visualization

**Status: Complete — browser integration and CI-verified.**

- Implemented in commit `a180e9c1c13aebad940b28ccbaafb9c260c3695d` on `wip/measured-fan-resistance-sweep`.
- The editor selects one Cybenetics dataset, measured PWM setting, and parallel-fan count, then plots total airflow and estimated array power against M8's logarithmic resistance-multiplier grid. A detail table preserves each scenario's status, root count, flow, estimated power, RPM, and changes from the dataset baseline.
- Numeric chart values are shown only for exactly one isolated mathematical intersection. Missing/no-root/multiple-root/coincident/solver-error scenarios remain gaps and table statuses. The response module never collapses a multiple-root result to an arbitrary root.
- CI [46636628214](https://github.com/HelaFaye/mi50-duct_shroud-sim-/actions/runs/46636628214) passed Python 3.10, 3.12, and 3.14. Each matrix job passed compilation, generated-site-data freshness, 193 Python tests, `node --check site/js/app.js`, and 27 Node browser-module tests.
- The response plots are conditional visualizations of hypothetical resistance scenarios. Array electrical power is estimated from per-fan telemetry; no installed MI50 airflow, static-pressure reference compatibility, physical stability, or thermal result is inferred. M7 physical metrology remains open.
## M10 — MI50 photogrammetry and geometry extraction

**Status: Software/procedure preparation added; physical reconstruction is not started.**

- Branch: \`wip/mi50-photogrammetry-reconstruction\`, based on \`wip/measured-fan-resistance-sweep\`.
- Added \`scripts/photogrammetry_landmark_report.py\`. It consumes named point picks from one reconstruction/cloud, optionally resolves indices from a CloudCompare ASCII point list, requires four datum landmarks (origin/+X/+Y/+Z), fits a single weighted scale from at least two independently checked references on different axes/planes, projects each reference into its declared card-frame axis/plane before fitting (so out-of-plane error is not included in an X-only scale reference), transforms points into a right-handed card frame, and reports requested X/Y/Z/plane/3D dimensions.
- The report records SHA-256 hashes for input CSVs, the exact dense-cloud file, and the optional point-pick export, reference residuals, coordinate-frame definitions, landmark IDs, dimension pairs, and declared scale-axis coverage. Every landmark source path must match the exact `--source-cloud` file supplied to the report tool. It rejects mixed source clouds, duplicate/missing landmarks, invalid datum geometry, unverified scale references, and malformed dimensions. The coverage flags represent operator declarations; they do not prove that a physical caliper reference was correctly aligned.
- Added templates: \`data/photogrammetry_landmarks_template.csv\`, \`data/photogrammetry_landmark_scale_constraints_template.csv\`, \`data/photogrammetry_dimension_pairs_template.csv\`, and \`data/photogrammetry_reconstruction_manifest_template.json\`.
- Added \`tests/test_photogrammetry_landmark_report.py\` with fourteen synthetic cases covering scale and coordinate transforms, CloudCompare index resolution/hash capture, axis-projected scale fitting with out-of-plane offsets, plane-versus-axis coverage, exact dense-cloud path/hash binding, missing source-cloud files, missing point IDs, multi-axis scale-reference rules, independent-check requirements, wrong +Z datum, invalid dimension landmark, duplicate IDs, and cross-cloud provenance.
- Added \`docs/PHOTOGRAMMETRY_RECONSTRUCTION_HANDOFF.md\` with a COLMAP/CloudCompare workflow and hardware evidence gates; linked the tool/templates from \`docs/PHOTOGRAMMETRY_WORKFLOW.md\`. Local specimen image/workspace/export directories are ignored by \`.gitignore\`.
- A scratch harness exercised all fourteen focused test cases and Python compilation during development. CI [47024579916](https://github.com/HelaFaye/mi50-duct_shroud-sim-/actions/runs/47024579916) passed on the geometry code/test commit `f22a9ce41434473f1f5837ebbd644132171b4c7d`: Python 3.10, 3.12, and 3.14 each passed all 207 Python tests (one pre-existing skip) and all 27 browser tests; compilation, generated-site-data freshness, and browser-entry syntax checks also passed. The subsequent `AGENTS.md`-only commit `d6b70bf` did not change executable code.
- Public teardown images were checked as qualitative references. They are different disassembly states and lack the overlapping views/calibration/scale records required for photogrammetry. They have not been used to derive dimensions.
- **No actual MI50 capture session, calibration artifact, COLMAP sparse/dense model, point cloud, or geometry measurement is present.** The JSON output status is always \`reconstruction_derived_unvalidated\`; no values in \`data/mi50_envelope.json\` have been promoted or changed.

### Physical work still required

1. Identify one actual specimen and record SKU, board/cooler revision, and assembly state.
2. Capture a calibrated, overlapping image set; preserve originals, EXIF, hashes, and photo IDs.
3. Run COLMAP sparse reconstruction and review camera calibration, registered-image fraction, connected components, and reprojection errors.
4. Produce a dense cloud with a verified supported backend; do not assume gfx906 HIP dense reconstruction works.
5. Pick landmarks from that single cloud, establish the card coordinate frame, and enter real independently checked dimensions/uncertainties.
6. Review the generated report and independently measure fit-critical interfaces before using the results in CAD.

## Progress log

| Date | Change | Evidence / result |
|---|---|---|
| 2026-11-21 | Published initial repository snapshot and configured `origin` | `main` initially pointed to `227ced78fa3fe52926d0108a0a40638814dd8c70` |
| 2026-11-21 | Audited repository scope and corrected README inventory | Confirmed absent CAD/STL/duct-sizing/acoustic/CFD assets |
| 2026-11-21 | Added Python CI matrix and repository status audit | Main commit `eca4f4493e4df18843932a3e755299645ef1822f` |
| 2026-11-21 | Verified main CI | Run `44953907969`; Python 3.10, 3.12, and 3.14 passed |
| 2026-11-21 | Added development plan and progress tracking | Commit `1a870566f3f412c79972589d93e16ca696a97ea8` |
| 2026-11-21 | Published and refined M1 uncertainty specification | Review commit `3c300ee02a2fbb7da8ae05094239ec1e7dea341f`; CI run `44976693486` passed |
| 2026-11-21 | Accepted M1 v1.0 recommendations | Owner instruction: proceed with the v0.2 recommendations without amendments |
| 2026-11-21 | Added M2 v1 tabulated-curve uncertainty prototype | Commit `f7f3b1fab65493cfc885befff4bee7c2dfe70a58`; 51 local tests passed; CI run `44986689330` passed all three Python versions |
| 2026-11-21 | Added M2 v1.1 DKW Monte Carlo quantile-precision reporting | Commit [`0f8e869`](https://github.com/HelaFaye/mi50-duct_shroud-sim-/commit/0f8e86976c7053c84b72bf3a4dfdcdf408f52e28); 56/56 local tests passed; [CI run 44999641433](https://github.com/HelaFaye/mi50-duct_shroud-sim-/actions/runs/44999641433) passed compilation and unit tests on Python 3.10, 3.12, and 3.14 |
| 2026-11-22 | Added M3 deterministic sensitivity prototype | Commit [`5919163`](https://github.com/HelaFaye/mi50-duct_shroud-sim-/commit/5919163e348cb757293b92dd0d82eba5dd46c80d); initial 85/85 tests passed locally; [CI run 45011421134](https://github.com/HelaFaye/mi50-duct_shroud-sim-/actions/runs/45011421134) passed all three Python versions |
| 2026-11-22 | Inspected and extracted ARCTIC P9 Max manufacturer CFD workbook table | 10 positive-pressure points; workbook SHA-256 `0d323c1ddc730919366df477a298f9d0cdbcee88d0a70e00674a47697d2d8854`; canonical CSV SHA-256 `d1c9123afa5bc3c95226cea0a57b58dc4bdc2a63d20e279fea4b5d09d15ae922`; existing solver load passed; `C=0.95` remains unresolved |
| 2026-11-22 | Compared manufacturer and historical P9 curves across the same 45 M3 scenarios | Both datasets solved 45/45 scenarios with the same solver source; maximum relative output difference was 1.50884%. Detailed baseline and scenario results are in [`ARCTIC_P9_MAX_CURVE_PROVENANCE.md`](ARCTIC_P9_MAX_CURVE_PROVENANCE.md). This is not physical validation. |
| 2026-11-22 | Imported Noctua NF-A14 manufacturer P–Q data and Cybenetics NF-A14x25 G2 raw measurements | Added solver-ready five-point NF-A14 curve at 1500 RPM and native source table; preserved all 72 Cybenetics measurements with point-level RPM, current and power. G2 remains raw-only pending a reviewed derivation. |
| 2026-11-23 | Repository audit: faster piecewise-linear interpolation; uncertainty CLI `--output` input-overwrite guard | `pressure_at` now locates segments by binary search; Monte Carlo outputs verified byte-identical before/after (20,000-trial synthetic run) and against the previous linear scan on 2,000 random curves. `operating_point_uncertainty --output` now refuses to overwrite its curve, sidecar, or engine source inputs (2 new tests). 156/156 tests pass locally on Python 3.13. Solver numerical results are unchanged; no physical validation implied. |
| 2026-11-23 | Added parametric shroud editor and in-browser simulation (`site/`); removed stale overlay manifests; shared solver failure classification | Watertight-mesh checks across all valid fan size/count/axis/offset variants; JS solver equals Python to 1e-12 on 24 cases; OpenSCAD render matches mesh volume within 0.003 % on 4 configurations; page exercised in headless Chromium (desktop and 390 px phone, STL download, table system, acoustics). Cooler inlet height is an unmeasured placeholder and system resistance defaults are hypothetical; no physical validation. |
| 2026-11-24 | Imported ARCTIC P8 Max (3000 RPM), P12 Max (3300 RPM) and P14 Max (2800 RPM) CFD-workbook curves; added them to the editor | Workbook SHA-256s pinned; verbatim source tables plus solver CSVs derived only by declared transformations (P8 duplicate row dropped; P12 terminal 0.02→0 mmH₂O), enforced by tests. The P12 workbook disagrees with ARCTIC's P12 chart; recorded, not reconciled. |
| 2026-11-30 | Imported Cybenetics NF-A12x25, NF-A12x25 HS and NF-A12x25 G2 raw P–Q tables (240 rows); measured-curve loader now validates interpolation only for requested PWM settings | PDF SHA-256s pinned; every table cross-checked against the report's Section E summary; raw anomalies (stalled 10% table, ±0.02 mmAq endpoints, small pressure rises) retained, not repaired. |
| 2026-11-30 | Corrected the M8 resistance-sweep regression fixture after CI feedback | Run [46565379783](https://github.com/HelaFaye/mi50-duct_shroud-sim-/actions/runs/46565379783) exposed a test-helper mismatch: the one-fan scenario omitted `baseline_fan_count=1`. The engine's baseline-grid validation behaved as designed; the test now supplies the matching baseline. No solver behavior or physical assumptions changed. |
| 2026-11-30 | Verified M8 resistance-sweep regression suite after fixture correction | Commit `b642c4882f332539cf4114b7c55acc0a026dfea3`; CI run [46568925852](https://github.com/HelaFaye/mi50-duct_shroud-sim-/actions/runs/46568925852) passed all three Python versions, with 193 Python tests and 19 browser tests passing in each matrix job. Generated site data and Python compilation checks passed. Physical MI50 system resistance remains unmeasured; screening inputs remain hypothetical. |
| 2026-12-01 | Completed M8 measured-fan resistance screening and browser grid-summary refinement | Commits `71860e5`, `9890a30`, `ae97ab8`, `4a98d32`, `323986c`, `61fd911`, `f00bb92`, and `aba3e61`. The 1,152-case default grid completed successfully in report workflow [46606563253](https://github.com/HelaFaye/mi50-duct_shroud-sim-/actions/runs/46606563253); artifact [15466011900](https://github.com/HelaFaye/mi50-duct_shroud-sim-/actions/runs/46606563253/artifacts/15466011900) uploaded (226,231 bytes; expires 2026-12-31). All 1,152 cases had unique mathematical intersections (288 per dataset), with zero multiple/no-root/coincident/error cases. Per-dataset baselines, flow spans, and relative changes are recorded in `MEASURED_FAN_RESISTANCE_SWEEP.md` and summarized in the browser editor. Final regression CI [46607656026](https://github.com/HelaFaye/mi50-duct_shroud-sim-/actions/runs/46607656026) passed Python 3.10/3.12/3.14, 193 Python tests, browser-entry syntax check, and 24 browser tests on each matrix job. Software screening is complete; MI50 system resistance and pressure-plane compatibility remain unmeasured.
| 2026-12-01 | Completed M9 interactive fan resistance-response visualization | Commit `a180e9c1c13aebad940b28ccbaafb9c260c3695d` adds dataset/PWM/fan-count selectors, separate logarithmic airflow and estimated-array-power charts, a scenario detail table, and response extraction that leaves multiple-root cases unresolved. CI [46636628214](https://github.com/HelaFaye/mi50-duct_shroud-sim-/actions/runs/46636628214) passed Python 3.10/3.12/3.14 with 193 Python tests and 27 browser-module tests on each matrix job, plus app syntax and generated-data checks. The view remains a hypothetical system-resistance screen; M7 physical MI50 resistance and pressure-reference compatibility remain unmeasured.

| 2026-12-02 | Prepared MI50 photogrammetry landmark-to-dimension workstream | Branch `wip/mi50-photogrammetry-reconstruction`; added report tool, nine synthetic tests, four data templates, reconstruction handoff, workflow link, and local-workspace ignores. No actual specimen capture, COLMAP reconstruction, dense cloud, or derived MI50 dimensions exist. Physical capture/calibration/reconstruction and independent metrology remain open. |

| 2026-12-02 | Verified M10 photogrammetry landmark reporting and hardened evidence provenance | CI [47024579916](https://github.com/HelaFaye/mi50-duct_shroud-sim-/actions/runs/47024579916) passed Python 3.10/3.12/3.14 with 207 Python tests (one skip) and 27 browser tests per matrix job, plus Python compilation, generated-data freshness, and browser-entry syntax checks. The 14 new photogrammetry tests cover coordinate/scale transform, axis projection, plane-vs-axis coverage, CloudCompare pick import, exact dense-cloud path/hash binding, and fail-closed invalid inputs. No physical MI50 photos, reconstruction, or dimensions were generated.

| 2026-12-02 | Finalized M10 repository entry points and verified branch head | Updated README and repository-status inventory to link the reconstruction-to-dimension workflow, templates, and current test totals. Branch head `2cc5fefb9111d0e132e51b906bc2508a460e4d59` passed CI [47024895750](https://github.com/HelaFaye/mi50-duct_shroud-sim-/actions/runs/47024895750) on Python 3.10/3.12/3.14 with 207 Python tests (one skip) and 27 browser tests per job. No physical capture, dense cloud, or measured MI50 dimensions exist.

## Update protocol

Append a dated row for each material change. For completed work, record the resulting commit, local test result, CI run URL/result, and remaining physical-validation limits. Do not mark M2 complete solely because synthetic tests pass.

| 2026-11-30 | Ported the measured-fan operating-point solver to the browser editor and exposed four Noctua Cybenetics datasets | Commits `d237612` (separate browser solver and six synthetic edge-case parity vectors), `0ad9c79` (generated measured data module and source-hash freshness check), `6191ad8` (PWM controls, multiple-root UI, signed-pressure chart), and `c1bc31e` (UI contract assertion correction). Embedded 312 raw source rows: NF-A12x25 80, NF-A12x25 HS 80, NF-A12x25 G2 80, NF-A14x25 G2 72. Raw CSVs and signed pressure/reversals are preserved; source SHA-256 values are embedded with report metadata. CI [46562282300](https://github.com/HelaFaye/mi50-duct_shroud-sim-/actions/runs/46562282300) passed Python 3.10/3.12/3.14 with 176 tests each, plus all 19 browser tests on each matrix job; generated-data freshness passed. The measured solver rejects nonzero shroud-loss K, does not use affinity scaling, and does not validate the MI50 cooler/system curve. The quadratic 2 mmH₂O @ 50 CFM remains hypothetical; no physical MI50 or multi-fan calibration is claimed. The faster exact solver remains a separate unselected decision. |
