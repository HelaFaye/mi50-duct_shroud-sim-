// Browser port of analysis/fan_array/airflow.py.
//
// Each fan keeps its own strictly decreasing P-Q curve and explicit reference
// and operating RPM evidence. The fan affinity laws are a named similarity
// assumption. All fans share one static-pressure node; this is not a duct
// network, branch-loss model, or fan-interaction solver.

const MODEL_FIDELITY = 'reduced_order_common_plenum_affinity_law';
const FAN_FLOW_MODEL = 'common_plenum_parallel_fans';
const SPEED_SCALING_MODEL = 'fan_affinity_laws_v1';
const EVIDENCE_CLASSES = new Set(['manufacturer', 'measured', 'derived', 'hypothetical', 'synthetic']);
const VALID_FAN_INPUTS = new WeakSet();

function finite(value, name, minimum = null) {
  if (typeof value !== 'number' || !Number.isFinite(value)) {
    throw new TypeError(name + ' must be a finite number');
  }
  if (minimum !== null && value < minimum) {
    throw new RangeError(name + ' must be >= ' + minimum);
  }
  return value;
}

function nonEmpty(value, name) {
  if (typeof value !== 'string' || !value.trim()) {
    throw new TypeError(name + ' must be a non-empty string');
  }
  return value;
}

function validateEvidence(record, name, expectedValue, unit) {
  if (!record || typeof record !== 'object' || Array.isArray(record)) {
    throw new TypeError(name + ' must be a parameter-evidence record');
  }
  finite(record.value, name + '.value', 0);
  if (record.value <= 0) throw new RangeError(name + ' must be greater than zero');
  if (record.unit !== unit) throw new TypeError(name + ' must use unit ' + unit);
  if (record.value !== expectedValue) throw new TypeError(name + ' evidence value must match the configured value');
  if (!EVIDENCE_CLASSES.has(record.classification)) {
    throw new TypeError(name + ' classification is not recognized');
  }
  nonEmpty(record.source, name + '.source');
  nonEmpty(record.operating_conditions, name + '.operating_conditions');
  if (record.standard_uncertainty !== undefined) {
    finite(record.standard_uncertainty, name + '.standard_uncertainty', 0);
  }
  return Object.freeze({ ...record });
}

function validateFanCurve(points, source, fanId) {
  if (!Array.isArray(points) || points.length < 2) {
    throw new TypeError('fan curve for ' + fanId + ' requires at least two points');
  }
  const clean = points.map((point, index) => {
    if (!Array.isArray(point) || point.length !== 2) {
      throw new TypeError('fan curve for ' + fanId + ' point ' + index + ' must contain flow and pressure');
    }
    const flow = finite(point[0], 'fan flow point', 0);
    const pressure = finite(point[1], 'fan pressure point', 0);
    if (index === 0) {
      if (Math.abs(flow) > 1e-9) throw new RangeError('fan curve for ' + fanId + ' must begin at 0 CFM');
    } else {
      if (flow <= points[index - 1][0]) {
        throw new RangeError('fan curve for ' + fanId + ' flow values must be strictly increasing');
      }
      if (pressure >= points[index - 1][1]) {
        throw new RangeError(
          'fan curve for ' + fanId + ' must have strictly decreasing pressure for common-plenum inversion',
        );
      }
    }
    return [flow, pressure];
  });
  if (clean[0][1] <= 0) throw new RangeError('fan curve for ' + fanId + ' shutoff pressure must be positive');
  if (Math.abs(clean.at(-1)[1]) > 1e-6) {
    throw new RangeError('fan curve for ' + fanId + ' must end at 0 mmH2O (free-air point)');
  }
  nonEmpty(source, 'fan curve source');
  return clean;
}

export function createFanArrayAirflowInput({
  fanId,
  modelId,
  curvePoints,
  curveSource,
  curveSha256 = null,
  referenceSpeedRpm,
  referenceSpeedEvidence,
  operatingSpeedRpm,
  operatingSpeedEvidence,
}) {
  nonEmpty(fanId, 'fanId');
  nonEmpty(modelId, 'modelId');
  const reference = finite(referenceSpeedRpm, 'referenceSpeedRpm', 0);
  const operating = finite(operatingSpeedRpm, 'operatingSpeedRpm', 0);
  if (reference <= 0 || operating <= 0) {
    throw new RangeError('reference and operating RPM must be greater than zero; stopped fan behavior is not modelled');
  }
  if (curveSha256 !== null && !/^[0-9a-f]{64}$/.test(curveSha256)) {
    throw new TypeError('curveSha256 must be a lowercase SHA-256 digest when supplied');
  }
  const input = Object.freeze({
    fanId,
    modelId,
    curvePoints: Object.freeze(
      validateFanCurve(curvePoints, curveSource, fanId)
        .map((point) => Object.freeze(point)),
    ),
    curveSource,
    curveSha256,
    referenceSpeedRpm: reference,
    operatingSpeedRpm: operating,
    referenceSpeedEvidence: validateEvidence(
      referenceSpeedEvidence, 'referenceSpeedEvidence', reference, 'rpm',
    ),
    operatingSpeedEvidence: validateEvidence(
      operatingSpeedEvidence, 'operatingSpeedEvidence', operating, 'rpm',
    ),
  });
  VALID_FAN_INPUTS.add(input);
  return input;
}

