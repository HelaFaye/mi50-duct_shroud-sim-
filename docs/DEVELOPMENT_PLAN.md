# MI50 cooling simulator development plan

_Last updated: 2026-11-30_

## Mission

Develop a hardware-independent, progressively higher-fidelity digital twin for the MI50 cooling system. GitHub Pages remains simple by default, with a conspicuous hazard-striped Advanced workbench for engineering controls. The simulator must run without ESP32 hardware, physical fans, USB, GPU access, or CFD software.

The desktop companion and eventual hardware are downstream consumers and validation instruments. They must not gate numerical model development.

The central architecture reference is [FAN_ARRAY_DIGITAL_TWIN_ARCHITECTURE.md](FAN_ARRAY_DIGITAL_TWIN_ARCHITECTURE.md). Executable fan-array contracts are in [FAN_ARRAY_MODEL_CONTRACTS.md](FAN_ARRAY_MODEL_CONTRACTS.md).

## Verified working baseline

- Repository: `HelaFaye/mi50-duct_shroud-sim-`
- Stable integration branch: `main`
- Active engineering branch: `wip/fan-array-digital-twin-architecture`
- Latest fully CI-validated implementation commit: `15edb83b1017e9a3cac309e636384dc6e27b91d6` (workflow [46540532876](https://github.com/HelaFaye/mi50-duct_shroud-sim-/actions/runs/46540532876) passed Python 3.10/3.12/3.14, 291 Python tests; all 55 browser tests; and Tauri Linux).
- Full workflow [46536802692](https://github.com/HelaFaye/mi50-duct_shroud-sim-/actions/runs/46536802692) passed Python 3.10/3.12/3.14 and Tauri Linux. The controller/browser port workflow [46535066862](https://github.com/HelaFaye/mi50-duct_shroud-sim-/actions/runs/46535066862) also passed all four jobs.
- Configured Python 3.10/3.12/3.14 matrix, browser-module tests, generated site data, Tauri Linux formatting, Rust tests, and desktop compilation are the acceptance gates.
- Existing analysis modules, fan data, shroud editor, browser operating-point solver, first-order acoustic budget, JSON presets/share links, and Tauri read-only serial-capture scaffold are retained.

This is a tested software baseline, not physical validation. The MI50 system-curve template is header-only; the 2.0 mmH2O at 50 CFM quadratic reference is hypothetical. The current branch has a software coupling interface from common-plenum total CFM to user-calibrated thermal-boundary resistance, but no MI50 airflow-indexed resistance measurements or component heat-load calibration. The canonical ARCTIC P9 Max manufacturer-workbook dataset contains ten points, has unresolved `C=0.95` notation, and has no published pointwise uncertainty. Its historical 19-point digitization remains a separate comparison artifact. Existing bulk-air temperature rise is an ideal stream energy balance, not a GPU/HBM/VRM temperature model. The original browser dBA budget remains an uncorrelated point-source screening estimate; a separate Advanced frequency-domain workbench now handles evidence-tagged tonal and broadband inputs. Neither path has physical MI50 acoustic calibration.

## Working agreements

### Branching and integration

- Keep `main` as the stable integration baseline.
- Continue simulator work on `wip/fan-array-digital-twin-architecture` until a focused milestone is ready for review.
- Preserve verified parent history; do not reset, force-push, or modify unrelated work.
- Re-check the branch head before writes and use compare-and-swap ref updates when publishing commits.

### Evidence and numerical integrity

- Every numerical input needs units, provenance, operating conditions, and uncertainty classification where known.
- Distinguish manufacturer data, raw measurements, derived parameters, hypothetical values, and synthetic fixtures.
- Never invent uncertainty or promote hypothetical MI50 resistance to measured data.
- Never extrapolate supplied fan/system curves without a separately declared model.
- Never silently smooth, repair, or discard source anomalies.
- Preserve deterministic solver behavior and Python/JavaScript parity unless a reviewed change explicitly requires otherwise.
- Passing tests is software verification, not physical validation.
- Do not infer transient RPM response from static P-Q data.
- Do not infer rotor phase or acoustic cancellation from equal RPM or ordinary tach pulses alone.
- Do not infer component thermal safety from bulk-air temperature rise.

### Validation commands

```bash
python3 -m compileall -q analysis scripts tests
python3 -m unittest discover -s tests -v
node --test site/tests/*.test.mjs
python3 scripts/build_site_data.py --check
git diff --check
```

GitHub Actions must pass the configured Python 3.10/3.12/3.14 matrix, browser tests, generated-data check, and Tauri Linux checks. Heavy CFD/acoustic cases remain optional, explicitly provisioned workflows.

## Milestones and priority

| ID | Scope | State | Exit criterion |
|---|---|---|---|
| M0 | Re-establish branch, tree, test and CI baseline; reconcile tracking docs | Rechecked at `e0a4081`; source CI run `46515886060` passed on parent `1a2530b` | Reproducible branch and CI record; no unrelated regression |
| M1 | Versioned model contracts and evidence/provenance schemas | v1 contract documented; characterization/array schemas added | Units, provenance, time/event and fidelity semantics are explicit |
| M2 | Four independent fan dynamics and event-driven tachometer model | Implemented; commit `828b3c0`; full CI run `46513488233` passed | Four-fan PWM/RPM/rotor state; startup/staggering, response, stall, disconnect, tach loss/noise and deterministic traces |
| M3 | Frequency-domain acoustics | Python reference engine and Advanced browser port implemented; shared Python/JavaScript parity fixture added; physical measurement remains open | BPF harmonics, complex coherent pressure, broadband PSD, receiver-specific results and phasor tests; no inferred source amplitudes or transfer paths |
| M4 | Virtual RPM controller and airflow integration | Reduced-order software integration implemented; full CI run `46528803747` passed. Physical characterization remains open. | Event-derived RPM feedback, startup staggering, anti-windup, watchdog/fault handling, per-fan common-plenum flow and explicit fidelity labels |
| M5 | Browser simple/advanced experience | Advanced-only four-fan plant, opt-in virtual RPM controller, common-plenum airflow solver, thermal workbench, and frequency-domain acoustic workbench implemented | Shared Python/JavaScript parity traces; simple defaults unchanged; source/transfer inputs require explicit evidence; browser outputs preserve model-fidelity and calibration gates |
| M6 | Desktop simulation/replay, firmware protocol and hardware validation | Read-only serial capture scaffold exists; control integration deferred | Virtual simulation/replay precede firmware/hardware coupling |
| M7 | Lumped thermal network and airflow-indexed boundary coupling | Python reference, Advanced browser port, and optional user-calibrated Rth-versus-CFM coupling implemented; no MI50 calibration or physical validation | Evidence-tagged R/C/heat/boundary inputs; transient/steady solver; energy-balance report; bounded airflow-map interpolation; Python/JavaScript parity; no default MI50 heat split or inferred convection coefficient |

## M0 — Baseline and documentation reconciliation

The active workstream is `wip/fan-array-digital-twin-architecture`, not the historical uncertainty-engine branch. The branch head and CI run must be rechecked before each material change. `docs/PROGRESS.md` is the chronological record; this file is forward-looking. The architecture document is the technical authority for layer boundaries and later high-fidelity solver candidates.

## M1 — Model contracts

Version contracts for fan characterization, fan instances/arrays, controller configuration, simulation time/events, tachometer observations, rotor-reference calibration, acoustic sources/recordings, and output fidelity. Require units, provenance, operating conditions, uncertainty classification, and source hashes where appropriate. Schema validation complements semantic checks in Python. Contracts for controller clocks, acoustic sources, and recordings may be specified before their engines exist, but must be marked not implemented until code and tests exist.

## M2 — Four-fan dynamic model

Implement the Python reference engine first. Each fan has independent PWM, RPM response, rotor angle, tachometer events, and fault state. Use explicit RPM/PWM characterization and separate rise/fall response parameters; never infer dynamics from static P-Q curves. Use deterministic virtual time and event-driven tach edges. Seed stochastic dropout/noise explicitly. Unmeasured parameters remain hypothetical.

Tests cover independent four-fan commands/states, analytic response, startup hysteresis, minimum stable speed, rotor integration, event timing, timestep-partition reproducibility, stall/disconnect, tach loss/dropout/noise, and recovery. An embedded controller and motor electrical model are not required for this first slice.

## M3 — Frequency-resolved acoustics

The first software implementation is committed as `1a2530b9d071a0c91dbb59fec3049fbc0bae03b1`; full workflow [46515886060](https://github.com/HelaFaye/mi50-duct_shroud-sim-/actions/runs/46515886060) passed all jobs. Physical acoustic measurement and validation remain outstanding.


The first reduced-order implementation is in [`analysis/acoustics/`](../analysis/acoustics/) and documented in [`FREQUENCY_DOMAIN_ACOUSTICS.md`](FREQUENCY_DOMAIN_ACOUSTICS.md). It calculates BPF harmonics, maps rotor angle through explicit reference evidence, applies receiver-specific complex transfer functions, sums equal-frequency coherent RMS phasors, and propagates/sums broadband PSD under an explicit uncorrelated assumption. Sampling grid/Nyquist and acoustic recording metadata schemas are present.

This is an input-driven model, not an acoustic source estimator. Unequal-frequency tones remain separate lines; beat envelopes, finite-window leakage, partial correlation, WAV ingestion/Welch analysis, one-third-octave and psychoacoustic metrics remain deferred. Absolute SPL requires measured/derived calibrated source, rotor/acoustic phase references, and receiver-path transfer. No physical acoustic validation is available.

## M4 — Virtual controller and airflow integration

### Common-plenum airflow substage

The first slice is implemented in `analysis/fan_array/airflow.py`; see [`FAN_ARRAY_AIRFLOW_COUPLING.md`](FAN_ARRAY_AIRFLOW_COUPLING.md). It uses per-fan reference P-Q curves and explicit operating-RPM evidence, applies a named affinity-law speed transformation, and solves each branch flow at a common static pressure. The original identical-fan solver remains unchanged and is the equal-speed regression reference. The model is quasi-steady common-plenum only; it does not model branch losses, leakage, passive blockage through an inactive fan, nonuniform inlet conditions, or fan interaction.

### Virtual RPM controller and airflow bridge

The per-fan controller is implemented in `analysis/fan_array/controller.py`. It consumes actual tach edge-index/timestamp observations; control-loop update intervals are scheduling deadlines only and do not create tach measurements. Behavior includes evidence-tagged per-fan setpoints/feed-forward/gains/timing, PI/PID correction, conditional anti-windup, output clamp/slew, spin-up boost, startup staggering, tach timeout/recovery, watchdog latching and fail-safe PWM.

`FanArrayControlSimulator.solve_airflow()` binds current virtual RPM states to per-fan reference P-Q curves and calls the common-plenum solver. Simulated operating RPM is labelled as derived virtual plant state—not a physical tach measurement. The adapter requires an exact fan-ID mapping for reference curves and reference-RPM evidence and rejects stopped/faulted fans. Controller outputs use `virtual_controller_simulation`; airflow outputs use `reduced_order_common_plenum_affinity_law`; generic model-fidelity records distinguish both from measured or CFD results.

All numeric control settings require matching ParameterEvidence for value, unit, source, operating conditions, and classification. Controller traces and airflow results carry distinct fidelity labels. Test fixtures are synthetic. A tach timeout must not be reported as a confirmed mechanical stall. No PID gains, startup timer, affinity-law envelope, or fail-safe PWM have been physically characterized.

## M5 — Browser application

The simple configurator remains the default. The Advanced-only fan-array panel uses `site/js/fan_array.js` for a synthetic four-fan plant and `site/js/fan_controller.js` for opt-in closed-loop RPM control. Manual open-loop PWM remains the default. Controller feedback is derived from tach-edge indices/timestamps; controller deadlines schedule updates but do not create RPM measurements. The browser controller uses deterministic physical edge timestamps and does not yet include the Python plant's seeded tach jitter/dropout. Its controller/fan parameters are synthetic and are not hardware-tuned.

The Advanced workbench now also includes `site/js/fan_array_airflow.js`, which solves four independent manufacturer/digitized P-Q branches at one common static pressure against a quadratic or tabulated system curve. Each operating RPM has explicit evidence/source/conditions and optional standard uncertainty. The solver is quasi-steady, uses affinity-law scaling, and does not read RPM from the synthetic plant or controller. It rejects out-of-domain curve data rather than extrapolating. The simple default is unchanged.

The Python/JavaScript parity contracts live in `tests/fixtures/fan_array_v1_parity.json`, `tests/fixtures/fan_controller_v1_parity.json`, `tests/fixtures/fan_array_airflow_v1_parity.json`, and `tests/fixtures/acoustic_workbench_v1_parity.json`. The selected manufacturer P-Q curve remains separate from the synthetic transient plant. The Advanced browser acoustic workbench is an input-driven port; its JSON editor starts empty and does not infer fan spectra or receiver paths. The simple configurator is unchanged.

## M7 — Lumped thermal network and airflow-indexed boundary coupling

The generic Python reference model is in `analysis/thermal/model.py`; the same-input browser port is `site/js/thermal.js`. A thermal model is supplied by the user as JSON matching `schemas/thermal-network-v1.schema.json`. Each lumped node has evidence-tagged heat capacity, initial temperature, and heat input; internal links and fixed-temperature boundaries have evidence-tagged thermal resistance. Transient simulation uses implicit Euler, steady state uses a linear conductance solve, and results report signed heat flows and an energy-balance residual. The Advanced browser workbench starts empty, accepts the same JSON contract, and reports per-node states.

The optional airflow link is documented in [`THERMAL_AIRFLOW_COUPLING.md`](THERMAL_AIRFLOW_COUPLING.md). It accepts the common-plenum solver's total CFM and a user-provided effective thermal boundary resistance map with at least two increasing CFM calibration points. A selected boundary link is updated by bounded linear interpolation; extrapolation is disabled. Exact calibration point evidence is retained, interpolated values are classified derived, and uncertainty is explicitly not propagated. The Advanced browser panel provides the same map editor and requires both a loaded thermal network and current valid airflow result. It never creates a map or default MI50 values.

The coupling is an empirical calibration interface, not a convection correlation. It does not infer heat-transfer coefficients, fin efficiency, Rth/Cth, local flow distribution, or component heat loads from fan RPM or total CFM. There is no validated MI50 GPU/HBM/VRM thermal prediction or safe-temperature claim. See [`THERMAL_NETWORK_MODEL.md`](THERMAL_NETWORK_MODEL.md) and [`THERMAL_AIRFLOW_COUPLING.md`](THERMAL_AIRFLOW_COUPLING.md).

## M6 — Desktop and hardware

Add virtual controller execution and deterministic record/replay before firmware coupling. Then define telemetry/protocol contracts and connect Tauri to the simulator backend. Physical ESP32-S3 work validates the model; it is not required to develop or run it. Defer PCB design, distributed node protocol, and high-fan-count hardware until four-fan model/control gates pass.

## Definition of done

A milestone is done only when implementation and interfaces are traceable, assumptions and limitations are documented, deterministic and adversarial tests pass, full local checks pass, GitHub Actions passes, and `docs/PROGRESS.md` records the exact commit/run plus remaining physical-validation gaps. Synthetic software verification alone cannot complete physical-validation work.
