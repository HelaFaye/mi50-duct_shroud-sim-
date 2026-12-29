// Browser port of the reduced-order, event-driven RPM controller.
//
// This module consumes actual fan-plant tach-edge events. Controller update
// deadlines schedule calculations; they never synthesize RPM observations.
// Browser v1 uses exact physical edge times and therefore does not model tach
// timestamp jitter/dropout. Those observation effects remain in the Python
// reference model and are not claimed as browser-validated behavior.

import {
  advanceFanArray,
  setFanFault,
  setFanPwm,
  setFanTachometerAvailable,
  snapshotFanArray,
} from './fan_array.js';

const EPSILON = 1e-12;
// Highest commanded duty, matching the ESP32 firmware's 9999 bp LEDC limit
// (FAN_CONTROLLER_HW_DUTY_MAX_BP); mirrors MAX_COMMAND_PWM_PERCENT in Python.
export const MAX_COMMAND_PWM_PERCENT = 99.99;
// Qualifying tach intervals before startup or recovery completes.
export const QUALIFYING_TACH_INTERVALS = 2;
const DEFAULT_PARAMETER_UNITS = Object.freeze({
  targetRpm: 'rpm',
  feedForwardPwmPercent: '%',
  kpPercent: 'PWM_percent_per_full_scale_error',
  kiPercentPerS: 'PWM_percent_per_full_scale_error_s',
  kdPercentS: 'PWM_percent_s_per_full_scale_error_rate',
  updateIntervalS: 's',
  startupDelayS: 's',
  startupPwmPercent: '%',
  startupHoldS: 's',
  startupTimeoutS: 's',
  tachTimeoutS: 's',
  watchdogTimeoutS: 's',
  recoveryHoldS: 's',
  integralLimitPercent: '%',
  maxPwmSlewRatePercentS: '%/s',
  failSafePwmPercent: '%',
  minimumFeedbackRpm: 'rpm',
});

const DEFAULTS = Object.freeze({
  targetRpm: 700,
  feedForwardPwmPercent: 55,
  kpPercent: 50,
  kiPercentPerS: 30,
  kdPercentS: 0,
  updateIntervalS: 0.05,
  startupDelayS: 0,
  startupPwmPercent: MAX_COMMAND_PWM_PERCENT,
  startupHoldS: 0.2,
  startupTimeoutS: 1.5,
  tachTimeoutS: 0.25,
  watchdogTimeoutS: 0.5,
  recoveryHoldS: 0.05,
  integralLimitPercent: 100,
  maxPwmSlewRatePercentS: 100,
  failSafePwmPercent: MAX_COMMAND_PWM_PERCENT,
});

function finite(value, name, minimum = null) {
  if (typeof value !== 'number' || !Number.isFinite(value)) {
    throw new TypeError(name + ' must be a finite number');
  }
  if (minimum !== null && value < minimum) {
    throw new RangeError(name + ' must be >= ' + minimum);
  }
  return value;
}

function parameterEvidence(value, unit, name) {
  return Object.freeze({
    value,
    unit,
    classification: 'synthetic',
    source: 'browser synthetic controller fixture',
    operatingConditions: 'illustrative controller settings; not hardware-tuned',
    parameter: name,
  });
}

export function createSyntheticControllerConfig(overrides = {}) {
  const config = { ...DEFAULTS, ...overrides };
  const evidence = {};
  for (const [name, unit] of Object.entries(DEFAULT_PARAMETER_UNITS)) {
    if (config[name] === null || config[name] === undefined) continue;
    evidence[name] = parameterEvidence(config[name], unit, name);
  }
  return { ...config, parameterEvidence: evidence };
}

