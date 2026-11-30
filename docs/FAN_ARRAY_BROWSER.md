# Advanced browser fan-array workbench

**Status:** the first browser fan-plant and virtual RPM-controller slices are implemented with synthetic inputs. They are deterministic software demonstrations, not a validated fan model, an MI50 airflow prediction, or hardware-tuned control firmware.

Implementation:
- \`site/js/fan_array.js\` — deterministic browser fan plant.
- \`site/js/fan_controller.js\` — browser port of the event-driven virtual RPM controller and fan-array scheduler.
- \`site/js/app.js\` — Advanced-only open-loop / closed-loop controls, virtual-time advancement, trace table and chart.
- \`site/tests/fan-array.test.mjs\` — browser plant tests.
- \`site/tests/fan-controller.test.mjs\` — controller trace, safety, integration and UI-contract tests.
- \`tests/fixtures/fan_array_v1_parity.json\` — shared Python/JavaScript plant parity vector.
- \`tests/fixtures/fan_controller_v1_parity.json\` — shared Python/JavaScript controller trace.
- Python consumers live in \`tests/test_fan_array_dynamics.py\` and \`tests/test_fan_array_controller.py\`.

## Interface scope

The panel is hidden in simple mode and appears only after the hazard-striped Advanced workbench is opened. It creates four independent synthetic fan instances and offers two mutually exclusive modes:

- **Manual open loop (default):** per-fan PWM slider, fault injection (none/stalled/disconnected), tachometer-availability toggle, deterministic virtual-time advance/reset, RPM/rotor/BPF display, tach event log and RPM history.
- **Closed-loop RPM control (opt-in):** enabling the checkbox resets the virtual plant, disables manual PWM sliders, and activates one independent RPM controller per fan. Per-fan targets are editable from 300 to 1200 RPM. Startup delay is staggered by 150 ms per fan. Disabling the controllers or resetting the demo restarts the virtual plant.

The table shows commanded PWM, controller state, RPM target, tach-derived RPM feedback, simulated plant RPM, rotor phase, BPF, fault, tach availability and edge count. The RPM chart remains the plant state, not the controller's estimated speed.

## Synthetic fan and controller settings

The bundled fan model is named \`synthetic-1200rpm-demo\` and uses the documented illustrative values:

| Fan parameter | Value |
|---|---:|
| Blade count | 7 |
| Tach pulses/revolution | 2 |
| PWM/RPM points | 0%/0, 25%/350, 100%/1200 |
| Minimum stable RPM | 300 |
| Start PWM | 25% |
| Minimum running PWM | 20% |
| Rise time constant | 0.02 s |
| Fall time constant | 0.25 s |

The default controller demonstration uses a 700 RPM target, 55% feed-forward PWM, \(K_p=50\), \(K_i=30\), \(K_d=0\), a 50 ms update interval, 100% startup PWM, 200 ms startup hold, 1.5 s startup timeout, 250 ms tach timeout, 500 ms watchdog timeout, 50 ms recovery hold, 100% integral limit, 100%/s PWM slew limit and 100% fail-safe PWM. All are synthetic settings, not values inferred from any manufacturer P–Q curve or validated on physical hardware. The UI's per-fan startup staggering and target choices are also demonstration settings.

## Controller/event semantics

The browser controller is a direct port of the reduced-order state machine in \`analysis/fan_array/controller.py\`:

- Tach RPM is calculated from tach edge-index differences and observed timestamp differences, including skipped edge indices.
- A scheduled controller update does not create a tach measurement. If no valid tach interval has been observed, measured RPM remains unavailable.
- Startup boost is maintained until tach-derived speed reaches the configured feedback threshold and the startup hold criterion is met.
- The PI/PID update includes derivative-on-measurement, conditional anti-windup, PWM clamp, and optional output slew limiting.
- Tach timeout enters fail-safe PWM; later tach edges initiate a recovery hold before normal control resumes.
- An update gap beyond the watchdog timeout latches the watchdog state until reset.
- Fan controllers run on independent configured update deadlines. All tach events generated before a due tick are delivered before that controller update.

The shared \`fan_controller_v1_parity.json\` trace is consumed by Python and Node tests. It checks startup, event-derived RPM, PI/slew output, timeout, recovery, watchdog and reset output values. The JavaScript fan-array integration is separately tested across four independent target speeds and tach-loss recovery.

**Browser observation limitation:** the current JavaScript plant emits deterministic physical edge times and does not yet implement the Python plant's seeded tach-edge dropout or timestamp jitter. Browser v1 therefore does not model those stochastic observation effects. The JavaScript closed-loop port must not be interpreted as a replacement for the Python reference implementation.

## Fidelity boundaries and deferred work

This slice does not provide:
- measured RPM/PWM curves or measured transient response constants;
- electrical motor, supply, PWM carrier, or tach pulse-width dynamics;
- stochastic tach jitter/dropout, timestamp quantization, delayed observations or clock drift in the browser;
- rotor-index calibration, phase lock, or phase-control behavior;
- browser common-plenum P–Q airflow integration;
- frequency-resolved acoustic prediction, calibrated acoustic amplitudes, or receiver transfer functions;
- a thermal network or GPU/HBM/VRM component-temperature prediction.

The browser controller and plant consume an explicitly synthetic characterization. They are independent of the selected manufacturer P–Q curve. Python remains the reference controller and plant. Passing Python/Node parity tests demonstrates implementation agreement for the shared deterministic trace; it does not establish physical validity or MI50 cooling performance.
