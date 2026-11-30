# Fan-array model contracts (v1)

**Status:** implemented software contract for independent fan dynamics and tachometer events. Test characterization is synthetic; no physical MI50 or fan validation is implied.

Reference implementation: `analysis/fan_array/`  
Schemas: [fan-characterization-v1](../schemas/fan-characterization-v1.schema.json), [fan-array-config-v1](../schemas/fan-array-config-v1.schema.json)  
Architecture: [Fan-array digital twin](FAN_ARRAY_DIGITAL_TWIN_ARCHITECTURE.md)

## Evidence and units

Every numeric characterization input is carried by `ParameterEvidence` with a value, explicit unit, evidence classification (`manufacturer`, `measured`, `derived`, `hypothetical`, or `synthetic`), source, operating conditions, and optional standard uncertainty in the same unit. Unknown uncertainty is omitted, never inferred as zero.

The v1 dynamic model uses RPM, PWM percent, seconds, radians, and radians/second. The existing P-Q solver remains in CFM and mmH2O and is not changed by this package.

## Fan characterization

A `FanCharacterization` identifies a fan model/revision and includes blade count, tachometer pulses per revolution, an RPM-versus-PWM table, minimum stable RPM, separate start and minimum-running PWM thresholds, and separate rising/falling response time constants.

The RPM/PWM table must contain exact 0% and 100% endpoints, strictly increasing PWM coordinates, non-decreasing RPM coordinates, and a 0 RPM origin. Interpolation is piecewise linear and bounded; extrapolation is rejected. Start and minimum-running thresholds encode hysteresis: a stopped fan requires the start threshold, while a running fan can remain operating down to the lower minimum-running threshold.

The reduced-order speed plant is first order:

```text
dn/dt = (n_target - n) / tau
omega = 2*pi*n / 60
```

Rotor angle is the analytic integral of this speed response over each constant-command interval. A fan below its minimum stable RPM while commanded off is treated as stopped. A `stalled` fault is an idealized immediate rotor lock; `disconnected` removes drive and uses the falling time constant as a simplified coast-down model. These are abstractions, not validated motor physics.

**Static P-Q curves do not provide transient RPM response.** The engine requires explicit RPM/PWM points and response constants; it never derives them from airflow data.

## Fan instances, arrays, and virtual time

Each `FanInstance` owns independent PWM, RPM, rotor angle, fault state, tachometer state, seeded random generator, and virtual time. `FanArraySimulator` coordinates instances at a common virtual time. Fan IDs are unique. The implementation has no fixed array-size assumption, but the current acceptance target and test fixtures are four fans; larger arrays require separate scaling and interaction review.

Time begins at 0 s and cannot move backwards. Commands and injected faults take effect at the current virtual time. For unchanged inputs, one large advance and many smaller advances produce the same trajectory and event trace within floating-point tolerance. Event ordering is chronological, with stable instance-order tie-breaking for simultaneous edges.

## Rotor-reference and tachometer semantics

Rotor angle is an unwrapped mechanical angle in radians; `rotor_phase_rad` is its modulo-2π presentation. Initial rotor angle is an explicit input. Tachometer phase offset is an edge reference in the simulator; its default zero is arbitrary, not a measured blade datum.

A tach edge is generated when rotor angle crosses the next pulse phase, with spacing set by pulses per revolution. An event contains fan ID, edge index, physical edge time, reported timestamp, and rotor angle. Missing feedback/dropout suppresses observations without stopping the fan. Timestamp jitter and dropout use an explicit per-fan seed.

The engine emits edge events at physical crossing times. It does not invent tach measurements at a fixed software tick. This is not yet an electrical waveform, input-filter, interrupt-latency, or controller-capture model.

A conventional two-pulse/revolution fan tachometer supplies a periodic timing reference with 180-degree mechanical ambiguity. It does not identify an absolute blade index. Phase-control claims require an independent optical/index reference or another validated rotor-angle sensor and calibration.

## Virtual controller contract (implemented v1)

The initial single-hub virtual RPM controller is implemented in `analysis/fan_array/controller.py` and specified in [`FAN_ARRAY_CONTROLLER.md`](FAN_ARRAY_CONTROLLER.md). It defines per-fan target/feed-forward/gain/timing evidence, normalized PI/PID behavior, conditional anti-windup, output limits/slew, startup boost/staggering, tach-edge-derived RPM, timeout/recovery, and watchdog handling. Config/output records have versioned schemas. Controller settings and test fixtures are not physically tuned.