function validateConfig(config, characterization) {
  if (!config || typeof config !== 'object' || Array.isArray(config)) {
    throw new TypeError('controller config must be an object');
  }
  const normalized = { ...config };
  delete normalized.parameterEvidence;
  const required = Object.keys(DEFAULTS);
  for (const name of required) {
    if (!(name in normalized)) throw new TypeError('missing controller setting: ' + name);
    if (name === 'maxPwmSlewRatePercentS' && normalized[name] === null) continue;
    finite(normalized[name], name, 0);
  }
  if (normalized.minimumFeedbackRpm !== undefined && normalized.minimumFeedbackRpm !== null) {
    finite(normalized.minimumFeedbackRpm, 'minimumFeedbackRpm', 0);
  } else {
    normalized.minimumFeedbackRpm = null;
  }
  for (const name of ['targetRpm', 'feedForwardPwmPercent', 'startupPwmPercent', 'failSafePwmPercent']) {
    if (normalized[name] > MAX_COMMAND_PWM_PERCENT && name !== 'targetRpm') {
      throw new RangeError(name + ' must be <= ' + MAX_COMMAND_PWM_PERCENT
        + " (the firmware's highest LEDC duty)");
    }
  }
  if (normalized.updateIntervalS <= 0) throw new RangeError('updateIntervalS must be positive');
  if (normalized.startupTimeoutS <= 0 || normalized.startupTimeoutS < normalized.startupHoldS) {
    throw new RangeError('startupTimeoutS must be positive and >= startupHoldS');
  }
  if (normalized.tachTimeoutS <= 0) throw new RangeError('tachTimeoutS must be positive');
  if (normalized.watchdogTimeoutS <= normalized.updateIntervalS) {
    throw new RangeError('watchdogTimeoutS must exceed updateIntervalS');
  }
  if (normalized.maxPwmSlewRatePercentS !== null && normalized.maxPwmSlewRatePercentS <= 0) {
    throw new RangeError('maxPwmSlewRatePercentS must be positive when supplied');
  }
  if (normalized.targetRpm > characterization.rpmPwmPoints.at(-1)[1]) {
    throw new RangeError('targetRpm exceeds maximum characterized RPM');
  }
  if (normalized.targetRpm > 0 && normalized.targetRpm < characterization.minimumStableRpm) {
    throw new RangeError('positive targetRpm must be at least minimum stable RPM');
  }
  if (normalized.startupPwmPercent < characterization.startPwmPercent) {
    throw new RangeError('startupPwmPercent must meet or exceed characterized start PWM');
  }
  if (normalized.minimumFeedbackRpm !== null
      && normalized.minimumFeedbackRpm > characterization.rpmPwmPoints.at(-1)[1]) {
    throw new RangeError('minimumFeedbackRpm exceeds maximum characterized RPM');
  }
  if (normalized.failSafePwmPercent < characterization.minimumRunningPwmPercent) {
    throw new RangeError('failSafePwmPercent must be at least minimum running PWM');
  }

  const evidence = config.parameterEvidence;
  if (!evidence || typeof evidence !== 'object' || Array.isArray(evidence)) {
    throw new TypeError('parameterEvidence must cover configured controller values');
  }
  const expected = Object.keys(DEFAULT_PARAMETER_UNITS).filter((name) =>
    normalized[name] !== undefined && normalized[name] !== null);
  const supplied = Object.keys(evidence);
  if (expected.length !== supplied.length || expected.some((name) => !(name in evidence))) {
    throw new TypeError('parameterEvidence must cover every configured numeric input exactly once');
  }
  for (const name of expected) {
    const record = evidence[name];
    if (!record || record.value !== normalized[name]
        || record.unit !== DEFAULT_PARAMETER_UNITS[name]
        || typeof record.source !== 'string' || !record.source.trim()
        || typeof record.operatingConditions !== 'string' || !record.operatingConditions.trim()
        || typeof record.classification !== 'string' || !record.classification.trim()) {
      throw new TypeError('parameterEvidence for ' + name + ' must match its value, unit, and provenance');
    }
  }
  return Object.freeze({
    ...normalized,
    parameterEvidence: Object.freeze({ ...evidence }),
  });
}

