# Fan-array digital twin: thermal, acoustic, and control architecture

**Status:** architecture proposal; no new physical model is considered validated by this document  
**Starting hardware target:** one 4-port ESP32-S3 hub controlling four 4-pin PWM fans  
**Expansion targets:** two 4-port hubs (8 fans), then larger hub/array topologies after hardware-resource and measurement gates

## 1. Purpose and scope

The MI50 duct/shroud simulator is to become the engineering digital-twin foundation for a controllable cooling and acoustic system. It must connect four independently testable questions:

1. **Airflow:** What flow and pressure operating point does each fan configuration produce through the shroud, heatsink, and exhaust path?
2. **Thermal performance:** What are the temperatures of the GPU-adjacent solids, heatsink, HBM/VRM regions, and cooling air under a defined heat load?
3. **Acoustics:** What frequency-dependent sound field is produced by the fans and duct, and how does it change with RPM, rotor phase, fan placement, and control mode?
4. **Control:** Can the fan controller achieve and maintain requested RPM and relative rotor phase under real fan dynamics, tachometer observability, clock error, packet jitter/loss, and faults?

The first validated implementation is **four fans on one hub**, not 64 fans. Fan count, hub count, topology, and per-fan configuration must be data-driven so the same models can later represent multiple hubs and larger arrays. The 64-fan topology is a future scaling target, not a first-milestone acceptance condition.

The existing reduced-order operating-point solver remains the fast screening model. High-fidelity CFD, conjugate heat transfer, and aeroacoustics are separate higher-cost backends. Results from one fidelity level must not be silently presented as results from another.

## 2. Model architecture

Use a layered model with explicit input/output contracts. Avoid one monolithic solver.

### 2.1 Aerodynamic and thermal plant

**Existing baseline:** analysis/fan_operating_point.py, analysis/measured_fan_operating_point.py, source fan-curve data, and site/js/solver.js.

Keep the current no-extrapolation fan/system intersection solver for fast configuration sweeps. Expand its inputs over time to include per-fan RPM/PWM operating data, fan arrangement, duct loss, and measured system curves. The current ideal bulk-air temperature rise remains a screening value only.

**High-fidelity candidate: OpenFOAM.**

- Use a steady RANS case first to establish pressure drop, flow distribution, bypass/leakage sensitivity, and fan/duct interaction.
- Use transient CFD only for questions that genuinely require time-resolved flow, rotor interaction, or acoustic source data.
- Use chtMultiRegionFoam for coupled fluid/solid heat transfer once solid geometry, material properties, heat partition, contact resistance, and boundary conditions are known.
- Begin with simplified or measured fan boundary conditions. A rotating-blade-resolved mesh is a later, much more expensive model and must be justified by a specific question.
- Measure the actual MI50 heatsink/system pressure-flow curve. A hypothetical quadratic resistance point is not a hardware calibration.

The thermal model must distinguish GPU package, HBM, VRM, heatsink/base, duct, and bulk air. Do not infer local component temperatures from bulk-air temperature rise alone.

### 2.2 Fan and controller plant

Create a separate, deterministic Python model of the fan array and its embedded control loops. It should run without OpenFOAM.

Each fan instance should have, at minimum:

- immutable fan identity and model/revision;
- blade count and rotor geometry metadata, with provenance;
- measured P-Q curves at explicit RPM/PWM conditions;
- measured RPM-versus-PWM behavior and electrical power/current;
- a measured or fitted speed-response model (acceleration and deceleration);
- tach pulses per revolution, edge polarity, pulse-width characteristics, and calibrated tach-to-rotor-index relationship where available;
- an explicit rotor-angle state and uncertainty;
- fault state, startup behavior, minimum stable RPM, and stall/restart behavior.

Model the controller as a discrete-time system with event-driven tachometer observations. A 1 kHz task tick is not equivalent to a 1 kHz tachometer measurement: tach edges arrive at a rate determined by RPM and pulses per revolution. Model both the scheduling tick and actual tach-edge events.

The first controller model should cover:

- per-fan RPM feedback and saturation/anti-windup;
- phase-control behavior as a separate loop or supervisory objective;
- startup ramp and spin-up staggering;
- clock offset and frequency drift;
- message latency, jitter, loss, replay/rejection, and stale-command timeout;
- standalone fan curves and fail-safe response;
- tach loss, stalled fan, sensor invalidity, and recovery.

