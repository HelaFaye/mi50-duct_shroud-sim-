# MI50 cooling project development plan

_Last updated: 2026-12-02_

## Purpose

This plan defines the evidence-gated engineering work for the MI50 active-cooling project. A model capability is not physically validated merely because its equations execute or its unit tests pass. Hypothetical inputs, chart digitization, measured data, and validated results must remain distinguishable.

The current repository is a solver/photogrammetry snapshot. CAD, reference STL, duct-sizing, acoustic-budget, and CFD assets that are absent are tracked as recovery/development work, not assumed to exist.

## Working agreements

### Branching and integration

- `main` is the stable tested integration baseline.
- Use a focused `wip/<topic>` branch for an active multi-step workstream. The current software workstream is `wip/measured-fan-resistance-sweep`. Physical system-resistance acquisition is separately tracked on `wip/mi50-system-resistance-metrology`; the measured-fan browser implementation remains on `wip/uncertainty-aware-operating-point`.
- Keep one coherent objective per WIP branch. Split CAD/CFD restoration into separate branches.
- Push WIP work and integrate through a pull request only after the acceptance gates pass.
- Do not report a branch as published until `git ls-remote --heads origin <branch>` confirms it.

### Evidence and model discipline

- Every input has units, provenance, operating condition, and quality classification.
- Never invent uncertainty values or present hypothetical system resistance as measured MI50 data.
- Preserve no-extrapolation behavior. An operating point outside either supplied curve domain is unresolved.
- Keep pressure and flow definitions compatible, including measurement planes and velocity-pressure corrections.
- Preserve deterministic API/CLI behavior unless a separately reviewed change is justified.
- Passing tests are software verification, not physical validation.

### Local validation and handoff

For each overlay or focused change, inspect its diff, run `git diff --check`, compile Python modules, run the complete unittest suite, and inspect status before committing. Update [`PROGRESS.md`](PROGRESS.md) with actual commit and CI evidence. Overlay manifests/application helpers are temporary and should be removed after successful checksum verification unless deliberately intended as repository files.

## Milestones

| ID | Milestone | State | Depends on |
|---|---|---|---|
| M0 | Repository baseline, scope audit, and automated Python CI | Complete | — |
| M1 | Specify uncertainty semantics and input-data contract | Complete — v1.0 accepted | M0 |
| M2 | Propagate curve/input uncertainty through operating-point solver | Implementation in progress — v1 prototype | M1 |
| M3 | Fan-RPM and system-resistance sensitivity analysis | Deterministic prototype committed and CI-verified; full acceptance remains in progress | M1; M2 for probabilistic comparisons |
| M4 | Evidence-based thermal model progression | Planned | M2; physical thermal measurements |
| M5 | Recover or develop revision-specific CAD and CFD assets | Manufacturer fan-source inventory and initial source-backed fan-envelope preview implemented; original MI50 assembly CAD, specimen-specific geometry, and validated CFD remain open | Verified physical geometry and provenance |
| M6 | Port measured-fan operating-point solver to the browser editor | Implemented and CI-verified; installed-system calibration remains open | Raw measured fan datasets; Python measured-solver reference |
| M7 | MI50 passive-system resistance metrology and curve qualification | Protocol and capture templates prepared; physical measurements pending | Identified specimen/configuration; calibrated flow and differential-pressure measurements |
| M8 | Parametric sensitivity analysis of raw measured fan datasets | Complete — Python and browser implementations, 1,152-case report artifact, and CI verified; physical MI50 validation remains separate under M7 | M6 measured-fan solver/data; explicit hypothetical system-resistance scenario grid |
| M9 | Interactive fan airflow/electrical resistance-response visualization | Complete — logarithmic airflow/power response charts, scenario table, selector behavior, and three-version CI verified | M8 scenario report and measured-fan response data; no new physical inputs |

### M0 — Repository baseline and CI

**Completed at** `eca4f4493e4df18843932a3e755299645ef1822f`.

Acceptance evidence:

- Repository inventory and absent assets documented.
- Python modules compile and the unittest suite runs on Python 3.10, 3.12, and 3.14.
- The original 21-test suite passed locally and on the CI matrix.
- Main CI run `44953907969` passed all three matrix jobs.

### M1 — Uncertainty semantics and input-data contract

**Complete — v1.0 accepted on 2026-11-21.** See [`UNCERTAINTY_MODEL_SPEC.md`](UNCERTAINTY_MODEL_SPEC.md).