export class FanRpmController {
  constructor(fanId, characterization, config, initialTimeS = 0) {
    if (typeof fanId !== 'string' || !fanId.trim()) throw new TypeError('fanId must be non-empty');
    if (!characterization || !Array.isArray(characterization.rpmPwmPoints)) {
      throw new TypeError('characterization must contain rpmPwmPoints');
    }
    finite(initialTimeS, 'initialTimeS', 0);
    this.fanId = fanId;
    this.characterization = characterization;
    this.config = validateConfig(config, characterization);
    this.targetRpm = this.config.targetRpm;
    this._validateTarget(this.targetRpm);
    this._originTimeS = initialTimeS;
    this._activationTimeS = initialTimeS + this.config.startupDelayS;
    this._lastUpdateTimeS = initialTimeS;
    this._lastEdge = null;
    this._lastTachEdgeTimeS = null;
    this._measuredRpm = null;
    this._previousNormalizedMeasurement = null;
    this._integralPercent = 0;
    this._outputPwmPercent = 0;
    this._status = 'off';
    this._spinupDetectedTimeS = null;
    this._stableTachIntervals = 0;
    this._recoveryStartedTimeS = null;
    this._watchdogLatched = false;
    this._edgeObservations = 0;
    this._rejectedEdgeObservations = 0;
    this._outputSaturated = false;
    this._targetEvidence = this.config.parameterEvidence.targetRpm;
  }

  _validateTarget(targetRpm) {
    const target = finite(targetRpm, 'targetRpm', 0);
    const maximum = this.characterization.rpmPwmPoints.at(-1)[1];
    if (target > maximum) throw new RangeError('targetRpm exceeds maximum characterized RPM');
    if (target > 0 && target < this.characterization.minimumStableRpm) {
      throw new RangeError('positive targetRpm must be at least minimum stable RPM');
    }
    return target;
  }

  observeTachEdge(edge) {
    if (!edge || typeof edge !== 'object' || edge.fanId !== this.fanId) {
      throw new TypeError('tachometer edge fanId does not match this controller');
    }
    const observedTimeS = edge.observedTimeS ?? edge.timeS;
    finite(observedTimeS, 'observedTimeS', 0);
    finite(edge.timeS, 'timeS', 0);
    if (!Number.isInteger(edge.edgeIndex)) throw new TypeError('edgeIndex must be an integer');

    const acceptedEdge = { ...edge, observedTimeS };
    if (this._status === 'tach_timeout') {
      this._lastEdge = acceptedEdge;
      this._lastTachEdgeTimeS = observedTimeS;
      this._measuredRpm = null;
      this._spinupDetectedTimeS = null;
      this._stableTachIntervals = 0;
      this._recoveryStartedTimeS = observedTimeS;
      this._status = 'recovering';
      this._edgeObservations += 1;
      return true;
    }

    const previous = this._lastEdge;
    if (previous === null) {
      this._lastEdge = acceptedEdge;
      this._lastTachEdgeTimeS = observedTimeS;
      this._edgeObservations += 1;
      return true;
    }
    if (edge.edgeIndex <= previous.edgeIndex) {
      this._rejectedEdgeObservations += 1;
      return false;
    }
    const elapsedS = observedTimeS - previous.observedTimeS;
    if (elapsedS <= 0) {
      this._rejectedEdgeObservations += 1;
      return false;
    }
    const pulseCount = edge.edgeIndex - previous.edgeIndex;
    const rpm = 60 * pulseCount
      / (this.characterization.tachPulsesPerRevolution * elapsedS);
    if (!Number.isFinite(rpm) || rpm < 0) {
      this._rejectedEdgeObservations += 1;
      return false;
    }
    this._lastEdge = acceptedEdge;
    this._lastTachEdgeTimeS = observedTimeS;
    this._measuredRpm = rpm;
    this._edgeObservations += 1;
    // Consecutive qualifying intervals; one below the threshold restarts the
    // count (firmware fan_controller_observe_tach_edge).
    if (this._status === 'starting' || this._status === 'recovering') {
      if (rpm >= this._minimumFeedbackRpm()) {
        if (this._spinupDetectedTimeS === null) {
          this._spinupDetectedTimeS = observedTimeS;
          this._stableTachIntervals = 1;
        } else {
          this._stableTachIntervals += 1;
        }
      } else {
        this._spinupDetectedTimeS = null;
        this._stableTachIntervals = 0;
      }
    }
    return true;
  }

  _minimumFeedbackRpm() {
    return this.config.minimumFeedbackRpm ?? this.characterization.minimumStableRpm;
  }

