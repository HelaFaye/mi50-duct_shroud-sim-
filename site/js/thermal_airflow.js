// Data-driven common-plenum airflow to thermal-boundary coupling.
//
// This module consumes a user-calibrated effective thermal resistance map.
// It does not derive h/UA from CFM or geometry. Interpolation is strictly
// bounded by the supplied calibration points; uncertainty is not propagated.

import { setThermalBoundaryResistance } from './thermal.js';

const MODEL_FIDELITY = 'user_calibrated_airflow_thermal_resistance_map';
const PHYSICAL_VALIDATION_STATUS = 'not_physically_validated';
const UNCERTAINTY_PROPAGATION = 'not_propagated';
const EVIDENCE_CLASSES = new Set(['manufacturer', 'measured', 'derived', 'hypothetical', 'synthetic']);

function finite(value, name, minimum = null) {
  if (typeof value !== 'number' || !Number.isFinite(value)) {
    throw new TypeError(name + ' must be a finite number');
  }
  if (minimum !== null && value < minimum) {
    throw new RangeError(name + ' must be >= ' + minimum);
  }
  return value;
}

function text(value, name) {
  if (typeof value !== 'string' || !value.trim()) {
    throw new TypeError(name + ' must be a non-empty string');
  }
  return value;
}

function evidence(record, name, unit, { minimum = null, positive = false } = {}) {
  if (!record || typeof record !== 'object' || Array.isArray(record)) {
    throw new TypeError(name + ' must be an evidence record');
  }
  const value = finite(record.value, name + '.value', minimum);
  if (positive && value <= 0) throw new RangeError(name + ' must be positive');
  if (record.unit !== unit) throw new TypeError(name + ' must use unit ' + unit);
  if (!EVIDENCE_CLASSES.has(record.classification)) {
    throw new TypeError(name + '.classification is not recognized');
  }
  text(record.source, name + '.source');
  text(record.operating_conditions, name + '.operating_conditions');
  if (record.standard_uncertainty !== undefined) {
    finite(record.standard_uncertainty, name + '.standard_uncertainty', 0);
  }
  return Object.freeze({ ...record });
}

function validateCurve(config) {
  if (!config || typeof config !== 'object' || Array.isArray(config)) {
    throw new TypeError('airflow thermal-resistance map must be an object');
  }
  if (config.schema_version !== '1.0') {
    throw new TypeError('airflow thermal-resistance schema_version must be 1.0');
  }
  const curveId = text(config.curve_id, 'curve_id');
  const source = text(config.source, 'source');
  const conditions = text(config.calibration_conditions, 'calibration_conditions');
  if (!Array.isArray(config.points) || config.points.length < 2) {
    throw new TypeError('airflow thermal-resistance curve requires at least two points');
  }
  const points = config.points.map((point, index) => ({
    flow: evidence(point.flow_cfm, 'points[' + index + '].flow_cfm', 'CFM', { minimum: 0 }),
    resistance: evidence(
      point.resistance_k_per_w,
      'points[' + index + '].resistance_k_per_w',
      'K/W',
      { positive: true },
    ),
  }));
  for (let index = 1; index < points.length; index += 1) {
    if (points[index].flow.value <= points[index - 1].flow.value) {
      throw new RangeError('airflow calibration flow values must be strictly increasing');
    }
  }
  return { curveId, source, conditions, points };
}

function flowEvidence(operatingPoint) {
  if (!operatingPoint || typeof operatingPoint !== 'object' || !Array.isArray(operatingPoint.fans)) {
    throw new TypeError('operatingPoint must be a common-plenum airflow result');
  }
  const flow = finite(operatingPoint.total_flow_cfm, 'total_flow_cfm', 0);
  const fanSources = operatingPoint.fans.map((fan) =>
    fan.fan_id + '=' + fan.model_id + ' [' + fan.fan_curve_source + ']'
  ).join('; ');
  return Object.freeze({
    value: flow,
    unit: 'CFM',
    classification: 'derived',
    source: 'browser solveCommonPlenumAirflow output; fidelity='
      + operatingPoint.model_fidelity + '; system=' + operatingPoint.system_model
      + '; system_source=' + operatingPoint.system_curve_source + '; fans=' + fanSources,
    operating_conditions: 'Derived quasi-steady common-plenum total airflow; speed_scaling='
      + operatingPoint.speed_scaling_model + '; fan_flow_model='
      + operatingPoint.fan_flow_model
      + '; not a direct airflow measurement and not physically validated',
  });
}