The controller update period is distinct from tachometer observation rate. RPM is derived from edge-index differences and observed timestamp differences; a single edge establishes only a baseline. Future-dated jitter observations are queued until the virtual clock reaches them. Tach timeout is not a diagnosis of mechanical stall.

The phase-control objective remains separate and requires an independently calibrated rotor reference. The current tach-only controller does not estimate absolute blade phase.

### Distributed controller contract (not implemented)

Distributed controllers additionally require clock identity, offset/skew, sequence-matched synchronization timestamps, clock-domain tags, path delay/asymmetry uncertainty, packet latency/jitter/loss, duplicate/out-of-order handling, and stale-command behavior. Transmit and receive timestamps must refer to the same sync sequence.

## Acoustic source and recording contract (partial v1 implementation)

The reduced-order implementation is in `analysis/acoustics/` and is specified in [`FREQUENCY_DOMAIN_ACOUSTICS.md`](FREQUENCY_DOMAIN_ACOUSTICS.md).

- `TonalSource` identifies the fan, RPM, blade count, mechanical rotor angle, harmonic, RMS source amplitude, rotor-reference offset, acoustic source phase offset, unit, evidence classification, and calibration status. BPF is RPM / 60 × blade count; harmonic phase multiplies mechanical angle by harmonic × blade count.
- A rotor-reference offset maps the simulator angle zero to a physical blade datum; the acoustic phase offset maps that datum to the tonal source phase. They are separate from propagation phase.
- `AcousticTransferFunction` binds a source to a receiver and contains complex pressure-transfer samples with evidence. Interpolation is linear in complex Cartesian coordinates; extrapolation is disabled.
- `AcousticFrequencyGrid` declares sample rate, sample count, frequency resolution, and Nyquist. Exact tone lines are not rounded to DFT bins in v1.
- Coherent sources are summed as complex RMS amplitudes only at exactly equal frequencies. Different-frequency tones remain independent lines rather than being treated as synchronized.
- `BroadbandSourceSpectrum` carries a one-sided PSD on an exact grid. The receiver path applies `|H|²`; v1 sums PSD only for the explicit uncorrelated model. Partial correlation/cross-spectral matrices are rejected as not implemented.
- Tonal SPL requires calibrated Pa RMS source amplitudes, measured/derived rotor-reference and acoustic-phase evidence, and calibrated measured/derived receiver-path transfer functions.
- Broadband SPL has no phase-reference requirement; it requires calibrated Pa²/Hz source PSDs with measured/derived provenance and calibrated measured/derived receiver paths.
- Relative or uncalibrated inputs produce no dB SPL value. Exact zero pressure is represented as null rather than a non-finite negative-infinity JSON value.

Versioned schemas cover the frequency grid, tonal source, complex transfer function, and recording metadata. Recording metadata includes WAV SHA-256, sample format/rate/channels, microphone and receiver positions, gain chain, calibration, room/duct setup, environment, fan operating points, and spectral processing configuration.

WAV reading, microphone calibration ingestion, Welch PSD estimation, repeated-recording uncertainty, time-domain beat-envelope reconstruction, one-third-octave/psychoacoustic metrics, and acoustic source estimation are not implemented. A relative or uncalibrated recording supports relative spectral comparison, not absolute dB SPL. The model has no measured source spectra or validated receiver transfer functions at present.

## Output fidelity

Use explicit labels such as `analytic_screening`, `synthetic_test`, `manufacturer_data`, `measured`, `derived_from_measurement`, `reduced_order_fan_dynamics`, `virtual_controller_simulation`, `reduced_order_common_plenum_affinity_law`, `frequency_domain_reduced_order`, `rans`, `cht`, and `aeroacoustic`. The `model-output-fidelity-v1.schema.json` record keeps model method, software-test status, and physical-validation status separate; `tests_passed` does not mean `validated_against_measurement`. High-fidelity labels require solver/case/mesh/boundary/convergence/validation provenance. Passing a software test never upgrades model fidelity or establishes physical validation.
