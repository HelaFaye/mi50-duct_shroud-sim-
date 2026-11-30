"""Hardware-independent fan-array simulation primitives."""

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
