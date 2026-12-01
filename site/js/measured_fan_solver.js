// Browser port of analysis/measured_fan_operating_point.py.
// Raw signed pressure values and pressure reversals are intentional. This
// solver is separate from PiecewiseCurve and never repairs measured data.

export const MEASURED_FLOW_TOLERANCE = 1e-9;
export const MEASURED_PRESSURE_TOLERANCE = 1e-10;
export const MEASURED_PRESSURE_UNIT_SCALE = 1.0; // nominal mmAq -> mmH2O

function finite(value, name) {
  if (typeof value !== 'number' || !Number.isFinite(value)) throw new TypeError(name + ' must be finite');
  return value;
}
function integer(value, name, minimum = 1) {
  if (!Number.isInteger(value) || value < minimum) throw new TypeError(name + ' must be an integer >= ' + minimum);
  return value;
}
function uniqueSorted(values, tolerance) {
  const result = [];
  for (const value of [...values].sort((a, b) => a - b)) {
    if (result.length === 0 || Math.abs(value - result[result.length - 1]) > tolerance) result.push(value);
  }
  return result;
}

export function createMeasuredFanCurve(config) {
  if (!config || typeof config !== 'object' || Array.isArray(config)) throw new TypeError('measured fan curve must be an object');
  const pwm = integer(config.pwm_percent, 'pwm_percent', 0);
  if (pwm > 100) throw new RangeError('pwm_percent must be between 0 and 100');
  if (!Array.isArray(config.points) || config.points.length < 2) throw new RangeError('at least two measured points are required');
  const points = [];
  for (let index = 0; index < config.points.length; index += 1) {
    const item = config.points[index];
    const point = {
      sourceRowIndex: integer(item.source_row_index, 'source_row_index'),
      pwmPercent: integer(item.pwm_percent, 'pwm_percent', 0),
      pointInSetting: integer(item.point_in_setting, 'point_in_setting'),
      flowCfm: finite(item.flow_cfm, 'flow_cfm'),
      staticPressureMmaq: finite(item.static_pressure_mmaq, 'static_pressure_mmaq'),
      fanSpeedRpm: finite(item.fan_speed_rpm, 'fan_speed_rpm'),
      currentA: finite(item.current_a, 'current_a'),
      powerW: finite(item.power_w, 'power_w'),
    };
    if (point.pwmPercent !== pwm) throw new RangeError('measured point PWM does not match selected setting');
    if (point.flowCfm < 0) throw new RangeError('measured flow must be non-negative');
    if (point.fanSpeedRpm <= 0) throw new RangeError('measured fan speed must be positive');
    if (point.currentA < 0 || point.powerW < 0) throw new RangeError('measured current and power must be non-negative');
    if (index > 0) {
      const previous = points[index - 1];
      if (point.pointInSetting !== previous.pointInSetting + 1) throw new RangeError('point_in_setting must be consecutive and retain source order');
      if (point.flowCfm <= previous.flowCfm) {
        throw new RangeError('PWM ' + pwm + '%: flow must be strictly increasing between points '
          + index + ' and ' + (index + 1) + '; raw pressure is not required to be monotonic');
      }
      if (point.sourceRowIndex <= previous.sourceRowIndex) throw new RangeError('source row indices must retain increasing source order');
    } else if (point.pointInSetting !== 1) {
      throw new RangeError('point_in_setting must start at 1');
    }
    points.push(Object.freeze(point));
  }
  const frozenPoints = Object.freeze(points);
  const rpms = points.map((point) => point.fanSpeedRpm);
  return Object.freeze({
    pwmPercent: pwm,
    points: frozenPoints,
    source: config.source || 'unspecified measured fan source',
    minFlowCfm: points[0].flowCfm,
    maxFlowCfm: points[points.length - 1].flowCfm,
    rpmMin: Math.min(...rpms),
    rpmMax: Math.max(...rpms),
    maxAdjacentPressureIncreaseMmaq: Math.max(0, ...points.slice(1).map(
      (point, index) => point.staticPressureMmaq - points[index].staticPressureMmaq)),
    interpolate(flowCfm) {
      let flow = finite(flowCfm, 'flow');
      const low = points[0].flowCfm;
      const high = points[points.length - 1].flowCfm;
      const tolerance = 1e-10 * Math.max(1, high);
      if (flow < low - tolerance || flow > high + tolerance) {
        throw new RangeError('flow ' + flow.toPrecision(9) + ' CFM is outside measured PWM ' + pwm
          + '% range (' + low + '–' + high + ' CFM); extrapolation is disabled');
      }
      flow = Math.min(Math.max(flow, low), high);
      for (let index = 0; index < points.length - 1; index += 1) {
        const left = points[index], right = points[index + 1];
        if (flow <= right.flowCfm) {
          const fraction = (flow - left.flowCfm) / (right.flowCfm - left.flowCfm);
          const lerp = (a, b) => a + (b - a) * fraction;
          return {
            static_pressure_mmaq: lerp(left.staticPressureMmaq, right.staticPressureMmaq),
            fan_speed_rpm: lerp(left.fanSpeedRpm, right.fanSpeedRpm),
            current_a: lerp(left.currentA, right.currentA),
            power_w: lerp(left.powerW, right.powerW),
          };
        }
      }
      const last = points[points.length - 1];
      return {static_pressure_mmaq:last.staticPressureMmaq,fan_speed_rpm:last.fanSpeedRpm,current_a:last.currentA,power_w:last.powerW};
    },
  });
}

