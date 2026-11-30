"""Hardware-independent fan-array simulation primitives."""

from .airflow import (
    FanArrayAirflowInput,
    FanArrayAirflowOperatingPoint,
    FanAirflowContribution,
    solve_fan_array_airflow,
)
from .controller import (
    ControllerOutput,
    ControllerStatus,
    FanArrayControlSimulator,
    FanRpmController,
    RpmControllerConfig,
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
    "ControllerOutput",
    "ControllerStatus",
    "FanArrayControlSimulator",
    "FanRpmController",
    "RpmControllerConfig",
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
