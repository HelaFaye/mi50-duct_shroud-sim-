// Deterministic, reduced-order browser fan plant for the Advanced workbench.
//
// The bundled characterization is synthetic demonstration data. It is not
// tied to the selected manufacturer P-Q curve or to a measured physical fan.
// Speed response is first-order and tach edges occur at rotor-phase crossings.

const TWO_PI = 2 * Math.PI;
const RPM_TO_RAD_S = TWO_PI / 60;

export const SYNTHETIC_FAN_CHARACTERIZATION = Object.freeze({
  modelId: 'synthetic-1200rpm-demo',
  bladeCount: 7,
  tachPulsesPerRevolution: 2,
  rpmPwmPoints: Object.freeze([
    Object.freeze([0, 0]),
    Object.freeze([25, 350]),
    Object.freeze([100, 1200]),
  ]),
  minimumStableRpm: 300,
  startPwmPercent: 25,
  minimumRunningPwmPercent: 20,
  riseTimeConstantS: 0.02,
  fallTimeConstantS: 0.25,
  evidence: Object.freeze({
    classification: 'synthetic',
    source: 'browser demonstration fixture',
    operatingConditions: 'illustrative values only; not measured fan data',
  }),
});

function finite(value, name, minimum = null) {
  if (typeof value !== 'number' || !Number.isFinite(value)) {
    throw new TypeError(`${name} must be a finite number`);
  }
  if (minimum !== null && value < minimum) {
    throw new RangeError(`${name} must be >= ${minimum}`);
  }
  return value;
}

function modulo(value, period) {
  return ((value % period) + period) % period;
}

function targetRpmAtPwm(characterization, pwmPercent) {
  const pwm = finite(pwmPercent, 'pwmPercent', 0);
  if (pwm > 100) throw new RangeError('pwmPercent must be <= 100');
  const points = characterization.rpmPwmPoints;
  for (const [x, rpm] of points) {
    if (pwm === x) return rpm;
  }
  for (let i = 0; i < points.length - 1; i += 1) {
    const [leftPwm, leftRpm] = points[i];
    const [rightPwm, rightRpm] = points[i + 1];
    if (leftPwm < pwm && pwm < rightPwm) {
      const fraction = (pwm - leftPwm) / (rightPwm - leftPwm);
      return leftRpm + (rightRpm - leftRpm) * fraction;
    }
  }
  throw new Error('PWM is outside the characterized range; extrapolation is disabled');
}

function speedAfter(rpmStart, targetRpm, tauS, elapsedS) {
  return targetRpm + (rpmStart - targetRpm) * Math.exp(-elapsedS / tauS);
}

function angleDelta(rpmStart, targetRpm, tauS, elapsedS) {
  const rpmSeconds = targetRpm * elapsedS
    + (rpmStart - targetRpm) * tauS * (1 - Math.exp(-elapsedS / tauS));
  return rpmSeconds * RPM_TO_RAD_S;
}

function targetRpm(fan) {
  const c = fan.characterization;
  if (fan.fault !== 'none') return 0;
  const running = fan.rpm > 0;
  if ((!running && fan.commandedPwmPercent < c.startPwmPercent)
    || (running && fan.commandedPwmPercent < c.minimumRunningPwmPercent)) {
    return 0;
  }
  const mapped = targetRpmAtPwm(c, fan.commandedPwmPercent);
  return mapped > 0 ? Math.max(mapped, c.minimumStableRpm) : 0;
}

export function createFanArray({
  fanCount = 4,
  characterization = SYNTHETIC_FAN_CHARACTERIZATION,
  initialRotorAnglesRad = null,
} = {}) {
  if (!Number.isInteger(fanCount) || fanCount < 1 || fanCount > 16) {
    throw new RangeError('fanCount must be an integer from 1 through 16');
  }
  const angles = initialRotorAnglesRad ?? Array.from({ length: fanCount }, (_, i) => i * 0.2);
  if (!Array.isArray(angles) || angles.length !== fanCount) {
    throw new TypeError('initialRotorAnglesRad must have one value per fan');
  }
  const pulsePeriod = TWO_PI / characterization.tachPulsesPerRevolution;
  const fans = Array.from({ length: fanCount }, (_, index) => {
    const initialAngle = modulo(finite(angles[index], 'initialRotorAngleRad'), TWO_PI);
    return {
      fanId: `fan-${index + 1}`,
      modelId: characterization.modelId,
      characterization,
      commandedPwmPercent: 0,
      rpm: 0,
      rotorAngleRad: initialAngle,
      timeS: 0,
      fault: 'none',
      tachometerAvailable: true,
      tachEdgeCount: 0,
      _lastTachEdgeIndex: Math.floor(initialAngle / pulsePeriod) + 1,
      _fanOrder: index,
    };
  });
  return { timeS: 0, fans, characterization };
}

export function setFanPwm(array, fanId, pwmPercent) {
  const pwm = finite(pwmPercent, 'pwmPercent', 0);
  if (pwm > 100) throw new RangeError('pwmPercent must be <= 100');
  const fan = array.fans.find((item) => item.fanId === fanId);
  if (!fan) throw new Error(`unknown fanId: ${fanId}`);
  fan.commandedPwmPercent = pwm;
}

