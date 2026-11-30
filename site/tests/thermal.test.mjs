import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import test from 'node:test';

import {
  advanceThermalNetwork,
  createThermalNetwork,
  resetThermalNetwork,
  setThermalBoundaryResistance,
  setThermalBoundaryTemperature,
  setThermalHeatInput,
  solveThermalSteadyState,
} from '../js/thermal.js';

const here = dirname(fileURLToPath(import.meta.url));
const root = resolve(here, '../..');
const fixture = JSON.parse(readFileSync(
  resolve(root, 'tests/fixtures/thermal_network_v1_parity.json'), 'utf8',
));

function networkConfig() {
  const source = JSON.parse(JSON.stringify(fixture));
  return {
    schema_version: source.schema_version,
    model_id: source.model_id,
    nodes: source.nodes,
    internal_links: source.internal_links,
    boundaries: source.boundaries,
  };
}

function close(actual, expected, tolerance = 1e-9) {
  assert.ok(Math.abs(actual - expected) <= tolerance,
    'expected ' + actual + ' to match ' + expected + ' ± ' + tolerance);
}

function compare(actual, expected) {
  assert.equal(actual.solver_method, expected.solver_method);
  close(actual.time_s, expected.time_s);
  for (const [nodeId, temperature] of Object.entries(expected.node_temperatures_c)) {
    const state = actual.node_states.find((item) => item.node_id === nodeId);
    assert.ok(state, 'missing thermal node ' + nodeId);
    close(state.temperature_c, temperature);
  }
  assert.equal(actual.internal_heat_flows.length, 1);
  close(actual.internal_heat_flows[0].heat_flow_a_to_b_w, expected.internal_heat_flow_w);
  for (const [nodeId, heatFlow] of Object.entries(expected.boundary_heat_rejection_w)) {
    const flow = actual.boundary_heat_flows.find((item) => item.node_id === nodeId);
    assert.ok(flow, 'missing boundary flow for ' + nodeId);
    close(flow.heat_rejection_w, heatFlow);
  }
  close(actual.total_heat_storage_rate_w, expected.total_heat_storage_rate_w);
  close(actual.energy_balance_residual_w, expected.energy_balance_residual_w, 1e-9);
  assert.equal(actual.model_fidelity, 'reduced_order_lumped_thermal_network');
  assert.equal(actual.physical_validation_status, 'not_physically_validated');
}

test('browser thermal network matches shared Python transient and steady-state parity vectors', () => {
  const network = createThermalNetwork(networkConfig());
  const transient = advanceThermalNetwork(network, fixture.transient_duration_s);
  compare(transient, fixture.expected.transient);

  setThermalHeatInput(network, 'package', fixture.updates.heat_inputs_w.package);
  setThermalBoundaryTemperature(network, 'ambient', fixture.updates.boundary_temperatures_c.ambient);
  const steady = solveThermalSteadyState(network);
  compare(steady, fixture.expected.steady_state);

  const resistanceUpdate = fixture.updates.boundary_resistances[0];
  setThermalBoundaryResistance(
    network,
    resistanceUpdate.boundary_index,
    resistanceUpdate.resistance_k_per_w,
  );
  const resistanceUpdated = solveThermalSteadyState(network);
  compare(resistanceUpdated, fixture.expected.boundary_resistance_updated_steady_state);
});

test('browser implicit Euler reports storage and boundary rejection without losing energy', () => {
  const network = createThermalNetwork(networkConfig());
  const output = advanceThermalNetwork(network, fixture.transient_duration_s);
  close(
    output.total_heat_input_w,
    output.total_boundary_heat_rejection_w + output.total_heat_storage_rate_w,
    1e-9,
  );
});

test('steady-state solve rejects a component with no fixed-temperature boundary path', () => {
  const config = networkConfig();
  config.internal_links = [];
  config.nodes = [config.nodes[0], {
    ...config.nodes[1],
    node_id: 'isolated',
  }];
  config.boundaries = [config.boundaries[0]];
  assert.throws(
    () => solveThermalSteadyState(createThermalNetwork(config)),
    /without a fixed-temperature boundary path/,
  );
});

test('evidence units, positive resistances and nonzero time steps are enforced', () => {
  const config = networkConfig();
  config.nodes[0].heat_capacity_j_per_k = {
    ...config.nodes[0].heat_capacity_j_per_k, unit: 'W',
  };
  assert.throws(
    () => createThermalNetwork(config),
    (error) => error.message.includes('unit J/K'),
  );
  const network = createThermalNetwork(networkConfig());
  assert.throws(() => advanceThermalNetwork(network, 0), /duration_s must be positive/);
  assert.throws(() => setThermalBoundaryResistance(network, 8, fixture.updates.boundary_resistances[0].resistance_k_per_w), /unknown thermal boundary link index/);
  assert.throws(
    () => setThermalBoundaryResistance(network, 0, { ...fixture.updates.boundary_resistances[0].resistance_k_per_w, unit: 'W' }),
    (error) => error.message.includes("unit 'K/W'"),
  );
  assert.throws(() => setThermalBoundaryResistance(network, 0, { ...fixture.updates.boundary_resistances[0].resistance_k_per_w, value: 0 }), /must be positive/);
  assert.throws(
    () => setThermalHeatInput(network, 'package', { ...fixture.updates.heat_inputs_w.package, unit: 'J' }),
    /unit W/,
  );
});

test('reset restores initial temperatures, configured heat and boundary conditions', () => {
  const network = createThermalNetwork(networkConfig());
  advanceThermalNetwork(network, fixture.transient_duration_s);
  setThermalHeatInput(network, 'package', fixture.updates.heat_inputs_w.package);
  setThermalBoundaryTemperature(network, 'ambient', fixture.updates.boundary_temperatures_c.ambient);
  setThermalBoundaryResistance(network, 0, fixture.updates.boundary_resistances[0].resistance_k_per_w);
  resetThermalNetwork(network);
  assert.equal(network.timeS, 0);
  close(network.temperaturesC.get('package'), 20);
  close(network.heatInputsW.get('package').value, 10);
  close(network.boundaryTemperatures.get('ambient').value, 20);
  close(network.boundaryResistances[0].value, 2);
});

test('Advanced browser markup provides a schema-driven thermal network workbench', () => {
  const html = readFileSync(resolve(root, 'site/index.html'), 'utf8');
  const app = readFileSync(resolve(root, 'site/js/app.js'), 'utf8');
  assert.match(html, /class="thermal-card panel advanced-only"/);
  assert.match(html, /id="thermal-config"/);
  assert.match(html, /id="thermal-apply"/);
  assert.match(html, /id="thermal-steady"/);
  assert.match(html, /id="thermal-advance"/);
  assert.match(html, /No default MI50 thermal model is supplied/i);
  assert.match(app, /createThermalNetwork/);
  assert.match(app, /solveThermalSteadyState/);
  assert.match(app, /advanceThermalNetwork/);
});
