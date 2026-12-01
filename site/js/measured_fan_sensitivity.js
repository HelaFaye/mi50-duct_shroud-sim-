// Deterministic browser-side sensitivity sweep for raw measured fan datasets.
// The caller supplies every scenario dimension; defaults live in the editor UI.
// All system-resistance values are hypothetical screening assumptions.
import { loadMeasuredFanCurve, solveMeasuredOperatingPoints } from './measured_fan_solver.js';

const STATUS_KEYS = [
  'unique_intersection',
  'multiple_intersections',
  'no_positive_intersection',
  'coincident_segment',
  'solver_error',
];

function list(values, name) {
  if (!Array.isArray(values) || values.length === 0) throw new TypeError(name + ' must be a non-empty array');
  if (new Set(values).size !== values.length) throw new RangeError(name + ' must not contain duplicates');
  return values.slice();
}

function finitePositive(value, name) {
  if (typeof value !== 'number' || !Number.isFinite(value) || value <= 0) {
    throw new RangeError(name + ' must be finite and positive');
  }
  return value;
}

function nearlyOne(value) {
  return Math.abs(value - 1) <= 1e-12;
}

function relativeChange(value, baseline) {
  return baseline === 0 ? null : (value - baseline) / Math.abs(baseline) * 100;
}

function compareScenario(scenario, baseline) {
  if (!baseline) {
    return { available: false, reason: 'baseline did not produce exactly one isolated intersection' };
  }
  if (scenario.status !== 'unique_intersection' || scenario.roots.length !== 1) {
    return { available: false, reason: 'scenario did not produce exactly one isolated intersection' };
  }
  const current = scenario.roots[0];
  const reference = baseline.roots[0];
  const fields = [
    'total_flow_cfm',
    'fan_static_pressure_mmh2o',
    'interpolated_fan_speed_rpm',
    'array_power_w_estimate',
    'array_current_a_estimate',
  ];
  const changes = {};
  for (const field of fields) {
    changes[field] = {
      absolute_change: current[field] - reference[field],
      relative_change_percent: relativeChange(current[field], reference[field]),
    };
  }
  return { available: true, changes_from_baseline: changes };
}

