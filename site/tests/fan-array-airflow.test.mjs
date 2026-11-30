import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import test from 'node:test';

import { FANS } from '../js/fan_data.js';
import {
  createFanArrayAirflowInput,
  solveCommonPlenumAirflow,
} from '../js/fan_array_airflow.js';

const here = dirname(fileURLToPath(import.meta.url));
const root = resolve(here, '../..');
const fixture = JSON.parse(readFileSync(
  resolve(root, 'tests/fixtures/fan_array_airflow_v1_parity.json'), 'utf8',
));

function makeFan(source, fanId = 'fan-1') {
  return createFanArrayAirflowInput({
    fanId,
    modelId: 'synthetic-linear-fan',
    curvePoints: [[0, 10], [50, 5], [100, 0]],
    curveSource: source,
    referenceSpeedRpm: 1000,
    referenceSpeedEvidence: {
      value: 1000, unit: 'rpm', classification: 'synthetic',
      source, operating_conditions: 'synthetic unit test',
    },
    operatingSpeedRpm: 1000,
    operatingSpeedEvidence: {
      value: 1000, unit: 'rpm', classification: 'hypothetical',
      source: 'unit-test operating RPM', operating_conditions: 'virtual scenario',
    },
  });
}

function fanFromFixture(raw) {
  return createFanArrayAirflowInput({
    fanId: raw.fan_id,
    modelId: raw.model_id,
    curvePoints: raw.curve_points,
    curveSource: raw.curve_source,
    referenceSpeedRpm: raw.reference_speed_rpm,
    referenceSpeedEvidence: raw.reference_speed_evidence,
    operatingSpeedRpm: raw.operating_speed_rpm,
    operatingSpeedEvidence: raw.operating_speed_evidence,
  });
}

test('browser common-plenum airflow matches the shared Python parity vector', () => {
  const fans = fixture.fans.map(fanFromFixture);
  const output = solveCommonPlenumAirflow(fans, {
    systemPressureMmH2O: fixture.system.pressure_mmh2o,
    systemReferenceFlowCfm: fixture.system.reference_flow_cfm,
    systemSource: fixture.system.source,
  });
  assert.ok(Math.abs(output.total_flow_cfm - fixture.expected.total_flow_cfm) < 1e-8);
  assert.ok(Math.abs(output.common_static_pressure_mmh2o - fixture.expected.common_static_pressure_mmh2o) < 1e-9);
  assert.ok(Math.abs(output.system_pressure_drop_mmh2o - fixture.expected.system_pressure_drop_mmh2o) < 1e-9);
  assert.ok(Math.abs(output.pressure_residual_mmh2o - fixture.expected.pressure_residual_mmh2o) < 1e-9);
  assert.equal(output.system_model, 'quadratic_screening_approximation');
  assert.equal(output.fan_flow_model, 'common_plenum_parallel_fans');
  assert.equal(output.speed_scaling_model, 'fan_affinity_laws_v1');
  assert.equal(output.model_fidelity, 'reduced_order_common_plenum_affinity_law');
  assert.deepEqual(output.fans.map((fan) => fan.fan_id), fixture.expected.fans.map((fan) => fan.fan_id));
  for (let index = 0; index < output.fans.length; index += 1) {
    assert.ok(Math.abs(output.fans[index].speed_ratio - fixture.expected.fans[index].speed_ratio) < 1e-12);
    assert.ok(Math.abs(output.fans[index].flow_cfm - fixture.expected.fans[index].flow_cfm) < 1e-8);
    assert.equal(output.fans[index].operating_speed_rpm.classification, 'hypothetical');
  }
});

test('identical four-fan inputs share flow equally at one common pressure', () => {
  const fans = Array.from({ length: 4 }, (_, index) => makeFan('synthetic identical curve', 'fan-' + index));
  const output = solveCommonPlenumAirflow(fans, {
    systemPressureMmH2O: 2.5,
    systemReferenceFlowCfm: 80,
  });
  assert.equal(output.fans.length, 4);
  assert.ok(output.fans.every((fan) => Math.abs(fan.flow_cfm - output.fans[0].flow_cfm) < 1e-10));
  assert.ok(Math.abs(output.fans.reduce((sum, fan) => sum + fan.flow_cfm, 0) - output.total_flow_cfm) < 1e-10);
  assert.ok(Math.abs(output.common_static_pressure_mmh2o - output.system_pressure_drop_mmh2o) < 1e-8);
});

test('tabulated system curve is solved without extrapolation', () => {
  const output = solveCommonPlenumAirflow([makeFan('curve', 'one')], {
    systemCurve: {
      points: [[0, 0], [20, 0.5], [40, 2], [60, 4.5], [80, 8], [100, 12.5]],
      source: 'synthetic tabulated system curve',
    },
  });
  assert.ok(Math.abs(output.common_static_pressure_mmh2o - output.system_pressure_drop_mmh2o) < 1e-8);
  assert.equal(output.system_model, 'tabulated_system_curve');
  assert.equal(output.system_curve_source, 'synthetic tabulated system curve');
});

