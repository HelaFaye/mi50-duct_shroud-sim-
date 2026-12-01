import assert from 'node:assert/strict';
import test from 'node:test';
import { MEASURED_FANS } from '../js/measured_fan_data.js';
import { runMeasuredFanSensitivitySweep } from '../js/measured_fan_sensitivity.js';
import { selectMeasuredFanResponse } from '../js/measured_fan_response.js';

const options = {
  pwmValues: [20, 30, 40, 50, 60, 70, 80, 90, 100],
  fanCounts: [1, 2, 3, 4],
  resistanceMultipliers: [0.25, 0.5, 0.75, 1, 1.5, 2, 3, 4],
  systemPressureMmH2O: 2,
  systemReferenceFlowCfm: 50,
  baselinePwm: 100,
  baselineFanCount: 2,
};

test('M9 selects and orders one dataset/PWM/fan-count response across resistance', () => {
  const report = runMeasuredFanSensitivitySweep(MEASURED_FANS, options);
  const response = selectMeasuredFanResponse(report, {
    datasetId: 'noctua_nf_a12x25_25FN4A',
    pwmPercent: 100,
    fanCount: 2,
  });
  assert.equal(response.dataset_label, report.datasets[0].label);
  assert.deepEqual(response.points.map((point) => point.resistance_multiplier), options.resistanceMultipliers);
  assert.equal(response.points.length, 8);
  assert.equal(response.unique_intersection_count, 8);
  assert.equal(response.unavailable_count, 0);
  assert.ok(response.points.every((point) => Number.isFinite(point.total_flow_cfm)));
  assert.ok(response.points.every((point) => Number.isFinite(point.array_power_w_estimate)));
  assert.ok(response.points[0].total_flow_cfm > response.points.at(-1).total_flow_cfm);
  const baseline = response.points.find((point) => point.resistance_multiplier === 1);
  assert.ok(Math.abs(baseline.relative_flow_change_percent) < 1e-10);
  assert.ok(Math.abs(baseline.relative_power_change_percent) < 1e-10);
  assert.ok(response.limitations.some((item) => /not measured MI50 resistance/.test(item)));
});

test('M9 never chooses one root from a multiple-intersection scenario', () => {
  const root = {
    total_flow_cfm: 40,
    array_power_w_estimate: 3,
    array_current_a_estimate: 0.25,
    interpolated_fan_speed_rpm: 2000,
  };
  const report = {
    datasets: [{
      dataset_id: 'sample',
      label: 'Synthetic test dataset',
      baseline: { status: 'unique_intersection', unique_root: root },
    }],
    inputs: {
      pwm_settings_percent: [100],
      fan_counts_parallel: [2],
      system_resistance_multipliers: [1, 2],
      base_quadratic_reference: { pressure_mmh2o: 2, flow_cfm: 50 },
    },
    scenarios: [
      {
        dataset_id: 'sample', pwm_percent: 100, fan_count_parallel: 2,
        system_resistance_multiplier: 1, status: 'unique_intersection',
        mathematical_intersection_count: 1, roots: [root],
        baseline_comparison: { available: true, changes_from_baseline: {
          total_flow_cfm: { relative_change_percent: 0 },
          array_power_w_estimate: { relative_change_percent: 0 },
        } },
      },
      {
        dataset_id: 'sample', pwm_percent: 100, fan_count_parallel: 2,
        system_resistance_multiplier: 2, status: 'multiple_intersections',
        mathematical_intersection_count: 2, roots: [root, { ...root, total_flow_cfm: 42 }],
        baseline_comparison: { available: false, reason: 'multiple intersections' },
      },
    ],
  };
  const response = selectMeasuredFanResponse(report, { datasetId: 'sample', pwmPercent: 100, fanCount: 2 });
  assert.equal(response.points[1].status, 'multiple_intersections');
  assert.equal(response.points[1].mathematical_intersection_count, 2);
  assert.equal(response.points[1].total_flow_cfm, null);
  assert.equal(response.points[1].array_power_w_estimate, null);
  assert.equal(response.unavailable_count, 1);
});

test('M9 rejects selectors outside the generated report grid', () => {
  const report = runMeasuredFanSensitivitySweep(MEASURED_FANS, {
    ...options, pwmValues: [100], fanCounts: [2], resistanceMultipliers: [1],
  });
  assert.throws(() => selectMeasuredFanResponse(report, {
    datasetId: 'missing', pwmPercent: 100, fanCount: 2,
  }), /not present/);
  assert.throws(() => selectMeasuredFanResponse(report, {
    datasetId: report.datasets[0].dataset_id, pwmPercent: 50, fanCount: 2,
  }), /not present in this report/);
});
