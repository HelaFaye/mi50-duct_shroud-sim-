// Select one measured-fan configuration across a resistance-sensitivity report.
// This deliberately refuses to choose a root when a scenario has multiple intersections.
export function selectMeasuredFanResponse(report, selectors) {
  if (!report || !report.inputs || !Array.isArray(report.scenarios)) {
    throw new TypeError('a measured-fan sensitivity report is required');
  }
  if (!selectors || typeof selectors !== 'object') throw new TypeError('response selectors are required');
  const { datasetId, pwmPercent, fanCount } = selectors;
  if (typeof datasetId !== 'string' || !datasetId) throw new TypeError('datasetId must be a non-empty string');
  if (!Number.isInteger(pwmPercent) || pwmPercent < 0 || pwmPercent > 100) {
    throw new RangeError('pwmPercent must be an integer in 0..100');
  }
  if (!Number.isInteger(fanCount) || fanCount < 1 || fanCount > 4) {
    throw new RangeError('fanCount must be an integer in 1..4');
  }
  const dataset = report.datasets?.find((item) => item.dataset_id === datasetId);
  if (!dataset) throw new RangeError('selected dataset is not present in this report');
  if (!report.inputs.pwm_settings_percent?.includes(pwmPercent)) {
    throw new RangeError('selected PWM setting is not present in this report');
  }
  if (!report.inputs.fan_counts_parallel?.includes(fanCount)) {
    throw new RangeError('selected fan count is not present in this report');
  }

  const multipliers = report.inputs.system_resistance_multipliers;
  if (!Array.isArray(multipliers) || multipliers.length === 0
      || multipliers.some((value) => typeof value !== 'number' || !Number.isFinite(value) || value <= 0)) {
    throw new TypeError('report does not contain valid system-resistance multipliers');
  }
  const sortedMultipliers = [...new Set(multipliers)].sort((a, b) => a - b);
  if (sortedMultipliers.length !== multipliers.length) {
    throw new RangeError('report contains duplicate system-resistance multipliers');
  }

  const scenarios = report.scenarios.filter((scenario) =>
    scenario.dataset_id === datasetId
    && scenario.pwm_percent === pwmPercent
    && scenario.fan_count_parallel === fanCount);
  const byMultiplier = new Map(scenarios.map((scenario) => [scenario.system_resistance_multiplier, scenario]));
  const points = sortedMultipliers.map((multiplier) => {
    const scenario = byMultiplier.get(multiplier);
    if (!scenario) {
      return {
        resistance_multiplier: multiplier,
        status: 'missing_scenario',
        mathematical_intersection_count: 0,
        total_flow_cfm: null,
        array_power_w_estimate: null,
        array_current_a_estimate: null,
        interpolated_fan_speed_rpm: null,
        relative_flow_change_percent: null,
        relative_power_change_percent: null,
      };
    }
    const uniqueRoot = scenario.status === 'unique_intersection'
      && scenario.mathematical_intersection_count === 1
      && Array.isArray(scenario.roots)
      && scenario.roots.length === 1
      ? scenario.roots[0] : null;
    const comparison = scenario.baseline_comparison?.available
      ? scenario.baseline_comparison.changes_from_baseline : null;
    return {
      resistance_multiplier: multiplier,
      status: scenario.status,
      mathematical_intersection_count: scenario.mathematical_intersection_count ?? 0,
      total_flow_cfm: uniqueRoot?.total_flow_cfm ?? null,
      array_power_w_estimate: uniqueRoot?.array_power_w_estimate ?? null,
      array_current_a_estimate: uniqueRoot?.array_current_a_estimate ?? null,
      interpolated_fan_speed_rpm: uniqueRoot?.interpolated_fan_speed_rpm ?? null,
      relative_flow_change_percent: comparison?.total_flow_cfm?.relative_change_percent ?? null,
      relative_power_change_percent: comparison?.array_power_w_estimate?.relative_change_percent ?? null,
    };
  });
  return {
    dataset_id: datasetId,
    dataset_label: dataset.label,
    pwm_percent: pwmPercent,
    fan_count_parallel: fanCount,
    base_reference: report.inputs.base_quadratic_reference,
    points,
    unique_intersection_count: points.filter((point) => point.status === 'unique_intersection' && point.total_flow_cfm !== null).length,
    unavailable_count: points.filter((point) => point.status !== 'unique_intersection' || point.total_flow_cfm === null).length,
    limitations: [
      'resistance multipliers are hypothetical design-space scenarios, not measured MI50 resistance',
      'only exactly one isolated mathematical intersection is plotted; multiple roots are not collapsed to a chosen root',
      'array current and power are estimates from per-fan telemetry interpolated at the operating point and multiplied by fan count',
      'the comparison assumes compatible static-pressure measurement bases and reference planes; compatibility with a future MI50 fixture is not established',
    ],
  };
}