Use custom discrete-time plant/controller code with NumPy/SciPy for numerical work and analysis. python-control may be evaluated for linearized controller design, but it is not a required dependency for the first nonlinear/event-driven fan model.

### 2.3 Frequency-resolved acoustic plant

The existing browser acousticBudget() is a first-order uncorrelated-source SPL budget. It remains useful for simple level planning, but it cannot represent the coherent tonal interference that phase control is intended to influence.

The new acoustic model must distinguish:

- **coherent tonal components:** blade-pass frequency (BPF), harmonics, motor/electrical tones, and other repeatable narrowband features;
- **partially correlated or broadband components:** turbulent flow, bearing/motor broadband noise, grille/fin interaction, and other non-tonal sources;
- **propagation:** direct path, duct transfer, reflections, resonances, radiation from openings, and receiver position.

For coherent sources, combine complex pressure contributions rather than adding dB values or assuming independent sources:

\[
p(f,\mathbf{x}) = \sum_i H_i(f,\mathbf{x})\,S_i(f)\,e^{j\phi_i(f)}
\]

Here, S_i is the source spectrum for fan i, H_i is the frequency- and receiver-dependent transfer function, and phi_i is the source/control phase. For uncorrelated broadband components, combine power spectral densities. Do not treat all fan noise as coherent simply because RPMs are locked.

The primary tonal frequency is:

\[
f_{\mathrm{BPF}} = \frac{\mathrm{RPM}}{60}N_b
\]

where N_b is blade count. Track the fundamental and several harmonics independently; reducing one peak does not establish that total perceived noise has decreased.

Report at multiple receiver positions, not one universal quiet result. Required reporting includes narrowband SPL, one-third-octave levels, dominant peaks, tonal prominence/tonality, and overall A-weighted and unweighted levels when the measurement chain is calibrated.

**Initial acoustic validation should be measurement-led.** Record controlled A/B cases (unsynchronized, RPM-locked/in-phase, candidate phase offsets, and optional RPM dither) with fixed microphone position, fixed gain, stable fan operating points, and an optical rotor reference. The handover's Welch/FFT script is a useful starting point, but dBFS/Hz from an ordinary WAV is not absolute dB SPL. Absolute levels require a calibrated microphone/measurement chain. Compare repeatability and confidence intervals, not one recording.

### 2.4 Acoustic solver candidates

- **OpenFOAM + libAcoustics:** candidate route for unsteady-flow acoustic source prediction using Curle and Ffowcs Williams-Hawkings (FW-H) methods. Do not make it a hard dependency until a clean build and a representative tutorial case pass against a pinned OpenFOAM distribution. The libAcoustics project lists OpenFOAM+ branches through v2412 and recommends v2112 or later; branch availability is not the same thing as a maintained, tested release matrix.
- **Bempp-cl:** candidate for selected frequency-domain Helmholtz boundary-element problems, especially exterior radiation/scattering and surface-boundary propagation. It is not a fan-noise source generator and should not be assumed to replace a duct-mode or internal-cavity model.
- **SciPy (scipy.signal), NumPy, SoundFile, and Matplotlib:** first-stage spectral processing, Welch PSD, filtering, windowing, plotting, and comparison of recorded WAV data. Use calibrated inputs for SPL claims.
- **Duct acoustics:** initially implement a small independently tested modal/transfer-function model for simple duct sections, with explicit validity limits. Use a suitable FEM/BEM or validated CFD/acoustic coupling for more complex geometry. Do not assume every GPU duct is a one-dimensional plane-wave guide.

The first prototype should prioritize a correct measurement/spectral pipeline and coherent-source model. Expensive transient aeroacoustics is a later fidelity milestone.

## 3. Phase control: physical observability and limits

The controller objective is not merely same RPM. Same RPM suppresses frequency mismatch between nominally identical fans, but it does not by itself set rotor phase or guarantee acoustic cancellation.

A 4-pin PC fan tachometer commonly provides two pulses per revolution. That yields a periodic timing reference with a 180-degree mechanical ambiguity; it is not automatically an absolute blade-index sensor. The electrical tach edge also need not have a known phase relationship to the physical blade pattern across different fan models or individual units.