function scaledPoints(fan) {
  const ratio = fan.operatingSpeedRpm / fan.referenceSpeedRpm;
  return {
    ratio,
    points: fan.curvePoints.map(([flow, pressure]) => [
      flow * ratio,
      pressure * ratio * ratio,
    ]),
  };
}

function flowAtPressure(points, pressure) {
  const shutoff = points[0][1];
  if (pressure < 0) throw new RangeError('common static pressure must be non-negative');
  if (pressure > shutoff + 1e-10 * Math.max(1, shutoff)) {
    throw new RangeError("common pressure exceeds a fan's shutoff pressure");
  }
  if (pressure >= shutoff) return 0;
  if (pressure === 0) return points.at(-1)[0];

  for (let index = 0; index < points.length - 1; index += 1) {
    const [flow0, pressure0] = points[index];
    const [flow1, pressure1] = points[index + 1];
    if (pressure0 >= pressure && pressure >= pressure1) {
      const fraction = (pressure0 - pressure) / (pressure0 - pressure1);
      return flow0 + fraction * (flow1 - flow0);
    }
  }
  throw new Error('could not invert fan curve inside its supplied pressure range');
}

function validateSystemCurve(points, source) {
  if (!Array.isArray(points) || points.length < 2) {
    throw new TypeError('system curve requires at least two points');
  }
  const clean = points.map((point, index) => {
    if (!Array.isArray(point) || point.length !== 2) {
      throw new TypeError('system curve point ' + index + ' must contain flow and pressure');
    }
    const flow = finite(point[0], 'system curve flow', 0);
    const pressure = finite(point[1], 'system curve pressure', 0);
    if (index === 0) {
      if (Math.abs(flow) > 1e-9 || Math.abs(pressure) > 1e-6) {
        throw new RangeError('system curve must begin at (0 CFM, 0 mmH2O)');
      }
    } else {
      if (flow <= points[index - 1][0]) {
        throw new RangeError('system curve flow values must be strictly increasing');
      }
      if (pressure < points[index - 1][1] - 1e-6) {
        throw new RangeError('system curve pressure must be non-decreasing');
      }
    }
    return [flow, pressure];
  });
  if (clean.at(-1)[1] <= 0) throw new RangeError('system curve must contain a positive pressure drop');
  nonEmpty(source, 'system curve source');
  return clean;
}

function systemPressureAt(flow, system) {
  if (system.type === 'quadratic') {
    return system.resistanceK * flow * flow;
  }
  const points = system.points;
  const maximum = points.at(-1)[0];
  const tolerance = 1e-10 * Math.max(1, maximum);
  if (flow < -tolerance || flow > maximum + tolerance) {
    throw new RangeError(
      'total flow ' + flow.toPrecision(6) + ' CFM is outside the supplied system curve; extrapolation is disabled',
    );
  }
  const bounded = Math.min(Math.max(flow, 0), maximum);
  for (let index = 1; index < points.length; index += 1) {
    const [flow0, pressure0] = points[index - 1];
    const [flow1, pressure1] = points[index];
    if (bounded <= flow1) {
      const fraction = (bounded - flow0) / (flow1 - flow0);
      return pressure0 + fraction * (pressure1 - pressure0);
    }
  }
  return points.at(-1)[1];
}

function makeSystem(options) {
  if (options.systemCurve !== undefined && options.systemCurve !== null) {
    if (options.systemPressureMmH2O !== undefined || options.systemReferenceFlowCfm !== undefined) {
      throw new TypeError('provide a systemCurve or quadratic reference values, not both');
    }
    const points = validateSystemCurve(options.systemCurve.points, options.systemCurve.source);
    return {
      type: 'table',
      points,
      maxFlow: points.at(-1)[0],
      model: 'tabulated_system_curve',
      source: options.systemCurve.source,
    };
  }
  const pressure = finite(options.systemPressureMmH2O, 'systemPressureMmH2O', 0);
  const flow = finite(options.systemReferenceFlowCfm, 'systemReferenceFlowCfm', 0);
  if (pressure <= 0 || flow <= 0) {
    throw new RangeError('quadratic reference pressure and flow must be positive');
  }
  const resistanceK = pressure / (flow * flow);
  if (!Number.isFinite(resistanceK) || resistanceK <= 0) {
    throw new RangeError('quadratic system resistance must be finite and positive');
  }
  return {
    type: 'quadratic',
    resistanceK,
    model: 'quadratic_screening_approximation',
    source: options.systemSource ?? 'user-supplied quadratic reference point',
  };
}

