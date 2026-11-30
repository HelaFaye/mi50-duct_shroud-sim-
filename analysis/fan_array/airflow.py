"""Quasi-steady common-plenum airflow coupling for a fan array.

This is a reduced-order model, not a duct-network solver. Each fan retains its
own P-Q curve and operating RPM. Curves at a different RPM are derived only
through the explicitly named fan-affinity-law model. All fan outlets and
inlets are assumed to share one static-pressure node; stopped/faulted fans,
reverse flow, branch losses, leakage, and fan interaction are unsupported.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable

from analysis.fan_operating_point import FanCurve, SystemCurve, validate_curve
from .model import FanFault, FanSnapshot, ParameterEvidence

FAN_SPEED_SCALING_MODEL = "fan_affinity_laws_v1"
FAN_FLOW_MODEL = "common_plenum_parallel_fans"
AIRFLOW_MODEL_FIDELITY = "reduced_order_common_plenum_affinity_law"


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


@dataclass(frozen=True)
class FanArrayAirflowInput:
    """One fan's fixed-speed P-Q curve and current operating-speed evidence.

    The reference P-Q curve is transformed with the fan affinity laws:
    Q scales linearly with RPM and static pressure scales with RPM squared.
    This is an explicit reduced-order similarity assumption, not a measured
    curve at the operating RPM.
    """

    fan_id: str
    model_id: str
    fan_curve: FanCurve
    reference_speed_rpm: ParameterEvidence
    operating_speed_rpm: ParameterEvidence

    def __post_init__(self) -> None:
        _non_empty_text(self.fan_id, "fan_id")
        _non_empty_text(self.model_id, "model_id")
        if not isinstance(self.fan_curve, FanCurve):
            raise ValueError("fan_curve must be a FanCurve")
        for name, evidence in (
            ("reference_speed_rpm", self.reference_speed_rpm),
            ("operating_speed_rpm", self.operating_speed_rpm),
        ):
            if not isinstance(evidence, ParameterEvidence):
                raise ValueError(f"{name} must be ParameterEvidence")
            if evidence.unit != "rpm":
                raise ValueError(f"{name} must use unit 'rpm'")
            if evidence.value <= 0.0:
                raise ValueError(f"{name} must be greater than zero")

        # The existing validator preserves the original fan-curve contract.
        # A stricter condition is needed here because pressure inversion must
        # be single-valued; pressure plateaus are therefore rejected.
        validate_curve(self.fan_curve.points, label=f"fan curve for {self.fan_id}")
        for left, right in zip(self.fan_curve.points, self.fan_curve.points[1:]):
            if right[1] >= left[1]:
                raise ValueError(
                    f"fan curve for {self.fan_id} must have strictly decreasing "
                    "pressure for common-plenum flow inversion"
                )
        object.__setattr__(
            self,
            "fan_curve",
            FanCurve(points=tuple(self.fan_curve.points), source=self.fan_curve.source),
        )

    @classmethod
    def from_snapshot(
        cls,
        snapshot: FanSnapshot,
        fan_curve: FanCurve,
        reference_speed_rpm: ParameterEvidence,
        operating_speed_rpm: ParameterEvidence,
    ) -> "FanArrayAirflowInput":
        """Bind airflow inputs to a fan snapshot without inventing evidence.

        The caller supplies provenance for the snapshot RPM, and the numeric
        value must match the snapshot exactly within a small floating tolerance.
        """
        if not isinstance(snapshot, FanSnapshot):
            raise ValueError("snapshot must be a FanSnapshot")
        if snapshot.fault is not FanFault.NONE:
            raise ValueError(
                f"fan {snapshot.fan_id} has fault {snapshot.fault.value}; "
                "faulted-fan airflow is not modelled"
            )
        if snapshot.rpm <= 0.0:
            raise ValueError(f"fan {snapshot.fan_id} must have positive RPM")
        if not isinstance(operating_speed_rpm, ParameterEvidence):
            raise ValueError("operating_speed_rpm must be ParameterEvidence")
        if not math.isclose(
            operating_speed_rpm.value, snapshot.rpm, rel_tol=0.0, abs_tol=1e-9
        ):
            raise ValueError(
                f"operating_speed_rpm evidence ({operating_speed_rpm.value:g}) "
                f"does not match fan snapshot RPM ({snapshot.rpm:g})"
            )
        return cls(
            fan_id=snapshot.fan_id,
            model_id=snapshot.model_id,
            fan_curve=fan_curve,
            reference_speed_rpm=reference_speed_rpm,
            operating_speed_rpm=operating_speed_rpm,
        )

    @property
    def speed_ratio(self) -> float:
        return self.operating_speed_rpm.value / self.reference_speed_rpm.value

    def speed_scaled_curve_points(self) -> tuple[tuple[float, float], ...]:
        """Return speed-scaled flow in CFM and pressure in mmH2O."""
        ratio = self.speed_ratio
        return tuple(
            (flow_cfm * ratio, pressure_mmh2o * ratio * ratio)
            for flow_cfm, pressure_mmh2o in self.fan_curve.points
        )


@dataclass(frozen=True)
class FanAirflowContribution:
    """One fan's solved flow and the evidence used to derive its curve."""

    fan_id: str
    model_id: str
    fan_curve_source: str
    reference_speed_rpm: ParameterEvidence
    operating_speed_rpm: ParameterEvidence
    speed_ratio: float
    flow_cfm: float