Consequences:

1. Tach RPM feedback and rotor-phase feedback are separate capabilities.
2. A phase-control experiment needs an independent rotor reference during characterization (for example, an optical mark/index sensor or another validated angle sensor).
3. Calibrate the tach-edge-to-blade relationship per fan or fan model; record uncertainty and whether it is stable with RPM.
4. Do not claim that the proposed tach-only algorithm can assign an unambiguous blade phase until this is demonstrated.
5. Phase cancellation is receiver- and geometry-dependent. A half-blade-pitch mechanical offset is a test candidate, not a universal cancellation law.

A mechanical rotor-angle change maps to BPF phase multiplied by blade count. If a simple direct acoustic path were the only propagation effect, a first-order mechanical compensation would have the form:

\[
\Delta\theta_{\mathrm{rotor}} =
\frac{180^\circ-\Delta\psi_{\mathrm{prop}}(f)}{N_b}
\quad \bmod \frac{360^\circ}{N_b}
\]

The sign depends on the phase convention and source/receiver direction. In a real duct, Delta psi propagation must come from the measured or simulated transfer function, not automatically from distance divided by speed of sound. The proposed push-pull expression adds an acoustic phase in degrees directly to a mechanical rotor angle; that mixes two different phase coordinates unless the acoustic phase is converted through blade count. Correct and validate this formula before using it in firmware.

Similarly, a long duct is not automatically a one-dimensional waveguide at every frequency. A plane-wave approximation is valid only over a bounded frequency range and geometry; leaks, openings, cross-sectional modes, the fin stack, and end conditions can materially change the field.

RPM dithering must be treated as a trade-off, not as guaranteed white-noise reduction. It can spread narrow tonal energy into sidebands or a broader spectrum and may increase broadband annoyance. Compare measured spectra and defined psychoacoustic metrics.

## 4. Clock synchronization and packet model

The simulator must represent local-clock offset, frequency skew, timestamp noise, radio-access delay, packet loss, and controller behavior when sync is stale.

The proposed two-step timestamp description needs correction before implementation: the receive timestamp for a sync event must be paired with the transmit timestamp for that **same event/sequence**. Sending a prior packet's TX-completion timestamp in the next beacon and comparing it with the next beacon's RX timestamp mixes different events and cannot produce a valid one-way offset sample.

Use an explicit event sequence:

1. Master emits a sync event identified by seq.
2. Hub records the receive timestamp associated with that exact seq.
3. Master sends a follow-up carrying the actual TX timestamp for the same seq.
4. Hub joins the matching records, rejects duplicates/out-of-order/stale samples, and estimates offset and frequency skew.
5. The control clock is slewed rather than stepped; loss of lock causes a defined fallback.

A four-timestamp path-delay exchange should likewise identify all four timestamps and their clock domains. Treat path asymmetry and wireless scheduling delay as measured uncertainties, not as zero.

The sub-50-microsecond target is a hardware verification criterion, not a simulator assumption. Sweep timing error and evaluate its effect on phase tracking at the BPF frequencies of interest.

## 5. ESP32-S3 resource constraints

The 4-port first milestone is a sensible hardware boundary:

- ESP32-S3 has four independent PCNT units. Four tach channels fit that resource count; an eight-port hub cannot assume eight independent PCNT units. For a later eight-port board, budget MCPWM capture channels, GPIO ISR timestamping, or an external capture/counter device and verify the exact pin/peripheral mapping.
- LEDC provides eight output channels, but each channel is associated with a timer. For standard 4-pin fan PWM, all channels can share a common 25 kHz timer while retaining independent duty commands. Do not allocate a unique timer per fan unless independently variable carrier frequencies are actually required.
- A separate audible motor-coil/PWM audio experiment has different timer, electrical, thermal, and safety requirements. Keep it out of the normal cooling-control path and disabled by default until a specific fan model has been safely characterized.

Represent the hardware resource budget as configuration/capability metadata rather than silently accepting impossible channel counts.

## 6. Staged implementation and acceptance gates