export function solveCommonPlenumAirflow(fans, options = {}) {
  if (!Array.isArray(fans) || fans.length < 1) {
    throw new TypeError('at least one fan input is required');
  }
  if (fans.some((fan) => !VALID_FAN_INPUTS.has(fan))) {
    throw new TypeError('fans must contain validated inputs created by createFanArrayAirflowInput');
  }
  const fanIds = fans.map((fan) => fan.fanId);
  if (new Set(fanIds).size !== fanIds.length) {
    throw new TypeError('fan_id values must be unique within an array');
  }
  const system = makeSystem(options);
  const scaled = fans.map(scaledPoints);
  const maxPressure = Math.min(...scaled.map((item) => item.points[0][1]));
  if (!(maxPressure > 0)) throw new RangeError('fan array has no positive common shutoff-pressure range');
  const totalFlowAtPressure = (pressure) =>
    scaled.reduce((sum, item) => sum + flowAtPressure(item.points, pressure), 0);
  const residual = (pressure) => pressure - systemPressureAt(totalFlowAtPressure(pressure), system);

  let low = 0;
  let high = maxPressure;
  const zeroPressureFlow = totalFlowAtPressure(low);
  if (system.type === 'table' && zeroPressureFlow > system.maxFlow) {
    const highFlow = totalFlowAtPressure(high);
    const flowTolerance = 1e-10 * Math.max(1, system.maxFlow);
    if (highFlow > system.maxFlow + flowTolerance) {
      throw new RangeError(
        'system curve does not cover any forward-flow point for this fan array; extrapolation is disabled',
      );
    }
    let bracketLow = low;
    let bracketHigh = high;
    for (let iteration = 0; iteration < 120; iteration += 1) {
      const midpoint = (bracketLow + bracketHigh) * 0.5;
      if (totalFlowAtPressure(midpoint) > system.maxFlow) bracketLow = midpoint;
      else bracketHigh = midpoint;
      if (bracketHigh - bracketLow <= 1e-12 * Math.max(1, bracketHigh)) break;
    }
    low = bracketHigh;
  }

  const residualLow = residual(low);
  const residualHigh = residual(high);
  const pressureTolerance = 1e-10 * Math.max(1, maxPressure);
  if (residualLow > pressureTolerance) {
    throw new RangeError(
      'system curve range is too short for the fan array operating point; higher-flow system data are required and extrapolation is disabled',
    );
  }
  if (residualHigh < -pressureTolerance) {
    throw new RangeError(
      'operating point would require pressure above the minimum fan shutoff; reverse-flow and inactive-fan behavior are not modelled',
    );
  }

  let pressure;
  if (Math.abs(residualLow) <= pressureTolerance) pressure = low;
  else if (Math.abs(residualHigh) <= pressureTolerance) pressure = high;
  else {
    let bracketLow = low;
    let bracketHigh = high;
    for (let iteration = 0; iteration < 120; iteration += 1) {
      const midpoint = (bracketLow + bracketHigh) * 0.5;
      if (residual(midpoint) > 0) bracketHigh = midpoint;
      else bracketLow = midpoint;
      if (bracketHigh - bracketLow <= 1e-10 * Math.max(1, bracketHigh)) break;
    }
    pressure = (bracketLow + bracketHigh) * 0.5;
  }

  const contributions = fans.map((fan, index) => ({
    fan_id: fan.fanId,
    model_id: fan.modelId,
    fan_curve_source: fan.curveSource,
    fan_curve_sha256: fan.curveSha256,
    reference_speed_rpm: fan.referenceSpeedEvidence,
    operating_speed_rpm: fan.operatingSpeedEvidence,
    speed_ratio: scaled[index].ratio,
    flow_cfm: flowAtPressure(scaled[index].points, pressure),
  }));
  const totalFlow = contributions.reduce((sum, item) => sum + item.flow_cfm, 0);
  const systemPressure = systemPressureAt(totalFlow, system);
  return {
    fans: contributions,
    total_flow_cfm: totalFlow,
    common_static_pressure_mmh2o: pressure,
    system_pressure_drop_mmh2o: systemPressure,
    pressure_residual_mmh2o: pressure - systemPressure,
    system_model: system.model,
    system_curve_source: system.source,
    fan_flow_model: FAN_FLOW_MODEL,
    speed_scaling_model: SPEED_SCALING_MODEL,
    model_fidelity: MODEL_FIDELITY,
  };
}
