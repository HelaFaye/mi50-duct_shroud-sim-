"""Hardware-independent fan-array simulation primitives."""

from .airflow import (
    FanArrayAirflowInput,
    FanArrayAirflowOperatingPoint,
    FanAirflowContribution,
    solve_fan_array_airflow,
)
from .model import (
    EvidenceClass,
    FanArraySimulator,
    FanCharacterization,
    FanFault,
    FanInstance,
    FanSnapshot,
    FanSpeedPoint,
    ParameterEvidence,
    TachometerConfig,
    TachometerEdge,
)

__all__ = [
    "FanArrayAirflowInput",
    "FanArrayAirflowOperatingPoint",
    "FanAirflowContribution",
    "solve_fan_array_airflow",
    "EvidenceClass",
    "FanArraySimulator",
    "FanCharacterization",
    "FanFault",
    "FanInstance",
    "FanSnapshot",
    "FanSpeedPoint",
    "ParameterEvidence",
    "TachometerConfig",
    "TachometerEdge",
]
