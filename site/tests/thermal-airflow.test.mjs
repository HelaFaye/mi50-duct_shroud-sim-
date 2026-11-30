import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import test from 'node:test';

import {
  createFanArrayAirflowInput,
  solveCommonPlenumAirflow,
} from '../js/fan_array_airflow.js';
import { createThermalNetwork, solveThermalSteadyState } from '../js/thermal.js';
import { applyAirflowThermalResistanceCurve } from '../js/thermal_airflow.js';

const here = dirname(fileURLToPath(import.meta.url));
const root = resolve(here, '../..');
const fixture = JSON.parse(readFileSync(
  resolve(root, 'tests/fixtures/airflow_thermal_coupling_v1_parity.json'), 'utf8',
));

function makeOperatingPoint() {
  const points = [[0, 10], [50, 5], [100, 0]];
  const fans = ['fan-a', 'fan-b'].map((fanId) => createFanArrayAirflowInput({
    fanId,
    modelId: 'synthetic-fan',
    curvePoints: points,
    curveSource: 'synthetic fan P-Q curve',
    referenceSpeedRpm: 1000,
    referenceSpeedEvidence: {
      value: 1000, unit: 'rpm', classification: 'synthetic',
      source: 'synthetic parity fan', operating_conditions: 'deterministic parity test',
    },
    operatingSpeedRpm: 1000,
    operatingSpeedEvidence: {
      value: 1000, unit: 'rpm', classification: 'hypothetical',
      source: 'synthetic parity RPM', operating_conditions: 'explicit test input',
    },
  }));
  return solveCommonPlenumAirflow(fans, {
    systemPressureMmH2O: 2.5,
    systemReferenceFlowCfm: 100,
    systemSource: 'synthetic thermal-airflow parity system',
  });
}

function thermalNetwork() {
  return createThermalNetwork({
    schema_version: '1.0',
    model_id: 'synthetic-thermal-airflow-network',
    nodes: [{
      node_id: 'gpu',
      heat_capacity_j_per_k: {
        value: 100, unit: 'J/K', classification: 'synthetic',
        source: 'test', operating_conditions: 'test only',
      },
      initial_temperature_c: {
        value: 25, unit: 'degC', classification: 'synthetic',
        source: 'test', operating_conditions: 'test only',
      },
      heat_input_w: {
        value: 30, unit: 'W', classification: 'synthetic',
        source: 'test', operating_conditions: 'test only',
      },
    }],
    internal_links: [],
    boundaries: [{
      node_id: 'gpu',
      boundary_id: 'ambient',
      temperature_c: {
        value: 20, unit: 'degC', classification: 'synthetic',
        source: 'test ambient', operating_conditions: 'test only',
      },
      resistance_k_per_w: {
        value: 2, unit: 'K/W', classification: 'hypothetical',
        source: 'base resistance before map application', operating_conditions: 'test only',
      },
    }],
  });
}

test('browser airflow-to-thermal resistance map matches the shared Python parity vector', () => {
  const network = thermalNetwork();
  const operatingPoint = makeOperatingPoint();
  const result = applyAirflowThermalResistanceCurve(network, {
    boundaryIndex: 0,
    operatingPoint,
    curveConfig: fixture.curve,
  });
  assert.ok(Math.abs(operatingPoint.total_flow_cfm - fixture.expected.total_flow_cfm) < 1e-8);
  assert.ok(Math.abs(result.interpolation_fraction - fixture.expected.interpolation_fraction) < 1e-9);
  assert.ok(Math.abs(result.resistance_k_per_w.value - fixture.expected.resistance_k_per_w) < 1e-9);
  assert.equal(result.airflow_cfm.classification, 'derived');
  assert.equal(result.resistance_k_per_w.classification, 'derived');
  assert.equal(result.model_fidelity, 'user_calibrated_airflow_thermal_resistance_map');
  assert.equal(result.physical_validation_status, 'not_physically_validated');
  assert.equal(result.uncertainty_propagation, 'not_propagated');
  assert.ok(Math.abs(network.boundaryResistances[0].value - fixture.expected.resistance_k_per_w) < 1e-9);
  const thermal = solveThermalSteadyState(network);
  assert.ok(Math.abs(thermal.node_states[0].temperature_c
    - (20 + 30 * fixture.expected.resistance_k_per_w)) < 1e-9);
});

