import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, resolve } from 'node:path';
import test from 'node:test';

import { SYNTHETIC_FAN_CHARACTERIZATION, createFanArray } from '../js/fan_array.js';
import {
  MAX_COMMAND_PWM_PERCENT,
  createFanArrayControlSimulator,
  createSyntheticControllerConfig,
  FanRpmController,
} from '../js/fan_controller.js';

const here = dirname(fileURLToPath(import.meta.url));
const root = resolve(here, '../..');
const parity = JSON.parse(readFileSync(
  resolve(root, 'tests/fixtures/fan_controller_v1_parity.json'), 'utf8',
));

function close(actual, expected, tolerance = 1e-9) {
  if (expected === null) assert.equal(actual, null);
  else assert.ok(Math.abs(actual - expected) <= tolerance,
    'expected ' + actual + ' to match ' + expected + ' ± ' + tolerance);
}

test('browser controller matches the shared Python reference trace', () => {
  const raw = parity.characterization;
  const characterization = {
    ...SYNTHETIC_FAN_CHARACTERIZATION,
    modelId: raw.model_id,
    bladeCount: raw.blade_count,
    tachPulsesPerRevolution: raw.tach_pulses_per_revolution,
    rpmPwmPoints: raw.rpm_pwm_points,
    minimumStableRpm: raw.minimum_stable_rpm,
    startPwmPercent: raw.start_pwm_percent,
    minimumRunningPwmPercent: raw.minimum_running_pwm_percent,
    riseTimeConstantS: raw.rise_time_constant_s,
    fallTimeConstantS: raw.fall_time_constant_s,
  };
  const controller = new FanRpmController('fan-1', characterization, parity.config);
  const outputs = [];
  for (const action of parity.actions) {
    if (action.type === 'edge') controller.observeTachEdge(action.edge);
    else if (action.type === 'step') outputs.push(controller.step(action.timeS));
    else if (action.type === 'reset') controller.reset(action.timeS);
    else if (action.type === 'setTarget') {
      controller.setTargetRpm(action.targetRpm, action.timeS, {
        value: action.targetRpm,
        unit: 'rpm',
        classification: 'synthetic',
        source: 'shared controller parity fixture',
        operatingConditions: 'deterministic software trace; not measured',
      });
    } else throw new Error('unknown parity action ' + action.type);
  }
  assert.equal(outputs.length, parity.expected.length);
  for (let index = 0; index < outputs.length; index += 1) {
    const actual = outputs[index];
    const expected = parity.expected[index];
    assert.equal(actual.status, expected.status, 'status at t=' + expected.timeS);
    assert.equal(actual.tachEdgeCount, expected.tachEdgeCount);
    assert.equal(actual.outputSaturated, expected.outputSaturated);
    for (const field of [
      'timeS', 'targetRpm', 'measuredRpm', 'rpmError', 'commandedPwmPercent',
      'integralPercent', 'lastTachEdgeTimeS',
    ]) close(actual[field], expected[field], 1e-9);
    assert.equal(actual.modelFidelity, 'virtual_controller_simulation');
  }
});

test('controller ticks do not invent tach measurements', () => {
  const controller = new FanRpmController(
    'fan-1',
    SYNTHETIC_FAN_CHARACTERIZATION,
    createSyntheticControllerConfig(),
  );
  const output = controller.step(0.05);
  assert.equal(output.status, 'starting');
  assert.equal(output.measuredRpm, null);
  assert.equal(output.tachEdgeCount, 0);
});

