// Browser reference port of analysis/acoustics/model.py.
// This v1 engine never infers source loudness or phase from RPM/P-Q data.
export const MODEL_FIDELITY = 'frequency_domain_reduced_order';
export const PHYSICAL_VALIDATION_STATUS = 'not_physically_validated';
export const SOUND_PRESSURE_REFERENCE_PA_RMS = 20e-6;
const EVIDENCE_CLASSES = new Set(['manufacturer', 'measured', 'derived', 'hypothetical', 'synthetic']);
const CALIBRATED_CLASSES = new Set(['measured', 'derived']);

function finite(value, name, minimum = null) {
  if (typeof value !== 'number' || !Number.isFinite(value)) throw new TypeError(name + ' must be a finite number');
  if (minimum !== null && value < minimum) throw new RangeError(name + ' must be >= ' + minimum);
  return value;
}
function identifier(value, name) {
  if (typeof value !== 'string' || !value.trim()) throw new TypeError(name + ' must be a non-empty string');
  return value;
}
function integer(value, name, minimum = 1) {
  if (!Number.isInteger(value) || value < minimum) throw new TypeError(name + ' must be an integer >= ' + minimum);
  return value;
}
function evidence(record, name, unit, minimum = null) {
  if (!record || typeof record !== 'object' || Array.isArray(record)) throw new TypeError(name + ' must be a parameter-evidence record');
  finite(record.value, name + '.value', minimum);
  if (record.unit !== unit) throw new TypeError(name + ' must use unit ' + unit);
  if (!EVIDENCE_CLASSES.has(record.classification)) throw new TypeError(name + '.classification is not recognized');
  identifier(record.source, name + '.source');
  identifier(record.operating_conditions, name + '.operating_conditions');
  if (record.standard_uncertainty !== undefined) finite(record.standard_uncertainty, name + '.standard_uncertainty', 0);
  return Object.freeze({ ...record });
}
function requireCalibrated(record, name) {
  if (!CALIBRATED_CLASSES.has(record.classification)) throw new RangeError(name + ' requires measured or derived evidence');
}
function levelDb(rms) {
  return rms > 0 ? 20 * Math.log10(rms / SOUND_PRESSURE_REFERENCE_PA_RMS) : null;
}
function versionOne(record, name) {
  if (!record || record.schema_version !== '1.0') throw new TypeError(name + '.schema_version must be "1.0"');
}

export function bladePassFrequencyHz(rpm, bladeCount) {
  finite(rpm, 'rpm', 0);
  integer(bladeCount, 'blade_count');
  return rpm / 60 * bladeCount;
}

export function createAcousticFrequencyGrid(config) {
  if (!config || typeof config !== 'object' || Array.isArray(config)) throw new TypeError('frequency_grid must be an object');
  const sampleRateHz = finite(config.sample_rate_hz, 'sample_rate_hz', 0);
  if (sampleRateHz <= 0) throw new RangeError('sample_rate_hz must be positive');
  const sampleCount = integer(config.sample_count, 'sample_count', 2);
  const frequencyResolutionHz = sampleRateHz / sampleCount;
  const frequenciesHz = Object.freeze(Array.from(
    { length: Math.floor(sampleCount / 2) + 1 },
    (_, index) => index * frequencyResolutionHz,
  ));
  return Object.freeze({
    sampleRateHz,
    sampleCount,
    frequencyResolutionHz,
    nyquistFrequencyHz: sampleRateHz / 2,
    durationS: sampleCount / sampleRateHz,
    frequenciesHz,
    validateToneFrequency(value) {
      const frequency = finite(value, 'frequency_hz', 0);
      if (frequency > sampleRateHz / 2) {
        throw new RangeError('tone frequency ' + frequency + ' Hz exceeds Nyquist (' + sampleRateHz / 2 + ' Hz)');
      }
      return frequency;
    },
  });
}

