"""Reduced-order thermal network primitives for the MI50 cooling simulator."""

from .airflow_coupling import (
    AIRFLOW_THERMAL_COUPLING_FIDELITY,
    AIRFLOW_THERMAL_PHYSICAL_VALIDATION_STATUS,
    AIRFLOW_THERMAL_UNCERTAINTY_STATUS,
    AirflowThermalResistanceApplication,
    AirflowThermalResistanceCurve,
    AirflowThermalResistancePoint,
    airflow_evidence_from_operating_point,
    apply_airflow_thermal_resistance_curve,
)
from .model import (
    THERMAL_MODEL_FIDELITY,
    THERMAL_VALIDATION_STATUS,
    ThermalBoundary,
    ThermalBoundaryHeatFlow,
    ThermalInternalHeatFlow,
    ThermalLink,
    ThermalNetworkOutput,
    ThermalNetworkSimulator,
    ThermalNode,
    ThermalNodeState,
)

__all__ = [
    "AIRFLOW_THERMAL_COUPLING_FIDELITY",
    "AIRFLOW_THERMAL_PHYSICAL_VALIDATION_STATUS",
    "AIRFLOW_THERMAL_UNCERTAINTY_STATUS",
    "AirflowThermalResistanceApplication",
    "AirflowThermalResistanceCurve",
    "AirflowThermalResistancePoint",
    "airflow_evidence_from_operating_point",
    "apply_airflow_thermal_resistance_curve",
    "THERMAL_MODEL_FIDELITY",
    "THERMAL_VALIDATION_STATUS",
    "ThermalBoundary",
    "ThermalBoundaryHeatFlow",
    "ThermalInternalHeatFlow",
    "ThermalLink",
    "ThermalNetworkOutput",
    "ThermalNetworkSimulator",
    "ThermalNode",
    "ThermalNodeState",
]