export function loadMeasuredFanCurve(dataset, pwmPercent) {
  if (!dataset || typeof dataset !== 'object' || !Array.isArray(dataset.points)) throw new TypeError('measured dataset must contain its raw point array');
  const pwm = integer(pwmPercent, 'pwm_percent', 0);
  if (pwm > 100) throw new RangeError('pwm_percent must be between 0 and 100');
  const raw = dataset.points;
  if (raw.length === 0) throw new RangeError('measured dataset contains no records');
  for (let index = 0; index < raw.length; index += 1) {
    if (raw[index].source_row_index !== index + 1) throw new RangeError('source_row_index must preserve sequential source order');
  }
  const selected = raw.filter((point) => point.pwm_percent === pwm);
  if (selected.length === 0) throw new RangeError('measured dataset has no PWM ' + pwm + '% setting');
  if (selected.length < 2) throw new RangeError('PWM ' + pwm + '%: at least two measured points are required');
  return createMeasuredFanCurve({pwm_percent:pwm,points:selected,source:dataset.source || dataset.label || dataset.id});
}

function measuredFanSegment(curve, totalFlowMidpoint, fanCount) {
  const perFanFlow = totalFlowMidpoint / fanCount;
  for (let index = 0; index < curve.points.length - 1; index += 1) {
    const left = curve.points[index], right = curve.points[index + 1];
    if (perFanFlow <= right.flowCfm) {
      const slope = (right.staticPressureMmaq - left.staticPressureMmaq)
        / (fanCount * (right.flowCfm - left.flowCfm));
      return {slope,intercept:left.staticPressureMmaq - slope * fanCount * left.flowCfm};
    }
  }
  throw new Error('could not identify measured fan segment inside interpolation domain');
}

function quadraticRoots(aValue, bValue, cValue) {
  if (![aValue,bValue,cValue].every(Number.isFinite)) return [];
  const scale = Math.max(Math.abs(aValue),Math.abs(bValue),Math.abs(cValue));
  if (scale === 0) return [];
  const a=aValue/scale,b=bValue/scale,c=cValue/scale;
  if (a === 0) {
    if (b === 0) return [];
    const root=-c/b;
    return Number.isFinite(root)?[root]:[];
  }
  const b2=b*b,fourAc=4*a*c;
  let discriminant=b2-fourAc;
  const tolerance=32*Number.EPSILON*Math.max(1,Math.abs(b2),Math.abs(fourAc));
  if (discriminant<0) {
    if (Math.abs(discriminant)>tolerance) return [];
    discriminant=0;
  }
  const sqrtD=Math.sqrt(discriminant);
  if (sqrtD===0) {
    const root=-b/(2*a);
    return Number.isFinite(root)?[root]:[];
  }
  const q=-0.5*(b+(b<0?-sqrtD:sqrtD));
  if (q===0) {
    const root=-b/(2*a);
    return Number.isFinite(root)?[root]:[];
  }
  return [q/a,c/q].filter(Number.isFinite).sort((x,y)=>x-y);
}