export function createAcousticReceiver(config) {
  if (!config || typeof config !== 'object' || Array.isArray(config)) throw new TypeError('receiver must be an object');
  const receiverId = identifier(config.receiver_id, 'receiver_id');
  if (!Array.isArray(config.position_m) || config.position_m.length !== 3) {
    throw new TypeError('position_m must contain exactly three coordinates');
  }
  return Object.freeze({
    receiverId,
    positionM: Object.freeze(config.position_m.map((value) => finite(value, 'receiver position coordinate'))),
  });
}

export function createAcousticTransferFunction(config) {
  if (!config || typeof config !== 'object' || Array.isArray(config)) throw new TypeError('transfer function must be an object');
  const receiverId = identifier(config.receiver_id, 'receiver_id');
  const sourceId = identifier(config.source_id, 'source_id');
  if (typeof config.calibrated_absolute !== 'boolean') throw new TypeError('calibrated_absolute must be a boolean');
  if (!Array.isArray(config.points) || config.points.length < 2) throw new TypeError('transfer function needs at least two points');
  const points = config.points.map((point) => Object.freeze({
    frequencyHz: finite(point.frequency_hz, 'frequency_hz', 0),
    gainReal: evidence(point.gain_real, 'gain_real', '1'),
    gainImag: evidence(point.gain_imag, 'gain_imag', '1'),
  }));
  for (let index = 1; index < points.length; index += 1) {
    if (points[index].frequencyHz <= points[index - 1].frequencyHz) {
      throw new RangeError('transfer-function frequencies must be strictly increasing');
    }
  }
  if (config.calibrated_absolute) {
    for (const point of points) {
      requireCalibrated(point.gainReal, 'calibrated transfer gain');
      requireCalibrated(point.gainImag, 'calibrated transfer gain');
    }
  }
  return Object.freeze({
    receiverId,
    sourceId,
    points: Object.freeze(points),
    calibratedAbsolute: config.calibrated_absolute,
    frequencyRangeHz: Object.freeze([points[0].frequencyHz, points.at(-1).frequencyHz]),
  });
}

function interpolateTransfer(path, value) {
  const frequency = finite(value, 'frequency_hz', 0);
  const [low, high] = path.frequencyRangeHz;
  if (frequency < low || frequency > high) {
    throw new RangeError(
      'frequency ' + frequency + ' Hz is outside transfer-function range (' + low + '–' + high
      + ' Hz); extrapolation is disabled',
    );
  }
  for (const point of path.points) {
    if (frequency === point.frequencyHz) return { real: point.gainReal.value, imag: point.gainImag.value };
  }
  for (let index = 0; index < path.points.length - 1; index += 1) {
    const left = path.points[index];
    const right = path.points[index + 1];
    if (left.frequencyHz < frequency && frequency < right.frequencyHz) {
      const fraction = (frequency - left.frequencyHz) / (right.frequencyHz - left.frequencyHz);
      return {
        real: left.gainReal.value + (right.gainReal.value - left.gainReal.value) * fraction,
        imag: left.gainImag.value + (right.gainImag.value - left.gainImag.value) * fraction,
      };
    }
  }
  throw new Error('could not locate frequency inside transfer-function range');
}

