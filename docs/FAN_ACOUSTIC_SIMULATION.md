# Fan-acoustic simulation: blade-pass pitch screen

_Status: browser-side kinematic estimate implemented; acoustic amplitude and physical fan validation remain unmodeled._

## Purpose

The fan operating-point simulator now has a small blade-pass-frequency (BPF) screen. It connects the measured-fan solver's interpolated point-level RPM to the fan-audio work in the firmware repository without duplicating the fan P–Q solver.

For a rotor with a user-supplied blade count (B) and operating speed (RPM):

[
f_{BPF}=\frac{B\times RPM}{60}
]

The UI also reports the nearest equal-tempered note using A4 = 440 Hz and its signed tuning deviation in cents. This makes a steady operating point comparable with the note contour in the fan-audio handoff.

## How to use it

1. Open the browser editor from `site/`.
2. Choose a measured Noctua Cybenetics fan and one of that dataset's measured PWM settings, or choose a solver-ready manufacturer curve.
3. Solve against the selected tabulated system curve or the explicit quadratic screening reference.
4. Enter the **actual rotor blade count** in the optional Fan field.
5. Read the BPF and nearest note beside each mathematical operating-point root.

For the measured-fan path, RPM is interpolated from the source report's point-level RPM values at each solved operating point. The solver keeps every segment-bounded root; the pitch screen reports each root rather than selecting a preferred one. For a manufacturer curve, the frequency uses the configured curve RPM (including any explicitly selected affinity-law scaling), not a tachometer measurement.

The existing SPL budget remains a separate broadband sound-level estimate. BPF is not converted into dBA.

## Relationship to the fan-audio reference

The audio handoff identifies a first-pass dominant melody around G4, G♯4, E5, F5 and G5, and uses an octave-down pitch contour for preliminary BPF mapping. The equation can now be evaluated against RPMs from the simulator's measured fan datasets, once the actual candidate fan's blade count is known.

This is a **steady-state pitch-feasibility screen**, not a WAV player, MIDI scheduler, or four-voice acoustic synthesizer. The current measured-fan solver evaluates identical parallel fans at one shared PWM setting. Such an array produces the same predicted BPF for each identical fan; it does not model independent notes on four channels.

## Evidence boundaries

The screen computes frequency from RPM and blade count only. It does not predict:

- whether BPF is prominent in the microphone spectrum or masked by motor/commutation tones;
- BPF harmonic amplitudes, SPL, timbre, or psychoacoustic loudness;
- fan/shroud/grille acoustic transfer functions, room modes, beating, or directionality;
- RPM attack/release, inertia, settling time, or pitch slew during a note transition;
- safe RPM, stable minimum RPM, or electrical/thermal limits.

Measured Cybenetics RPM values are steady test observations at published PWM settings, not transient response curves. The hypothetical quadratic system reference remains hypothetical; a solved operating point is only as representative as the selected system curve and pressure-reference compatibility.

A blade count is intentionally not pre-populated. Do not infer it from a fan frame size or another fan model. The next physical step remains characterization of the actual candidate fan, including blade count, safe RPM range, tach PPR, BPF prominence, and step response.

## Implementation

- Pure calculation: `site/js/acoustics.js`.
- UI integration: `site/js/app.js` and `site/index.html`.
- Regression tests: `site/tests/acoustics.test.mjs`.
- The measured P–Q solver and raw CSV datasets are unchanged.
- Firmware-side synthesis requirements and cooling-priority rules remain in [the firmware audio handoff](https://github.com/HelaFaye/esp32-fan-array-driver/blob/wip/fan-rpm-controller/docs/FAN_AUDIO_SYNTHESIS_HANDOFF.md).
