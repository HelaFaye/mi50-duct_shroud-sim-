"""Event-driven virtual RPM controllers for the fan-array plant.

The controller loop has a configurable scheduling interval, but RPM feedback
is estimated only from timestamped tachometer edges. The controller never
assumes that one RPM observation exists per loop tick.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from enum import Enum
from typing import Iterable, Mapping

from analysis.fan_operating_point import FanCurve, SystemCurve

from .airflow import (
    FanArrayAirflowInput,
    FanArrayAirflowOperatingPoint,
    solve_fan_array_airflow,
)
from .model import (
    FanArraySimulator,
    FanCharacterization,
    FanInstance,
    EvidenceClass,
    FanSnapshot,
    ParameterEvidence,
    TachometerEdge,
)

_EPS = 1e-12

# Highest commanded duty, matching the ESP32 firmware (fan_controller.h,
# FAN_CONTROLLER_HW_DUTY_MAX_BP = 9999 bp): the LEDC duty register cannot hold
# 100% at 10-bit resolution. Startup, feed-forward and fail-safe duties and the
# PI output are all limited to it.
MAX_COMMAND_PWM_PERCENT = 99.99

# Tach intervals at or above the qualification RPM needed before startup or
# recovery completes (firmware: stable_tach_intervals >= 2).
QUALIFYING_TACH_INTERVALS = 2


def _finite(value: object, name: str, *, minimum: float | None = None) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a finite number")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{name} must be a finite number")
    if minimum is not None and number < minimum:
        raise ValueError(f"{name} must be greater than or equal to {minimum:g}")
    return number


class ControllerStatus(str, Enum):
    OFF = "off"
    STARTING = "starting"
    RUNNING = "running"
    RECOVERING = "recovering"
    TACH_TIMEOUT = "tach_timeout"
    WATCHDOG = "watchdog"


@dataclass(frozen=True)
class RpmControllerConfig:
    """PI/PID and startup configuration for one fan.

    Gains use normalized RPM error: (setpoint - measured RPM) / fan maximum
    RPM. Kp is PWM percentage per unit normalized error, Ki is PWM percentage
    per normalized-error second, and Kd is PWM percentage-seconds per unit
    normalized-error rate. A zero Kd gives PI control, which is what the ESP32
    firmware implements; the firmware parity fixture uses Kd = 0.
    """

    target_rpm: float
    feed_forward_pwm_percent: float
    parameter_evidence: tuple[tuple[str, ParameterEvidence], ...]
    kp_percent: float = 40.0
    ki_percent_per_s: float = 20.0
    kd_percent_s: float = 0.0
    update_interval_s: float = 0.05
    startup_delay_s: float = 0.0
    startup_pwm_percent: float = MAX_COMMAND_PWM_PERCENT
    startup_hold_s: float = 0.2
    startup_timeout_s: float = 2.0
    minimum_feedback_rpm: float | None = None
    tach_timeout_s: float = 0.25
    watchdog_timeout_s: float = 0.5
    recovery_hold_s: float = 0.1
    integral_limit_percent: float = 100.0
    max_pwm_slew_rate_percent_s: float | None = 100.0
    fail_safe_pwm_percent: float = MAX_COMMAND_PWM_PERCENT

    def __post_init__(self) -> None:
        for name in (
            "target_rpm",
            "feed_forward_pwm_percent",
            "kp_percent",
            "ki_percent_per_s",
            "kd_percent_s",
            "update_interval_s",
            "startup_delay_s",
            "startup_pwm_percent",
            "startup_hold_s",
            "startup_timeout_s",
            "tach_timeout_s",
            "watchdog_timeout_s",
            "recovery_hold_s",
            "integral_limit_percent",
            "fail_safe_pwm_percent",
        ):
            minimum = 0.0
            value = _finite(getattr(self, name), name, minimum=minimum)
            object.__setattr__(self, name, value)

        if self.minimum_feedback_rpm is not None:
            value = _finite(self.minimum_feedback_rpm, "minimum_feedback_rpm", minimum=0.0)
            object.__setattr__(self, "minimum_feedback_rpm", value)

        if self.max_pwm_slew_rate_percent_s is not None:
            value = _finite(
                self.max_pwm_slew_rate_percent_s,
                "max_pwm_slew_rate_percent_s",
                minimum=0.0,
            )
            if value <= 0.0:
                raise ValueError("max_pwm_slew_rate_percent_s must be positive when supplied")
            object.__setattr__(self, "max_pwm_slew_rate_percent_s", value)

        for name in ("feed_forward_pwm_percent", "startup_pwm_percent", "fail_safe_pwm_percent"):
            if getattr(self, name) > MAX_COMMAND_PWM_PERCENT:
                raise ValueError(
                    f"{name} must be between 0 and {MAX_COMMAND_PWM_PERCENT:g} "
                    "(the firmware's highest LEDC duty)"
                )
        if self.update_interval_s <= 0.0:
            raise ValueError("update_interval_s must be positive")
        if self.startup_timeout_s <= 0.0:
            raise ValueError("startup_timeout_s must be positive")
        if self.startup_timeout_s < self.startup_hold_s:
            raise ValueError("startup_timeout_s must be greater than or equal to startup_hold_s")
        if self.tach_timeout_s <= 0.0:
            raise ValueError("tach_timeout_s must be positive")
        if self.watchdog_timeout_s <= self.update_interval_s:
            raise ValueError("watchdog_timeout_s must exceed update_interval_s")

        expected_evidence = {
            "target_rpm": ("rpm", self.target_rpm),
            "feed_forward_pwm_percent": ("%", self.feed_forward_pwm_percent),
            "kp_percent": ("PWM_percent_per_full_scale_error", self.kp_percent),
            "ki_percent_per_s": ("PWM_percent_per_full_scale_error_s", self.ki_percent_per_s),
            "kd_percent_s": ("PWM_percent_s_per_full_scale_error_rate", self.kd_percent_s),
            "update_interval_s": ("s", self.update_interval_s),
            "startup_delay_s": ("s", self.startup_delay_s),
            "startup_pwm_percent": ("%", self.startup_pwm_percent),
            "startup_hold_s": ("s", self.startup_hold_s),
            "startup_timeout_s": ("s", self.startup_timeout_s),
            "tach_timeout_s": ("s", self.tach_timeout_s),
            "watchdog_timeout_s": ("s", self.watchdog_timeout_s),
            "recovery_hold_s": ("s", self.recovery_hold_s),
            "integral_limit_percent": ("%", self.integral_limit_percent),
            "fail_safe_pwm_percent": ("%", self.fail_safe_pwm_percent),
        }
        if self.minimum_feedback_rpm is not None:
            expected_evidence["minimum_feedback_rpm"] = ("rpm", self.minimum_feedback_rpm)
        if self.max_pwm_slew_rate_percent_s is not None:
            expected_evidence["max_pwm_slew_rate_percent_s"] = (
                "%/s", self.max_pwm_slew_rate_percent_s
            )
        evidence_items = tuple(self.parameter_evidence)
        supplied: dict[str, ParameterEvidence] = {}
        for item in evidence_items:
            if (
                not isinstance(item, tuple)
                or len(item) != 2
                or not isinstance(item[0], str)
                or not isinstance(item[1], ParameterEvidence)
            ):
                raise ValueError("parameter_evidence must contain (parameter_name, ParameterEvidence) pairs")
            name, record = item
            if name in supplied:
                raise ValueError(f"duplicate controller parameter evidence: {name}")
            supplied[name] = record
        if set(supplied) != set(expected_evidence):
            missing = sorted(set(expected_evidence) - set(supplied))
            extra = sorted(set(supplied) - set(expected_evidence))
            raise ValueError(
                f"controller parameter evidence must cover all configured numeric inputs; "
                f"missing={missing}, extra={extra}"
            )
        for name, (unit, value) in expected_evidence.items():
            record = supplied[name]
            if record.unit != unit or record.value != value:
                raise ValueError(
                    f"controller parameter evidence for {name} must match value {value:g} {unit}"
                )
        object.__setattr__(self, "parameter_evidence", evidence_items)


@dataclass(frozen=True)
class ControllerOutput:
    fan_id: str
    time_s: float
    status: ControllerStatus
    target_rpm: float
    measured_rpm: float | None
    rpm_error: float | None
    commanded_pwm_percent: float
    integral_percent: float
    output_saturated: bool
    last_tach_edge_time_s: float | None
    tach_edge_count: int
    model_fidelity: str = "virtual_controller_simulation"


class FanRpmController:
    """One fan's discrete PI/PID loop with event-derived RPM feedback."""

    def __init__(
        self,
        fan_id: str,
        characterization: FanCharacterization,
        config: RpmControllerConfig,
        *,
        initial_time_s: float = 0.0,
    ) -> None:
        if not isinstance(fan_id, str) or not fan_id.strip():
            raise ValueError("fan_id must be a non-empty string")
        if not isinstance(characterization, FanCharacterization):
            raise ValueError("characterization must be FanCharacterization")
        if not isinstance(config, RpmControllerConfig):
            raise ValueError("config must be RpmControllerConfig")
        initial_time = _finite(initial_time_s, "initial_time_s", minimum=0.0)
        self.fan_id = fan_id
        self.characterization = characterization
        self.config = config
        self.target_rpm = config.target_rpm
        self._target_evidence = dict(config.parameter_evidence)["target_rpm"]
        self._validate_target(self.target_rpm)
        if config.startup_pwm_percent < characterization.start_pwm_percent.value:
            raise ValueError("startup_pwm_percent must meet or exceed the fan start PWM characterization")
        if config.minimum_feedback_rpm is not None and config.minimum_feedback_rpm > characterization.maximum_rpm:
            raise ValueError("minimum_feedback_rpm cannot exceed maximum characterized RPM")
        if config.fail_safe_pwm_percent < characterization.minimum_running_pwm_percent.value:
            raise ValueError("fail_safe_pwm_percent must be at least the minimum running PWM")
        self._origin_time_s = initial_time
        self._activation_time_s = initial_time + config.startup_delay_s
        self._last_update_time_s = initial_time
        self._last_edge: TachometerEdge | None = None
        self._last_tach_edge_time_s: float | None = None
        self._measured_rpm: float | None = None
        self._previous_normalized_measurement: float | None = None
        self._integral_percent = 0.0
        self._output_pwm_percent = 0.0
        self._status = ControllerStatus.OFF
        self._spinup_detected_time_s: float | None = None
        self._stable_tach_intervals = 0
        self._recovery_started_time_s: float | None = None
        self._watchdog_latched = False
        self._edge_observations = 0
        self._rejected_edge_observations = 0
        self._output_saturated = False

    def _validate_target(self, target_rpm: float) -> float:
        target = _finite(target_rpm, "target_rpm", minimum=0.0)
        if target > self.characterization.maximum_rpm:
            raise ValueError("target_rpm cannot exceed maximum characterized RPM")
        if 0.0 < target < self.characterization.minimum_stable_rpm.value:
            raise ValueError("positive target_rpm must be at least the minimum stable RPM")
        return target

    @property
    def status(self) -> ControllerStatus:
        return self._status

    @property
    def measured_rpm(self) -> float | None:
        return self._measured_rpm

    @property
    def commanded_pwm_percent(self) -> float:
        return self._output_pwm_percent

    @property
    def edge_observations(self) -> int:
        return self._edge_observations

    @property
    def rejected_edge_observations(self) -> int:
        return self._rejected_edge_observations

    def observe_tach_edge(self, edge: TachometerEdge) -> bool:
        """Consume one timestamped tach edge; return False for stale/duplicate edges.

        RPM uses the observed timestamp and edge-index difference. If one or
        more pulses were dropped, the count difference accounts for them.
        """
        if not isinstance(edge, TachometerEdge):
            raise ValueError("edge must be a TachometerEdge")
        if edge.fan_id != self.fan_id:
            raise ValueError("tachometer edge fan_id does not match this controller")
        observed_time = _finite(edge.observed_time_s, "observed_time_s", minimum=0.0)
        _finite(edge.time_s, "time_s", minimum=0.0)
        if isinstance(edge.edge_index, bool) or not isinstance(edge.edge_index, int):
            raise ValueError("tachometer edge_index must be an integer")

        if self._status is ControllerStatus.TACH_TIMEOUT:
            self._last_edge = edge
            self._last_tach_edge_time_s = observed_time
            self._measured_rpm = None
            self._spinup_detected_time_s = None
            self._stable_tach_intervals = 0
            self._recovery_started_time_s = observed_time
            self._status = ControllerStatus.RECOVERING
            self._edge_observations += 1
            return True

        previous = self._last_edge
        if previous is None:
            self._last_edge = edge
            self._last_tach_edge_time_s = observed_time
            self._edge_observations += 1
            return True

        if edge.edge_index <= previous.edge_index:
            self._rejected_edge_observations += 1
            return False
        elapsed = observed_time - previous.observed_time_s
        if elapsed <= 0.0:
            self._rejected_edge_observations += 1
            return False

        pulse_count = edge.edge_index - previous.edge_index
        pulses_per_revolution = self.characterization.tach_pulses_per_revolution
        estimated_rpm = 60.0 * pulse_count / (pulses_per_revolution * elapsed)
        if not math.isfinite(estimated_rpm) or estimated_rpm < 0.0:
            self._rejected_edge_observations += 1
            return False

        self._last_edge = edge
        self._last_tach_edge_time_s = observed_time
        self._measured_rpm = estimated_rpm
        self._edge_observations += 1
        # Startup and recovery qualification count consecutive intervals at or
        # above the threshold; one below it restarts the count (firmware
        # fan_controller_observe_tach_edge).
        if self._status in (ControllerStatus.STARTING, ControllerStatus.RECOVERING):
            if estimated_rpm >= self._minimum_feedback_rpm():
                if self._spinup_detected_time_s is None:
                    self._spinup_detected_time_s = observed_time
                    self._stable_tach_intervals = 1
                else:
                    self._stable_tach_intervals += 1
            else:
                self._spinup_detected_time_s = None
                self._stable_tach_intervals = 0
        return True

    def _minimum_feedback_rpm(self) -> float:
        configured = self.config.minimum_feedback_rpm
        return (
            self.characterization.minimum_stable_rpm.value
            if configured is None
            else configured
        )

    def set_target_rpm(
        self,
        target_rpm: float,
        *,
        time_s: float,
        evidence: ParameterEvidence,
    ) -> None:
        """Change the setpoint with matching provenance (firmware fan_controller_set_target).

        A change between two nonzero targets is bumpless: state, PWM, integral,
        tach baseline and startup qualification are kept, and the PI loop moves
        to the new target. A latched watchdog is a local fault: the setpoint is
        stored, but the latch and fail-safe output stay. Only a change from or
        to zero restarts the startup sequence.
        """
        now = _finite(time_s, "time_s", minimum=0.0)
        if now < self._last_update_time_s:
            raise ValueError("controller time cannot move backwards")
        target = self._validate_target(target_rpm)
        if not isinstance(evidence, ParameterEvidence) or evidence.unit != "rpm" or evidence.value != target:
            raise ValueError("setpoint evidence must match target_rpm and use unit 'rpm'")
        previous_target = self.target_rpm
        self._target_evidence = evidence
        self.target_rpm = target
        if self._watchdog_latched:
            return
        if previous_target != 0.0 and target != 0.0:
            return
        self._restart(now)

    def _restart(self, now: float) -> None:
        """Run a fresh startup sequence (firmware restart_controller)."""
        self._origin_time_s = now
        self._activation_time_s = now + self.config.startup_delay_s
        self._last_update_time_s = now
        self._last_edge = None
        self._last_tach_edge_time_s = None
        self._measured_rpm = None
        self._previous_normalized_measurement = None
        self._integral_percent = 0.0
        self._output_pwm_percent = 0.0
        self._status = ControllerStatus.OFF
        self._spinup_detected_time_s = None
        self._stable_tach_intervals = 0
        self._recovery_started_time_s = None
        self._output_saturated = False

    def reset(self, *, time_s: float) -> bool:
        """Local recovery from a latched watchdog (firmware fan_controller_clear_watchdog).

        Clears the latch and restarts the startup sequence; returns True. With
        no latch set it does nothing and returns False. A tach timeout is not
        cleared here: it recovers on tach edges.
        """
        now = _finite(time_s, "time_s", minimum=0.0)
        if now < self._last_update_time_s:
            raise ValueError("controller time cannot move backwards")
        if not self._watchdog_latched:
            return False
        self._watchdog_latched = False
        self._restart(now)
        return True

    def _output(self, now: float) -> ControllerOutput:
        # The firmware reports the RPM error whenever a measurement is valid,
        # in every state (fill_output).
        error = None if self._measured_rpm is None else self.target_rpm - self._measured_rpm
        return ControllerOutput(
            fan_id=self.fan_id,
            time_s=now,
            status=self._status,
            target_rpm=self.target_rpm,
            measured_rpm=self._measured_rpm,
            rpm_error=error,
            commanded_pwm_percent=self._output_pwm_percent,
            integral_percent=self._integral_percent,
            output_saturated=self._output_saturated,
            last_tach_edge_time_s=self._last_tach_edge_time_s,
            tach_edge_count=self._edge_observations,
        )

    def _set_fail_safe(self, status: ControllerStatus, now: float) -> ControllerOutput:
        self._status = status
        self._output_pwm_percent = self.config.fail_safe_pwm_percent
        self._output_saturated = False
        return self._output(now)

    def _run_pid(self, now: float, elapsed_s: float) -> ControllerOutput:
        assert self._measured_rpm is not None
        max_rpm = self.characterization.maximum_rpm
        normalized_measurement = self._measured_rpm / max_rpm
        normalized_error = (self.target_rpm - self._measured_rpm) / max_rpm
        derivative_measurement = 0.0
        if self._previous_normalized_measurement is not None and elapsed_s > 0.0:
            derivative_measurement = (
                normalized_measurement - self._previous_normalized_measurement
            ) / elapsed_s

        minimum_pwm = self.characterization.minimum_running_pwm_percent.value
        delta_integral = self.config.ki_percent_per_s * normalized_error * elapsed_s
        proposed_integral = max(
            -self.config.integral_limit_percent,
            min(self.config.integral_limit_percent, self._integral_percent + delta_integral),
        )

        def raw_output(integral: float) -> float:
            return (
                self.config.feed_forward_pwm_percent
                + self.config.kp_percent * normalized_error
                + integral
                - self.config.kd_percent_s * derivative_measurement
            )

        raw = raw_output(proposed_integral)
        pushes_high = raw > MAX_COMMAND_PWM_PERCENT and normalized_error > 0.0
        pushes_low = raw < minimum_pwm and normalized_error < 0.0
        if pushes_high or pushes_low:
            proposed_integral = self._integral_percent
            raw = raw_output(proposed_integral)

        self._integral_percent = proposed_integral
        limited = min(MAX_COMMAND_PWM_PERCENT, max(minimum_pwm, raw))
        if self.config.max_pwm_slew_rate_percent_s is not None and elapsed_s > 0.0:
            max_change = self.config.max_pwm_slew_rate_percent_s * elapsed_s
            limited = min(
                self._output_pwm_percent + max_change,
                max(self._output_pwm_percent - max_change, limited),
            )

        self._output_saturated = raw < minimum_pwm or raw > MAX_COMMAND_PWM_PERCENT
        self._output_pwm_percent = limited
        self._previous_normalized_measurement = normalized_measurement
        return self._output(now)

    def step(self, time_s: float) -> ControllerOutput:
        """Run one scheduled control update (firmware fan_controller_step).

        Uses the latest tach-derived RPM; never interpolates tach samples.
        """
        now = _finite(time_s, "time_s", minimum=0.0)
        if now < self._last_update_time_s:
            raise ValueError("controller time cannot move backwards")
        elapsed = now - self._last_update_time_s
        self._last_update_time_s = now

        if self._watchdog_latched:
            return self._set_fail_safe(ControllerStatus.WATCHDOG, now)
        if elapsed > self.config.watchdog_timeout_s:
            self._watchdog_latched = True
            return self._set_fail_safe(ControllerStatus.WATCHDOG, now)

        if self.target_rpm == 0.0:
            self._status = ControllerStatus.OFF
            self._output_pwm_percent = 0.0
            self._integral_percent = 0.0
            self._measured_rpm = None
            self._output_saturated = False
            return self._output(now)

        if now + _EPS < self._activation_time_s:
            # A staggered start is genuinely off until its activation deadline.
            self._status = ControllerStatus.OFF
            self._output_pwm_percent = 0.0
            self._output_saturated = False
            return self._output(now)

        if self._status is ControllerStatus.OFF:
            self._status = ControllerStatus.STARTING
            self._spinup_detected_time_s = None

        if self._status is ControllerStatus.TACH_TIMEOUT:
            return self._set_fail_safe(ControllerStatus.TACH_TIMEOUT, now)

        if self._status in (ControllerStatus.STARTING, ControllerStatus.RECOVERING):
            recovering = self._status is ControllerStatus.RECOVERING
            hold_s = self.config.recovery_hold_s if recovering else self.config.startup_hold_s
            qualified = (
                self._measured_rpm is not None
                and self._measured_rpm >= self._minimum_feedback_rpm()
                and self._spinup_detected_time_s is not None
                and self._stable_tach_intervals >= QUALIFYING_TACH_INTERVALS
                and now - self._spinup_detected_time_s + _EPS >= hold_s
            )
            # Firmware: in recovery the tach watch starts at the first edge;
            # in startup, once spin-up has been detected.
            tach_watched = (
                self._last_tach_edge_time_s is not None
                if recovering
                else self._spinup_detected_time_s is not None
            )
            if (
                tach_watched
                and self._last_tach_edge_time_s is not None
                and now - self._last_tach_edge_time_s > self.config.tach_timeout_s
            ):
                return self._set_fail_safe(ControllerStatus.TACH_TIMEOUT, now)
            if qualified:
                self._status = ControllerStatus.RUNNING
                self._integral_percent = 0.0
                self._previous_normalized_measurement = None
            else:
                started_s = (
                    self._recovery_started_time_s if recovering else self._activation_time_s
                )
                assert started_s is not None
                if now - started_s > self.config.startup_timeout_s:
                    return self._set_fail_safe(ControllerStatus.TACH_TIMEOUT, now)
                self._output_pwm_percent = self.config.startup_pwm_percent
                self._output_saturated = False
                return self._output(now)

        if self._status is ControllerStatus.RUNNING:
            if (
                self._measured_rpm is None
                or self._last_tach_edge_time_s is None
                or now - self._last_tach_edge_time_s > self.config.tach_timeout_s
            ):
                return self._set_fail_safe(ControllerStatus.TACH_TIMEOUT, now)
            return self._run_pid(now, elapsed)

        return self._output(now)