Accepted decisions include explicit per-coordinate coverage, SHA-256-bound sidecars, source-ID shared latent draws, declared independence between distinct source IDs, fail-closed unsupported dependence, four zero-mean correction PDFs, conditional rejection sampling, fixed attempted-trial accounting, exact anchors, and joint output statistics. The structural contract is [`schemas/curve-uncertainty-v1.schema.json`](../schemas/curve-uncertainty-v1.schema.json).

### M2 — Propagate uncertainty through the operating point

**Implementation in progress.** The first opt-in engine is in [`operating_point_uncertainty.py`](../analysis/operating_point_uncertainty.py); its usage and report are documented in [`M2_UNCERTAINTY_ENGINE.md`](M2_UNCERTAINTY_ENGINE.md).

V1 is limited to tabulated fan and system curves with fixed fan/thermal inputs. Preserve deterministic API/CLI behavior. Use exact CSV hashes, explicit seed/trial count, one draw per shared source ID, no implicit independence beyond the declared v1 assumption, physical curve validation, no extrapolation, fixed attempted-trial accounting, and categorized failures. Report conditional marginal intervals and joint covariance/correlation from the same valid output vectors.

Acceptance tests include zero-uncertainty recovery, source sharing, seeded reproducibility, strict sidecar validation, anchor handling, unsupported-dependence rejection, invalid-curve accounting, range/root failures, Type 7 quantiles, DKW finite-Monte-Carlo quantile-precision bounds with familywise coverage across outputs, and joint output statistics. Synthetic tests do not constitute MI50 hardware validation. The DKW diagnostic must remain separate from the predictive output interval and must not impose an undocumented automatic sample-size threshold.

### M3 — Fan-RPM and system-resistance sensitivity

**Implementation in progress — deterministic scenario-sweep prototype.** The first opt-in implementation is documented in [`M3_SENSITIVITY_ENGINE.md`](M3_SENSITIVITY_ENGINE.md) and implemented in [`operating_point_sensitivity.py`](../analysis/operating_point_sensitivity.py). It calls the existing solver without changing its API or CLI.

- Sweep explicit RPM values, identical parallel-fan counts, and positive system-resistance multipliers around an explicit baseline.
- Keep RPM at the reference-curve speed by default. Affinity-law scaling requires explicit opt-in, labels derived curves, and records constant-density/fixed-geometry/similarity assumptions and Reynolds-regime caveats.
- Support the existing quadratic screening reference and uniform pressure scaling of a supplied tabulated system curve; preserve the solver's no-extrapolation behavior and retain failed scenarios.
- Compare every solved scenario with the reference-RPM, baseline-fan-count, resistance-multiplier-1.0 case.
- Do not infer electrical input from RPM. Keep fan speed, motor/electrical input, and system-resistance changes distinct.
- The canonical P9 curve is the ten-point manufacturer-workbook extraction, with unresolved `C=0.95` flow notation and no published pointwise uncertainty; the manual digitization remains a comparison artifact. The MI50 system-curve template is empty. Outputs using the quadratic reference are hypothetical screening scenarios, not measured MI50 performance. Probabilistic sweeps remain deferred until M2 is accepted for that use.

### M6 — Measured-fan solver in the browser editor

**Browser implementation and Python/JavaScript parity are CI-verified.** The Python reference remains `analysis/measured_fan_operating_point.py`; the browser port is `site/js/measured_fan_solver.js`. It remains separate from the strict monotonic `FanCurve`/standard browser solver and does not normalize the Cybenetics observations.