export function runMeasuredFanSensitivitySweep(datasets, options) {
  if (!Array.isArray(datasets) || datasets.length === 0) throw new TypeError('at least one measured fan dataset is required');
  if (!options || typeof options !== 'object') throw new TypeError('sweep options are required');

  const datasetIds = datasets.map((dataset) => dataset && dataset.id);
  if (datasetIds.some((id) => typeof id !== 'string' || id.length === 0)) {
    throw new TypeError('every measured fan dataset must have a non-empty id');
  }
  if (new Set(datasetIds).size !== datasetIds.length) throw new RangeError('dataset IDs must be unique');

  const pwms = list(options.pwmValues, 'pwmValues');
  const fanCounts = list(options.fanCounts, 'fanCounts');
  const multipliers = list(options.resistanceMultipliers, 'resistanceMultipliers');
  if (pwms.some((value) => !Number.isInteger(value) || value < 0 || value > 100)) {
    throw new RangeError('pwmValues must contain integers in 0..100');
  }
  if (fanCounts.some((value) => !Number.isInteger(value) || value < 1 || value > 4)) {
    throw new RangeError('fanCounts must contain integers in 1..4');
  }
  if (multipliers.some((value) => typeof value !== 'number' || !Number.isFinite(value) || value <= 0)) {
    throw new RangeError('resistanceMultipliers must contain finite positive numbers');
  }
  if (!multipliers.some(nearlyOne)) throw new RangeError('resistanceMultipliers must include 1.0');

  const pressure = finitePositive(options.systemPressureMmH2O, 'systemPressureMmH2O');
  const referenceFlow = finitePositive(options.systemReferenceFlowCfm, 'systemReferenceFlowCfm');
  const baselinePwm = options.baselinePwm;
  const baselineFanCount = options.baselineFanCount;
  if (!pwms.includes(baselinePwm)) throw new RangeError('baselinePwm must be included in pwmValues');
  if (!fanCounts.includes(baselineFanCount)) throw new RangeError('baselineFanCount must be included in fanCounts');

  const baseK = pressure / (referenceFlow ** 2);
  const statusCounts = Object.fromEntries(STATUS_KEYS.map((key) => [key, 0]));
  const allScenarios = [];
  const datasetReports = [];

  for (const dataset of datasets) {
    const curves = new Map();
    const diagnostics = [];
    for (const pwm of pwms) {
      try {
        const curve = loadMeasuredFanCurve(dataset, pwm);
        curves.set(pwm, { curve, error: null });
        diagnostics.push({
          pwm_percent: pwm,
          measurement_points: curve.points.length,
          rpm_min: curve.rpmMin,
          rpm_max: curve.rpmMax,
          maximum_adjacent_pressure_increase_mmaq: curve.maxAdjacentPressureIncreaseMmaq,
          flow_domain_cfm: [curve.minFlowCfm, curve.maxFlowCfm],
        });
      } catch (error) {
        curves.set(pwm, { curve: null, error });
        diagnostics.push({ pwm_percent: pwm, unavailable_reason: error.message });
      }
    }

    const datasetScenarios = [];
    for (const pwm of pwms) {
      for (const fanCount of fanCounts) {
        for (const multiplier of multipliers) {
          const referencePressure = pressure * multiplier;
          const scenario = {
            dataset_id: dataset.id,
            pwm_percent: pwm,
            fan_count_parallel: fanCount,
            system_resistance_multiplier: multiplier,
            system_reference_pressure_mmh2o: referencePressure,
            system_reference_flow_cfm: referenceFlow,
            system_resistance_k_mmh2o_per_cfm2: baseK * multiplier,
            measured_curve_rpm_range: curves.get(pwm).curve
              ? [curves.get(pwm).curve.rpmMin, curves.get(pwm).curve.rpmMax]
              : null,
          };
          const entry = curves.get(pwm);
          try {
            if (entry.error) throw entry.error;
            const solved = solveMeasuredOperatingPoints(entry.curve, fanCount, {
              systemPressureMmH2O: referencePressure,
              systemReferenceFlowCfm: referenceFlow,
            });
            Object.assign(scenario, solved);
          } catch (error) {
            scenario.status = 'solver_error';
            scenario.mathematical_intersection_count = 0;
            scenario.roots = [];
            scenario.coincident_segments_total_flow_cfm = [];
            scenario.error = error.message;
          }
          statusCounts[scenario.status] += 1;
          datasetScenarios.push(scenario);
        }
      }
    }

    const baselineScenario = datasetScenarios.find((scenario) =>
      scenario.pwm_percent === baselinePwm
      && scenario.fan_count_parallel === baselineFanCount
      && nearlyOne(scenario.system_resistance_multiplier));
    const baselineRoot = baselineScenario
      && baselineScenario.status === 'unique_intersection'
      && baselineScenario.roots.length === 1
      ? baselineScenario : null;

    for (const scenario of datasetScenarios) {
      scenario.baseline_comparison = compareScenario(scenario, baselineRoot);
    }

    const datasetStatusCounts = Object.fromEntries(STATUS_KEYS.map((key) => [key, 0]));
    for (const scenario of datasetScenarios) datasetStatusCounts[scenario.status] += 1;
    const validCurves = Array.from(curves.values()).filter((entry) => entry.curve);
    datasetReports.push({
      dataset_id: dataset.id,
      label: dataset.label,
      model: dataset.model,
      report_id: dataset.report_id,
      source_path: dataset.source,
      source_sha256: dataset.sha256,
      source_measurement_record_count: dataset.source_row_count ?? dataset.points.length,
      selected_measurement_record_count: validCurves.reduce((sum, entry) => sum + entry.curve.points.length, 0),
      selected_pwm_settings: pwms,
      pwm_curve_diagnostics: diagnostics,
      scenario_status_counts: datasetStatusCounts,
      baseline: {
        pwm_percent: baselinePwm,
        fan_count_parallel: baselineFanCount,
        resistance_multiplier: 1.0,
        status: baselineScenario ? baselineScenario.status : 'missing',
        unique_root: baselineRoot ? baselineRoot.roots[0] : null,
        relative_comparisons_available: Boolean(baselineRoot),
      },
    });
    allScenarios.push(...datasetScenarios);
  }

  return {
    report_version: '1.0',
    analysis: 'measured_fan_parametric_system_resistance_sensitivity',
    interpretation: 'Conditional deterministic screening across raw measured fan curves and caller-selected hypothetical quadratic system-resistance scenarios. This is not an MI50 system measurement.',
    inputs: {
      datasets: datasets.map((dataset) => ({
        dataset_id: dataset.id, label: dataset.label, path: dataset.source, sha256: dataset.sha256,
      })),
      pwm_settings_percent: pwms,
      fan_counts_parallel: fanCounts,
      system_resistance_multipliers: multipliers,
      base_quadratic_reference: {
        pressure_mmh2o: pressure,
        flow_cfm: referenceFlow,
        resistance_k_mmh2o_per_cfm2: baseK,
        classification: 'hypothetical_screening_reference',
      },
      baseline_definition: {
        pwm_percent: baselinePwm,
        fan_count_parallel: baselineFanCount,
        resistance_multiplier: 1.0,
        scope: 'one independent baseline per measured fan dataset',
      },
      fan_speed_treatment: 'actual point-level RPM from each measured PWM table; no affinity-law scaling',
      pressure_basis_note: 'mathematical comparison assumes compatible fan/system static-pressure reference conventions; compatibility with a specific MI50 fixture is not established',
    },
    run: {
      dataset_count: datasets.length,
      scenario_count: allScenarios.length,
      status_counts: statusCounts,
      relative_comparison_rule: 'available only when both scenario and that dataset baseline have exactly one isolated mathematical intersection',
    },
    datasets: datasetReports,
    global_limitations: [
      'the quadratic reference and every resistance multiplier are caller-selected hypothetical screening inputs, not measured MI50 resistance',
      'relative changes are conditional on the selected baseline and are not uncertainty intervals or confidence intervals',
      'raw fan measurements are retained in source order; signed values and pressure reversals are not repaired',
      'the solver reports every positive mathematical intersection in the common measured flow domain; multiple roots are not assumed to be distinct stable physical states',
      'fan counts assume identical fans with equal flow sharing; electrical array current and power remain per-fan telemetry multiplied by fan count estimates',
      'no affinity-law RPM scaling, separate shroud-loss coefficient, CFD, thermal network, or component-temperature prediction is included',
      'the intersection assumes compatible static-pressure measurement bases and reference planes; the Cybenetics report label alone does not establish compatibility with a future MI50 fixture',
      'no measurement uncertainty distribution, covariance model, or M2 uncertainty sidecar is inferred',
    ],
    scenarios: allScenarios,
  };
}