The chronological baseline and current engineering state are recorded in [`docs/PROGRESS.md`](PROGRESS.md); the forward plan is [`docs/DEVELOPMENT_PLAN.md`](DEVELOPMENT_PLAN.md). The executable fan characterization and event contracts are in [`docs/FAN_ARRAY_MODEL_CONTRACTS.md`](FAN_ARRAY_MODEL_CONTRACTS.md).

### M0 — repository baseline

- Verify the active branch, commit, checked-in tree, Python/browser tests, generated site data, and desktop CI.
- Reconcile progress and development-plan records against the actual branch.
- Preserve the existing deterministic airflow solver and Python/JavaScript parity.

**Exit:** exact branch/commit and full CI evidence documented; no unrelated regression.

### M1 — versioned model contracts

- Define fan characterization, fan instances/arrays, controller configuration, virtual time/events, tachometer observations, rotor-reference calibration, acoustic source/recording, receiver, and output-fidelity contracts.
- Attach units, provenance, operating conditions, uncertainty classification, and source hashes where applicable.
- Distinguish contracts that are implemented from interfaces reserved for later milestones.

**Exit:** documented schemas/contracts and deterministic fixtures; no high-fidelity dependency.

### M2 — deterministic four-fan dynamic model

- Model four independent fans with individual PWM, RPM, rotor-angle, tachometer, and fault state.
- Require explicit RPM/PWM data and rising/falling response parameters; do not derive transient dynamics from static P-Q curves.
- Implement startup thresholds/hysteresis, minimum stable speed, rotor integration, event-driven tach edges, stall/disconnect, tach loss/dropout/noise, and deterministic recovery.
- Use synthetic fixtures for algorithms and label unmeasured parameter values hypothetical.

**Exit:** repeatable four-fan state and event traces, tested across Python 3.10/3.12/3.14. Software tests do not complete physical validation.

### M3 — frequency-resolved acoustics

- The first reduced-order model is implemented in `analysis/acoustics/` and documented in `FREQUENCY_DOMAIN_ACOUSTICS.md`.
- It calculates BPF/harmonics, uses explicit rotor-reference and acoustic-phase evidence, applies receiver-specific complex transfer functions, and sums RMS phasors at exactly equal frequencies.
- It propagates one-sided broadband PSD by squared transfer magnitude and sums only under the explicit uncorrelated-source assumption.
- Frequency-grid/Nyquist, tonal-source, transfer-function, and recording-metadata schemas are present.
- Remain explicit that unequal-frequency beat envelopes, finite-window leakage, partial correlation, WAV/Welch ingestion, one-third-octave/psychoacoustic metrics, and measured source spectra are not implemented.
- Preserve the distinction between RPM lock and actual rotor-phase observability; never emit calibrated SPL without measured/derived source, rotor/acoustic phase, and receiver-path calibration provenance.

**Exit:** CI-verified source/path/PSD calculations, followed by a calibrated recording and optical rotor-reference pipeline; no physical acoustic validation until measured A/B comparisons exist.

### M4 — virtual controller and airflow coupling

- The quasi-steady common-plenum airflow model is implemented in `analysis/fan_array/airflow.py`; see `FAN_ARRAY_AIRFLOW_COUPLING.md`.
- Each fan retains its own reference P-Q curve, reference RPM, and operating RPM evidence. Affinity-law speed scaling is explicit and model-labelled.
- Individual fan flows are solved at one common static pressure; the old identical/equal-sharing solver remains unchanged as a regression reference.
- The airflow model does not yet cover branch losses, stopped-fan blockage, leakage, nonuniform inlet flow, fan interaction, or transients.
- The virtual RPM controller consumes tach edge-index/timestamp events, with evidence-tagged per-fan settings, PI/PID, startup staggering, anti-windup, watchdog and fault recovery.
- `FanArrayControlSimulator.solve_airflow()` couples current virtual fan RPM snapshots to the common-plenum airflow model using explicit per-fan reference curves and reference RPM evidence. Simulated RPM is labelled `derived`, not measured.
- Controller outputs are labelled `virtual_controller_simulation`; airflow outputs are labelled `reduced_order_common_plenum_affinity_law`. The generic fidelity schema includes these labels and `reduced_order_fan_dynamics`.
- For unequal fans or RPMs, do not average RPM or sum free-air ratings. Preserve each curve's domain and the common system-pressure constraint.