- Four Noctua Cybenetics raw tables are generated into `site/js/measured_fan_data.js` by `scripts/build_site_data.py`. The source CSVs remain authoritative; generated data carries exact SHA-256, report, frame, PWM, and point-level telemetry metadata. `--check` verifies generated-data freshness.
- The Advanced fan selector uses the selected report's PWM table directly. Point-level RPM, current, and power are interpolated at each mathematical operating point; no affinity-law speed scaling is applied.
- The solver retains signed pressure and pressure reversals, reports every segment-bounded isolated intersection and coincident interval, and does not extrapolate. Multiple roots are mathematical properties of the interpolated measurements, not proof of multiple physical stable states.
- The measured solver does not include the separate shroud-loss coefficient. The editor rejects nonzero shroud K rather than silently omitting it. The quadratic 2 mmH₂O at 50 CFM reference remains a hypothetical screening input; a supplied tabulated system curve is preferred when compatible measurements exist.
- CI run [46562282300](https://github.com/HelaFaye/mi50-duct_shroud-sim-/actions/runs/46562282300) passed 176 Python tests and 19 browser-module tests on Python 3.10, 3.12, and 3.14.
- Software verification does not establish installed MI50 airflow, GPU temperatures, measured fan-array electrical behavior, or physical multi-root stability. No pointwise uncertainty model is inferred from the Cybenetics reports.

The separately audited faster exact solver has not been selected or modified by this milestone; that remains a distinct solver decision.


### M7 — MI50 passive-system resistance metrology and curve qualification

**Protocol and capture templates prepared; no physical MI50 system measurements have been recorded.** See [MI50_SYSTEM_CURVE_MEASUREMENT.md](MI50_SYSTEM_CURVE_MEASUREMENT.md).

- Measure the passive air path for one identified specimen and one frozen shroud/cooler configuration. The curve is total flow versus differential static-pressure loss; the production fan pressure rise remains a separate fan-curve input.
- Prefer an external flow bench/auxiliary blower so the passive system can be characterized without powering the MI50 or using the evaluated fan as the sole source of operating points.
- Define upstream/downstream static-pressure planes, sign convention, flow basis, and compatibility with the selected fan curve before collecting data. Static-pressure labels or matching units alone do not prove compatible reference planes.
- Preserve all raw readings, source order, repeats, sweep direction, zero checks, native units, calibration records, ambient conditions, and instrument uncertainty. Use the JSON run-metadata and CSV raw-log templates.
- Derive a separate solver CSV with documented conversions and repeat aggregation. Keep the solver's exact (0, 0) anchor as a model convention, not a claimed measurement. Do not sort/repair raw data, smooth pressure reversals, or force a non-monotonic table through the current validator.
- For a system curve that includes the shroud and cooler, set the measured-fan path's separate shroud K to zero to prevent double-counting. The current measured-fan solver rejects nonzero K.
- Do not generate an M2 system-curve sidecar until the measurement uncertainty sources, shared effects, dependencies, and probability model are evaluated under the accepted M1 contract.
- Physical-measurement acceptance requires configuration identity, pressure-plane/flow-basis compatibility, traceable instrument metadata, raw-to-derived provenance, solver-domain coverage, and a clean solver validation. Passing the software tests alone is not hardware validation.


### M8 — Parametric sensitivity analysis of raw measured fan datasets

**Complete — deterministic software screening and reproducible report artifact are CI-verified.** The Python engine is `analysis/measured_fan_sensitivity.py`; the browser engine and editor panel are `site/js/measured_fan_sensitivity.js` and the measured-fan UI. The default grid executes four raw Cybenetics datasets × nine measured PWM settings × four identical-fan counts × eight hypothetical resistance multipliers = 1,152 scenarios.

- The browser panel offers the dimensions, base quadratic reference pressure/flow, per-dataset baseline PWM/fan count, baseline airflow, grid-wide total-flow span, baseline-relative flow changes, intersection-status counts, and complete JSON export. The browser suite executes the full default grid and checks the derived grid-summary values.
- Report workflow [46606563253](https://github.com/HelaFaye/mi50-duct_shroud-sim-/actions/runs/46606563253) passed, generated the 1,152-scenario JSON, and uploaded artifact [15466011900](https://github.com/HelaFaye/mi50-duct_shroud-sim-/actions/runs/46606563253/artifacts/15466011900) (226,231 bytes; expires 2026-12-31). The workflow prints baseline, total-flow span, relative-change span, and status counts.
- Latest regression CI [46607656026](https://github.com/HelaFaye/mi50-duct_shroud-sim-/actions/runs/46607656026) passed Python 3.10, 3.12, and 3.14 after the browser grid-summary enhancement. Each job passed compilation, generated-data freshness, 193 Python tests, browser-entry syntax, and 24 browser tests.
- With the illustrative hypothetical reference of 2 mmH₂O at 50 CFM and per-dataset baseline of 100% PWM / two fans / multiplier 1.0, all 1,152 grid scenarios produced exactly one isolated mathematical intersection (288 per dataset); no multiple-root, no-root, coincident-segment, or solver-error outcomes occurred. Per-dataset baselines and flow spans are in [MEASURED_FAN_RESISTANCE_SWEEP.md](MEASURED_FAN_RESISTANCE_SWEEP.md).

**Acceptance scope:** M8 completes the deterministic software comparison capability and its reproducible example report. It does not validate the selected fan curve’s static-pressure reference planes against a future MI50 fixture, determine actual MI50 system resistance, or establish installed airflow/thermal performance. The quadratic reference and multiplier grid are hypothetical scenario choices, not measured limits or probability/uncertainty bounds. M7 remains open for physical system-resistance metrology; it is explicitly independent of M8 software completion.

### M9 — Interactive airflow and electrical resistance-response visualization

**Complete — response extraction, charts, browser integration, and regression tests are CI-verified.** Commit `a180e9c1c13aebad940b28ccbaafb9c260c3695d` adds `site/js/measured_fan_response.js`, `site/js/measured_fan_response_chart.js`, and the editor's M9 response view.

- The user selects one dataset, PWM setting, and parallel-fan count. Two separate SVG charts show total airflow and estimated array electrical power versus the hypothetical resistance multiplier on a logarithmic horizontal axis.
- The scenario table retains solver status and root count alongside flow, estimated array power, RPM, and baseline-relative changes. Only exactly one isolated mathematical intersection supplies numeric chart values. Multiple-root, no-root, coincident, solver-error, and missing cases remain gaps and explicit table rows; no root is arbitrarily selected.
- Regression tests exercise the actual four-dataset scenario grid, verify multiplier ordering and the baseline's zero relative change, reject selectors outside the report, and prove with a synthetic multiple-root case that the response extractor returns null numeric values rather than choosing a root.
- CI [46636628214](https://github.com/HelaFaye/mi50-duct_shroud-sim-/actions/runs/46636628214) passed Python 3.10, 3.12, and 3.14. Every job passed Python compilation, generated-site-data freshness, all 193 Python tests, `node --check site/js/app.js`, and all 27 browser-module tests.

**Acceptance boundary:** M9 is a visualization/decision-support layer over M8's deterministic, hypothetical scenarios. It does not measure MI50 system resistance, prove static-pressure reference-plane compatibility, identify stable physical operating states, or predict installed airflow or thermal performance. The electrical array series is an estimate based on interpolated per-fan telemetry multiplied by fan count.
### M4 — Evidence-based thermal model progression

The existing `P/(rho * cp * Q)` result is an ideal bulk-air energy balance, not a GPU junction, HBM, VRM, or heatsink-base temperature.

1. Keep bulk-air rise explicitly named and scoped.
2. Add a thermal-resistance/network model only with defensible heat paths, component loads, and resistance values.
3. Keep die, HBM, VRM, heatsink, inlet, and outlet temperatures distinct where data permit.
4. Validate with sustained-load measurements including board power, fan RPM, inlet/outlet temperature, component telemetry, ambient conditions, workload duration, and sensor calibration.

### M5 — CAD and CFD recovery/development

Treat CAD/CFD restoration as a separate workstream. The software-only fan-source inventory is recorded in [FAN_CAD_MODEL_CATALOG.md](FAN_CAD_MODEL_CATALOG.md): it identifies external STEP downloads, manufacturer 2D drawings, community MI50 shrouds, and their licensing/accuracy limits. The browser editor now has an initial manufacturer-dimensioned external fan-envelope selector for P8 Slim, P9 Max, and three exact Delta PFB part numbers. It renders only documented outer frame bounds and documented mounting-hole datums; it does not import vendor STEP files or infer rotor/hub geometry. Keep it independent from fan P–Q data and shroud STL/OpenSCAD exports. No vendor STEP or community STL is copied into this repository. Recover MI50 assembly assets only from an authoritative source or backup with provenance; otherwise measure specimen-specific geometry. Keep MI50 16 GB and 32 GB geometry separate until verified. Any envelope model derived from a 2D fan drawing must be explicitly labelled as a simplified dimensional reference, not a rotor/airflow model. CFD is not validated without a defined domain, mesh-quality evidence, boundary conditions, fan curves, thermal properties, and convergence evidence.

## Definition of done

A milestone is complete only when its changes are traceable, assumptions and limitations are documented, deterministic and edge-case tests pass, the full local suite passes, GitHub Actions passes on the configured Python matrix, and `docs/PROGRESS.md` records the commit, CI evidence, and remaining physical-validation limits.
