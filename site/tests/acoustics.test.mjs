import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import test from 'node:test';
import { runAcousticWorkbench, bladePassFrequencyHz, createAcousticFrequencyGrid } from '../js/acoustics.js';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '../..');
const fixture = JSON.parse(readFileSync(resolve(root, 'tests/fixtures/acoustic_workbench_v1_parity.json'), 'utf8'));
function close(actual, expected, tolerance = 1e-10) {
  assert.ok(Number.isFinite(actual) && Math.abs(actual - expected) <= tolerance,
    'expected ' + actual + ' to match ' + expected + ' ± ' + tolerance);
}

test('frequency grid and BPF calculation retain the Python reference contract', () => {
  assert.equal(bladePassFrequencyHz(1800, 7), 210);
  const grid = createAcousticFrequencyGrid({sample_rate_hz:48000,sample_count:48000});
  assert.equal(grid.frequencyResolutionHz, 1);
  assert.equal(grid.nyquistFrequencyHz, 24000);
  assert.equal(grid.durationS, 1);
  assert.equal(grid.frequenciesHz.length, 24001);
  assert.throws(() => grid.validateToneFrequency(24000.01), /exceeds Nyquist/);
});

test('multi-receiver coherent tone and broadband outputs match the shared Python parity fixture', () => {
  const result = runAcousticWorkbench(fixture.config);
  assert.equal(result.model_fidelity, 'frequency_domain_reduced_order');
  assert.equal(result.physical_validation_status, 'not_physically_validated');
  for (const receiver of result.receivers) {
    const expected = fixture.expected[receiver.receiver_id];
    assert.ok(expected);
    assert.equal(receiver.tonal_lines.length, expected.tonal_lines.length);
    for (let index = 0; index < expected.tonal_lines.length; index += 1) {
      const actual = receiver.tonal_lines[index];
      const wanted = expected.tonal_lines[index];
      close(actual.frequency_hz, wanted.frequency_hz);
      assert.deepEqual(actual.source_ids, wanted.source_ids);
      close(actual.complex_amplitude_rms.real, wanted.real);
      close(actual.complex_amplitude_rms.imag, wanted.imag);
      close(actual.amplitude_magnitude_rms, wanted.magnitude);
      assert.equal(actual.calibrated_absolute_pressure, false);
      assert.equal(actual.spl_db, null);
    }
    assert.deepEqual(receiver.broadband_spectrum.psd_values, expected.broadband.psd_values);
    close(receiver.broadband_spectrum.mean_square, expected.broadband.mean_square);
    close(receiver.broadband_spectrum.rms_amplitude, expected.broadband.rms_amplitude);
    assert.equal(receiver.broadband_spectrum.calibrated_absolute, false);
    assert.equal(receiver.broadband_spectrum.spl_db, null);
    assert.equal(receiver.broadband_spectrum.correlation_model, 'uncorrelated');
  }
});

test('unequal RPM tones remain separate spectral lines', () => {
  const lines = runAcousticWorkbench(fixture.config).receivers[0].tonal_lines;
  assert.equal(lines.length, 3);
  assert.notEqual(lines[0].frequency_hz, lines[1].frequency_hz);
  close(lines[2].complex_amplitude_rms.imag, 0.25 * Math.sin(0.7));
});

test('calibrated absolute SPL requires amplitude, phase, and path calibration evidence', () => {
  const config = structuredClone(fixture.config);
  config.receivers = [config.receivers[0]];
  config.tonal_sources = [structuredClone(config.tonal_sources[0])];
  config.broadband_sources = [];
  config.transfer_functions = [structuredClone(config.transfer_functions[0])];
  const tone = config.tonal_sources[0];
  tone.amplitude = {value:0.002,unit:'Pa_rms',classification:'measured',source:'calibrated microphone',operating_conditions:'bench calibration'};
  tone.rotor_reference_offset_rad.classification = 'measured';
  tone.source_phase_offset_rad.classification = 'measured';
  tone.calibrated_absolute_pressure = true;
  const path = config.transfer_functions[0];
  path.calibrated_absolute = true;
  for (const point of path.points) {
    point.gain_real.classification = 'measured';
    point.gain_imag.classification = 'measured';
  }
  const line = runAcousticWorkbench(config).receivers[0].tonal_lines[0];
  assert.equal(line.calibrated_absolute_pressure, true);
  close(line.spl_db, 40);
});

test('out-of-domain transfer interpolation, unsupported correlation, and invalid evidence fail closed', () => {
  const extrapolation = structuredClone(fixture.config);
  extrapolation.transfer_functions[0].points = [
    {...extrapolation.transfer_functions[0].points[0],frequency_hz:200},
    {...extrapolation.transfer_functions[0].points[1],frequency_hz:400},
  ];
  assert.throws(() => runAcousticWorkbench(extrapolation), /outside transfer-function range.*extrapolation is disabled/);
  const correlation = structuredClone(fixture.config);
  correlation.broadband_correlation_model = 'partially_correlated';
  assert.throws(() => runAcousticWorkbench(correlation), /only the explicit 'uncorrelated'/);
  const invalid = structuredClone(fixture.config);
  invalid.tonal_sources[0].amplitude.standard_uncertainty = -1;
  assert.throws(() => runAcousticWorkbench(invalid), /standard_uncertainty must be >= 0/);
  const duplicate = structuredClone(fixture.config);
  duplicate.tonal_sources.push(structuredClone(duplicate.tonal_sources[0]));
  assert.throws(() => runAcousticWorkbench(duplicate), /duplicate tonal component/);
  const mixed = structuredClone(fixture.config);
  mixed.tonal_sources[1].amplitude.unit = 'Pa_rms';
  assert.throws(() => runAcousticWorkbench(mixed), /mixed amplitude units/);
});
