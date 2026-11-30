# Advanced browser fan-array demonstration

**Status:** first reduced-order browser fan-plant demonstration implemented; synthetic inputs only. It is not a validated fan model, a controller, or an MI50 airflow prediction.

Implementation:
- `site/js/fan_array.js` — deterministic browser fan-array plant.
- `site/js/app.js` — Advanced-only controls, virtual-time advancement, trace table/chart.
- `site/tests/fan-array.test.mjs` — browser plant tests.
- `tests/fixtures/fan_array_v1_parity.json` — shared Python/JavaScript parity vector.
- `tests/test_fan_array_dynamics.py` — Python consumer of the shared vector.

## Interface scope

The panel is hidden in simple mode and appears only after the hazard-striped Advanced workbench is opened. It creates four independent fan instances and exposes:

- per-fan PWM slider;
- fault injection for no fault, stalled rotor, and disconnected/coasting rotor;
- tachometer availability toggle;
- deterministic virtual-time step and reset;
- per-fan RPM, rotor phase, blade-pass frequency, fault and tach-availability state;
- tach edge count for the last time step and a bounded recent edge-event log;
- an RPM history plot for the four independent fan states.

The browser demonstration is not the Python controller UI. It does not execute PID, tach-timeout recovery, watchdog, or the Python common-plenum airflow solver. It is a fan-plant visualization and interaction surface only.

## Synthetic characterization

The bundled model is deliberately named `synthetic-1200rpm-demo` and has these illustrative values:

| Parameter | Value |
|---|---:|
| Blade count | 7 |
| Tach pulses/revolution | 2 |
| PWM/RPM points | 0%/0, 25%/350, 100%/1200 |
| Minimum stable RPM | 300 |
| Start PWM | 25% |
| Minimum running PWM | 20% |
| Rise time constant | 0.02 s |
| Fall time constant | 0.25 s |

These values are demonstration fixtures, not published ARCTIC/Noctua measurements or MI50 fan measurements. They are not used by the P-Q steady airflow solver and must not be interpreted as fan-specific acoustic or thermal input data.

## Plant equations and event semantics

For each interval with constant PWM command, speed follows a first-order response:

[
n(t+Delta t) = n^* + (n(t)-n^*)e^{-Delta t/	au}
]

The rotor angle is advanced by the analytic integral of that response:

[
Delta	heta = rac{2pi}{60}left[
n^*Delta t + (n(t)-n^*)	au(1-e^{-Delta t/	au})
ight]
]

The tachometer emits an event when rotor angle crosses the next pulse phase. Event times are located within the interval by deterministic bisection. The browser model does not synthesize tach samples at a polling/update rate. Tach availability suppresses observations while rotor speed and angle continue evolving.

A stalled fault is an ideal immediate rotor lock. A disconnected fault removes drive and uses the falling response constant as a simplified coast-down model. Restart resumes from the stopped state after the fault is cleared. These are reduced-order abstractions.

## Python/browser numerical parity

The same JSON fixture is loaded by a Python unittest and a Node test. It checks the fan RPM, unwrapped rotor angle, tach edge count, and final edge index for one specified initial rotor angle, PWM command, and virtual duration. This is a deterministic software parity check; it does not validate the synthetic model against physical fan behavior.

## Limitations and next steps

Not implemented in the browser panel:
- browser closed-loop PI/PID controller and event-driven feedback;
- controller startup timeout/watchdog/recovery logic;
- browser per-fan common-plenum airflow solution;
- fan motor electrical model, supply dynamics, or measured tach jitter/dropout;
- rotor optical-index calibration or phase locking;
- acoustic source amplitude estimation, receiver transfer functions, or acoustic predictions;
- thermal network and component temperature predictions.

The next browser milestone should port the virtual controller only after a shared Python/JavaScript controller trace format and deterministic parity vectors are specified. The existing Python controller and airflow models remain the reference implementation. Simple mode must remain focused on shroud geometry and the steady first-pass estimate.
