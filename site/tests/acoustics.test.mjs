import assert from 'node:assert/strict';
import test from 'node:test';
import { bladePassPitch } from '../js/acoustics.js';

test('seven blades at 1,680 RPM produce a 196 Hz G3 blade-pass tone', () => {
  const result = bladePassPitch(7, 1680);
  assert.equal(result.frequencyHz, 196);
  assert.equal(result.midiNote, 55);
  assert.equal(result.noteName, 'G3');
  assert.ok(Math.abs(result.centsFromNote) < 1e-10);
});

test('nine-blade RPM mapping uses the same blade-pass equation', () => {
  const rpm = 60 * 196 / 9;
  const result = bladePassPitch(9, rpm);
  assert.ok(Math.abs(result.frequencyHz - 196) < 1e-12);
  assert.equal(result.noteName, 'G3');
});

test('pitch result reports signed cents from the nearest equal-tempered note', () => {
  const result = bladePassPitch(7, 1700);
  assert.ok(Number.isFinite(result.centsFromNote));
  assert.ok(Math.abs(result.centsFromNote) <= 50);
});

test('blade count must be a positive safe integer', () => {
  for (const value of [0, -1, 1.5, NaN, Infinity, '7']) {
    assert.throws(() => bladePassPitch(value, 1680), /bladeCount/);
  }
});

test('RPM must be finite and positive', () => {
  for (const value of [0, -1, NaN, Infinity, '1680']) {
    assert.throws(() => bladePassPitch(7, value), /rpm/);
  }
});