class FanArrayControlSimulator:
    """Coordinate independent fan plants and RPM controllers on virtual time.

    Each controller has its own scheduled update interval. The plant is advanced
    to the next controller deadline; all tach edges generated during that plant
    interval are delivered with their physical and observed timestamps before
    the due controller runs. Updates do not create or interpolate tach samples.
    """

    def __init__(
        self,
        plant: FanArraySimulator,
        configurations: dict[str, RpmControllerConfig],
    ) -> None:
        if not isinstance(plant, FanArraySimulator):
            raise ValueError("plant must be a FanArraySimulator")
        if not isinstance(configurations, dict) or set(configurations) != set(plant.fans):
            raise ValueError("controller configurations must contain exactly one entry for every fan_id")
        self.plant = plant
        self.time_s = plant.time_s
        self.controllers: dict[str, FanRpmController] = {}
        self._next_update_s: dict[str, float] = {}
        self._trace: list[ControllerOutput] = []
        self._pending_tach_edges: list[TachometerEdge] = []
        for fan_id, config in configurations.items():
            fan = plant.fans[fan_id]
            controller = FanRpmController(
                fan_id,
                fan.characterization,
                config,
                initial_time_s=self.time_s,
            )
            self.controllers[fan_id] = controller
            self._next_update_s[fan_id] = self.time_s + config.update_interval_s
            fan.command_pwm(0.0)

    @property
    def control_trace(self) -> tuple[ControllerOutput, ...]:
        return tuple(self._trace)

    def _deliver_edges(
        self,
        edges: Iterable[TachometerEdge],
        *,
        available_time_s: float,
    ) -> None:
        # Timestamp jitter may place an observation after the physical event.
        # Do not deliver a future-dated observation before virtual time reaches it.
        self._pending_tach_edges.extend(edges)
        ready = [
            edge for edge in self._pending_tach_edges
            if edge.observed_time_s <= available_time_s + _EPS
        ]
        self._pending_tach_edges = [
            edge for edge in self._pending_tach_edges
            if edge.observed_time_s > available_time_s + _EPS
        ]
        ready.sort(key=lambda edge: (edge.observed_time_s, edge.fan_id, edge.edge_index))
        for edge in ready:
            controller = self.controllers.get(edge.fan_id)
            if controller is not None:
                controller.observe_tach_edge(edge)

    def advance(self, duration_s: float) -> tuple[TachometerEdge, ...]:
        duration = _finite(duration_s, "duration_s", minimum=0.0)
        return self.advance_to(self.time_s + duration)

    def advance_to(self, target_time_s: float) -> tuple[TachometerEdge, ...]:
        target = _finite(target_time_s, "target_time_s", minimum=0.0)
        if target < self.time_s:
            raise ValueError("simulation time cannot move backwards")
        all_edges: list[TachometerEdge] = []

        while self._next_update_s:
            next_tick = min(self._next_update_s.values())
            if next_tick > target + _EPS:
                break
            edges = self.plant.advance_to(next_tick)
            all_edges.extend(edges)
            self._deliver_edges(edges, available_time_s=next_tick)
            self.time_s = next_tick

            due_fans = [
                fan_id for fan_id, due in self._next_update_s.items()
                if abs(due - next_tick) <= _EPS
            ]
            for fan_id in due_fans:
                output = self.controllers[fan_id].step(next_tick)
                self.plant.command_pwm(fan_id, output.commanded_pwm_percent)
                self._trace.append(output)
                self._next_update_s[fan_id] += self.controllers[fan_id].config.update_interval_s

        if target > self.time_s:
            edges = self.plant.advance_to(target)
            all_edges.extend(edges)
            self._deliver_edges(edges, available_time_s=target)
            self.time_s = target
        return tuple(all_edges)

    def set_target_rpm(
        self,
        fan_id: str,
        target_rpm: float,
        *,
        evidence: ParameterEvidence,
    ) -> None:
        if fan_id not in self.controllers:
            raise KeyError(f"unknown fan_id: {fan_id}")
        self.controllers[fan_id].set_target_rpm(
            target_rpm, time_s=self.time_s, evidence=evidence
        )
        self.plant.command_pwm(fan_id, 0.0)

    def inject_fault(self, fan_id: str, fault: str) -> None:
        self.plant.inject_fault(fan_id, fault)

    def set_tachometer_available(self, fan_id: str, available: bool) -> None:
        self.plant.set_tachometer_available(fan_id, available)

    def reset_controller(self, fan_id: str) -> None:
        if fan_id not in self.controllers:
            raise KeyError(f"unknown fan_id: {fan_id}")
        self.controllers[fan_id].reset(time_s=self.time_s)
        self.plant.command_pwm(fan_id, 0.0)

    def solve_airflow(
        self,
        fan_curves: Mapping[str, FanCurve],
        reference_speed_evidence: Mapping[str, ParameterEvidence],
        *,
        system_curve: SystemCurve | None = None,
        system_pressure_mmh2o: float | None = None,
        system_reference_flow_cfm: float | None = None,
    ) -> FanArrayAirflowOperatingPoint:
        """Solve quasi-steady airflow using the current simulated fan RPM states.

        Reference P-Q curves and their stated RPM are caller-supplied. The
        operating RPM evidence is generated from each FanSnapshot and labelled
        derived from the virtual fan plant, never as a physical tach reading.
        The common-plenum solver rejects stopped/faulted fans because passive
        blockage and reverse flow are not modelled.
        """
        if not isinstance(fan_curves, Mapping):
            raise ValueError("fan_curves must be a mapping from fan_id to FanCurve")
        if not isinstance(reference_speed_evidence, Mapping):
            raise ValueError(
                "reference_speed_evidence must be a mapping from fan_id to ParameterEvidence"
            )
        fan_ids = set(self.plant.fans)
        if set(fan_curves) != fan_ids:
            raise ValueError("fan_curves must contain exactly one curve for every fan_id")
        if set(reference_speed_evidence) != fan_ids:
            raise ValueError(
                "reference_speed_evidence must contain exactly one RPM record for every fan_id"
            )
        inputs = []
        for fan_id in self.plant.fans:
            snapshot = self.plant.snapshot(fan_id)
            operating_speed = ParameterEvidence(
                value=snapshot.rpm,
                unit="rpm",
                classification=EvidenceClass.DERIVED,
                source=f"virtual fan plant state: {snapshot.model_id}",
                operating_conditions=(
                    f"fan={fan_id}; virtual_time_s={self.time_s:.9g}; "
                    "RPM is the reduced-order simulated plant state, not a physical tach measurement"
                ),
            )
            inputs.append(FanArrayAirflowInput.from_snapshot(
                snapshot,
                fan_curves[fan_id],
                reference_speed_evidence[fan_id],
                operating_speed,
            ))
        return solve_fan_array_airflow(
            inputs,
            system_curve=system_curve,
            system_pressure_mmh2o=system_pressure_mmh2o,
            system_reference_flow_cfm=system_reference_flow_cfm,
        )

    def controller_output(self, fan_id: str) -> ControllerOutput:
        try:
            controller = self.controllers[fan_id]
        except KeyError as exc:
            raise KeyError(f"unknown fan_id: {fan_id}") from exc
        return controller._output(self.time_s)

    def fan_snapshot(self, fan_id: str) -> FanSnapshot:
        return self.plant.snapshot(fan_id)

    def snapshots(self) -> tuple[tuple[FanSnapshot, ControllerOutput], ...]:
        return tuple(
            (self.plant.snapshot(fan_id), self.controllers[fan_id]._output(self.time_s))
            for fan_id in self.plant.fans
        )
