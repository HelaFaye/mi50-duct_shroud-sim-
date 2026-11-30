"""Evidence-tagged lumped thermal resistance/capacitance network.

This is a general reduced-order RC network solver. It does not contain MI50
thermal parameters, infer component heat splits, or derive convection from fan
RPM/airflow. Every thermal path and boundary condition is an explicit input.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable

from analysis.fan_array.model import ParameterEvidence

THERMAL_MODEL_FIDELITY = "reduced_order_lumped_thermal_network"
THERMAL_VALIDATION_STATUS = "not_physically_validated"


def _finite(value: object, name: str, *, minimum: float | None = None) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a finite number")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{name} must be a finite number")
    if minimum is not None and number < minimum:
        raise ValueError(f"{name} must be greater than or equal to {minimum:g}")
    return number


def _identifier(value: str, name: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")


def _evidence(record: ParameterEvidence, name: str, unit: str) -> ParameterEvidence:
    if not isinstance(record, ParameterEvidence):
        raise ValueError(f"{name} must be ParameterEvidence")
    if record.unit != unit:
        raise ValueError(f"{name} must use unit {unit!r}")
    return record


@dataclass(frozen=True)
class ThermalNode:
    """One lumped solid/air node with thermal capacitance and initial state."""

    node_id: str
    heat_capacity_j_per_k: ParameterEvidence
    initial_temperature_c: ParameterEvidence
    heat_input_w: ParameterEvidence

    def __post_init__(self) -> None:
        _identifier(self.node_id, "node_id")
        capacity = _evidence(self.heat_capacity_j_per_k, "heat_capacity_j_per_k", "J/K")
        temperature = _evidence(self.initial_temperature_c, "initial_temperature_c", "degC")
        heat = _evidence(self.heat_input_w, "heat_input_w", "W")
        _finite(capacity.value, "heat_capacity_j_per_k", minimum=0.0)
        if capacity.value <= 0.0:
            raise ValueError("heat_capacity_j_per_k must be positive")
        _finite(temperature.value, "initial_temperature_c")
        _finite(heat.value, "heat_input_w")


@dataclass(frozen=True)
class ThermalLink:
    """A symmetric thermal resistance between two modelled nodes."""

    node_a: str
    node_b: str
    resistance_k_per_w: ParameterEvidence

    def __post_init__(self) -> None:
        _identifier(self.node_a, "node_a")
        _identifier(self.node_b, "node_b")
        if self.node_a == self.node_b:
            raise ValueError("thermal link endpoints must be different nodes")
        resistance = _evidence(self.resistance_k_per_w, "resistance_k_per_w", "K/W")
        _finite(resistance.value, "resistance_k_per_w", minimum=0.0)
        if resistance.value <= 0.0:
            raise ValueError("resistance_k_per_w must be positive")


@dataclass(frozen=True)
class ThermalBoundary:
    """A node connected through a resistance to a fixed-temperature reservoir.

    Several links may share a boundary_id (for example, multiple surfaces
    coupled to one well-mixed air node). All links sharing an ID use one
    boundary temperature, updated through set_boundary_temperature().
    """

    node_id: str
    boundary_id: str
    temperature_c: ParameterEvidence
    resistance_k_per_w: ParameterEvidence

    def __post_init__(self) -> None:
        _identifier(self.node_id, "node_id")
        _identifier(self.boundary_id, "boundary_id")
        temperature = _evidence(self.temperature_c, "temperature_c", "degC")
        resistance = _evidence(self.resistance_k_per_w, "resistance_k_per_w", "K/W")
        _finite(temperature.value, "temperature_c")
        _finite(resistance.value, "resistance_k_per_w", minimum=0.0)
        if resistance.value <= 0.0:
            raise ValueError("boundary resistance_k_per_w must be positive")


@dataclass(frozen=True)
class ThermalNodeState:
    node_id: str
    temperature_c: float
    heat_input_w: float
    heat_storage_rate_w: float


@dataclass(frozen=True)
class ThermalInternalHeatFlow:
    node_a: str
    node_b: str
    heat_flow_a_to_b_w: float


@dataclass(frozen=True)
class ThermalBoundaryHeatFlow:
    node_id: str
    boundary_id: str
    heat_rejection_w: float


@dataclass(frozen=True)
class ThermalNetworkOutput:
    time_s: float
    solver_method: str
    node_states: tuple[ThermalNodeState, ...]
    internal_heat_flows: tuple[ThermalInternalHeatFlow, ...]
    boundary_heat_flows: tuple[ThermalBoundaryHeatFlow, ...]
    total_heat_input_w: float
    total_boundary_heat_rejection_w: float
    total_heat_storage_rate_w: float
    energy_balance_residual_w: float
    maximum_node_temperature_c: float
    model_fidelity: str = THERMAL_MODEL_FIDELITY
    physical_validation_status: str = THERMAL_VALIDATION_STATUS


def _solve_linear_system(matrix: list[list[float]], rhs: list[float]) -> list[float]:
    """Solve a dense linear system using Gaussian elimination with pivoting."""
    size = len(rhs)
    if size == 0 or len(matrix) != size or any(len(row) != size for row in matrix):
        raise ValueError("thermal matrix must be non-empty and square")
    a = [list(row) for row in matrix]
    b = list(rhs)
    scale = max((abs(value) for row in a for value in row), default=0.0)
    if not math.isfinite(scale) or scale <= 0.0:
        raise ValueError("thermal network matrix is singular; no fixed-temperature path exists")

    for column in range(size):
        pivot = max(range(column, size), key=lambda row: abs(a[row][column]))
        if abs(a[pivot][column]) <= 1e-14 * scale:
            raise ValueError("thermal network matrix is singular; no fixed-temperature path exists")
        if pivot != column:
            a[column], a[pivot] = a[pivot], a[column]
            b[column], b[pivot] = b[pivot], b[column]
        divisor = a[column][column]
        for row in range(column + 1, size):
            factor = a[row][column] / divisor
            if factor == 0.0:
                continue
            a[row][column] = 0.0
            for item in range(column + 1, size):
                a[row][item] -= factor * a[column][item]
            b[row] -= factor * b[column]

    solution = [0.0] * size
    for row in range(size - 1, -1, -1):
        remainder = b[row] - sum(a[row][column] * solution[column] for column in range(row + 1, size))
        solution[row] = remainder / a[row][row]
        if not math.isfinite(solution[row]):
            raise ValueError("thermal solve produced a non-finite temperature")
    return solution


class ThermalNetworkSimulator:
    """Implicit-Euler transient and linear steady-state thermal network.

    Temperatures are expressed in degrees Celsius; only temperature
    differences enter the resistance equations, so the linear solve is
    independent of the selected absolute temperature scale.
    """

    def __init__(
        self,
        nodes: Iterable[ThermalNode],
        *,
        links: Iterable[ThermalLink] = (),
        boundaries: Iterable[ThermalBoundary] = (),
    ) -> None:
        node_list = tuple(nodes)
        link_list = tuple(links)
        boundary_list = tuple(boundaries)
        if not node_list or any(not isinstance(item, ThermalNode) for item in node_list):
            raise ValueError("thermal network requires at least one ThermalNode")
        if any(not isinstance(item, ThermalLink) for item in link_list):
            raise ValueError("links must contain ThermalLink objects")
        if any(not isinstance(item, ThermalBoundary) for item in boundary_list):
            raise ValueError("boundaries must contain ThermalBoundary objects")
        node_ids = [node.node_id for node in node_list]
        if len(set(node_ids)) != len(node_ids):
            raise ValueError("thermal node IDs must be unique")
        known = set(node_ids)
        for link in link_list:
            if link.node_a not in known or link.node_b not in known:
                raise ValueError("thermal link references an unknown node")
        for boundary in boundary_list:
            if boundary.node_id not in known:
                raise ValueError("thermal boundary references an unknown node")

        boundary_temperatures: dict[str, ParameterEvidence] = {}
        for boundary in boundary_list:
            previous = boundary_temperatures.get(boundary.boundary_id)
            if previous is not None and previous.value != boundary.temperature_c.value:
                raise ValueError(
                    f"boundary {boundary.boundary_id!r} has inconsistent initial temperatures"
                )
            boundary_temperatures[boundary.boundary_id] = boundary.temperature_c

        self.nodes = node_list
        self.links = link_list
        self.boundaries = boundary_list
        self._node_index = {node.node_id: index for index, node in enumerate(node_list)}
        self._initial_temperatures_c = {
            node.node_id: node.initial_temperature_c.value for node in node_list
        }
        self._temperatures_c = dict(self._initial_temperatures_c)
        self._heat_inputs = {node.node_id: node.heat_input_w for node in node_list}
        self._boundary_temperatures = boundary_temperatures
        self._initial_boundary_resistances = tuple(
            boundary.resistance_k_per_w for boundary in boundary_list
        )
        self._boundary_resistances = list(self._initial_boundary_resistances)
        self.time_s = 0.0

    @property
    def temperatures_c(self) -> dict[str, float]:
        return dict(self._temperatures_c)

    def set_heat_input(self, node_id: str, heat_input_w: ParameterEvidence) -> None:
        if node_id not in self._node_index:
            raise KeyError(f"unknown thermal node: {node_id}")
        self._heat_inputs[node_id] = _evidence(heat_input_w, "heat_input_w", "W")
        _finite(heat_input_w.value, "heat_input_w")

    def set_boundary_temperature(self, boundary_id: str, temperature_c: ParameterEvidence) -> None:
        if boundary_id not in self._boundary_temperatures:
            raise KeyError(f"unknown thermal boundary: {boundary_id}")
        record = _evidence(temperature_c, "temperature_c", "degC")
        _finite(record.value, "temperature_c")
        self._boundary_temperatures[boundary_id] = record

    def set_boundary_resistance(
        self,
        boundary_index: int,
        resistance_k_per_w: ParameterEvidence,
    ) -> None:
        """Update one boundary link's resistance without resetting node state."""
        if isinstance(boundary_index, bool) or not isinstance(boundary_index, int):
            raise ValueError("boundary_index must be an integer")
        if boundary_index < 0 or boundary_index >= len(self.boundaries):
            raise IndexError(f"unknown thermal boundary link index: {boundary_index}")
        record = _evidence(resistance_k_per_w, "resistance_k_per_w", "K/W")
        _finite(record.value, "resistance_k_per_w", minimum=0.0)
        if record.value <= 0.0:
            raise ValueError("boundary resistance_k_per_w must be positive")
        self._boundary_resistances[boundary_index] = record

    @property
    def boundary_resistances(self) -> tuple[ParameterEvidence, ...]:
        """Current per-link boundary resistance evidence, in configured order."""
        return tuple(self._boundary_resistances)

    def reset(self) -> None:

        """Restore initial node temperatures, input powers, boundaries, and time."""
        self._temperatures_c = dict(self._initial_temperatures_c)
        self._heat_inputs = {node.node_id: node.heat_input_w for node in self.nodes}
        self._boundary_temperatures = {
            boundary.boundary_id: boundary.temperature_c
            for boundary in self.boundaries
        }
        self._boundary_resistances = list(self._initial_boundary_resistances)
        self.time_s = 0.0

    def _matrix(self, *, duration_s: float | None) -> tuple[list[list[float]], list[float]]:
        count = len(self.nodes)
        matrix = [[0.0] * count for _ in range(count)]
        rhs = [0.0] * count
        transient = duration_s is not None

        for index, node in enumerate(self.nodes):
            if transient:
                storage = node.heat_capacity_j_per_k.value / duration_s
                matrix[index][index] += storage
                rhs[index] += storage * self._temperatures_c[node.node_id]
            rhs[index] += self._heat_inputs[node.node_id].value

        for link in self.links:
            left = self._node_index[link.node_a]
            right = self._node_index[link.node_b]
            conductance = 1.0 / link.resistance_k_per_w.value
            matrix[left][left] += conductance
            matrix[right][right] += conductance
            matrix[left][right] -= conductance
            matrix[right][left] -= conductance

        for boundary_index, boundary in enumerate(self.boundaries):
            index = self._node_index[boundary.node_id]
            conductance = 1.0 / self._boundary_resistances[boundary_index].value
            temperature = self._boundary_temperatures[boundary.boundary_id].value
            matrix[index][index] += conductance
            rhs[index] += conductance * temperature

        return matrix, rhs

    def _steady_state_is_anchored(self) -> None:
        anchored = {boundary.node_id for boundary in self.boundaries}
        changed = True
        while changed:
            changed = False
            for link in self.links:
                if link.node_a in anchored and link.node_b not in anchored:
                    anchored.add(link.node_b)
                    changed = True
                if link.node_b in anchored and link.node_a not in anchored:
                    anchored.add(link.node_a)
                    changed = True
        missing = sorted(set(self._node_index) - anchored)
        if missing:
            raise ValueError(
                "steady-state thermal network has nodes without a fixed-temperature "
                f"boundary path: {', '.join(missing)}"
            )

    def _output(
        self,
        *,
        solver_method: str,
        previous_temperatures_c: dict[str, float],
        duration_s: float | None,
    ) -> ThermalNetworkOutput:
        internal_flows = tuple(
            ThermalInternalHeatFlow(
                node_a=link.node_a,
                node_b=link.node_b,
                heat_flow_a_to_b_w=(
                    self._temperatures_c[link.node_a] - self._temperatures_c[link.node_b]
                ) / link.resistance_k_per_w.value,
            )
            for link in self.links
        )
        boundary_flows = tuple(
            ThermalBoundaryHeatFlow(
                node_id=boundary.node_id,
                boundary_id=boundary.boundary_id,
                heat_rejection_w=(
                    self._temperatures_c[boundary.node_id]
                    - self._boundary_temperatures[boundary.boundary_id].value
                ) / self._boundary_resistances[boundary_index].value,
            )
            for boundary_index, boundary in enumerate(self.boundaries)
        )
        states = tuple(
            ThermalNodeState(
                node_id=node.node_id,
                temperature_c=self._temperatures_c[node.node_id],
                heat_input_w=self._heat_inputs[node.node_id].value,
                heat_storage_rate_w=(
                    node.heat_capacity_j_per_k.value
                    * (self._temperatures_c[node.node_id] - previous_temperatures_c[node.node_id])
                    / duration_s
                    if duration_s is not None else 0.0
                ),
            )
            for node in self.nodes
        )
        total_input = sum(state.heat_input_w for state in states)
        total_boundary = sum(flow.heat_rejection_w for flow in boundary_flows)
        total_storage = sum(state.heat_storage_rate_w for state in states)
        return ThermalNetworkOutput(
            time_s=self.time_s,
            solver_method=solver_method,
            node_states=states,
            internal_heat_flows=internal_flows,
            boundary_heat_flows=boundary_flows,
            total_heat_input_w=total_input,
            total_boundary_heat_rejection_w=total_boundary,
            total_heat_storage_rate_w=total_storage,
            energy_balance_residual_w=total_input - total_boundary - total_storage,
            maximum_node_temperature_c=max(state.temperature_c for state in states),
        )

    def advance(self, duration_s: float) -> ThermalNetworkOutput:
        """Advance with one backward-Euler (implicit Euler) time step."""
        duration = _finite(duration_s, "duration_s", minimum=0.0)
        if duration <= 0.0:
            raise ValueError("duration_s must be positive")
        previous = dict(self._temperatures_c)
        matrix, rhs = self._matrix(duration_s=duration)
        solution = _solve_linear_system(matrix, rhs)
        self._temperatures_c = {
            node.node_id: solution[index] for index, node in enumerate(self.nodes)
        }
        self.time_s += duration
        return self._output(
            solver_method="implicit_euler",
            previous_temperatures_c=previous,
            duration_s=duration,
        )

    def solve_steady_state(self) -> ThermalNetworkOutput:
        """Solve the time-invariant network; every node needs a path to a boundary."""
        self._steady_state_is_anchored()
        matrix, rhs = self._matrix(duration_s=None)
        solution = _solve_linear_system(matrix, rhs)
        previous = dict(self._temperatures_c)
        self._temperatures_c = {
            node.node_id: solution[index] for index, node in enumerate(self.nodes)
        }
        return self._output(
            solver_method="steady_state_linear",
            previous_temperatures_c=previous,
            duration_s=None,
        )