@dataclass(frozen=True)
class FanArrayAirflowOperatingPoint:
    """Quasi-steady common-plenum fan-array/system operating point."""

    fans: tuple[FanAirflowContribution, ...]
    total_flow_cfm: float
    common_static_pressure_mmh2o: float
    system_pressure_drop_mmh2o: float
    pressure_residual_mmh2o: float
    system_model: str
    system_curve_source: str
    fan_flow_model: str = FAN_FLOW_MODEL
    speed_scaling_model: str = FAN_SPEED_SCALING_MODEL
    model_fidelity: str = AIRFLOW_MODEL_FIDELITY


def _validate_system_curve(curve: SystemCurve) -> None:
    if not isinstance(curve, SystemCurve):
        raise ValueError("system_curve must be a SystemCurve")
    points = tuple(curve.points)
    if len(points) < 2:
        raise ValueError("system curve requires at least two points")
    for index, (flow, pressure) in enumerate(points):
        _finite_number(flow, f"system curve flow point {index}", minimum=0.0)
        _finite_number(pressure, f"system curve pressure point {index}", minimum=0.0)
        if index == 0:
            if abs(flow) > 1e-9 or abs(pressure) > 1e-6:
                raise ValueError("system curve must begin at (0 CFM, 0 mmH2O)")
        else:
            previous_flow, previous_pressure = points[index - 1]
            if flow <= previous_flow:
                raise ValueError("system-curve flow values must be strictly increasing")
            if pressure < previous_pressure - 1e-6:
                raise ValueError("system-curve pressure must be non-decreasing")
    if points[-1][1] <= 0.0:
        raise ValueError("system curve must contain a positive pressure drop")


def _flow_at_pressure(
    points: tuple[tuple[float, float], ...],
    pressure_mmh2o: float,
) -> float:
    """Invert one strictly decreasing fan curve at a shared static pressure."""
    shutoff = points[0][1]
    if pressure_mmh2o < 0.0:
        raise ValueError("common static pressure must be non-negative")
    if pressure_mmh2o > shutoff + 1e-10 * max(1.0, shutoff):
        raise ValueError("common pressure exceeds a fan's shutoff pressure")
    if pressure_mmh2o >= shutoff:
        return 0.0
    if pressure_mmh2o == 0.0:
        return points[-1][0]

    for (flow0, pressure0), (flow1, pressure1) in zip(points, points[1:]):
        if pressure0 >= pressure_mmh2o >= pressure1:
            fraction = (pressure0 - pressure_mmh2o) / (pressure0 - pressure1)
            return flow0 + fraction * (flow1 - flow0)
    raise RuntimeError("could not invert fan curve inside its supplied pressure range")


