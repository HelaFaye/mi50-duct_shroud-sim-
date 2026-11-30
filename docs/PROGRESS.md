# MI50 cooling project progress

_Last updated: 2026-11-30_

## Current baseline

- Repository: `HelaFaye/mi50-duct_shroud-sim-`
- Stable integration branch: `main`
- Active engineering branch: `wip/fan-array-digital-twin-architecture`
- Current branch head before the M4 virtual controller change: `44e3303d400324d0ad30349dbc8beb12e3267e25`.
- Latest source commit with a successful full CI run: `1a2530b9d071a0c91dbb59fec3049fbc0bae03b1`.
- M2 implementation commit: `828b3c02ccacc761a57549e090563c1108d4c70f`
- Latest verified full CI: [46515886060](https://github.com/HelaFaye/mi50-duct_shroud-sim-/actions/runs/46515886060), run against source commit `1a2530b9d071a0c91dbb59fec3049fbc0bae03b1` (parent of the documentation-only `e0a4081` commit) — all four jobs passed.
- CI evidence: Python 3.10/3.12/3.14, generated site-data check, browser-module tests, Rust formatting/backend tests, and Tauri Linux compilation all passed.
- Existing capabilities include the deterministic airflow/operating-point models, fan data, browser shroud editor and STL/OpenSCAD export, simple/advanced web experience, and Tauri read-only serial capture.

The baseline is software-verified, not physically validated. The MI50 system-curve template remains header-only. The 2.0 mmH2O at 50 CFM quadratic reference is hypothetical. The canonical P9 Max manufacturer-workbook curve has ten points, unresolved `C=0.95` notation, and no published pointwise uncertainty; historical manual digitization remains separate. Bulk-air temperature rise is not a GPU/HBM/VRM temperature prediction. Browser acoustic budgeting remains an uncorrelated point-source estimate.

## Current engineering truth

- The checked-out workstream is the fan-array digital-twin branch, not `wip/uncertainty-aware-operating-point`.
- The fan-array architecture is the central technical reference. Versioned fan and acoustic schemas cover characterization, source, path, sampling, recording metadata, and output fidelity. The M4 common-plenum airflow layer is implemented; the virtual RPM controller is the current coding substage.
- The four-fan Python engine is a reduced-order speed/rotor/tachometer plant. Its first-order response constants and PWM/RPM characterization must be explicitly supplied; static P-Q curves do not determine transient dynamics.
- All new synthetic fixtures are software tests only. Dynamic parameters, affinity-law assumptions, and tonal/PSD source data remain hypothetical until measured. There is no rotor phase-lock loop, WAV ingestion pipeline, partial-correlation model, or fan-to-fan aerodynamic interaction yet.
- No measured MI50 system curve or physical MI50 performance validation is available.

## M2 — four-fan dynamic model: software milestone complete

The implementation is in `analysis/fan_array/`. Each fan has independent PWM, RPM, rotor-angle, tachometer, and fault state. It uses provenance-tagged RPM/PWM characterization, separate rise/fall response constants, analytic first-order speed response, rotor integration, event-driven tach edges, seeded tach dropout/jitter, stall/disconnect injection, restart, and deterministic common virtual time. The tests cover independent speed mismatch, startup staggering, faults, recovery, and timestep-partition-stable event traces. Commit `828b3c0` passed the full Python 3.10/3.12/3.14, browser, generated-site-data, and Tauri Linux CI workflow in run `46513488233`.

The plant remains reduced-order: stall is an ideal immediate rotor lock, and disconnection uses the falling time constant as a coast-down approximation. Dynamic parameters are not inferred from static P-Q data and remain hypothetical until measured. The software milestone is complete; physical fan characterization and validation are not.

## M3 — frequency-domain acoustics: first reduced-order software milestone complete

The first reduced-order layer is in `analysis/acoustics/`. Commit `1a2530b9d071a0c91dbb59fec3049fbc0bae03b1` adds BPF/harmonic source records, explicit rotor-reference and acoustic-phase evidence, receiver-specific complex transfer paths, coherent equal-frequency RMS phasor summation, one-sided broadband PSD propagation and uncorrelated power summation. Frequency-grid/Nyquist, tonal-source, transfer-function, and recording metadata schemas plus a separate model-output fidelity schema are versioned. The isolated fan/acoustic suite passed 47/47 tests. Full CI run [46515886060](https://github.com/HelaFaye/mi50-duct_shroud-sim-/actions/runs/46515886060) passed Python 3.10/3.12/3.14, generated site-data validation, browser-module tests, Rust formatting/backend tests, and Tauri Linux compilation.

This is not a WAV/FFT/Welch ingestion pipeline and does not estimate harmonic amplitude from RPM. Unequal-frequency tones remain separate lines; beat envelopes and finite-window leakage are deferred. Partial broadband correlation is rejected rather than silently ignored. Absolute tonal SPL requires calibrated source amplitude, rotor and acoustic phase references, and measured/derived receiver transfer paths; broadband SPL requires calibrated source PSD and receiver paths but no phase reference. No measured MI50 acoustic data or physical acoustic validation is available.

## M4 — common-plenum airflow implemented; virtual RPM controller in progress

The first airflow coupling slice is in `analysis/fan_array/airflow.py`. Each positive-RPM fan retains its own P-Q curve and explicit reference/operating RPM evidence. The reduced-order model applies a named fan-affinity-law scaling, inverts each fan curve at one common static pressure, and solves the system intersection. `FanArrayAirflowInput.from_snapshot()` binds the RPM evidence to the exact fan snapshot and rejects stopped/faulted fans. The existing identical-fan solver remains unchanged and is the regression reference. Commit `9505aef` adds the model; follow-up `44e3303` fixes test imports and the suite count. Its Python 3.10/3.12/3.14 workflow lanes pass; the desktop job is still completing.

The airflow model is quasi-steady common-plenum only. Affinity-law validity, pressure uniformity, branch losses, leakage, inactive-fan blockage, fan interaction, and transients are not validated or modelled. The MI50 system-curve template remains header-only.

The virtual RPM controller is integrated with the airflow solver through `FanArrayControlSimulator.solve_airflow()`. Each solve uses the current per-fan virtual snapshot and generates a `derived` RPM evidence record that explicitly identifies simulated plant state, not physical tach measurement. It requires a separate reference P-Q curve and reference-RPM evidence per fan. The common-plenum solver rejects stopped/faulted fans. New tests cover controller-to-airflow coupling, evidence labelling, and exact mapping validation. The coupled software is not physically validated.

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
| 2026-11-30 | Added a simple-by-default GitHub Pages experience with a hazard-striped Advanced workbench toggle; documented desktop/mobile capability split and staged fan-array digital-twin architecture | UI, docs, and UI-contract test through `1230ae5`; [CI run 46476497857](https://github.com/HelaFaye/mi50-duct_shroud-sim-/actions/runs/46476497857) passed Python 3.10/3.12/3.14 and all browser-module tests, including the new simple-default/advanced-opt-in assertions. Quick mode still uses the hypothetical default system resistance; high-fidelity acoustic/thermal models and companion app binaries are not implemented. |
| 2026-11-30 | Scaffolded Tauri 2 Linux desktop companion with read-only USB serial discovery/capture and JSONL logging | Added Rust native commands/events, desktop-only advanced UI panel, capture schema, serial frontend adapter, starter icon, and Linux CI. [CI run 46479700155](https://github.com/HelaFaye/mi50-duct_shroud-sim-/actions/runs/46479700155) passed Python 3.10/3.12/3.14, browser tests, Rust formatting, native Rust unit tests, and Tauri desktop `cargo check`. No physical ESP32 serial test, fan-control protocol, packaged installer, or mobile build yet. |

| 2026-11-30 | Added the first deterministic fan-array dynamics engine and v1 model contracts | Added independent fan PWM/RPM/rotor instances, first-order rise/fall speed response with explicit evidence-tagged parameters, event-driven tach edges, seeded dropout/jitter, stall/disconnect injection, and virtual-time array coordination. Added 20 synthetic tests and two JSON Schemas. Isolated tests: 20/20 passed. Commit `828b3c0`; full workflow [46513488233](https://github.com/HelaFaye/mi50-duct_shroud-sim-/actions/runs/46513488233) passed all four jobs (Python 3.10/3.12/3.14, browser/data checks, and Tauri Linux). Reduced-order software verification only; no fan dynamics, rotor reference, acoustic, or MI50 physical validation yet. |

| 2026-11-30 | Added first frequency-domain acoustics layer and acoustic provenance schemas | Commit `1a2530b9d071a0c91dbb59fec3049fbc0bae03b1`; added BPF/harmonic source records, explicit rotor-reference and acoustic-phase evidence, receiver-specific complex transfer paths, coherent equal-frequency RMS phasor summation, one-sided broadband PSD propagation and uncorrelated power summation. Added frequency-grid, tonal-source, transfer-function, and recording-metadata schemas plus 26 synthetic acoustic tests and one additional startup-staggering dynamic test. Isolated model suite: 47/47 passed; full CI [46515886060](https://github.com/HelaFaye/mi50-duct_shroud-sim-/actions/runs/46515886060) passed all four jobs. No measured acoustic source spectra, calibrated rotor references, transfer functions, WAV pipeline, or physical validation yet. |

## Update protocol

Append a dated row for each material change. For completed work, record the implementation commit, relevant local checks, CI run/result, model assumptions, and remaining physical-validation limits. Keep software verification separate from physical validation.
