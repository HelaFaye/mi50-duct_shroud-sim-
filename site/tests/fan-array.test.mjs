import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, resolve } from 'node:path';
import test from 'node:test';

import {
  advanceFanArray,
  createFanArray,
  setFanFault,
  setFanPwm,
  setFanTachometerAvailable,
  snapshotFanArray,
} from '../js/fan_array.js';

const here = dirname(fileURLToPath(import.meta.url));
const root = resolve(here, '../..');
const parity = JSON.parse(readFileSync(resolve(root, 'tests/fixtures/fan_array_v1_parity.json'), 'utf8'));

test('browser plant matches the shared Python/browser deterministic parity vector', () => {
  const array = createFanArray({
    fanCount: 1,
    initialRotorAnglesRad: [parity.input.initial_rotor_angle_rad],
  });
  setFanPwm(array, 'fan-1', parity.input.pwm_percent);
  const events = advanceFanArray(array, parity.input.advance_duration_s);
  const [fan] = snapshotFanArray(array);
  assert.ok(Math.abs(fan.rpm - parity.expected.rpm) < 1e-7);
  assert.ok(Math.abs(fan.rotorAngleRad - parity.expected.rotor_angle_rad) < 1e-9);
  assert.equal(events.length, parity.expected.tach_edge_count);
  assert.equal(events.at(-1).edgeIndex, parity.expected.last_tach_edge_index);
});

test('four fan instances retain independent PWM, RPM, rotor and tach state', () => {
  const array = createFanArray();
  [25, 50, 75, 100].forEach((pwm, index) => setFanPwm(array, `fan-${index + 1}`, pwm));
  advanceFanArray(array, 0.5);
  const fans = snapshotFanArray(array);
  assert.deepEqual(fans.map((fan) => fan.commandedPwmPercent), [25, 50, 75, 100]);
  assert.ok(fans.every((fan, index) => index === 0 || fans[index - 1].rpm < fan.rpm));
  assert.equal(new Set(fans.map((fan) => fan.rotorPhaseRad.toFixed(8))).size, 4);
  assert.ok(fans.every((fan) => fan.bladePassFrequencyHz > 0));
});

test('startup threshold and running hysteresis are separate', () => {
  const array = createFanArray({ fanCount: 1 });
  setFanPwm(array, 'fan-1', 24);
  advanceFanArray(array, 0.5);
  assert.equal(snapshotFanArray(array)[0].rpm, 0);
  setFanPwm(array, 'fan-1', 25);
  advanceFanArray(array, 0.5);
  assert.ok(snapshotFanArray(array)[0].rpm > 300);
  setFanPwm(array, 'fan-1', 21);
  advanceFanArray(array, 0.5);
  assert.ok(snapshotFanArray(array)[0].rpm >= 300);
});

test('stall locks rotor; disconnect coasts down; tach loss does not stop the fan', () => {
  const stalled = createFanArray({ fanCount: 1 });
  setFanPwm(stalled, 'fan-1', 100);
  advanceFanArray(stalled, 0.5);
  const angle = snapshotFanArray(stalled)[0].rotorAngleRad;
  setFanFault(stalled, 'fan-1', 'stalled');
  advanceFanArray(stalled, 0.5);
  assert.equal(snapshotFanArray(stalled)[0].rpm, 0);
  assert.equal(snapshotFanArray(stalled)[0].rotorAngleRad, angle);

  const disconnected = createFanArray({ fanCount: 1 });
  setFanPwm(disconnected, 'fan-1', 100);
  advanceFanArray(disconnected, 0.5);
  const rpmBefore = snapshotFanArray(disconnected)[0].rpm;
  setFanFault(disconnected, 'fan-1', 'disconnected');
  advanceFanArray(disconnected, 0.1);
  assert.ok(snapshotFanArray(disconnected)[0].rpm < rpmBefore);
  assert.ok(snapshotFanArray(disconnected)[0].rpm > 0);

  const tachLost = createFanArray({ fanCount: 1 });
  setFanPwm(tachLost, 'fan-1', 100);
  setFanTachometerAvailable(tachLost, 'fan-1', false);
  const events = advanceFanArray(tachLost, 0.5);
  assert.equal(events.length, 0);
  assert.ok(snapshotFanArray(tachLost)[0].rpm > 0);
});

test('single-step and partitioned advances preserve the same trajectory', () => {
  const one = createFanArray();
  const chunks = createFanArray();
  for (let i = 0; i < 4; i += 1) {
    setFanPwm(one, `fan-${i + 1}`, 100);
    setFanPwm(chunks, `fan-${i + 1}`, 100);
  }
  const oneEvents = advanceFanArray(one, 3);
  const chunkEvents = [];
  for (let index = 0; index < 30; index += 1) chunkEvents.push(...advanceFanArray(chunks, 0.1));
  assert.equal(oneEvents.length, chunkEvents.length);
  for (let index = 0; index < oneEvents.length; index += 1) {
    assert.equal(oneEvents[index].fanId, chunkEvents[index].fanId);
    assert.equal(oneEvents[index].edgeIndex, chunkEvents[index].edgeIndex);
    assert.ok(Math.abs(oneEvents[index].timeS - chunkEvents[index].timeS) < 1e-9);
  }
  const oneSnapshots = snapshotFanArray(one);
  const chunkSnapshots = snapshotFanArray(chunks);
  for (let index = 0; index < oneSnapshots.length; index += 1) {
    assert.ok(Math.abs(oneSnapshots[index].rpm - chunkSnapshots[index].rpm) < 1e-9);
    assert.ok(Math.abs(oneSnapshots[index].rotorAngleRad - chunkSnapshots[index].rotorAngleRad) < 1e-9);
  }
});

test('invalid commands, faults and backwards time fail closed', () => {
  const array = createFanArray({ fanCount: 1 });
  assert.throws(() => setFanPwm(array, 'fan-1', 101), /<= 100/);
  assert.throws(() => setFanFault(array, 'fan-1', 'unknown'), /fault must be/);
  assert.throws(() => advanceFanArray(array, -0.1), />= 0/);
  advanceFanArray(array, 1);
  assert.throws(() => advanceFanArray(array, -1), />= 0/);
  assert.throws(() => setFanPwm(array, 'missing', 50), /unknown fanId/);
});