**Software exit:** controller event/trace tests and common-plenum coupling pass the Python matrix and full CI (run `46528803747`). **Physical-validation work remains open:** characterize real RPM/PWM dynamics, controller gains and startup behavior, verify affinity-law applicability, and measure the MI50 system curve. Software tests do not imply physical accuracy.

### M5 — browser integration

- The simple shroud configurator remains the default; engineering controls stay behind the hazard-striped Advanced workbench.
- The first browser fan-array plant is implemented in `site/js/fan_array.js` and exposed only in an Advanced-only panel. It uses a clearly synthetic speed/PWM characterization, independent PWM/fault/tach availability, virtual-time advancement, rotor integration, and event-driven tach edges.
- The panel reports RPM, rotor phase, BPF, fault/tach state and a bounded recent tach-event log; it plots RPM over virtual time.
- A shared deterministic JSON parity vector is consumed by Python and Node tests. It checks RPM, rotor angle and tach edge sequence. It is not physical fan validation.
- The browser demonstration does not yet run the Python closed-loop controller, common-plenum airflow model, frequency-domain acoustics, or thermal network.
- Add model integrations only after each JavaScript port has deterministic parity tests and explicit provenance/fidelity output.

**Exit:** the browser plant matches the Python vector, Advanced mode remains opt-in, and the ordinary configurator remains unchanged. Full browser CI is pending for the current implementation.

### M6 — desktop and hardware integration

- Add virtual controller execution and simulation recording/replay before firmware coupling.
- Then define telemetry/protocol contracts and validate physical fan/ESP32-S3 behavior.
- Hardware validates and improves the simulator; it is not a prerequisite for web or desktop simulation.

**Exit:** model-backed desktop workflows and bench comparisons; no required hardware dependency for ordinary simulation.

### Later high-fidelity backends

Steady RANS, CHT, transient CFD, FW-H/libAcoustics, and selected BEM/FEM acoustic propagation remain optional, evidence-gated backends. They require measured geometry, boundary conditions, mesh/time-step convergence, and comparison against calibrated measurements. They are not required by GitHub Pages or ordinary CI.

## 7. Initial repository organization proposal

Keep these as proposed modules until the contracts and test vectors are agreed:

- analysis/fan_array/ — fan plant, rotor state, tach model, PID/phase controller, virtual clocks, packet/sync model, array orchestration.
- analysis/acoustics/ — source spectra, coherent phasor summation, broadband PSD summation, duct transfer functions, receiver evaluation, metric calculations.
- data/fan_characterization/ — raw RPM/PWM, current/power, tach/index calibration, microphone recordings, setup metadata, calibration references.
- schemas/ — versioned fan, controller, sync-trace, acoustic-recording, and model-output schemas.
- simulation/openfoam/ — pinned external solver requirements, meshing scripts, case templates, run manifests, and post-processing; avoid checking large generated meshes/results into normal source history.
- docs/ — model contracts, bench procedures, source provenance, and validation reports.

Do not add OpenFOAM, libAcoustics, or Bempp-cl as mandatory CI dependencies. Keep fast unit tests and deterministic fixtures in standard CI; run heavyweight CFD/acoustic cases in explicitly provisioned jobs or reproducible external workflows.

## 8. Initial source references

- OpenFOAM chtMultiRegionFoam: https://api.openfoam.com/2506/chtMultiRegionFoam_8C.html
- libAcoustics (Curle, FW-H, CFD-BEM and OpenFOAM+ branch notes): https://github.com/unicfdlab/libAcoustics
- Bempp-cl Helmholtz boundary operators: https://bempp-cl.readthedocs.io/en/latest/docs/bempp_cl/api/operators/boundary/helmholtz/
- ESP32-S3 LEDC: https://docs.espressif.com/projects/esp-idf/en/latest/esp32s3/api-reference/peripherals/ledc.html
- ESP32-S3 MCPWM capture: https://docs.espressif.com/projects/esp-idf/en/stable/esp32s3/api-reference/peripherals/mcpwm.html
- ESP32-S3 datasheet (PCNT resources): https://documentation.espressif.com/esp32_s3_datasheet_en.pdf
