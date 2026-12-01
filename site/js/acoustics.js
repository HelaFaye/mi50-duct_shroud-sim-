// First-order blade-pass kinematics; deliberately not an acoustic-amplitude model.
const NOTE_NAMES = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B'];

function positiveFinite(value, label) {
  if (typeof value !== 'number' || !Number.isFinite(value) || value <= 0) {
    throw new RangeError(label + ' must be finite and greater than zero');
  }
  return value;
}

/**
 * Calculate blade-pass frequency and its nearest equal-tempered pitch.
 * A4 is fixed at 440 Hz. Blade count must be supplied from the actual fan.
 */
export function bladePassPitch(bladeCount, rpm) {
  if (!Number.isSafeInteger(bladeCount) || bladeCount < 1) {
    throw new RangeError('bladeCount must be a positive safe integer');
  }
  positiveFinite(rpm, 'rpm');
  const frequencyHz = positiveFinite(bladeCount * rpm / 60, 'blade-pass frequency');
  const midiFloat = 69 + 12 * Math.log2(frequencyHz / 440);
  if (!Number.isFinite(midiFloat)) {
    throw new RangeError('blade-pass pitch is outside the representable range');
  }
  const midiNote = Math.round(midiFloat);
  const noteFrequencyHz = 440 * (2 ** ((midiNote - 69) / 12));
  const centsFromNote = 1200 * Math.log2(frequencyHz / noteFrequencyHz);
  const noteName = NOTE_NAMES[((midiNote % 12) + 12) % 12] + (Math.floor(midiNote / 12) - 1);
  return Object.freeze({
    bladeCount,
    rpm,
    frequencyHz,
    midiNote,
    noteName,
    noteFrequencyHz,
    centsFromNote,
    tuningReferenceHz: 440,
  });
}
