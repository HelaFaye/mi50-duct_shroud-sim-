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

## Controller contract boundary (not yet implemented)

The next controller layer must define per-fan RPM targets, gains, update interval, integrator bounds, anti-windup, startup ramp/stagger policy, startup timeout, stall thresholds, missing-tach timeout, recovery policy, watchdog timeout, and safety state. The phase supervisory objective is separate and must declare rotor-reference observability and uncertainty.

Distributed controllers additionally require clock identity, offset/skew, sequence-matched synchronization timestamps, clock-domain tags, path delay/asymmetry uncertainty, packet latency/jitter/loss, duplicate/out-of-order handling, and stale-command behavior. Transmit and receive timestamps must refer to the same sync sequence.

## Acoustic source and recording contract (not yet implemented)

Tonal source records will identify fan, source location/orientation, calibrated rotor reference, RPM at capture, blade count, harmonic, frequency, complex source pressure (or explicitly relative amplitude), phase convention, calibration, and provenance. Blade-pass frequency is RPM / 60 × blade count. Harmonics remain separate. Coherent tones are summed as complex pressure after propagation transfer functions; uncorrelated broadband components are combined as power spectral densities with explicit correlation assumptions.

Recording metadata must include WAV hash, sample rate, channels/sample format, microphone identity and location/orientation, gain chain, calibration sensitivity/date, duct/room configuration, fan operating points, ambient conditions, repeat count, and PSD/window settings. An uncalibrated WAV supports relative dBFS analysis, not absolute dB SPL.

Receiver outputs must identify receiver coordinates, transfer-function provenance, frequency grid, coherent/broadband treatment, weighting, and fidelity. A single receiver result is not a universal array-noise result.

## Output fidelity

Use explicit labels such as `analytic_screening`, `synthetic_test`, `manufacturer_data`, `measured`, `derived_from_measurement`, `rans`, `cht`, and `aeroacoustic`. High-fidelity labels require solver/case/mesh/boundary/convergence/validation provenance. Passing a software test never upgrades model fidelity or establishes physical validation.