  // Firmware fan_controller_set_target: a change between two nonzero targets is
  // bumpless; a latched watchdog keeps its latch and fail-safe output; only a
  // change from or to zero restarts the startup sequence.
  setTargetRpm(targetRpm, timeS, evidence) {
    const now = finite(timeS, 'timeS', 0);
    if (now < this._lastUpdateTimeS) throw new RangeError('controller time cannot move backwards');
    const target = this._validateTarget(targetRpm);
    if (!evidence || evidence.unit !== 'rpm' || evidence.value !== target) {
      throw new TypeError('setpoint evidence must match targetRpm and use rpm');
    }
    const previousTarget = this.targetRpm;
    this._targetEvidence = evidence;
    this.targetRpm = target;
    if (this._watchdogLatched) return;
    if (previousTarget !== 0 && target !== 0) return;
    this._restart(now);
  }

  // Firmware restart_controller.
  _restart(now) {
    this._originTimeS = now;
    this._activationTimeS = now + this.config.startupDelayS;
    this._lastUpdateTimeS = now;
    this._lastEdge = null;
    this._lastTachEdgeTimeS = null;
    this._measuredRpm = null;
    this._previousNormalizedMeasurement = null;
    this._integralPercent = 0;
    this._outputPwmPercent = 0;
    this._status = 'off';
    this._spinupDetectedTimeS = null;
    this._stableTachIntervals = 0;
    this._recoveryStartedTimeS = null;
    this._outputSaturated = false;
  }

  // Firmware fan_controller_clear_watchdog: local recovery from a latched
  // watchdog. Returns true when a latch was cleared; does nothing otherwise.
  // A tach timeout is not cleared here: it recovers on tach edges.
  reset(timeS) {
    const now = finite(timeS, 'timeS', 0);
    if (now < this._lastUpdateTimeS) throw new RangeError('controller time cannot move backwards');
    if (!this._watchdogLatched) return false;
    this._watchdogLatched = false;
    this._restart(now);
    return true;
  }

  // The firmware reports the RPM error whenever a measurement is valid.
  _output(timeS) {
    return {
      fanId: this.fanId,
      timeS,
      status: this._status,
      targetRpm: this.targetRpm,
      measuredRpm: this._measuredRpm,
      rpmError: this._measuredRpm === null ? null : this.targetRpm - this._measuredRpm,
      commandedPwmPercent: this._outputPwmPercent,
      integralPercent: this._integralPercent,
      outputSaturated: this._outputSaturated,
      lastTachEdgeTimeS: this._lastTachEdgeTimeS,
      tachEdgeCount: this._edgeObservations,
      modelFidelity: 'virtual_controller_simulation',
    };
  }

  _setFailSafe(status, now) {
    this._status = status;
    this._outputPwmPercent = this.config.failSafePwmPercent;
    this._outputSaturated = false;
    return this._output(now);
  }

  _runPid(now, elapsedS) {
    const maxRpm = this.characterization.rpmPwmPoints.at(-1)[1];
    const normalizedMeasurement = this._measuredRpm / maxRpm;
    const normalizedError = (this.targetRpm - this._measuredRpm) / maxRpm;
    let derivativeMeasurement = 0;
    if (this._previousNormalizedMeasurement !== null && elapsedS > 0) {
      derivativeMeasurement = (normalizedMeasurement - this._previousNormalizedMeasurement) / elapsedS;
    }
    const minimumPwm = this.characterization.minimumRunningPwmPercent;
    const deltaIntegral = this.config.kiPercentPerS * normalizedError * elapsedS;
    let proposedIntegral = Math.max(
      -this.config.integralLimitPercent,
      Math.min(this.config.integralLimitPercent, this._integralPercent + deltaIntegral),
    );
    const rawOutput = (integral) => this.config.feedForwardPwmPercent
      + this.config.kpPercent * normalizedError
      + integral
      - this.config.kdPercentS * derivativeMeasurement;
    let raw = rawOutput(proposedIntegral);
    if ((raw > MAX_COMMAND_PWM_PERCENT && normalizedError > 0)
        || (raw < minimumPwm && normalizedError < 0)) {
      proposedIntegral = this._integralPercent;
      raw = rawOutput(proposedIntegral);
    }
    this._integralPercent = proposedIntegral;
    let limited = Math.min(MAX_COMMAND_PWM_PERCENT, Math.max(minimumPwm, raw));
    if (this.config.maxPwmSlewRatePercentS !== null && elapsedS > 0) {
      const maxChange = this.config.maxPwmSlewRatePercentS * elapsedS;
      limited = Math.min(
        this._outputPwmPercent + maxChange,
        Math.max(this._outputPwmPercent - maxChange, limited),
      );
    }
    this._outputSaturated = raw < minimumPwm || raw > MAX_COMMAND_PWM_PERCENT;
    this._outputPwmPercent = limited;
    this._previousNormalizedMeasurement = normalizedMeasurement;
    return this._output(now);
  }

