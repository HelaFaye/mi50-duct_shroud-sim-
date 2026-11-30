// Browser port of the evidence-tagged, reduced-order thermal RC network.
//
// The browser consumes the same snake_case JSON contract as the Python
// reference model. It does not ship an MI50 thermal preset: node capacitances,
// heat inputs, resistances and reservoir temperatures must be supplied with
// provenance. Implicit Euler is used for transient steps.

const MODEL_FIDELITY = 'reduced_order_lumped_thermal_network';
const PHYSICAL_VALIDATION_STATUS = 'not_physically_validated';

function finite(value, name, minimum = null) {
  if (typeof value !== 'number' || !Number.isFinite(value)) {
    throw new TypeError(name + ' must be a finite number');
  }
  if (minimum !== null && value < minimum) {
    throw new RangeError(name + ' must be >= ' + minimum);
  }
  return value;
}

function identifier(value, name) {
  if (typeof value !== 'string' || !value.trim()) {
    throw new TypeError(name + ' must be a non-empty string');
  }
  return value;
}

function evidence(record, name, unit, { positive = false } = {}) {
  if (!record || typeof record !== 'object' || Array.isArray(record)) {
    throw new TypeError(name + ' must be an evidence record');
  }
  finite(record.value, name + '.value');
  if (record.unit !== unit) throw new TypeError(name + ' must use unit ' + unit);
  for (const field of ['classification', 'source', 'operating_conditions']) {
    if (typeof record[field] !== 'string' || !record[field].trim()) {
      throw new TypeError(name + '.' + field + ' must be non-empty');
    }
  }
  if (record.standard_uncertainty !== undefined) {
    finite(record.standard_uncertainty, name + '.standard_uncertainty', 0);
  }
  if (positive && record.value <= 0) throw new RangeError(name + ' must be positive');
  return Object.freeze({ ...record });
}

function solveLinearSystem(matrix, rhs) {
  const size = rhs.length;
  if (!size || matrix.length !== size || matrix.some((row) => row.length !== size)) {
    throw new TypeError('thermal matrix must be non-empty and square');
  }
  const a = matrix.map((row) => [...row]);
  const b = [...rhs];
  const scale = Math.max(0, ...a.flat().map(Math.abs));
  if (!Number.isFinite(scale) || scale <= 0) {
    throw new RangeError('thermal network matrix is singular; no fixed-temperature path exists');
  }
  for (let column = 0; column < size; column += 1) {
    let pivot = column;
    for (let row = column + 1; row < size; row += 1) {
      if (Math.abs(a[row][column]) > Math.abs(a[pivot][column])) pivot = row;
    }
    if (Math.abs(a[pivot][column]) <= 1e-14 * scale) {
      throw new RangeError('thermal network matrix is singular; no fixed-temperature path exists');
    }
    if (pivot !== column) {
      [a[column], a[pivot]] = [a[pivot], a[column]];
      [b[column], b[pivot]] = [b[pivot], b[column]];
    }
    const divisor = a[column][column];
    for (let row = column + 1; row < size; row += 1) {
      const factor = a[row][column] / divisor;
      if (factor === 0) continue;
      a[row][column] = 0;
      for (let item = column + 1; item < size; item += 1) {
        a[row][item] -= factor * a[column][item];
      }
      b[row] -= factor * b[column];
    }
  }
  const solution = Array(size).fill(0);
  for (let row = size - 1; row >= 0; row -= 1) {
    let remainder = b[row];
    for (let column = row + 1; column < size; column += 1) {
      remainder -= a[row][column] * solution[column];
    }
    solution[row] = remainder / a[row][row];
    if (!Number.isFinite(solution[row])) {
      throw new RangeError('thermal solve produced a non-finite temperature');
    }
  }
  return solution;
}