test('exact calibration point preserves supplied resistance classification and uncertainty', () => {
  const operatingPoint = makeOperatingPoint();
  const flow = operatingPoint.total_flow_cfm;
  const curve = {
    ...fixture.curve,
    points: [
      fixture.curve.points[0],
      {
        flow_cfm: {
          value: flow, unit: 'CFM', classification: 'measured',
          source: 'exact airflow calibration point', operating_conditions: 'synthetic test',
        },
        resistance_k_per_w: {
          value: 2.5, unit: 'K/W', classification: 'measured',
          source: 'exact resistance measurement', operating_conditions: 'synthetic test',
          standard_uncertainty: 0.1,
        },
      },
      {
        flow_cfm: {
          value: 200, unit: 'CFM', classification: 'synthetic',
          source: 'upper flow point', operating_conditions: 'synthetic test',
        },
        resistance_k_per_w: {
          value: 2, unit: 'K/W', classification: 'synthetic',
          source: 'upper resistance point', operating_conditions: 'synthetic test',
        },
      },
    ],
  };
  const result = applyAirflowThermalResistanceCurve(thermalNetwork(), {
    boundaryIndex: 0, operatingPoint, curveConfig: curve,
  });
  assert.equal(result.resistance_k_per_w.value, 2.5);
  assert.equal(result.resistance_k_per_w.classification, 'measured');
  assert.equal(result.resistance_k_per_w.standard_uncertainty, 0.1);
  assert.equal(result.interpolation_fraction, 0);
});

test('airflow beyond the user calibration range is rejected without extrapolation', () => {
  const network = thermalNetwork();
  const narrowCurve = {
    ...fixture.curve,
    points: fixture.curve.points.map((point) => ({
      ...point,
      flow_cfm: { ...point.flow_cfm, value: point.flow_cfm.value / 100 },
    })),
  };
  assert.throws(
    () => applyAirflowThermalResistanceCurve(network, {
      boundaryIndex: 0,
      operatingPoint: makeOperatingPoint(),
      curveConfig: narrowCurve,
    }),
    /extrapolation is disabled/,
  );
  assert.equal(network.boundaryResistances[0].value, 2);
});

test('invalid map units, non-monotone flow points and unknown boundaries fail closed', () => {
  const operatingPoint = makeOperatingPoint();
  const network = thermalNetwork();
  const wrongUnit = structuredClone(fixture.curve);
  wrongUnit.points[0].resistance_k_per_w.unit = 'W';
  assert.throws(() => applyAirflowThermalResistanceCurve(network, {
    boundaryIndex: 0, operatingPoint, curveConfig: wrongUnit,
  }), (error) => error.message.includes('unit K/W'));
  const unordered = structuredClone(fixture.curve);
  [unordered.points[0], unordered.points[1]] = [unordered.points[1], unordered.points[0]];
  assert.throws(() => applyAirflowThermalResistanceCurve(network, {
    boundaryIndex: 0, operatingPoint, curveConfig: unordered,
  }), /strictly increasing/);
  assert.throws(() => applyAirflowThermalResistanceCurve(network, {
    boundaryIndex: 3, operatingPoint, curveConfig: fixture.curve,
  }), /unknown thermal boundary link index/);
});

test('Advanced thermal workbench exposes only a user-supplied airflow resistance map', () => {
  const html = readFileSync(resolve(root, 'site/index.html'), 'utf8');
  const app = readFileSync(resolve(root, 'site/js/app.js'), 'utf8');
  assert.match(html, /id="thermal-airflow-map"/);
  assert.match(html, /id="thermal-airflow-boundary-index"/);
  assert.match(html, /id="thermal-airflow-apply"/);
  assert.match(html, /No default MI50 airflow-to-thermal calibration/i);
  assert.match(app, /applyAirflowThermalResistanceCurve/);
  assert.match(app, /airflowArrayLastResult/);
  assert.ok(app.includes('applyButton.disabled = !thermalNetwork || !airflowArrayLastResult'));
  assert.ok(app.includes('function applyThermalAirflowMap()'));
  assert.match(app, /thermalAirflowAppliedOperatingPoint/);
});