export function createTonalSource(config) {
  if (!config || typeof config !== 'object' || Array.isArray(config)) throw new TypeError('tonal source must be an object');
  const fanId = identifier(config.fan_id, 'fan_id');
  const rpm = finite(config.rpm, 'rpm', 0);
  if (rpm <= 0) throw new RangeError('tonal sources require positive RPM; stopped fans have no BPF tone');
  const bladeCount = integer(config.blade_count, 'blade_count');
  const rotorAngleRad = finite(config.rotor_angle_rad, 'rotor_angle_rad');
  const harmonicNumber = integer(config.harmonic_number, 'harmonic_number');
  const amplitudeUnit = config.amplitude?.unit;
  if (amplitudeUnit !== 'Pa_rms' && amplitudeUnit !== 'relative') {
    throw new TypeError("amplitude unit must be 'Pa_rms' or 'relative'");
  }
  const amplitude = evidence(config.amplitude, 'amplitude', amplitudeUnit, 0);
  const rotorReference = evidence(config.rotor_reference_offset_rad, 'rotor_reference_offset_rad', 'rad');
  const sourcePhase = evidence(config.source_phase_offset_rad, 'source_phase_offset_rad', 'rad');
  if (typeof config.calibrated_absolute_pressure !== 'boolean') throw new TypeError('calibrated_absolute_pressure must be a boolean');
  if (config.calibrated_absolute_pressure) {
    if (amplitude.unit !== 'Pa_rms') throw new RangeError('calibrated absolute source amplitude must use Pa_rms');
    requireCalibrated(amplitude, 'calibrated absolute source amplitude');
    requireCalibrated(rotorReference, 'calibrated rotor reference');
    requireCalibrated(sourcePhase, 'calibrated acoustic phase reference');
  }
  const bpf = bladePassFrequencyHz(rpm, bladeCount);
  const phase = harmonicNumber * bladeCount * (rotorAngleRad + rotorReference.value) + sourcePhase.value;
  return Object.freeze({
    fanId,
    rpm,
    bladeCount,
    rotorAngleRad,
    harmonicNumber,
    amplitude,
    rotorReference,
    sourcePhase,
    calibratedAbsolutePressure: config.calibrated_absolute_pressure,
    bladePassFrequencyHz: bpf,
    frequencyHz: bpf * harmonicNumber,
    sourcePhaseRad: phase,
  });
}

export function createBroadbandSourceSpectrum(config, grid) {
  if (!config || typeof config !== 'object' || Array.isArray(config)) throw new TypeError('broadband source must be an object');
  const sourceId = identifier(config.source_id, 'source_id');
  if (!Array.isArray(config.psd_values)) throw new TypeError('psd_values must be an array');
  const psdValues = Object.freeze(config.psd_values.map((value) => finite(value, 'PSD value', 0)));
  if (psdValues.length !== grid.frequenciesHz.length) throw new RangeError('PSD value count must match the one-sided frequency grid');
  if (config.unit !== 'Pa2_per_Hz' && config.unit !== 'relative2_per_Hz') {
    throw new TypeError("PSD unit must be 'Pa2_per_Hz' or 'relative2_per_Hz'");
  }
  if (!EVIDENCE_CLASSES.has(config.classification)) throw new TypeError('invalid broadband evidence classification');
  identifier(config.source, 'source');
  identifier(config.operating_conditions, 'operating_conditions');
  if (typeof config.calibrated_absolute !== 'boolean') throw new TypeError('calibrated_absolute must be a boolean');
  if (config.calibrated_absolute) {
    if (config.unit !== 'Pa2_per_Hz') throw new RangeError('calibrated broadband PSD must use Pa2_per_Hz');
    requireCalibrated({ classification: config.classification }, 'calibrated broadband PSD');
  }
  return Object.freeze({
    sourceId,
    frequencyGrid: grid,
    psdValues,
    unit: config.unit,
    classification: config.classification,
    source: config.source,
    operatingConditions: config.operating_conditions,
    calibratedAbsolute: config.calibrated_absolute,
  });
}

