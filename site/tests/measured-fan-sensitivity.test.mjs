import assert from 'node:assert/strict';
import test from 'node:test';
import { MEASURED_FANS } from '../js/measured_fan_data.js';
import { runMeasuredFanSensitivitySweep, summarizeMeasuredFanSensitivity } from '../js/measured_fan_sensitivity.js';

const defaults = {
  pwmValues: [20, 30, 40, 50, 60, 70, 80, 90, 100],
  fanCounts: [1, 2, 3, 4],
  resistanceMultipliers: [0.25, 0.5, 0.75, 1, 1.5, 2, 3, 4],
  systemPressureMmH2O: 2,
  systemReferenceFlowCfm: 50,
  baselinePwm: 100,
  baselineFanCount: 2,
};

test('four raw Noctua datasets produce the complete documented 1,152-scenario grid', () => {
  const report = runMeasuredFanSensitivitySweep(MEASURED_FANS, defaults);
  assert.equal(report.run.dataset_count, 4);
  assert.equal(report.run.scenario_count, 1152);
  assert.equal(report.scenarios.length, 1152);
  assert.deepEqual(report.datasets.map((item) => item.source_measurement_record_count), [80, 80, 80, 72]);
  assert.equal(new Set(report.datasets.map((item) => item.source_sha256)).size, 4);
  assert.equal(Object.values(report.run.status_counts).reduce((sum, value) => sum + value, 0), 1152);
  assert.equal(report.inputs.base_quadratic_reference.classification, 'hypothetical_screening_reference');
  assert.match(report.inputs.pressure_basis_note, /not established/);
  assert.ok(report.global_limitations.some((item) => /not measured MI50 resistance/.test(item)));
});

test('each fan dataset receives its own explicitly scoped baseline', () => {
  const report = runMeasuredFanSensitivitySweep(MEASURED_FANS, {
    ...defaults, pwmValues: [100], fanCounts: [2], resistanceMultipliers: [1],
  });
  assert.equal(report.run.scenario_count, 4);
  assert.equal(report.datasets.length, 4);
  for (const dataset of report.datasets) {
    assert.equal(dataset.baseline.pwm_percent, 100);
    assert.equal(dataset.baseline.fan_count_parallel, 2);
    assert.equal(dataset.baseline.resistance_multiplier, 1);
  }
  for (const scenario of report.scenarios) {
    assert.equal(scenario.baseline_comparison.available, scenario.status === 'unique_intersection');
  }
});

test('invalid and stalled PWM settings are retained as explicit solver errors', () => {
  const a12 = MEASURED_FANS.find((dataset) => dataset.report_id === '25FN4A');
  const report = runMeasuredFanSensitivitySweep([a12], {
    ...defaults, pwmValues: [10], fanCounts: [1], resistanceMultipliers: [1],
    baselinePwm: 10, baselineFanCount: 1,
  });
  assert.equal(report.run.scenario_count, 1);
  assert.equal(report.scenarios[0].status, 'solver_error');
  assert.match(report.scenarios[0].error, /flow must be strictly increasing/);
  assert.equal(report.datasets[0].baseline.relative_comparisons_available, false);
});

test('rejects incomplete or inconsistent baseline and resistance grids', () => {
  assert.throws(() => runMeasuredFanSensitivitySweep(MEASURED_FANS, {
    ...defaults, fanCounts: [1],
  }), /baselineFanCount/);
  assert.throws(() => runMeasuredFanSensitivitySweep(MEASURED_FANS, {
    ...defaults, resistanceMultipliers: [0.5, 2],
  }), /include 1.0/);
  assert.throws(() => runMeasuredFanSensitivitySweep(MEASURED_FANS, {
    ...defaults, pwmValues: [20, 20],
  }), /duplicates/);
});

test('browser dataset summary reports grid flow spans and baseline-relative deltas', () => {
  const report = runMeasuredFanSensitivitySweep(MEASURED_FANS, defaults);
  const summary = summarizeMeasuredFanSensitivity(report);
  assert.equal(summary.length, 4);
  const a12 = summary.find((item) => item.dataset_id === 'noctua_nf_a12x25_25FN4A');
  assert.ok(Math.abs(a12.baseline_total_flow_cfm - 44.232) < 0.01);
  assert.ok(Math.abs(a12.grid_total_flow_min_cfm - 2.99) < 0.02);
  assert.ok(Math.abs(a12.grid_total_flow_max_cfm - 88.46) < 0.02);
  assert.ok(Math.abs(a12.relative_flow_change_min_percent - (-93.2)) < 0.1);
  assert.ok(Math.abs(a12.relative_flow_change_max_percent - 100.0) < 0.1);
  assert.equal(a12.status_counts.unique_intersection, 288);
  assert.equal(a12.scenario_count, 288);
  assert.equal(a12.baseline_comparison_count, 288);
});
