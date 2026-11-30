"""Deterministic reduced-order dynamics for independently modelled fans.

This module deliberately does not infer transient behavior from static P-Q
curves. Speed/PWM points and response time constants are explicit inputs with
provenance records. The initial implementation is a first-order speed plant,
not a validated motor-electromechanical model.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass
from enum import Enum
from typing import Iterable

_TWO_PI = 2.0 * math.pi
_RPM_TO_RAD_S = _TWO_PI / 60.0


def _finite_number(value: object, name: str, *, minimum: float | None = None) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a finite number")
    parsed = float(value)
    if not math.isfinite(parsed):
        raise ValueError(f"{name} must be a finite number")
    if minimum is not None and parsed < minimum:
        raise ValueError(f"{name} must be greater than or equal to {minimum:g}")
    return parsed


def _non_empty_text(value: str, name: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")


class EvidenceClass(str, Enum):
    """Classification for numerical model inputs."""

    MANUFACTURER = "manufacturer"
    MEASURED = "measured"
    DERIVED = "derived"
    HYPOTHETICAL = "hypothetical"
    SYNTHETIC = "synthetic"


@dataclass(frozen=True)
class ParameterEvidence:
    """A numeric value together with units and provenance metadata.

    ``standard_uncertainty`` is optional and is never inferred. It is expressed
    in the same unit as ``value`` when supplied.
    """

    value: float
    unit: str
    classification: EvidenceClass | str
    source: str
    operating_conditions: str
    standard_uncertainty: float | None = None

    def __post_init__(self) -> None:
        _finite_number(self.value, "evidence value")
        _non_empty_text(self.unit, "evidence unit")
        _non_empty_text(self.source, "evidence source")
        _non_empty_text(self.operating_conditions, "operating_conditions")
        try:
            classification = EvidenceClass(self.classification)
        except (TypeError, ValueError) as exc:
            raise ValueError("classification must be manufacturer, measured, derived, hypothetical, or synthetic") from exc
        object.__setattr__(self, "classification", classification)
        if self.standard_uncertainty is not None:
            uncertainty = _finite_number(self.standard_uncertainty, "standard_uncertainty", minimum=0.0)
            object.__setattr__(self, "standard_uncertainty", uncertainty)


@dataclass(frozen=True)
class FanSpeedPoint:
    """One RPM-versus-command point with evidence attached to its RPM value."""

    pwm_percent: float
    rpm: ParameterEvidence

    def __post_init__(self) -> None:
        pwm = _finite_number(self.pwm_percent, "pwm_percent", minimum=0.0)
        if pwm > 100.0:
            raise ValueError("pwm_percent must be between 0 and 100")
        if not isinstance(self.rpm, ParameterEvidence) or self.rpm.unit != "rpm":
            raise ValueError("rpm must be ParameterEvidence with unit 'rpm'")
        if self.rpm.value < 0.0:
            raise ValueError("RPM values must be non-negative")
        object.__setattr__(self, "pwm_percent", pwm)


@dataclass(frozen=True)
class FanCharacterization:
    """Static characterization plus explicitly supplied dynamic parameters.

    ``rpm_pwm_points`` must cover the full [0, 100]% command interval. This
    avoids silently extrapolating the command-to-speed mapping.
    """

    model_id: str
    blade_count: int
    tach_pulses_per_revolution: int
    rpm_pwm_points: tuple[FanSpeedPoint, ...]
    minimum_stable_rpm: ParameterEvidence
    start_pwm_percent: ParameterEvidence
    minimum_running_pwm_percent: ParameterEvidence
    rise_time_constant_s: ParameterEvidence
    fall_time_constant_s: ParameterEvidence

    def __post_init__(self) -> None:
        _non_empty_text(self.model_id, "model_id")
        if isinstance(self.blade_count, bool) or not isinstance(self.blade_count, int) or self.blade_count < 1:
            raise ValueError("blade_count must be a positive integer")
        if (
            isinstance(self.tach_pulses_per_revolution, bool)
            or not isinstance(self.tach_pulses_per_revolution, int)
            or self.tach_pulses_per_revolution < 1
        ):
            raise ValueError("tach_pulses_per_revolution must be a positive integer")
        points = tuple(self.rpm_pwm_points)
        if len(points) < 2 or any(not isinstance(point, FanSpeedPoint) for point in points):
            raise ValueError("rpm_pwm_points must contain at least two FanSpeedPoint records")
        if points[0].pwm_percent != 0.0 or points[-1].pwm_percent != 100.0:
            raise ValueError("rpm_pwm_points must include exact 0% and 100% endpoints; extrapolation is disabled")
        for left, right in zip(points, points[1:]):
            if right.pwm_percent <= left.pwm_percent:
                raise ValueError("rpm_pwm_points PWM coordinates must be strictly increasing")
            if right.rpm.value < left.rpm.value:
                raise ValueError("rpm_pwm_points RPM values must be non-decreasing")
        if points[0].rpm.value != 0.0 or points[-1].rpm.value <= 0.0:
            raise ValueError("rpm_pwm_points must start at 0 RPM and end above 0 RPM")
        object.__setattr__(self, "rpm_pwm_points", points)

        for field_name, evidence, unit in (
            ("minimum_stable_rpm", self.minimum_stable_rpm, "rpm"),
            ("start_pwm_percent", self.start_pwm_percent, "%"),
            ("minimum_running_pwm_percent", self.minimum_running_pwm_percent, "%"),
            ("rise_time_constant_s", self.rise_time_constant_s, "s"),
            ("fall_time_constant_s", self.fall_time_constant_s, "s"),
        ):
            if not isinstance(evidence, ParameterEvidence) or evidence.unit != unit:
                raise ValueError(f"{field_name} must be ParameterEvidence with unit {unit!r}")
        if self.minimum_stable_rpm.value <= 0.0:
            raise ValueError("minimum_stable_rpm must be positive")
        if self.minimum_stable_rpm.value > points[-1].rpm.value:
            raise ValueError("minimum_stable_rpm cannot exceed the 100% RPM point")
        if self.start_pwm_percent.value < self.minimum_running_pwm_percent.value:
            raise ValueError("start_pwm_percent must be greater than or equal to minimum_running_pwm_percent")
        if not 0.0 <= self.minimum_running_pwm_percent.value <= 100.0:
            raise ValueError("minimum_running_pwm_percent must be between 0 and 100")
        if not 0.0 <= self.start_pwm_percent.value <= 100.0:
            raise ValueError("start_pwm_percent must be between 0 and 100")
        if self.rise_time_constant_s.value <= 0.0 or self.fall_time_constant_s.value <= 0.0:
            raise ValueError("rise_time_constant_s and fall_time_constant_s must be positive")

    @property
    def maximum_rpm(self) -> float:
        return self.rpm_pwm_points[-1].rpm.value

    def target_rpm_at_pwm(self, pwm_percent: float) -> float:
        """Interpolate the supplied RPM/PWM table without extrapolation."""
        pwm = _finite_number(pwm_percent, "pwm_percent", minimum=0.0)
        if pwm > 100.0:
            raise ValueError("pwm_percent must be between 0 and 100")
        for point in self.rpm_pwm_points:
            if pwm == point.pwm_percent:
                return point.rpm.value
        for left, right in zip(self.rpm_pwm_points, self.rpm_pwm_points[1:]):
            if left.pwm_percent < pwm < right.pwm_percent:
                fraction = (pwm - left.pwm_percent) / (right.pwm_percent - left.pwm_percent)
                return left.rpm.value + (right.rpm.value - left.rpm.value) * fraction
        raise RuntimeError("could not locate PWM inside the characterized [0, 100]% range")


@dataclass(frozen=True)
class TachometerConfig:
    """Tachometer observation model, separate from rotor dynamics."""

    enabled: bool = True
    drop_probability: float = 0.0
    timestamp_jitter_std_s: float = 0.0
    random_seed: int = 0
    phase_offset_rad: float = 0.0

    def __post_init__(self) -> None:
        if not isinstance(self.enabled, bool):
            raise ValueError("tachometer enabled must be a boolean")
        drop = _finite_number(self.drop_probability, "drop_probability", minimum=0.0)
        if drop > 1.0:
            raise ValueError("drop_probability must not exceed 1")
        jitter = _finite_number(self.timestamp_jitter_std_s, "timestamp_jitter_std_s", minimum=0.0)
        phase = _finite_number(self.phase_offset_rad, "phase_offset_rad")
        if isinstance(self.random_seed, bool) or not isinstance(self.random_seed, int):
            raise ValueError("random_seed must be an integer")
        object.__setattr__(self, "drop_probability", drop)
        object.__setattr__(self, "timestamp_jitter_std_s", jitter)
        object.__setattr__(self, "phase_offset_rad", phase % _TWO_PI)


class FanFault(str, Enum):
    NONE = "none"
    STALLED = "stalled"
    DISCONNECTED = "disconnected"


@dataclass(frozen=True)
class TachometerEdge:
    """One observed tach edge, retaining the physical and reported times."""

    fan_id: str
    edge_index: int
    time_s: float
    observed_time_s: float
    rotor_angle_rad: float


@dataclass(frozen=True)
class FanSnapshot:
    fan_id: str
    model_id: str
    commanded_pwm_percent: float
    target_rpm: float
    rpm: float
    rotor_angle_rad: float
    rotor_phase_rad: float
    angular_velocity_rad_s: float
    fault: FanFault
    tachometer_available: bool
    dropped_tach_edges: int


class FanInstance:
    """One independently advancing fan instance with event-driven tach edges."""

    def __init__(
        self,
        fan_id: str,
        characterization: FanCharacterization,
        *,
        tachometer: TachometerConfig | None = None,
        initial_rotor_angle_rad: float = 0.0,
    ) -> None:
        _non_empty_text(fan_id, "fan_id")
        if not isinstance(characterization, FanCharacterization):
            raise ValueError("characterization must be a FanCharacterization")
        angle = _finite_number(initial_rotor_angle_rad, "initial_rotor_angle_rad") % _TWO_PI
        self.fan_id = fan_id
        self.characterization = characterization
        self.tachometer = tachometer or TachometerConfig()
        if not isinstance(self.tachometer, TachometerConfig):
            raise ValueError("tachometer must be TachometerConfig")
        self.commanded_pwm_percent = 0.0
        self.rpm = 0.0
        self.rotor_angle_rad = angle
        self.time_s = 0.0
        self.fault = FanFault.NONE
        self.tachometer_available = self.tachometer.enabled
        self.dropped_tach_edges = 0
        self._rng = random.Random(self.tachometer.random_seed)
        self._last_observed_time_s = -math.inf
        period = _TWO_PI / self.characterization.tach_pulses_per_revolution
        self._tach_phase_offset_rad = self.tachometer.phase_offset_rad % period
        self._next_edge_index = math.floor(
            (self.rotor_angle_rad - self._tach_phase_offset_rad) / period
        ) + 1

    def command_pwm(self, pwm_percent: float) -> None:
        pwm = _finite_number(pwm_percent, "pwm_percent", minimum=0.0)
        if pwm > 100.0:
            raise ValueError("pwm_percent must be between 0 and 100")
        self.commanded_pwm_percent = pwm

    def inject_fault(self, fault: FanFault | str) -> None:
        try:
            selected = FanFault(fault)
        except (TypeError, ValueError) as exc:
            raise ValueError("fault must be none, stalled, or disconnected") from exc
        self.fault = selected
        if selected is FanFault.STALLED:
            self.rpm = 0.0

    def set_tachometer_available(self, available: bool) -> None:
        if not isinstance(available, bool):
            raise ValueError("available must be a boolean")
        self.tachometer_available = available

    def _target_rpm(self) -> float:
        if self.fault is not FanFault.NONE:
            return 0.0
        minimum_run = self.characterization.minimum_running_pwm_percent.value
        start = self.characterization.start_pwm_percent.value
        is_spinning = self.rpm > 0.0
        if (not is_spinning and self.commanded_pwm_percent < start) or (
            is_spinning and self.commanded_pwm_percent < minimum_run
        ):
            return 0.0
        mapped = self.characterization.target_rpm_at_pwm(self.commanded_pwm_percent)
        if mapped <= 0.0:
            return 0.0
        return max(mapped, self.characterization.minimum_stable_rpm.value)

    def snapshot(self) -> FanSnapshot:
        target = self._target_rpm()
        return FanSnapshot(
            fan_id=self.fan_id,
            model_id=self.characterization.model_id,
            commanded_pwm_percent=self.commanded_pwm_percent,
            target_rpm=target,
            rpm=self.rpm,
            rotor_angle_rad=self.rotor_angle_rad,
            rotor_phase_rad=self.rotor_angle_rad % _TWO_PI,
            angular_velocity_rad_s=self.rpm * _RPM_TO_RAD_S,
            fault=self.fault,
            tachometer_available=self.tachometer_available,
            dropped_tach_edges=self.dropped_tach_edges,
        )

    @staticmethod
    def _speed_after(rpm_start: float, target_rpm: float, tau_s: float, elapsed_s: float) -> float:
        return target_rpm + (rpm_start - target_rpm) * math.exp(-elapsed_s / tau_s)

    @staticmethod
    def _angle_delta(rpm_start: float, target_rpm: float, tau_s: float, elapsed_s: float) -> float:
        integral_rpm_seconds = (
            target_rpm * elapsed_s
            + (rpm_start - target_rpm) * tau_s * (1.0 - math.exp(-elapsed_s / tau_s))
        )
        return integral_rpm_seconds * _RPM_TO_RAD_S

    def _make_observation(self, edge_index: int, physical_time_s: float, angle_rad: float) -> TachometerEdge | None:
        if not self.tachometer_available or self._rng.random() < self.tachometer.drop_probability:
            self.dropped_tach_edges += 1
            return None
        jitter = 0.0
        if self.tachometer.timestamp_jitter_std_s > 0.0:
            jitter = self._rng.gauss(0.0, self.tachometer.timestamp_jitter_std_s)
        observed = max(0.0, physical_time_s + jitter)
        if observed < self._last_observed_time_s:
            observed = self._last_observed_time_s
        self._last_observed_time_s = observed
        return TachometerEdge(
            fan_id=self.fan_id,
            edge_index=edge_index,
            time_s=physical_time_s,
            observed_time_s=observed,
            rotor_angle_rad=angle_rad % _TWO_PI,
        )

    def advance_to(self, target_time_s: float) -> tuple[TachometerEdge, ...]:
        """Advance to an absolute virtual time and return tach observations.

        Speed follows an exact first-order response over each constant-command
        interval. Rotor angle is the analytic integral of that speed response.
        Each tach edge is located inside the interval by deterministic bisection;
        it is not synthesized from a fixed-rate software tick.
        """
        target_time = _finite_number(target_time_s, "target_time_s")
        if target_time < 0.0:
            raise ValueError("simulation time cannot be negative")
        if target_time < self.time_s:
            raise ValueError("simulation time cannot move backwards")
        elapsed = target_time - self.time_s
        if elapsed == 0.0:
            return ()

        rpm_start = self.rpm
        angle_start = self.rotor_angle_rad
        if self.fault is FanFault.STALLED:
            self.rpm = 0.0
            self.time_s = target_time
            return ()

        target_rpm = self._target_rpm()
        tau = (
            self.characterization.rise_time_constant_s.value
            if target_rpm > rpm_start
            else self.characterization.fall_time_constant_s.value
        )
        active_elapsed = elapsed
        rpm_end = self._speed_after(rpm_start, target_rpm, tau, elapsed)
        stop_threshold = self.characterization.minimum_stable_rpm.value
        if target_rpm == 0.0 and rpm_start <= stop_threshold:
            active_elapsed = 0.0
            rpm_end = 0.0
        elif target_rpm == 0.0 and rpm_end <= stop_threshold:
            active_elapsed = tau * math.log(rpm_start / stop_threshold)
            active_elapsed = min(max(active_elapsed, 0.0), elapsed)
            rpm_end = 0.0

        angle_delta = self._angle_delta(rpm_start, target_rpm, tau, active_elapsed)
        angle_end = angle_start + angle_delta
        observations: list[TachometerEdge] = []
        if angle_delta > 0.0:
            period = _TWO_PI / self.characterization.tach_pulses_per_revolution
            while True:
                edge_angle = self._tach_phase_offset_rad + self._next_edge_index * period
                if edge_angle > angle_end + 1e-12:
                    break
                low = 0.0
                high = active_elapsed
                for _ in range(64):
                    middle = (low + high) * 0.5
                    angle_middle = angle_start + self._angle_delta(
                        rpm_start, target_rpm, tau, middle
                    )
                    if angle_middle < edge_angle:
                        low = middle
                    else:
                        high = middle
                edge_elapsed = (low + high) * 0.5
                physical_time = self.time_s + edge_elapsed
                observation = self._make_observation(
                    self._next_edge_index,
                    physical_time,
                    edge_angle,
                )
                if observation is not None:
                    observations.append(observation)
                self._next_edge_index += 1

        self.rotor_angle_rad = angle_end
        self.rpm = rpm_end
        self.time_s = target_time
        return tuple(observations)

    def advance(self, duration_s: float) -> tuple[TachometerEdge, ...]:
        """Advance by a non-negative duration and return tach observations."""
        duration = _finite_number(duration_s, "duration_s", minimum=0.0)
        return self.advance_to(self.time_s + duration)


class FanArraySimulator:
    """Deterministic virtual-time coordinator for independently configured fans."""

    def __init__(self, fans: Iterable[FanInstance]) -> None:
        fan_list = tuple(fans)
        if not fan_list:
            raise ValueError("at least one fan instance is required")
        if any(not isinstance(fan, FanInstance) for fan in fan_list):
            raise ValueError("fans must contain FanInstance objects")
        ids = [fan.fan_id for fan in fan_list]
        if len(set(ids)) != len(ids):
            raise ValueError("fan_id values must be unique within an array")
        if any(fan.time_s != fan_list[0].time_s for fan in fan_list):
            raise ValueError("all fan instances must begin at the same simulation time")
        self.fans = {fan.fan_id: fan for fan in fan_list}
        self.time_s = fan_list[0].time_s

    def command_pwm(self, fan_id: str, pwm_percent: float) -> None:
        try:
            fan = self.fans[fan_id]
        except KeyError as exc:
            raise KeyError(f"unknown fan_id: {fan_id}") from exc
        fan.command_pwm(pwm_percent)

    def inject_fault(self, fan_id: str, fault: FanFault | str) -> None:
        try:
            fan = self.fans[fan_id]
        except KeyError as exc:
            raise KeyError(f"unknown fan_id: {fan_id}") from exc
        fan.inject_fault(fault)

    def set_tachometer_available(self, fan_id: str, available: bool) -> None:
        try:
            fan = self.fans[fan_id]
        except KeyError as exc:
            raise KeyError(f"unknown fan_id: {fan_id}") from exc
        fan.set_tachometer_available(available)

    def advance(self, duration_s: float) -> tuple[TachometerEdge, ...]:
        duration = _finite_number(duration_s, "duration_s", minimum=0.0)
        return self.advance_to(self.time_s + duration)

    def advance_to(self, target_time_s: float) -> tuple[TachometerEdge, ...]:
        target_time = _finite_number(target_time_s, "target_time_s")
        if target_time < 0.0:
            raise ValueError("simulation time cannot be negative")
        if target_time < self.time_s:
            raise ValueError("simulation time cannot move backwards")
        if target_time == self.time_s:
            return ()
        events: list[tuple[int, TachometerEdge]] = []
        for order, fan in enumerate(self.fans.values()):
            events.extend((order, event) for event in fan.advance_to(target_time))
        events.sort(key=lambda item: (item[1].time_s, item[0], item[1].edge_index))
        self.time_s = target_time
        return tuple(event for _, event in events)

    def snapshots(self) -> tuple[FanSnapshot, ...]:
        return tuple(fan.snapshot() for fan in self.fans.values())

    def snapshot(self, fan_id: str) -> FanSnapshot:
        try:
            return self.fans[fan_id].snapshot()
        except KeyError as exc:
            raise KeyError(f"unknown fan_id: {fan_id}") from exc
