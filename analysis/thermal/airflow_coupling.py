"""Data-driven common-plenum airflow to thermal-boundary coupling.

The module never derives convection from CFM. A caller supplies a calibrated
effective thermal-boundary resistance versus total-airflow curve. The
common-plenum solver provides a reduced-order airflow result, which is
interpolated only inside the supplied calibration domain. No extrapolation or
uncertainty propagation is performed.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable

from analysis.fan_array.airflow import FanArrayAirflowOperatingPoint
from analysis.fan_array.model import EvidenceClass, ParameterEvidence
from .model import ThermalNetworkSimulator

AIRFLOW_THERMAL_COUPLING_FIDELITY = "user_calibrated_airflow_thermal_resistance_map"
AIRFLOW_THERMAL_PHYSICAL_VALIDATION_STATUS = "not_physically_validated"
AIRFLOW_THERMAL_UNCERTAINTY_STATUS = "not_propagated"


def _finite(value: object, name: str, *, minimum: float | None = None) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a finite number")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{name} must be a finite number")
    if minimum is not None and number < minimum:
        raise ValueError(f"{name} must be greater than or equal to {minimum:g}")
    return number


def _text(value: str, name: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")


def _evidence(record: ParameterEvidence, name: str, unit: str) -> ParameterEvidence:
    if not isinstance(record, ParameterEvidence):
        raise ValueError(f"{name} must be ParameterEvidence")
    if record.unit != unit:
        raise ValueError(f"{name} must use unit {unit!r}")
    return record


@dataclass(frozen=True)
class AirflowThermalResistancePoint:
    """One calibrated total-airflow/effective-boundary-resistance pair."""

    flow_cfm: ParameterEvidence
    resistance_k_per_w: ParameterEvidence

    def __post_init__(self) -> None:
        flow = _evidence(self.flow_cfm, "flow_cfm", "CFM")
        resistance = _evidence(self.resistance_k_per_w, "resistance_k_per_w", "K/W")
        _finite(flow.value, "flow_cfm", minimum=0.0)
        _finite(resistance.value, "resistance_k_per_w", minimum=0.0)
        if resistance.value <= 0.0:
            raise ValueError("resistance_k_per_w must be positive")


@dataclass(frozen=True)
class AirflowThermalResistanceCurve:
    """A user-calibrated boundary resistance map indexed by total fan-array flow."""

    curve_id: str
    source: str
    calibration_conditions: str
    points: tuple[AirflowThermalResistancePoint, ...]

    def __post_init__(self) -> None:
        _text(self.curve_id, "curve_id")
        _text(self.source, "source")
        _text(self.calibration_conditions, "calibration_conditions")
        points = tuple(self.points)
        if len(points) < 2 or any(
            not isinstance(point, AirflowThermalResistancePoint) for point in points
        ):
            raise ValueError("airflow thermal resistance curve requires at least two valid points")
        flows = [point.flow_cfm.value for point in points]
        if any(right <= left for left, right in zip(flows, flows[1:])):
            raise ValueError("airflow calibration flow values must be strictly increasing")
        object.__setattr__(self, "points", points)


@dataclass(frozen=True)
class AirflowThermalResistanceApplication:
    """Evidence and interpolation metadata for one updated thermal boundary."""

    boundary_index: int
    node_id: str
    boundary_id: str
    airflow_cfm: ParameterEvidence
    resistance_k_per_w: ParameterEvidence
    lower_calibration_flow_cfm: float
    upper_calibration_flow_cfm: float
    interpolation_fraction: float
    curve_id: str
    curve_source: str
    model_fidelity: str = AIRFLOW_THERMAL_COUPLING_FIDELITY
    physical_validation_status: str = AIRFLOW_THERMAL_PHYSICAL_VALIDATION_STATUS
    uncertainty_propagation: str = AIRFLOW_THERMAL_UNCERTAINTY_STATUS


def airflow_evidence_from_operating_point(
    operating_point: FanArrayAirflowOperatingPoint,
) -> ParameterEvidence:
    """Create explicitly derived total-flow evidence from a common-plenum result."""
    if not isinstance(operating_point, FanArrayAirflowOperatingPoint):
        raise ValueError("operating_point must be a FanArrayAirflowOperatingPoint")
    flow = _finite(operating_point.total_flow_cfm, "total_flow_cfm", minimum=0.0)
    fan_sources = "; ".join(
        f"{fan.fan_id}={fan.model_id} [{fan.fan_curve_source}]"
        for fan in operating_point.fans
    )
    source = (
        "analysis.fan_array.airflow.solve_fan_array_airflow output; "
        f"fidelity={operating_point.model_fidelity}; "
        f"system={operating_point.system_model}; "
        f"system_source={operating_point.system_curve_source}; fans={fan_sources}"
    )
    conditions = (
        "Derived quasi-steady common-plenum total airflow; "
        f"speed_scaling={operating_point.speed_scaling_model}; "
        f"fan_flow_model={operating_point.fan_flow_model}; "
        "not a direct airflow measurement and not physically validated"
    )
    return ParameterEvidence(
        value=flow,
        unit="CFM",
        classification=EvidenceClass.DERIVED,
        source=source,
        operating_conditions=conditions,
    )


def _interpolate_resistance(
    curve: AirflowThermalResistanceCurve,
    flow: ParameterEvidence,
) -> tuple[ParameterEvidence, float, float, float]:
    record = _evidence(flow, "airflow", "CFM")
    value = _finite(record.value, "airflow.value", minimum=0.0)
    points = curve.points
    minimum = points[0].flow_cfm.value
    maximum = points[-1].flow_cfm.value
    tolerance = 1e-12 * max(1.0, abs(minimum), abs(maximum))
    if value < minimum - tolerance or value > maximum + tolerance:
        raise ValueError(
            f"airflow {value:g} CFM is outside calibration range "
            f"{minimum:g} to {maximum:g} CFM; extrapolation is disabled"
        )

    bounded = min(max(value, minimum), maximum)
    for point in points:
        if abs(bounded - point.flow_cfm.value) <= tolerance:
            return (
                point.resistance_k_per_w,
                point.flow_cfm.value,
                point.flow_cfm.value,
                0.0,
            )

    for left, right in zip(points, points[1:]):
        flow0 = left.flow_cfm.value
        flow1 = right.flow_cfm.value
        if flow0 < bounded < flow1:
            fraction = (bounded - flow0) / (flow1 - flow0)
            resistance0 = left.resistance_k_per_w.value
            resistance1 = right.resistance_k_per_w.value
            resistance_value = resistance0 + fraction * (resistance1 - resistance0)
            derived = ParameterEvidence(
                value=resistance_value,
                unit="K/W",
                classification=EvidenceClass.DERIVED,
                source=(
                    f"Linear interpolation of airflow thermal resistance curve "
                    f"{curve.curve_id!r} from {left.resistance_k_per_w.source!r} "
                    f"and {right.resistance_k_per_w.source!r}"
                ),
                operating_conditions=(
                    f"Total airflow {bounded:g} CFM; interpolation fraction {fraction:.12g} "
                    f"between {flow0:g} and {flow1:g} CFM; {curve.calibration_conditions}; "
                    f"flow evidence: {record.source}. Standard uncertainty is not propagated."
                ),
            )
            return derived, flow0, flow1, fraction

    raise RuntimeError("could not bracket airflow inside the calibrated thermal-resistance map")


def apply_airflow_thermal_resistance_curve(
    simulator: ThermalNetworkSimulator,
    *,
    boundary_index: int,
    operating_point: FanArrayAirflowOperatingPoint,
    curve: AirflowThermalResistanceCurve,
) -> AirflowThermalResistanceApplication:
    """Apply a calibrated Rth-vs-CFM map to one thermal boundary link.

    The common-plenum flow is marked as derived evidence. A map must cover the
    solved flow; outside its domain the operation fails rather than
    extrapolating. The active boundary resistance changes without resetting
    any thermal node temperatures.
    """
    if not isinstance(simulator, ThermalNetworkSimulator):
        raise ValueError("simulator must be a ThermalNetworkSimulator")
    if not isinstance(curve, AirflowThermalResistanceCurve):
        raise ValueError("curve must be an AirflowThermalResistanceCurve")
    if isinstance(boundary_index, bool) or not isinstance(boundary_index, int):
        raise ValueError("boundary_index must be an integer")
    if boundary_index < 0 or boundary_index >= len(simulator.boundaries):
        raise IndexError(f"unknown thermal boundary link index: {boundary_index}")

    flow_evidence = airflow_evidence_from_operating_point(operating_point)
    resistance, lower_flow, upper_flow, fraction = _interpolate_resistance(
        curve, flow_evidence
    )
    simulator.set_boundary_resistance(boundary_index, resistance)
    boundary = simulator.boundaries[boundary_index]
    return AirflowThermalResistanceApplication(
        boundary_index=boundary_index,
        node_id=boundary.node_id,
        boundary_id=boundary.boundary_id,
        airflow_cfm=flow_evidence,
        resistance_k_per_w=resistance,
        lower_calibration_flow_cfm=lower_flow,
        upper_calibration_flow_cfm=upper_flow,
        interpolation_fraction=fraction,
        curve_id=curve.curve_id,
        curve_source=curve.source,
    )
