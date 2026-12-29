#!/usr/bin/env python3
"""Generate tests/fixtures/fan_controller_v1_parity.json from the Python reference controller.

The trace is the shared contract between the Python reference
(analysis/fan_array/controller.py), the browser port (site/js/fan_controller.js)
and the ESP32 firmware's C controller (HelaFaye/esp32-fan-array-driver,
components/fan_controller), which replays this file with its SHA-256 pinned.
The firmware defines the behaviour; see docs/FAN_ARRAY_CONTROLLER.md.

Every tach interval in the trace gives an integer RPM, so the firmware's
integer RPM rounding does not change the comparison. Kd is 0: the firmware
implements PI only.

usage: python3 scripts/generate_fan_controller_parity.py [--check]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from analysis.fan_array import (  # noqa: E402
    FanCharacterization,
    FanRpmController,
    FanSpeedPoint,
    ParameterEvidence,
    RpmControllerConfig,
    TachometerEdge,
)

FIXTURE = ROOT / "tests" / "fixtures" / "fan_controller_v1_parity.json"
SOURCE = "shared controller parity fixture"
CONDITIONS = "deterministic software trace; not measured"

CHARACTERIZATION = {
    "model_id": "synthetic-controller-parity-fan",
    "blade_count": 7,
    "tach_pulses_per_revolution": 2,
    "rpm_pwm_points": [[0.0, 0.0], [25.0, 350.0], [100.0, 1200.0]],
    "minimum_stable_rpm": 300.0,
    "start_pwm_percent": 25.0,
    "minimum_running_pwm_percent": 20.0,
    "rise_time_constant_s": 0.02,
    "fall_time_constant_s": 0.25,
}

# camelCase name -> (snake_case field, unit, value)
CONFIG = {
    "targetRpm": ("target_rpm", "rpm", 700.0),
    "feedForwardPwmPercent": ("feed_forward_pwm_percent", "%", 55.0),
    "kpPercent": ("kp_percent", "PWM_percent_per_full_scale_error", 50.0),
    "kiPercentPerS": ("ki_percent_per_s", "PWM_percent_per_full_scale_error_s", 30.0),
    "kdPercentS": ("kd_percent_s", "PWM_percent_s_per_full_scale_error_rate", 0.0),
    "updateIntervalS": ("update_interval_s", "s", 0.05),
    "startupDelayS": ("startup_delay_s", "s", 0.0),
    "startupPwmPercent": ("startup_pwm_percent", "%", 99.99),
    "startupHoldS": ("startup_hold_s", "s", 0.1),
    "startupTimeoutS": ("startup_timeout_s", "s", 1.5),
    "tachTimeoutS": ("tach_timeout_s", "s", 0.25),
    "watchdogTimeoutS": ("watchdog_timeout_s", "s", 0.5),
    "recoveryHoldS": ("recovery_hold_s", "s", 0.05),
    "integralLimitPercent": ("integral_limit_percent", "%", 100.0),
    "maxPwmSlewRatePercentS": ("max_pwm_slew_rate_percent_s", "%/s", 100.0),
    "failSafePwmPercent": ("fail_safe_pwm_percent", "%", 99.99),
}


def _actions() -> list[dict]:
    """The trace, in time order. Each comment names the behaviour it covers."""
    edges: list[tuple[float, int]] = [
        (0.06, 0),                      # baseline
        (0.11, 2),                      # 1200 RPM: spin-up detected, 1 interval
        # 0.25 and 0.30: the 0.1 s hold from 0.11 has elapsed with one interval:
        # still starting (two intervals are required)
        (0.31, 3),                      # 150 RPM: below minimum stable, count restarts
        (0.36, 5),                      # 1200 RPM: spin-up again at 0.36, 1 interval
        (0.41, 7),                      # 1200 RPM: 2 intervals; hold runs from 0.36
        (0.46, 9), (0.51, 11),          # 1200 RPM
        (0.56, 12), (0.61, 13), (0.66, 14),             # 600 RPM: +100 RPM error
        (0.74, 16), (0.82, 18), (0.90, 20),             # 750 RPM (after retarget to 800)
        # 0.90 -> 1.23: no edges, tach timeout while running at 1.20
        (1.23, 21),                     # recovery baseline
        (1.28, 23),                     # 1200 RPM: recovery spin-up, 1 interval
        # 1.35: the 0.05 s recovery hold has elapsed with one interval: still recovering
        (1.38, 25),                     # 600 RPM: 2 intervals
        (1.43, 27),                     # 1200 RPM
        # After the restart at 2.20 (target 0 -> 700):
        (2.27, 31),                     # baseline
        (2.32, 33),                     # 1200 RPM: spin-up detected; then edges stop
        # 2.60: tach timeout during startup (0.28 s since the last edge), well
        # before the 1.5 s startup timeout
    ]
    steps = [round(0.05 * k, 2) for k in range(1, 29)]          # 0.05 .. 1.40
    steps += [2.00, 2.05, 2.10, 2.15, 2.20, 2.25]               # 1.40 -> 2.00: watchdog gap
    steps += [2.30, 2.35, 2.40, 2.45, 2.50, 2.55, 2.60]
    events: list[tuple[float, int, dict]] = []
    for time_s, index in edges:
        events.append((time_s, 0, {"type": "edge", "edge": {
            "fanId": "fan-1", "edgeIndex": index, "timeS": time_s,
            "observedTimeS": time_s, "rotorAngleRad": 0.0}}))
    for time_s in steps:
        events.append((time_s, 2, {"type": "step", "timeS": time_s}))
    events += [
        (0.70, 1, {"type": "setTarget", "timeS": 0.70, "targetRpm": 800.0}),   # bumpless
        (2.00, 3, {"type": "setTarget", "timeS": 2.00, "targetRpm": 750.0}),   # latched: stored only
        (2.05, 3, {"type": "reset", "timeS": 2.05}),                           # local watchdog clear
        (2.10, 3, {"type": "setTarget", "timeS": 2.10, "targetRpm": 0.0}),     # to zero: restart
        (2.20, 3, {"type": "setTarget", "timeS": 2.20, "targetRpm": 700.0}),   # from zero: restart
    ]
    events.sort(key=lambda event: (event[0], event[1]))
    return [event[2] for event in events]


def _evidence(value: float, unit: str) -> ParameterEvidence:
    return ParameterEvidence(value=value, unit=unit, classification="synthetic",
                             source=SOURCE, operating_conditions=CONDITIONS)


def _controller() -> FanRpmController:
    raw = CHARACTERIZATION
    characterization = FanCharacterization(
        model_id=raw["model_id"],
        blade_count=raw["blade_count"],
        tach_pulses_per_revolution=raw["tach_pulses_per_revolution"],
        rpm_pwm_points=tuple(FanSpeedPoint(pwm, _evidence(rpm, "rpm"))
                             for pwm, rpm in raw["rpm_pwm_points"]),
        minimum_stable_rpm=_evidence(raw["minimum_stable_rpm"], "rpm"),
        start_pwm_percent=_evidence(raw["start_pwm_percent"], "%"),
        minimum_running_pwm_percent=_evidence(raw["minimum_running_pwm_percent"], "%"),
        rise_time_constant_s=_evidence(raw["rise_time_constant_s"], "s"),
        fall_time_constant_s=_evidence(raw["fall_time_constant_s"], "s"),
    )
    config = RpmControllerConfig(
        **{field: value for field, _unit, value in CONFIG.values()},
        parameter_evidence=tuple((field, _evidence(value, unit))
                                 for field, unit, value in CONFIG.values()),
    )
    return FanRpmController("fan-1", characterization, config)


def build() -> dict:
    controller = _controller()
    actions = _actions()
    expected = []
    for action in actions:
        if action["type"] == "edge":
            edge = action["edge"]
            controller.observe_tach_edge(TachometerEdge(
                fan_id=edge["fanId"], edge_index=edge["edgeIndex"], time_s=edge["timeS"],
                observed_time_s=edge["observedTimeS"], rotor_angle_rad=edge["rotorAngleRad"]))
        elif action["type"] == "setTarget":
            controller.set_target_rpm(action["targetRpm"], time_s=action["timeS"],
                                      evidence=_evidence(action["targetRpm"], "rpm"))
        elif action["type"] == "reset":
            controller.reset(time_s=action["timeS"])
        else:
            output = controller.step(action["timeS"])
            expected.append({
                "timeS": output.time_s,
                "status": output.status.value,
                "targetRpm": output.target_rpm,
                "measuredRpm": output.measured_rpm,
                "rpmError": output.rpm_error,
                "commandedPwmPercent": output.commanded_pwm_percent,
                "integralPercent": output.integral_percent,
                "outputSaturated": output.output_saturated,
                "lastTachEdgeTimeS": output.last_tach_edge_time_s,
                "tachEdgeCount": output.tach_edge_count,
            })
    config = {name: value for name, (_field, _unit, value) in CONFIG.items()}
    config["parameterEvidence"] = {
        name: {"value": value, "unit": unit, "classification": "synthetic",
               "source": SOURCE, "operatingConditions": CONDITIONS}
        for name, (_field, unit, value) in CONFIG.items()
    }
    return {
        "schema_version": "fan-controller-parity-v2",
        "description": (
            "Deterministic direct controller trace shared by the Python reference model, the "
            "browser port and the ESP32 firmware's C controller, whose behaviour it follows. "
            "Generated by scripts/generate_fan_controller_parity.py. All values are synthetic "
            "software inputs, not measured fan data."
        ),
        "classification": "synthetic",
        "characterization": CHARACTERIZATION,
        "config": config,
        "actions": actions,
        "expected": expected,
    }


def render() -> str:
    return json.dumps(build(), indent=2) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true",
                        help="fail if the committed fixture differs from a fresh build")
    args = parser.parse_args()
    text = render()
    if args.check:
        if FIXTURE.read_text(encoding="utf-8") != text:
            print(f"{FIXTURE.relative_to(ROOT)} is stale; rerun without --check", file=sys.stderr)
            return 1
        print("fixture is current")
        return 0
    FIXTURE.write_text(text, encoding="utf-8")
    print(f"wrote {FIXTURE.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