export function sumCoherentTones(sources, receiver, grid, transferFunctions) {
  if (!Array.isArray(sources) || !Array.isArray(transferFunctions)) throw new TypeError('sources and transfer_functions must be arrays');
  const paths = new Map();
  for (const path of transferFunctions) {
    const key = path.receiverId + '\u0000' + path.sourceId;
    if (paths.has(key)) throw new RangeError('duplicate transfer function for receiver/source pair');
    paths.set(key, path);
  }
  const groups = new Map();
  const seen = new Set();
  for (const source of sources) {
    const frequency = grid.validateToneFrequency(source.frequencyHz);
    const component = source.fanId + '\u0000' + source.harmonicNumber;
    if (seen.has(component)) throw new RangeError('duplicate tonal component for fan/harmonic pair');
    seen.add(component);
    const pathKey = receiver.receiverId + '\u0000' + source.fanId;
    if (!paths.has(pathKey)) throw new RangeError('missing transfer function for receiver/source pair: ' + receiver.receiverId + ', ' + source.fanId);
    const path = paths.get(pathKey);
    const gain = interpolateTransfer(path, frequency);
    const amplitude = source.amplitude.value;
    const sourceReal = amplitude * Math.cos(source.sourcePhaseRad);
    const sourceImag = amplitude * Math.sin(source.sourcePhaseRad);
    const real = sourceReal * gain.real - sourceImag * gain.imag;
    const imag = sourceReal * gain.imag + sourceImag * gain.real;
    let group = groups.get(frequency);
    if (!group) {
      group = { real: 0, imag: 0, sourceIds: [], unit: source.amplitude.unit, calibrated: true };
      groups.set(frequency, group);
    }
    if (group.unit !== source.amplitude.unit) throw new RangeError('cannot coherently sum mixed amplitude units at ' + frequency + ' Hz');
    group.real += real;
    group.imag += imag;
    group.sourceIds.push(source.fanId);
    group.calibrated = group.calibrated && source.calibratedAbsolutePressure && path.calibratedAbsolute;
  }
  return Object.freeze([...groups.entries()].sort((a, b) => a[0] - b[0]).map(([frequency, group]) => {
    const magnitude = Math.hypot(group.real, group.imag);
    const calibrated = group.calibrated && group.unit === 'Pa_rms';
    return Object.freeze({
      receiver_id: receiver.receiverId,
      frequency_hz: frequency,
      source_ids: Object.freeze([...group.sourceIds]),
      complex_amplitude_rms: Object.freeze({ real: group.real, imag: group.imag }),
      amplitude_unit: group.unit,
      calibrated_absolute_pressure: Boolean(calibrated),
      amplitude_magnitude_rms: magnitude,
      spl_db: calibrated ? levelDb(magnitude) : null,
      model_fidelity: MODEL_FIDELITY,
    });
  }));
}

export function sumUncorrelatedBroadband(sources, receiver, transferFunctions, correlationModel = 'uncorrelated') {
  if (correlationModel !== 'uncorrelated') {
    throw new RangeError("only the explicit 'uncorrelated' broadband model is implemented");
  }
  if (!Array.isArray(sources) || sources.length === 0) throw new RangeError('at least one broadband source is required');
  const sourceIds = sources.map((source) => source.sourceId);
  if (new Set(sourceIds).size !== sourceIds.length) throw new RangeError('broadband source_id values must be unique');
  const grid = sources[0].frequencyGrid;
  const unit = sources[0].unit;
  for (const source of sources) {
    if (source.frequencyGrid.sampleRateHz !== grid.sampleRateHz || source.frequencyGrid.sampleCount !== grid.sampleCount) {
      throw new RangeError('broadband sources must use the exact same frequency grid');
    }
    if (source.unit !== unit) throw new RangeError('broadband sources must use the same PSD unit');
  }
  const paths = new Map();
  for (const path of transferFunctions) {
    if (path.receiverId !== receiver.receiverId) continue;
    if (paths.has(path.sourceId)) throw new RangeError('duplicate transfer function for receiver/source pair: ' + path.sourceId);
    paths.set(path.sourceId, path);
  }
  const frequencies = grid.frequenciesHz;
  const psd = Array(frequencies.length).fill(0);
  let calibrated = unit === 'Pa2_per_Hz';
  for (const source of sources) {
    if (!paths.has(source.sourceId)) {
      throw new RangeError('missing transfer function for receiver/source pair: ' + receiver.receiverId + ', ' + source.sourceId);
    }
    const path = paths.get(source.sourceId);
    calibrated = calibrated && source.calibratedAbsolute && path.calibratedAbsolute;
    for (let index = 0; index < frequencies.length; index += 1) {
      const gain = interpolateTransfer(path, frequencies[index]);
      psd[index] += source.psdValues[index] * (gain.real * gain.real + gain.imag * gain.imag);
    }
  }
  let meanSquare = 0;
  for (let index = 0; index < frequencies.length - 1; index += 1) {
    meanSquare += 0.5 * (psd[index] + psd[index + 1]) * (frequencies[index + 1] - frequencies[index]);
  }
  const rms = Math.sqrt(meanSquare);
  return Object.freeze({
    receiver_id: receiver.receiverId,
    frequency_grid: Object.freeze({
      sample_rate_hz: grid.sampleRateHz,
      sample_count: grid.sampleCount,
      frequency_resolution_hz: grid.frequencyResolutionHz,
      nyquist_frequency_hz: grid.nyquistFrequencyHz,
    }),
    psd_values: Object.freeze(psd),
    unit,
    source_ids: Object.freeze([...sourceIds]),
    calibrated_absolute: Boolean(calibrated),
    mean_square: meanSquare,
    rms_amplitude: rms,
    spl_db: calibrated ? levelDb(rms) : null,
    correlation_model: correlationModel,
    model_fidelity: MODEL_FIDELITY,
  });
}