  step(timeS) {
    const now = finite(timeS, 'timeS', 0);
    if (now < this._lastUpdateTimeS) throw new RangeError('controller time cannot move backwards');
    const elapsedS = now - this._lastUpdateTimeS;
    this._lastUpdateTimeS = now;

    if (this._watchdogLatched) return this._setFailSafe('watchdog', now);
    if (elapsedS > this.config.watchdogTimeoutS) {
      this._watchdogLatched = true;
      return this._setFailSafe('watchdog', now);
    }
    if (this.targetRpm === 0) {
      this._status = 'off';
      this._outputPwmPercent = 0;
      this._integralPercent = 0;
      this._measuredRpm = null;
      this._outputSaturated = false;
      return this._output(now);
    }
    if (now + EPSILON < this._activationTimeS) {
      this._status = 'off';
      this._outputPwmPercent = 0;
      this._outputSaturated = false;
      return this._output(now);
    }
    if (this._status === 'off') {
      this._status = 'starting';
      this._spinupDetectedTimeS = null;
    }
    if (this._status === 'tach_timeout') {
      return this._setFailSafe('tach_timeout', now);
    }

    if (this._status === 'starting' || this._status === 'recovering') {
      const recovering = this._status === 'recovering';
      const holdS = recovering ? this.config.recoveryHoldS : this.config.startupHoldS;
      const qualified = this._measuredRpm !== null
        && this._measuredRpm >= this._minimumFeedbackRpm()
        && this._spinupDetectedTimeS !== null
        && this._stableTachIntervals >= QUALIFYING_TACH_INTERVALS
        && now - this._spinupDetectedTimeS + EPSILON >= holdS;
      const tachWatched = recovering
        ? this._lastTachEdgeTimeS !== null
        : this._spinupDetectedTimeS !== null;
      if (tachWatched && this._lastTachEdgeTimeS !== null
          && now - this._lastTachEdgeTimeS > this.config.tachTimeoutS) {
        return this._setFailSafe('tach_timeout', now);
      }
      if (qualified) {
        this._status = 'running';
        this._integralPercent = 0;
        this._previousNormalizedMeasurement = null;
      } else {
        const startedS = recovering ? this._recoveryStartedTimeS : this._activationTimeS;
        if (now - startedS > this.config.startupTimeoutS) {
          return this._setFailSafe('tach_timeout', now);
        }
        this._outputPwmPercent = this.config.startupPwmPercent;
        this._outputSaturated = false;
        return this._output(now);
      }
    }

    if (this._status === 'running') {
      if (this._lastTachEdgeTimeS === null
          || now - this._lastTachEdgeTimeS > this.config.tachTimeoutS
          || this._measuredRpm === null) {
        return this._setFailSafe('tach_timeout', now);
      }
      return this._runPid(now, elapsedS);
    }
    return this._output(now);
  }
}