export function setFanFault(array, fanId, fault) {
  if (!['none', 'stalled', 'disconnected'].includes(fault)) {
    throw new RangeError('fault must be none, stalled, or disconnected');
  }
  const fan = array.fans.find((item) => item.fanId === fanId);
  if (!fan) throw new Error(`unknown fanId: ${fanId}`);
  fan.fault = fault;
  if (fault === 'stalled') fan.rpm = 0;
}

export function setFanTachometerAvailable(array, fanId, available) {
  if (typeof available !== 'boolean') throw new TypeError('available must be a boolean');
  const fan = array.fans.find((item) => item.fanId === fanId);
  if (!fan) throw new Error(`unknown fanId: ${fanId}`);
  fan.tachometerAvailable = available;
}

function advanceFanTo(fan, targetTimeS) {
  const targetTime = finite(targetTimeS, 'targetTimeS', 0);
  if (targetTime < fan.timeS) throw new RangeError('simulation time cannot move backwards');
  const elapsedS = targetTime - fan.timeS;
  if (elapsedS === 0) return [];

  const rpmStart = fan.rpm;
  const angleStart = fan.rotorAngleRad;
  if (fan.fault === 'stalled') {
    fan.rpm = 0;
    fan.timeS = targetTime;
    return [];
  }

  const c = fan.characterization;
  const desiredRpm = targetRpm(fan);
  const tauS = desiredRpm > rpmStart ? c.riseTimeConstantS : c.fallTimeConstantS;
  let activeElapsedS = elapsedS;
  let rpmEnd = speedAfter(rpmStart, desiredRpm, tauS, elapsedS);
  if (desiredRpm === 0 && rpmStart <= c.minimumStableRpm) {
    activeElapsedS = 0;
    rpmEnd = 0;
  } else if (desiredRpm === 0 && rpmEnd <= c.minimumStableRpm) {
    activeElapsedS = tauS * Math.log(rpmStart / c.minimumStableRpm);
    activeElapsedS = Math.min(Math.max(activeElapsedS, 0), elapsedS);
    rpmEnd = 0;
  }

  const delta = angleDelta(rpmStart, desiredRpm, tauS, activeElapsedS);
  const angleEnd = angleStart + delta;
  const events = [];
  if (delta > 0) {
    const pulsePeriod = TWO_PI / c.tachPulsesPerRevolution;
    while (true) {
      const edgeAngle = fan._lastTachEdgeIndex * pulsePeriod;
      if (edgeAngle > angleEnd + 1e-12) break;
      let low = 0;
      let high = activeElapsedS;
      for (let iteration = 0; iteration < 64; iteration += 1) {
        const middle = (low + high) * 0.5;
        const angleMiddle = angleStart + angleDelta(rpmStart, desiredRpm, tauS, middle);
        if (angleMiddle < edgeAngle) low = middle;
        else high = middle;
      }
      const edgeElapsed = (low + high) * 0.5;
      const edgeIndex = fan._lastTachEdgeIndex;
      if (fan.tachometerAvailable) {
        events.push({
          fanId: fan.fanId,
          edgeIndex,
          timeS: fan.timeS + edgeElapsed,
          rotorAngleRad: modulo(edgeAngle, TWO_PI),
        });
        fan.tachEdgeCount += 1;
      }
      fan._lastTachEdgeIndex += 1;
    }
  }

  fan.rotorAngleRad = angleEnd;
  fan.rpm = rpmEnd;
  fan.timeS = targetTime;
  return events;
}

export function advanceFanArray(array, durationS) {
  const duration = finite(durationS, 'durationS', 0);
  const targetTime = array.timeS + duration;
  const events = [];
  for (const fan of array.fans) events.push(...advanceFanTo(fan, targetTime));
  events.sort((left, right) =>
    left.timeS - right.timeS
    || array.fans.findIndex((fan) => fan.fanId === left.fanId)
      - array.fans.findIndex((fan) => fan.fanId === right.fanId)
    || left.edgeIndex - right.edgeIndex);
  array.timeS = targetTime;
  return events;
}

export function snapshotFanArray(array) {
  const c = array.characterization;
  return array.fans.map((fan) => ({
    fanId: fan.fanId,
    modelId: fan.modelId,
    commandedPwmPercent: fan.commandedPwmPercent,
    targetRpm: targetRpm(fan),
    rpm: fan.rpm,
    rotorAngleRad: fan.rotorAngleRad,
    rotorPhaseRad: modulo(fan.rotorAngleRad, TWO_PI),
    rotorPhaseDeg: modulo(fan.rotorAngleRad, TWO_PI) * 180 / Math.PI,
    bladePassFrequencyHz: fan.rpm / 60 * c.bladeCount,
    fault: fan.fault,
    tachometerAvailable: fan.tachometerAvailable,
    tachEdgeCount: fan.tachEdgeCount,
  }));
}