export function summarizeMeasuredFanSensitivity(report) {
  if (!report || !Array.isArray(report.datasets) || !Array.isArray(report.scenarios)) {
    throw new TypeError('a measured-fan sensitivity report is required');
  }
  return report.datasets.map((dataset) => {
    const scenarios = report.scenarios.filter((scenario) => scenario.dataset_id === dataset.dataset_id);
    const solvedFlows = scenarios
      .filter((scenario) => scenario.status === 'unique_intersection' && scenario.roots.length === 1)
      .map((scenario) => scenario.roots[0].total_flow_cfm)
      .filter((value) => Number.isFinite(value));
    const relativeChanges = scenarios
      .filter((scenario) => scenario.baseline_comparison?.available)
      .map((scenario) => scenario.baseline_comparison.changes_from_baseline?.total_flow_cfm?.relative_change_percent)
      .filter((value) => typeof value === 'number' && Number.isFinite(value));
    return {
      dataset_id: dataset.dataset_id,
      label: dataset.label,
      baseline_status: dataset.baseline.status,
      baseline_total_flow_cfm: dataset.baseline.unique_root?.total_flow_cfm ?? null,
      grid_total_flow_min_cfm: solvedFlows.length ? Math.min(...solvedFlows) : null,
      grid_total_flow_max_cfm: solvedFlows.length ? Math.max(...solvedFlows) : null,
      relative_flow_change_min_percent: relativeChanges.length ? Math.min(...relativeChanges) : null,
      relative_flow_change_max_percent: relativeChanges.length ? Math.max(...relativeChanges) : null,
      status_counts: dataset.scenario_status_counts,
      scenario_count: scenarios.length,
      baseline_comparison_count: relativeChanges.length,
    };
  });
}