def solve_fan_array_airflow(
    fans: Iterable[FanArrayAirflowInput],
    *,
    system_curve: SystemCurve | None = None,
    system_pressure_mmh2o: float | None = None,
    system_reference_flow_cfm: float | None = None,
) -> FanArrayAirflowOperatingPoint:
    """Solve individual fan flows against one common system pressure.

    Fans are assumed to connect to common inlet and discharge plenums with no
    individual branch losses. At a trial common pressure, each fan's own
    speed-scaled P-Q curve is inverted to obtain that fan's flow. Individual
    flows are summed and compared with the system pressure curve.

    Supply a tabulated SystemCurve or both values defining the quadratic
    screening approximation. Curve extrapolation and reverse-flow operation
    are rejected. A stopped or faulted fan is rejected because passive
    blockage and reverse-flow behavior are not represented.
    """
    fan_list = tuple(fans)
    if not fan_list:
        raise ValueError("at least one fan input is required")
    if any(not isinstance(fan, FanArrayAirflowInput) for fan in fan_list):
        raise ValueError("fans must contain FanArrayAirflowInput objects")
    fan_ids = [fan.fan_id for fan in fan_list]
    if len(set(fan_ids)) != len(fan_ids):
        raise ValueError("fan_id values must be unique within an array")

    if system_curve is not None:
        if system_pressure_mmh2o is not None or system_reference_flow_cfm is not None:
            raise ValueError("provide a system_curve or quadratic reference values, not both")
        _validate_system_curve(system_curve)
        system_model = "tabulated_system_curve"
        system_source = system_curve.source

        def system_pressure_at(total_flow_cfm: float) -> float:
            return system_curve.pressure_at(total_flow_cfm)
    else:
        if system_pressure_mmh2o is None or system_reference_flow_cfm is None:
            raise ValueError("provide system_curve or both quadratic reference values")
        reference_pressure = _finite_number(
            system_pressure_mmh2o, "system_pressure_mmh2o", minimum=0.0
        )
        reference_flow = _finite_number(
            system_reference_flow_cfm, "system_reference_flow_cfm", minimum=0.0
        )
        if reference_pressure <= 0.0 or reference_flow <= 0.0:
            raise ValueError("quadratic reference pressure and flow must be positive")
        resistance_k = reference_pressure / (reference_flow * reference_flow)
        if not math.isfinite(resistance_k) or resistance_k <= 0.0:
            raise ValueError("quadratic system resistance must be finite and positive")
        system_model = "quadratic_screening_approximation"
        system_source = "user-supplied quadratic reference point"

        def system_pressure_at(total_flow_cfm: float) -> float:
            return resistance_k * total_flow_cfm * total_flow_cfm

    scaled_curves = tuple(fan.speed_scaled_curve_points() for fan in fan_list)
    max_common_pressure = min(points[0][1] for points in scaled_curves)
    if max_common_pressure <= 0.0:
        raise RuntimeError("fan array has no positive common shutoff-pressure range")

    def total_flow_at_pressure(pressure_mmh2o: float) -> float:
        return sum(_flow_at_pressure(points, pressure_mmh2o) for points in scaled_curves)

    def residual(pressure_mmh2o: float) -> float:
        total_flow = total_flow_at_pressure(pressure_mmh2o)
        return pressure_mmh2o - system_pressure_at(total_flow)

    low = 0.0
    high = max_common_pressure
    flow_at_zero_pressure = total_flow_at_pressure(low)

    if system_curve is not None and flow_at_zero_pressure > system_curve.max_flow_cfm:
        high_flow = total_flow_at_pressure(high)
        flow_tolerance = 1e-10 * max(1.0, system_curve.max_flow_cfm)
        if high_flow > system_curve.max_flow_cfm + flow_tolerance:
            raise RuntimeError(
                "system curve does not cover any forward-flow point for this fan array; "
                "extrapolation is disabled"
            )
        # Locate the first pressure at which aggregate flow is inside the
        # supplied system-curve domain. The endpoint is selected from the side
        # whose flow is not greater than the measured/tabulated maximum.
        bracket_low = low
        bracket_high = high
        for _ in range(120):
            midpoint = (bracket_low + bracket_high) * 0.5
            if total_flow_at_pressure(midpoint) > system_curve.max_flow_cfm:
                bracket_low = midpoint
            else:
                bracket_high = midpoint
            if bracket_high - bracket_low <= 1e-12 * max(1.0, bracket_high):
                break
        low = bracket_high

    residual_low = residual(low)
    residual_high = residual(high)
    pressure_tolerance = 1e-10 * max(1.0, max_common_pressure)
    if residual_low > pressure_tolerance:
        raise RuntimeError(
            "system curve range is too short for the fan array operating point; "
            "higher-flow system data are required and extrapolation is disabled"
        )
    if residual_high < -pressure_tolerance:
        raise RuntimeError(
            "operating point would require pressure above the minimum fan shutoff; "
            "reverse-flow and inactive-fan behavior are not modelled"
        )

    if abs(residual_low) <= pressure_tolerance:
        pressure = low
    elif abs(residual_high) <= pressure_tolerance:
        pressure = high
    else:
        bracket_low = low
        bracket_high = high
        for _ in range(120):
            midpoint = (bracket_low + bracket_high) * 0.5
            if residual(midpoint) > 0.0:
                bracket_high = midpoint
            else:
                bracket_low = midpoint
            if bracket_high - bracket_low <= 1e-10 * max(1.0, bracket_high):
                break
        pressure = (bracket_low + bracket_high) * 0.5

    per_fan_flows = tuple(
        _flow_at_pressure(points, pressure) for points in scaled_curves
    )
    total_flow = sum(per_fan_flows)
    system_pressure = system_pressure_at(total_flow)
    contributions = tuple(
        FanAirflowContribution(
            fan_id=fan.fan_id,
            model_id=fan.model_id,
            fan_curve_source=fan.fan_curve.source,
            reference_speed_rpm=fan.reference_speed_rpm,
            operating_speed_rpm=fan.operating_speed_rpm,
            speed_ratio=fan.speed_ratio,
            flow_cfm=flow,
        )
        for fan, flow in zip(fan_list, per_fan_flows)
    )
    return FanArrayAirflowOperatingPoint(
        fans=contributions,
        total_flow_cfm=total_flow,
        common_static_pressure_mmh2o=pressure,
        system_pressure_drop_mmh2o=system_pressure,
        pressure_residual_mmh2o=pressure - system_pressure,
        system_model=system_model,
        system_curve_source=system_source,
    )