test('conditional anti-windup prevents integrator growth into upper PWM saturation', () => {
  const controller = new FanRpmController(
    'fan-1',
    SYNTHETIC_FAN_CHARACTERIZATION,
    createSyntheticControllerConfig({
      feedForwardPwmPercent: MAX_COMMAND_PWM_PERCENT,
      kpPercent: 100,
      kiPercentPerS: 200,
      startupHoldS: 0,
      maxPwmSlewRatePercentS: null,
    }),
  );
  controller.step(0.05);
  controller.observeTachEdge({
    fanId: 'fan-1', edgeIndex: 0, timeS: 0.05, observedTimeS: 0.05, rotorAngleRad: 0,
  });
  controller.observeTachEdge({
    fanId: 'fan-1', edgeIndex: 2, timeS: 0.25, observedTimeS: 0.25, rotorAngleRad: Math.PI,
  });
  // Firmware contract: a second qualifying interval before RUNNING.
  controller.observeTachEdge({
    fanId: 'fan-1', edgeIndex: 4, timeS: 0.45, observedTimeS: 0.45, rotorAngleRad: 0,
  });
  const output = controller.step(0.45);
  assert.equal(output.status, 'running');
  assert.equal(output.commandedPwmPercent, MAX_COMMAND_PWM_PERCENT);
  assert.equal(output.integralPercent, 0);
  assert.equal(output.outputSaturated, true);
});

test('four controller instances close the loop from plant tach events independently', () => {
  const plant = createFanArray({ fanCount: 4 });
  const configurations = Object.fromEntries(plant.fans.map((fan, index) => [
    fan.fanId,
    createSyntheticControllerConfig({
      targetRpm: 400 + index * 150,
      startupDelayS: index * 0.1,
    }),
  ]));
  const simulator = createFanArrayControlSimulator(plant, configurations);
  simulator.advance(3);
  const results = simulator.snapshots();
  assert.equal(results.length, 4);
  assert.ok(results.every(({ controller }) => controller.status === 'running'));
  assert.equal(new Set(results.map(({ controller }) => controller.targetRpm)).size, 4);
  assert.ok(results.every(({ controller }) => controller.tachEdgeCount > 0));
  assert.ok(results.every(({ fan, controller }) =>
    fan.commandedPwmPercent === controller.commandedPwmPercent));
  assert.ok(simulator.controlTrace.length > 4);
});

test('tach loss reaches fail-safe and recovers from new observed edges', () => {
  const plant = createFanArray({ fanCount: 1 });
  const simulator = createFanArrayControlSimulator(plant, {
    'fan-1': createSyntheticControllerConfig({ startupHoldS: 0.1 }),
  });
  simulator.advance(1);
  assert.equal(simulator.controllerOutput('fan-1').status, 'running');
  simulator.setTachometerAvailable('fan-1', false);
  simulator.advance(0.5);
  assert.equal(simulator.controllerOutput('fan-1').status, 'tach_timeout');
  assert.equal(simulator.controllerOutput('fan-1').commandedPwmPercent, MAX_COMMAND_PWM_PERCENT);
  simulator.setTachometerAvailable('fan-1', true);
  simulator.advance(0.8);
  assert.equal(simulator.controllerOutput('fan-1').status, 'running');
});

test('controller configuration provenance and invalid time fail closed', () => {
  const original = createSyntheticControllerConfig();
  const config = {
    ...original,
    parameterEvidence: {
      ...original.parameterEvidence,
      targetRpm: { ...original.parameterEvidence.targetRpm, value: 800 },
    },
  };
  assert.throws(
    () => new FanRpmController('fan-1', SYNTHETIC_FAN_CHARACTERIZATION, config),
    /parameterEvidence/,
  );
  const controller = new FanRpmController(
    'fan-1', SYNTHETIC_FAN_CHARACTERIZATION, createSyntheticControllerConfig(),
  );
  assert.equal(controller.config.parameterEvidence.targetRpm.value, 700);
  assert.throws(() => controller.step(-0.1), />= 0/);
  controller.step(0.1);
  assert.throws(() => controller.step(0.05), /cannot move backwards/);
});

test('Advanced browser panel contains the controller opt-in and target controls', () => {
  const html = readFileSync(resolve(root, 'site/index.html'), 'utf8');
  const app = readFileSync(resolve(root, 'site/js/app.js'), 'utf8');
  assert.match(html, /id="fan-array-controller-enabled"/);
  assert.match(html, /id="fan-array-targets"/);
  assert.match(html, /tach-edge events/i);
  assert.match(app, /createFanArrayControlSimulator/);
  assert.match(app, /controllerOutput/);
});