function interpolate(curve, flowRecord) {
  const flow = flowRecord.value;
  const first = curve.points[0].flow.value;
  const last = curve.points.at(-1).flow.value;
  const tolerance = 1e-12 * Math.max(1, Math.abs(first), Math.abs(last));
  if (flow < first - tolerance || flow > last + tolerance) {
    throw new RangeError(
      'airflow ' + flow + ' CFM is outside calibration range ' + first + ' to '
      + last + ' CFM; extrapolation is disabled',
    );
  }
  const bounded = Math.min(Math.max(flow, first), last);
  for (const point of curve.points) {
    if (Math.abs(bounded - point.flow.value) <= tolerance) {
      return {
        resistance: point.resistance,
        lower: point.flow.value,
        upper: point.flow.value,
        fraction: 0,
      };
    }
  }
  for (let index = 0; index < curve.points.length - 1; index += 1) {
    const left = curve.points[index];
    const right = curve.points[index + 1];
    const flow0 = left.flow.value;
    const flow1 = right.flow.value;
    if (flow0 < bounded && bounded < flow1) {
      const fraction = (bounded - flow0) / (flow1 - flow0);
      const resistance = left.resistance.value
        + fraction * (right.resistance.value - left.resistance.value);
      return {
        resistance: Object.freeze({
          value: resistance,
          unit: 'K/W',
          classification: 'derived',
          source: 'Linear interpolation of airflow thermal-resistance curve '
            + curve.curveId + ' from ' + left.resistance.source + ' and ' + right.resistance.source,
          operating_conditions: 'Total airflow ' + bounded + ' CFM; interpolation fraction '
            + fraction + ' between ' + flow0 + ' and ' + flow1 + ' CFM; '
            + curve.conditions + '; flow evidence: ' + flowRecord.source
            + '. Standard uncertainty is not propagated.',
        }),
        lower: flow0,
        upper: flow1,
        fraction,
      };
    }
  }
  throw new Error('could not bracket airflow inside the calibrated thermal-resistance map');
}

export function applyAirflowThermalResistanceCurve(
  network,
  { boundaryIndex, operatingPoint, curveConfig },
) {
  if (!network || !Array.isArray(network.boundaries) || !Array.isArray(network.boundaryResistances)) {
    throw new TypeError('network must be a loaded thermal network');
  }
  if (!Number.isInteger(boundaryIndex)) throw new TypeError('boundary_index must be an integer');
  if (boundaryIndex < 0 || boundaryIndex >= network.boundaries.length) {
    throw new RangeError('unknown thermal boundary link index: ' + boundaryIndex);
  }
  const curve = validateCurve(curveConfig);
  const airflow = flowEvidence(operatingPoint);
  const result = interpolate(curve, airflow);
  setThermalBoundaryResistance(network, boundaryIndex, result.resistance);
  const boundary = network.boundaries[boundaryIndex];
  return Object.freeze({
    boundary_index: boundaryIndex,
    node_id: boundary.node_id,
    boundary_id: boundary.boundary_id,
    airflow_cfm: airflow,
    resistance_k_per_w: result.resistance,
    lower_calibration_flow_cfm: result.lower,
    upper_calibration_flow_cfm: result.upper,
    interpolation_fraction: result.fraction,
    curve_id: curve.curveId,
    curve_source: curve.source,
    model_fidelity: MODEL_FIDELITY,
    physical_validation_status: PHYSICAL_VALIDATION_STATUS,
    uncertainty_propagation: UNCERTAINTY_PROPAGATION,
  });
}