function validateSystemCurve(systemCurve) {
  if (!systemCurve || !Array.isArray(systemCurve.points) || systemCurve.points.length<2
      || typeof systemCurve.pressureAt!=='function' || !Number.isFinite(systemCurve.maxFlow)) {
    throw new TypeError('systemCurve must be a validated tabulated system curve');
  }
}

export function solveMeasuredOperatingPoints(curve,fanCount,options={}) {
  if (!curve || !Array.isArray(curve.points) || typeof curve.interpolate!=='function') throw new TypeError('curve must be a validated measured fan curve');
  integer(fanCount,'fan_count');
  const systemCurve=options.systemCurve??null;
  const hasPressure=options.systemPressureMmH2O!==undefined&&options.systemPressureMmH2O!==null;
  const hasReference=options.systemReferenceFlowCfm!==undefined&&options.systemReferenceFlowCfm!==null;
  let resistanceK=null,systemModel,minTotalFlow,maxTotalFlow;
  if (systemCurve!==null) {
    if (hasPressure||hasReference) throw new RangeError('provide systemCurve or quadratic reference values, not both');
    validateSystemCurve(systemCurve);
    systemModel='tabulated_system_curve';
    minTotalFlow=fanCount*curve.minFlowCfm;
    maxTotalFlow=Math.min(fanCount*curve.maxFlowCfm,systemCurve.maxFlow);
  } else {
    if (!hasPressure||!hasReference) throw new RangeError('provide systemCurve or both quadratic reference values');
    const pressure=finite(options.systemPressureMmH2O,'system_pressure_mmh2o');
    const referenceFlow=finite(options.systemReferenceFlowCfm,'system_reference_flow_cfm');
    if (pressure<=0||referenceFlow<=0) throw new RangeError('quadratic system reference pressure and flow must be positive');
    resistanceK=pressure/(referenceFlow**2);
    if (!Number.isFinite(resistanceK)||resistanceK<=0) throw new RangeError('quadratic system resistance must be finite and positive');
    systemModel='quadratic_screening_reference';
    minTotalFlow=fanCount*curve.minFlowCfm;
    maxTotalFlow=fanCount*curve.maxFlowCfm;
  }
  if (maxTotalFlow<=minTotalFlow) throw new RangeError('common fan/system interpolation domain must have positive flow range');
  const flowTolerance=MEASURED_FLOW_TOLERANCE*Math.max(1,maxTotalFlow);
  if (maxTotalFlow-minTotalFlow<=flowTolerance) throw new RangeError('common fan/system interpolation domain is below flow resolution');
  const breaks=[minTotalFlow,maxTotalFlow];
  for (const point of curve.points) {
    const flow=point.flowCfm*fanCount;
    if (flow>minTotalFlow&&flow<maxTotalFlow) breaks.push(flow);
  }
  if (systemCurve) for (const point of systemCurve.points) {
    if (point[0]>minTotalFlow&&point[0]<maxTotalFlow) breaks.push(point[0]);
  }
  const intervals=uniqueSorted(breaks,flowTolerance);
  const roots=[],coincidentSegments=[];
  for (let index=0;index<intervals.length-1;index+=1) {
    const left=intervals[index],right=intervals[index+1];
    const fan=measuredFanSegment(curve,(left+right)/2,fanCount);
    if (systemCurve) {
      const sysLeft=systemCurve.pressureAt(left),sysRight=systemCurve.pressureAt(right);
      const residualLeft=fan.slope*left+fan.intercept-sysLeft;
      const residualRight=fan.slope*right+fan.intercept-sysRight;
      if (Math.abs(residualLeft)<=MEASURED_PRESSURE_TOLERANCE&&Math.abs(residualRight)<=MEASURED_PRESSURE_TOLERANCE) {
        coincidentSegments.push([left,right]);continue;
      }
      if (Math.abs(residualLeft)<=MEASURED_PRESSURE_TOLERANCE) roots.push(left);
      if (Math.abs(residualRight)<=MEASURED_PRESSURE_TOLERANCE) roots.push(right);
      if (residualLeft*residualRight<0) roots.push(left+(right-left)*(-residualLeft)/(residualRight-residualLeft));
    } else {
      for (const candidate of quadraticRoots(-resistanceK,fan.slope,fan.intercept)) {
        if (Number.isFinite(candidate)&&candidate>=left-flowTolerance&&candidate<=right+flowTolerance) {
          roots.push(Math.min(Math.max(candidate,left),right));
        }
      }
    }
  }
  const bounded=roots.filter((root)=>Number.isFinite(root)&&root>Math.max(0,minTotalFlow-flowTolerance)&&root<=maxTotalFlow+flowTolerance)
    .map((root)=>Math.min(Math.max(root,minTotalFlow),maxTotalFlow));
  const uniqueRoots=uniqueSorted(bounded,flowTolerance);
  const merged=[];
  for (const [left,right] of coincidentSegments.sort((a,b)=>a[0]-b[0])) {
    const previous=merged[merged.length-1];
    if(previous&&Math.abs(left-previous[1])<=flowTolerance) previous[1]=right;
    else merged.push([left,right]);
  }
  const isolated=uniqueRoots.filter((root)=>!merged.some(([left,right])=>root>=left-flowTolerance&&root<=right+flowTolerance));
  const rootRecords=isolated.map((totalFlow)=>{
    const perFanFlow=totalFlow/fanCount,measured=curve.interpolate(perFanFlow);
    const fanPressure=measured.static_pressure_mmaq*MEASURED_PRESSURE_UNIT_SCALE;
    const systemPressure=systemCurve?systemCurve.pressureAt(totalFlow):resistanceK*totalFlow**2;
    return Object.freeze({
      total_flow_cfm:totalFlow,per_fan_flow_cfm:perFanFlow,fan_static_pressure_mmh2o:fanPressure,
      system_pressure_drop_mmh2o:systemPressure,pressure_residual_mmh2o:fanPressure-systemPressure,
      interpolated_fan_speed_rpm:measured.fan_speed_rpm,per_fan_current_a:measured.current_a,
      per_fan_power_w:measured.power_w,array_current_a_estimate:measured.current_a*fanCount,
      array_power_w_estimate:measured.power_w*fanCount,
      electrical_array_estimate_basis:'per-fan telemetry linearly interpolated at the operating point, multiplied by fan count',
    });
  });
  const status=merged.length?'coincident_segment':rootRecords.length===0?'no_positive_intersection':rootRecords.length===1?'unique_intersection':'multiple_intersections';
  return Object.freeze({
    status,mathematical_intersection_count:rootRecords.length,fan_count_parallel:fanCount,pwm_percent:curve.pwmPercent,
    system_model:systemModel,common_flow_domain_cfm:Object.freeze([minTotalFlow,maxTotalFlow]),
    roots:Object.freeze(rootRecords),coincident_segments_total_flow_cfm:Object.freeze(merged.map((segment)=>Object.freeze(segment))),
    limitations:Object.freeze([
      'measured pressure reversals and signed terminal values are retained; no smoothing, clipping, or monotonic projection is applied',
      'quadratic roots are retained only inside the measured segment that generated each polynomial; segment extrapolation is disabled',
      'all intersections inside the common supplied curve domain are reported; multiple intersections are not silently reduced to one',
      'mmAq measurements are treated as nominally equivalent to mmH2O for pressure comparison',
      'interpolated current and power, and fan-count-scaled array totals, are estimates between measured points',
    ]),
  });
}