export function createThermalNetwork(config) {
  if (!config || typeof config !== 'object' || Array.isArray(config)) {
    throw new TypeError('thermal network config must be an object');
  }
  if (config.schema_version !== '1.0') throw new TypeError('thermal network schema_version must be 1.0');
  identifier(config.model_id, 'model_id');
  if (!Array.isArray(config.nodes) || config.nodes.length < 1) {
    throw new TypeError('thermal network requires at least one node');
  }
  if (!Array.isArray(config.internal_links) || !Array.isArray(config.boundaries)) {
    throw new TypeError('thermal network internal_links and boundaries must be arrays');
  }

  const nodes = config.nodes.map((node) => {
    identifier(node.node_id, 'node_id');
    const capacity = evidence(node.heat_capacity_j_per_k, node.node_id + '.heat_capacity_j_per_k', 'J/K', { positive: true });
    const initial = evidence(node.initial_temperature_c, node.node_id + '.initial_temperature_c', 'degC');
    const heat = evidence(node.heat_input_w, node.node_id + '.heat_input_w', 'W');
    return {
      node_id: node.node_id,
      heat_capacity_j_per_k: capacity,
      initial_temperature_c: initial,
      heat_input_w: heat,
    };
  });
  const nodeIds = nodes.map((node) => node.node_id);
  if (new Set(nodeIds).size !== nodeIds.length) throw new TypeError('thermal node IDs must be unique');
  const nodeIndex = new Map(nodeIds.map((id, index) => [id, index]));

  const links = config.internal_links.map((link) => {
    identifier(link.node_a, 'node_a');
    identifier(link.node_b, 'node_b');
    if (link.node_a === link.node_b) throw new TypeError('thermal link endpoints must be different nodes');
    if (!nodeIndex.has(link.node_a) || !nodeIndex.has(link.node_b)) {
      throw new TypeError('thermal link references an unknown node');
    }
    return {
      node_a: link.node_a,
      node_b: link.node_b,
      resistance_k_per_w: evidence(link.resistance_k_per_w, 'resistance_k_per_w', 'K/W', { positive: true }),
    };
  });

  const boundaries = config.boundaries.map((boundary) => {
    identifier(boundary.node_id, 'node_id');
    identifier(boundary.boundary_id, 'boundary_id');
    if (!nodeIndex.has(boundary.node_id)) throw new TypeError('thermal boundary references an unknown node');
    return {
      node_id: boundary.node_id,
      boundary_id: boundary.boundary_id,
      temperature_c: evidence(boundary.temperature_c, 'temperature_c', 'degC'),
      resistance_k_per_w: evidence(boundary.resistance_k_per_w, 'resistance_k_per_w', 'K/W', { positive: true }),
    };
  });

  const boundaryTemperatures = new Map();
  for (const boundary of boundaries) {
    const previous = boundaryTemperatures.get(boundary.boundary_id);
    if (previous && previous.value !== boundary.temperature_c.value) {
      throw new TypeError('boundary ' + boundary.boundary_id + ' has inconsistent initial temperatures');
    }
    boundaryTemperatures.set(boundary.boundary_id, boundary.temperature_c);
  }

  return {
    modelId: config.model_id,
    nodes,
    links,
    boundaries,
    nodeIndex,
    initialTemperaturesC: new Map(nodes.map((node) => [node.node_id, node.initial_temperature_c.value])),
    temperaturesC: new Map(nodes.map((node) => [node.node_id, node.initial_temperature_c.value])),
    heatInputsW: new Map(nodes.map((node) => [node.node_id, node.heat_input_w])),
    boundaryTemperatures,
    initialBoundaryResistances: boundaries.map((boundary) => boundary.resistance_k_per_w),
    boundaryResistances: boundaries.map((boundary) => boundary.resistance_k_per_w),
    timeS: 0,
  };
}

export function setThermalHeatInput(network, nodeId, heatInputW) {
  if (!network.nodeIndex.has(nodeId)) throw new Error('unknown thermal node: ' + nodeId);
  network.heatInputsW.set(nodeId, evidence(heatInputW, 'heat_input_w', 'W'));
}

export function setThermalBoundaryTemperature(network, boundaryId, temperatureC) {
  if (!network.boundaryTemperatures.has(boundaryId)) {
    throw new Error('unknown thermal boundary: ' + boundaryId);
  }
  network.boundaryTemperatures.set(
    boundaryId,
    evidence(temperatureC, 'temperature_c', 'degC'),
  );
}

export function setThermalBoundaryResistance(network, boundaryIndex, resistanceKPerW) {
  if (!Number.isInteger(boundaryIndex)) throw new TypeError('boundary_index must be an integer');
  if (boundaryIndex < 0 || boundaryIndex >= network.boundaries.length) {
    throw new RangeError('unknown thermal boundary link index: ' + boundaryIndex);
  }
  const record = evidence(resistanceKPerW, 'resistance_k_per_w', 'K/W', { positive: true });
  network.boundaryResistances[boundaryIndex] = record;
}

export function resetThermalNetwork(network) {
  network.temperaturesC = new Map(network.initialTemperaturesC);
  network.heatInputsW = new Map(network.nodes.map((node) => [node.node_id, node.heat_input_w]));
  network.boundaryTemperatures = new Map();
  for (const boundary of network.boundaries) {
    network.boundaryTemperatures.set(boundary.boundary_id, boundary.temperature_c);
  }
  network.boundaryResistances = [...network.initialBoundaryResistances];
  network.timeS = 0;
}