export function runAcousticWorkbench(config) {
  if (!config || typeof config !== 'object' || Array.isArray(config)) throw new TypeError('acoustic workbench configuration must be an object');
  versionOne(config, 'workbench');
  identifier(config.model_id, 'model_id');
  versionOne(config.frequency_grid, 'frequency_grid');
  for (const field of ['receivers', 'tonal_sources', 'broadband_sources', 'transfer_functions']) {
    if (!Array.isArray(config[field])) throw new TypeError(field + ' must be an array');
  }
  if (config.receivers.length === 0) throw new RangeError('receivers must contain at least one receiver');
  if (config.tonal_sources.length === 0 && config.broadband_sources.length === 0) {
    throw new RangeError('provide at least one tonal or broadband source');
  }
  for (const [field, label] of [
    ['receivers', 'receiver'], ['tonal_sources', 'tonal source'],
    ['broadband_sources', 'broadband source'], ['transfer_functions', 'transfer function'],
  ]) {
    for (const item of config[field]) versionOne(item, label);
  }
  const correlation = config.broadband_correlation_model ?? 'uncorrelated';
  if (correlation !== 'uncorrelated') throw new RangeError("only the explicit 'uncorrelated' broadband model is implemented");
  const grid = createAcousticFrequencyGrid(config.frequency_grid);
  const receivers = config.receivers.map(createAcousticReceiver);
  if (new Set(receivers.map((receiver) => receiver.receiverId)).size !== receivers.length) {
    throw new RangeError('receiver_id values must be unique');
  }
  const tones = config.tonal_sources.map(createTonalSource);
  const broadband = config.broadband_sources.map((source) => createBroadbandSourceSpectrum(source, grid));
  const paths = config.transfer_functions.map(createAcousticTransferFunction);
  const results = receivers.map((receiver) => Object.freeze({
    receiver_id: receiver.receiverId,
    position_m: receiver.positionM,
    tonal_lines: sumCoherentTones(tones, receiver, grid, paths),
    broadband_spectrum: broadband.length
      ? sumUncorrelatedBroadband(broadband, receiver, paths, correlation)
      : null,
  }));
  return Object.freeze({
    schema_version: '1.0',
    model_id: config.model_id,
    frequency_grid: Object.freeze({
      sample_rate_hz: grid.sampleRateHz,
      sample_count: grid.sampleCount,
      frequency_resolution_hz: grid.frequencyResolutionHz,
      nyquist_frequency_hz: grid.nyquistFrequencyHz,
      duration_s: grid.durationS,
    }),
    receivers: Object.freeze(results),
    model_fidelity: MODEL_FIDELITY,
    physical_validation_status: PHYSICAL_VALIDATION_STATUS,
    limitations: Object.freeze([
      'Tones are grouped only at exactly equal frequencies; unequal-frequency beat envelopes and finite-window leakage are not modelled.',
      'Broadband sources are summed only under the explicit uncorrelated assumption; partial correlation and cross-spectral matrices are not implemented.',
      'Complex transfer interpolation is Cartesian and bounded; extrapolation is disabled.',
      'Tonal frequencies are checked against Nyquist but are not rounded or convolved into DFT bins.',
      'Source spectra, rotor references, receiver paths, and calibration data are explicit inputs; none are inferred from RPM or P-Q curves.',
      'Absolute SPL requires measured or derived source amplitude, rotor/acoustic phase references, and calibrated absolute receiver paths.',
    ]),
  });
}
