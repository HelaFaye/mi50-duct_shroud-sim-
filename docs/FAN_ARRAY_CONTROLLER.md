# Virtual fan RPM controller (v1)

**Status:** first software controller implementation. Controller tuning values and synthetic fixtures are not measured or validated hardware settings.

Implementation: `analysis/fan_array/controller.py`
Fan plant and tachometer events: `analysis/fan_array/model.py`
Schemas: [controller config](../schemas/fan-controller-config-v1.schema.json), [controller output](../schemas/fan-controller-output-v1.schema.json)
Architecture: [fan-array digital twin](FAN_ARRAY_DIGITAL_TWIN_ARCHITECTURE.md)

## Controller/plant separation

Each `FanRpmController` operates one `FanInstance`. It emits a PWM command but does not alter the fan's physical model directly. `FanArrayControlSimulator` coordinates the four (or configured number of) fan plants, controller deadlines, tachometer event delivery, and deterministic control traces.

Each controller can have its own RPM target, feed-forward PWM, gains, update period, startup delay, and fault timers. Commands are independent. The initial four-fan use case does not require an ESP32, fan, serial link, GPU, or CFD backend.

## Event-derived RPM feedback

The controller derives RPM from timestamped tachometer observations:

\[
n_{\mathrm{RPM}} = \frac{60\,\Delta k}{N_{\mathrm{tach}}\,\Delta t_{\mathrm{observed}}}
\]

where \(\Delta k\) is the tach edge-index difference, \(N_{\mathrm{tach}}\) is pulses per mechanical revolution, and \(\Delta t_{\mathrm{observed}}\) is the difference between observed edge timestamps. Using the edge-index difference accounts for dropped pulses when their indices are known. The controller does not create one RPM sample per software loop tick. A single edge is only a timing baseline; at least two accepted edges are required for a speed estimate.

The controller update interval is a scheduling cadence. At each scheduled update, the latest tach-derived RPM estimate is used if it remains fresh. A larger update interval does not create additional tach observations. Jittered observations whose timestamp lies in the future relative to virtual time are queued until the virtual clock reaches that timestamp.

A conventional two-pulse/revolution tach signal reports speed timing, not absolute blade index. This controller therefore does not implement rotor-phase control.

## PI/PID law and output limits

The normalized error is:

\[
e = \frac{n_{\mathrm{target}} - n_{\mathrm{measured}}}{n_{\mathrm{maximum,characterized}}}
\]

The output law is a feed-forward PWM command plus proportional, integral, and derivative-on-measurement terms:

\[
u^* = u_{\mathrm{ff}} + K_p e + I -
K_d\frac{d(n_{\mathrm{measured}}/n_{\mathrm{maximum}})}{dt}
\]

The integral term advances by \(K_i e \Delta t\). Conditional integration blocks additional integral accumulation when the unsaturated output is already beyond a PWM limit and the current error would push it farther into saturation. A separate optional PWM slew-rate limit constrains the command change per update. Output is clamped between the fan's characterized minimum-running PWM and 99.99%, the ESP32 firmware's highest LEDC duty (9999 bp at 10-bit resolution); startup, feed-forward and fail-safe PWM share that ceiling.

The gains have explicit unit conventions:
- \(K_p\): PWM percentage per unit normalized RPM error.
- \(K_i\): PWM percentage per normalized RPM-error second.
- \(K_d\): PWM percentage-seconds per normalized RPM-error rate.

The first implementation supports PI by setting \(K_d=0\). There is no automatic gain tuning, feed-forward identification, or stability guarantee. Gains and the feed-forward term must be characterized/tuned for each fan/controller combination. All numeric controller settings require matching `ParameterEvidence` with units, source, operating conditions, classification, and optional standard uncertainty. The value and unit in the evidence record must exactly match the configured setting.

## Startup, staggering, and recovery

Each controller has a separate startup delay. Once activated, it applies a characterized-compatible startup PWM boost until:
1. two consecutive tach intervals have met the minimum feedback speed (an interval below it restarts the count); and
2. the startup hold time has elapsed since the first of those intervals (spin-up detection), not since activation.

Once spin-up has been detected, a tach timeout during startup also enters `tach_timeout`.

If no valid tach-derived RPM is obtained before the startup timeout, the controller enters `tach_timeout` and commands the fail-safe PWM. The status deliberately does not diagnose a mechanical stall versus a disconnected/missing tach sensor; those conditions are not distinguishable from this signal alone.