function assemble(network, durationS = null) {
  const count = network.nodes.length;
  const matrix = Array.from({ length: count }, () => Array(count).fill(0));
  const rhs = Array(count).fill(0);
  const transient = durationS !== null;

  for (let index = 0; index < count; index += 1) {
    const node = network.nodes[index];
    if (transient) {
      const storage = node.heat_capacity_j_per_k.value / durationS;
      matrix[index][index] += storage;
      rhs[index] += storage * network.temperaturesC.get(node.node_id);
    }
    rhs[index] += network.heatInputsW.get(node.node_id).value;
  }

  for (const link of network.links) {
    const left = network.nodeIndex.get(link.node_a);
    const right = network.nodeIndex.get(link.node_b);
    const conductance = 1 / link.resistance_k_per_w.value;
    matrix[left][left] += conductance;
    matrix[right][right] += conductance;
    matrix[left][right] -= conductance;
    matrix[right][left] -= conductance;
  }

  for (let boundaryIndex = 0; boundaryIndex < network.boundaries.length; boundaryIndex += 1) {
    const boundary = network.boundaries[boundaryIndex];
    const index = network.nodeIndex.get(boundary.node_id);
    const conductance = 1 / network.boundaryResistances[boundaryIndex].value;
    const temperature = network.boundaryTemperatures.get(boundary.boundary_id).value;
    matrix[index][index] += conductance;
    rhs[index] += conductance * temperature;
  }
  return { matrix, rhs };
}

function requireSteadyAnchors(network) {
  const anchored = new Set(network.boundaries.map((boundary) => boundary.node_id));
  let changed = true;
  while (changed) {
    changed = false;
    for (const link of network.links) {
      if (anchored.has(link.node_a) && !anchored.has(link.node_b)) {
        anchored.add(link.node_b);
        changed = true;
      }
      if (anchored.has(link.node_b) && !anchored.has(link.node_a)) {
        anchored.add(link.node_a);
        changed = true;
      }
    }
  }
  const missing = [...network.nodeIndex.keys()].filter((nodeId) => !anchored.has(nodeId)).sort();
  if (missing.length) {
    throw new TypeError(
      'steady-state thermal network has nodes without a fixed-temperature boundary path: '
      + missing.join(', '),
    );
  }
}

function buildOutput(network, solverMethod, previousTemperatures, durationS) {
  const internalFlows = network.links.map((link) => ({
    node_a: link.node_a,
    node_b: link.node_b,
    heat_flow_a_to_b_w: (
      network.temperaturesC.get(link.node_a) - network.temperaturesC.get(link.node_b)
    ) / link.resistance_k_per_w.value,
  }));
  const boundaryFlows = network.boundaries.map((boundary, boundaryIndex) => ({
    node_id: boundary.node_id,
    boundary_id: boundary.boundary_id,
    heat_rejection_w: (
      network.temperaturesC.get(boundary.node_id)
      - network.boundaryTemperatures.get(boundary.boundary_id).value
    ) / network.boundaryResistances[boundaryIndex].value,
  }));
  const nodeStates = network.nodes.map((node) => {
    const temperature = network.temperaturesC.get(node.node_id);
    return {
      node_id: node.node_id,
      temperature_c: temperature,
      heat_input_w: network.heatInputsW.get(node.node_id).value,
      heat_storage_rate_w: durationS === null ? 0 : (
        node.heat_capacity_j_per_k.value
        * (temperature - previousTemperatures.get(node.node_id)) / durationS
      ),
    };
  });
  const totalInput = nodeStates.reduce((sum, state) => sum + state.heat_input_w, 0);
  const totalBoundary = boundaryFlows.reduce((sum, flow) => sum + flow.heat_rejection_w, 0);
  const totalStorage = nodeStates.reduce((sum, state) => sum + state.heat_storage_rate_w, 0);
  return {
    time_s: network.timeS,
    solver_method: solverMethod,
    node_states: nodeStates,
    internal_heat_flows: internalFlows,
    boundary_heat_flows: boundaryFlows,
    total_heat_input_w: totalInput,
    total_boundary_heat_rejection_w: totalBoundary,
    total_heat_storage_rate_w: totalStorage,
    energy_balance_residual_w: totalInput - totalBoundary - totalStorage,
    maximum_node_temperature_c: Math.max(...nodeStates.map((state) => state.temperature_c)),
    model_fidelity: MODEL_FIDELITY,
    physical_validation_status: PHYSICAL_VALIDATION_STATUS,
  };
}

export function advanceThermalNetwork(network, durationS) {
  const duration = finite(durationS, 'duration_s', 0);
  if (duration <= 0) throw new RangeError('duration_s must be positive');
  const previous = new Map(network.temperaturesC);
  const { matrix, rhs } = assemble(network, duration);
  const solution = solveLinearSystem(matrix, rhs);
  network.temperaturesC = new Map(
    network.nodes.map((node, index) => [node.node_id, solution[index]]),
  );
  network.timeS += duration;
  return buildOutput(network, 'implicit_euler', previous, duration);
}

export function solveThermalSteadyState(network) {
  requireSteadyAnchors(network);
  const { matrix, rhs } = assemble(network);
  const solution = solveLinearSystem(matrix, rhs);
  const previous = new Map(network.temperaturesC);
  network.temperaturesC = new Map(
    network.nodes.map((node, index) => [node.node_id, solution[index]]),
  );
  return buildOutput(network, 'steady_state_linear', previous, null);
}

export const thermalNetworkFidelity = MODEL_FIDELITY;