export class FanArrayControlSimulator {
  constructor(plant, configurations) {
    if (!plant || !Array.isArray(plant.fans)) throw new TypeError('plant must be a fan array');
    if (!configurations || typeof configurations !== 'object' || Array.isArray(configurations)) {
      throw new TypeError('configurations must map fan IDs to controller configs');
    }
    const fanIds = plant.fans.map((fan) => fan.fanId);
    const suppliedIds = Object.keys(configurations);
    if (fanIds.length !== suppliedIds.length || fanIds.some((id) => !Object.hasOwn(configurations, id))) {
      throw new TypeError('configurations must contain exactly one entry for each fanId');
    }
    this.plant = plant;
    this.timeS = plant.timeS;
    this.controllers = {};
    this.nextUpdateS = {};
    this.pendingEdges = [];
    this.trace = [];
    for (const fan of plant.fans) {
      const config = configurations[fan.fanId];
      this.controllers[fan.fanId] = new FanRpmController(
        fan.fanId, fan.characterization, config, this.timeS,
      );
      this.nextUpdateS[fan.fanId] = this.timeS + config.updateIntervalS;
      setFanPwm(plant, fan.fanId, 0);
    }
  }

  get controlTrace() {
    return [...this.trace];
  }

  _deliverEdges(edges, availableTimeS) {
    this.pendingEdges.push(...edges.map((edge) => ({ ...edge, observedTimeS: edge.timeS })));
    const ready = [];
    const pending = [];
    for (const edge of this.pendingEdges) {
      if (edge.observedTimeS <= availableTimeS + EPSILON) ready.push(edge);
      else pending.push(edge);
    }
    this.pendingEdges = pending;
    ready.sort((a, b) => a.observedTimeS - b.observedTimeS
      || a.fanId.localeCompare(b.fanId) || a.edgeIndex - b.edgeIndex);
    for (const edge of ready) this.controllers[edge.fanId]?.observeTachEdge(edge);
  }

  advance(durationS) {
    const duration = finite(durationS, 'durationS', 0);
    return this.advanceTo(this.timeS + duration);
  }

  advanceTo(targetTimeS) {
    const target = finite(targetTimeS, 'targetTimeS', 0);
    if (target < this.timeS) throw new RangeError('simulation time cannot move backwards');
    const allEdges = [];
    while (Object.keys(this.nextUpdateS).length) {
      const nextTick = Math.min(...Object.values(this.nextUpdateS));
      if (nextTick > target + EPSILON) break;
      const edges = advanceFanArray(this.plant, nextTick - this.timeS);
      allEdges.push(...edges);
      this._deliverEdges(edges, nextTick);
      this.timeS = nextTick;
      const due = Object.keys(this.nextUpdateS).filter((fanId) =>
        Math.abs(this.nextUpdateS[fanId] - nextTick) <= EPSILON);
      for (const fanId of due) {
        const output = this.controllers[fanId].step(nextTick);
        setFanPwm(this.plant, fanId, output.commandedPwmPercent);
        this.trace.push(output);
        this.nextUpdateS[fanId] += this.controllers[fanId].config.updateIntervalS;
      }
    }
    if (target > this.timeS) {
      const edges = advanceFanArray(this.plant, target - this.timeS);
      allEdges.push(...edges);
      this._deliverEdges(edges, target);
      this.timeS = target;
    }
    return allEdges;
  }

  setTargetRpm(fanId, targetRpm) {
    const controller = this.controllers[fanId];
    if (!controller) throw new Error('unknown fanId: ' + fanId);
    const evidence = parameterEvidence(targetRpm, 'rpm', 'targetRpm');
    controller.setTargetRpm(targetRpm, this.timeS, evidence);
    setFanPwm(this.plant, fanId, 0);
  }

  injectFault(fanId, fault) {
    setFanFault(this.plant, fanId, fault);
  }

  setTachometerAvailable(fanId, available) {
    setFanTachometerAvailable(this.plant, fanId, available);
  }

  resetController(fanId) {
    const controller = this.controllers[fanId];
    if (!controller) throw new Error('unknown fanId: ' + fanId);
    controller.reset(this.timeS);
    setFanPwm(this.plant, fanId, 0);
  }

  controllerOutput(fanId) {
    const controller = this.controllers[fanId];
    if (!controller) throw new Error('unknown fanId: ' + fanId);
    return controller._output(this.timeS);
  }

  snapshots() {
    return snapshotFanArray(this.plant).map((fan) => ({
      fan,
      controller: this.controllerOutput(fan.fanId),
    }));
  }
}

export function createFanArrayControlSimulator(plant, configurations) {
  return new FanArrayControlSimulator(plant, configurations);
}