During normal running, absence of new tach edges past the tach timeout also triggers `tach_timeout`. When valid edges resume, the controller uses the first edge as a new baseline; it applies the startup boost during recovery and returns to closed-loop control after the same qualification as startup (two consecutive qualifying intervals, then the recovery hold from the first). A tach timeout during recovery re-enters `tach_timeout`.

A missed controller update interval larger than the watchdog timeout latches `watchdog`. The controller commands fail-safe PWM until `reset()`, the local clear (firmware `fan_controller_clear_watchdog()`), which restarts startup; `reset()` does nothing without a latch and does not clear a tach timeout, which recovers on tach edges. A new setpoint never clears the latch: it is stored and applies after the clear.

## Setpoint changes

A change between two nonzero targets is bumpless: state, PWM, integral, tach baseline and startup qualification are kept, and the PI loop with its slew limit moves to the new target. Only a change from or to zero restarts the startup sequence. A zero target turns the output off and invalidates the measured RPM.

## Firmware contract

The ESP32 firmware's C controller (`HelaFaye/esp32-fan-array-driver`, `components/fan_controller`) defines this behaviour. `tests/fixtures/fan_controller_v1_parity.json`, generated from the Python reference by `scripts/generate_fan_controller_parity.py`, is replayed by the Python tests, the browser port's tests and the firmware's native C tests. Differences that remain by design:
- \(K_d\) exists only here; the firmware is PI and the fixture uses \(K_d = 0\).
- The firmware's optional rotor-phase loop and optional automatic watchdog recovery are not modelled; the fixture keeps both off.
- The firmware works in integer microseconds, whole RPM and basis points; the fixture's tach intervals give whole RPM, and the firmware compares within stated tolerances.
- `minimum_feedback_rpm` is a twin-only override; the firmware qualifies on minimum stable RPM, and the fixture leaves the override unset.
- The firmware reports the RPM error whenever a measurement is valid, in every state, and never flags startup or fail-safe PWM as saturated; this model does the same. The watchdog is checked when the virtual controller is next called; it is a simulated scheduler/heartbeat contract, not an independent asynchronous hardware watchdog.

## Virtual-time coordinator

`FanArrayControlSimulator` advances to the next scheduled controller deadline. It advances the fan plant first, collects the actual tach events generated during that interval, delivers observations whose observed timestamps are no later than current virtual time, then runs each due controller and applies its PWM command for the following interval.

Event times are not rounded to the control-loop period. Future-dated jitter observations remain queued until their timestamp is reached. Controllers with different update periods can share the same array plant.

The coordinator keeps a deterministic output trace. Advancing once by a large duration or in smaller chunks yields the same scheduled update times and commands for unchanged inputs and seeded tachometer models. Every `ControllerOutput` carries `model_fidelity = virtual_controller_simulation`; that label identifies the simulated model method and is independent of test status or physical validation.

## Airflow coupling

`FanArrayControlSimulator.solve_airflow()` connects the current virtual fan states to the common-plenum quasi-steady airflow model. The caller supplies a reference-speed `FanCurve` and matching reference-RPM `ParameterEvidence` for every fan. The adapter reads each fan's current snapshot and constructs operating-RPM evidence classified as `derived`, sourced from the virtual fan plant, with operating conditions that explicitly state that it is not a physical tach measurement.

The method then invokes `solve_fan_array_airflow()`. Per-fan outputs retain reference/operating RPM evidence, speed ratio, curve source, and individual flow. A stopped or faulted fan is rejected rather than treated as a zero-flow fan, since passive blockage and reverse flow through an inactive fan are not represented. The airflow model remains common-plenum, quasi-steady, and affinity-law-derived; it does not model branch pressure losses, leakage, recirculation, or fan interaction.

## Safety and fidelity limits

- `tach_timeout` means required feedback is absent or stale; it does not prove the rotor is stalled.
- `watchdog` is latched until the local `reset()`; a setpoint does not clear it.
- Fail-safe PWM is a software policy input, not a proof of thermal safety.
- Startup PWM, time constants, RPM/PWM curves, PID gains, timeout values, and feed-forward settings are not measured unless their evidence records say so.
- The engine models a first-order speed plant. It does not model motor electrical dynamics, fan commutation, PWM carrier behavior, supply droop, mechanical torque, or thermal consequences.
- Tachometer timestamp jitter/dropout is synthetic unless measured characterization is supplied.
- There is no distributed clock, radio, multi-hub transport, rotor phase controller, or firmware protocol in this milestone.

A passing test suite verifies software behavior only. Hardware validation requires recording PWM, tach edges, actual fan RPM, startup/restart behavior, supply voltage/current, and controller timing for each fan model and operating condition.