test('too-short system curve rejects extrapolation instead of inventing an intersection', () => {
  assert.throws(
    () => solveCommonPlenumAirflow([makeFan('curve', 'one')], {
      systemCurve: {
        points: [[0, 0], [10, 0.1], [20, 0.4]],
        source: 'short test system curve',
      },
    }),
    /system curve range is too short|does not cover any forward-flow point/,
  );
});

test('fan curve pressure must be strictly decreasing and both RPM values must be positive', () => {
  const base = {
    fanId: 'bad',
    modelId: 'synthetic',
    curveSource: 'test curve',
    referenceSpeedRpm: 1000,
    referenceSpeedEvidence: {
      value: 1000, unit: 'rpm', classification: 'synthetic',
      source: 'test', operating_conditions: 'test',
    },
    operatingSpeedRpm: 900,
    operatingSpeedEvidence: {
      value: 900, unit: 'rpm', classification: 'hypothetical',
      source: 'test', operating_conditions: 'test',
    },
  };
  assert.throws(
    () => createFanArrayAirflowInput({ ...base, curvePoints: [[0, 10], [50, 10], [100, 0]] }),
    /strictly decreasing pressure/,
  );
  assert.throws(
    () => createFanArrayAirflowInput({ ...base, curvePoints: [[0, 10], [50, 5], [100, 0]], operatingSpeedRpm: 0 }),
    /greater than zero/,
  );
});

test('RPM evidence must match values, units and provenance', () => {
  const base = {
    fanId: 'fan',
    modelId: 'synthetic',
    curvePoints: [[0, 10], [50, 5], [100, 0]],
    curveSource: 'synthetic curve',
    referenceSpeedRpm: 1000,
    referenceSpeedEvidence: {
      value: 999, unit: 'rpm', classification: 'synthetic',
      source: 'test', operating_conditions: 'test',
    },
    operatingSpeedRpm: 1000,
    operatingSpeedEvidence: {
      value: 1000, unit: 'rpm', classification: 'hypothetical',
      source: 'test', operating_conditions: 'test',
    },
  };
  assert.throws(() => createFanArrayAirflowInput(base), /must match the configured value/);
});

test('Advanced workbench provides an explicit four-fan common-plenum solver', () => {
  const html = readFileSync(resolve(root, 'site/index.html'), 'utf8');
  const app = readFileSync(resolve(root, 'site/js/app.js'), 'utf8');
  assert.match(html, /class="airflow-array-card panel advanced-only"/);
  assert.match(html, /id="airflow-array-controls"/);
  assert.match(html, /id="airflow-array-solve"/);
  assert.match(html, /id="airflow-array-results"/);
  assert.match(app, /const uncertaintyLabel = fanArrayElement/);
  assert.match(app, /id: 'airflow-fan-uncertainty-'/);
  assert.match(app, /standard_uncertainty: standardUncertainty/);
  assert.match(app, /Operating RPM standard uncertainty:/);
  assert.match(app, /System curve source/);
  assert.match(html, /common static pressure/i);
  assert.match(html, /affinity-law/i);
  assert.ok(app.includes('solveCommonPlenumAirflow'));
  assert.ok(app.includes('createFanArrayAirflowInput'));
});


test('all embedded manufacturer and digitized P-Q curves pass evidence-tagged airflow input validation', () => {
  assert.ok(FANS.length >= 4);
  const inputs = FANS.map((model) => {
    const classification = model.id.includes('digitized') ? 'derived' : 'manufacturer';
    const input = createFanArrayAirflowInput({
      fanId: 'catalog-' + model.id,
      modelId: model.id,
      curvePoints: model.points,
      curveSource: model.source,
      curveSha256: model.sha256,
      referenceSpeedRpm: model.rpm,
      referenceSpeedEvidence: {
        value: model.rpm, unit: 'rpm', classification,
        source: model.source,
        operating_conditions: model.label + '; reference P-Q curve at ' + model.rpm + ' RPM',
      },
      operatingSpeedRpm: model.rpm,
      operatingSpeedEvidence: {
        value: model.rpm, unit: 'rpm', classification: 'derived',
        source: 'Catalog reference operating point',
        operating_conditions: 'Operating RPM intentionally equals reference RPM; no speed scaling applied',
      },
    });
    assert.equal(input.curveSha256, model.sha256);
    assert.equal(input.curvePoints.length, model.points.length);
    assert.ok(Object.isFrozen(input));
    assert.ok(Object.isFrozen(input.curvePoints));
    assert.ok(input.curvePoints.every(Object.isFrozen));
    return input;
  });
  assert.equal(inputs.length, FANS.length);
  assert.throws(
    () => solveCommonPlenumAirflow([{
      fanId: 'unchecked',
      modelId: 'unchecked',
      curvePoints: [[0, 10], [50, 5], [100, 0]],
    }], { systemPressureMmH2O: 2, systemReferenceFlowCfm: 50 }),
    /validated inputs created by createFanArrayAirflowInput/,
  );
});
