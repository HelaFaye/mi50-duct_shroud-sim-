# Frequency-domain fan-array acoustics (v1)

**Status:** reduced-order numerical model implemented; no fan-specific acoustic source spectra, duct transfer functions, or calibrated recording pipeline have been supplied. Synthetic tests establish software behavior only, not acoustic accuracy or physical validation.

Reference implementation: `analysis/acoustics/`
Fan dynamics: `analysis/fan_array/`
Central architecture: [Fan-array digital twin](FAN_ARRAY_DIGITAL_TWIN_ARCHITECTURE.md)
Model contracts: [Fan-array model contracts](FAN_ARRAY_MODEL_CONTRACTS.md)
Fidelity contract: [Model output fidelity schema](../schemas/model-output-fidelity-v1.schema.json)

## Scope

The first frequency-domain layer consumes explicit fan speed/rotor state, explicit harmonic source amplitudes, and receiver-specific propagation transfer functions. It does not infer acoustic source amplitudes from fan RPM, P-Q curves, electrical power, blade count, or a generic fan model. A fan's BPF identifies the frequency; it does not determine how loud that harmonic is.

The implementation provides:

- blade-pass frequency and harmonic calculation;
- rotor-angle-to-BPF phase mapping;
- complex RMS phasor propagation and summation for exactly equal-frequency coherent tones;
- frequency-dependent complex path transfer functions with bounded Cartesian interpolation;
- independent broadband PSD propagation using squared transfer magnitude and uncorrelated power summation;
- receiver coordinates, explicit sampling/frequency grids, Nyquist checks, and a frequency-resolution field;
- calibrated SPL output only when source amplitude, phase requirements (for tonal sources), and the receiver path have measured/derived calibration provenance.

Outputs carry the fidelity label `frequency_domain_reduced_order`. The versioned model-output-fidelity schema keeps method, software-test status, and physical-validation status separate. It is not a validated acoustic prediction merely because absolute units are available.

## Blade-pass frequency and rotor phase

For fan speed `n` in RPM and blade count `N_b`:

\[
f_{\mathrm{BPF}} = \frac{n}{60}N_b
\]

Harmonic `h` occurs at `f_h = h f_BPF`. Under the module's RMS phasor convention, a source tone has phase:

\[
\phi_h = h N_b(\theta_{\mathrm{rotor}} + \theta_{\mathrm{reference}}) + \phi_{h,\mathrm{source}}
\]

The mechanical rotor angle is not itself BPF phase. The `rotor_reference_offset_rad` calibrates the simulator's rotor-angle zero to a physical blade reference; `source_phase_offset_rad` describes the acoustic source phase at that reference. Both are distinct from the propagation phase in the receiver transfer function.

An ordinary two-pulse/revolution PC-fan tachometer does not provide an absolute blade index. A calibrated rotor reference requires an optical/index measurement or another demonstrated angle-reference method. If that is absent, phase values are synthetic/hypothetical and the result must not claim measured phase cancellation.

## Coherent tonal summation

Each `TonalSource` provides RPM, blade count, rotor angle, harmonic number, an RMS amplitude, a calibrated rotor-reference offset, and a source phase offset. Each source/receiver pair requires an `AcousticTransferFunction`:

\[
H_i(f,\mathbf{x}) = H_{i,r}(f,\mathbf{x}) + j H_{i,i}(f,\mathbf{x})
\]

Transfer samples are interpolated linearly in real/imaginary coordinates. Extrapolation is disabled. Sparse transfer samples can poorly represent narrow duct resonances; point density and interpolation error remain the responsibility of characterization and validation.

For sources at the **same exact frequency**, the code sums RMS complex amplitudes:

\[
P(f,\mathbf{x}) = \sum_i H_i(f,\mathbf{x}) A_i e^{j\phi_i}
\]

It does not add decibels. Sources at different exact frequencies remain separate spectral lines. Close but unequal frequencies are not silently grouped as coherent; their beat envelope and finite-window spectral leakage are not modeled by this line-sum function. A later recording/FFT pipeline must represent those effects using its sample window and resolution.

The `AcousticFrequencyGrid` records sample rate, sample count, bin spacing `f_s/N`, and Nyquist frequency. In v1, exact tonal lines are checked against Nyquist but are not rounded or convolved into DFT bins. The grid is therefore a sampling contract, not an implicit window/FFT measurement.

## Broadband PSD summation

A `BroadbandSourceSpectrum` is already a one-sided PSD on an explicit frequency grid. The receiver path transforms it by:

\[
S_{pp,\mathrm{receiver}}(f) = |H(f)|^2 S_{pp,\mathrm{source}}(f)
\]

The v1 array operation sums PSD only for the explicitly selected `uncorrelated` model:

\[
S_{pp,\mathrm{total}}(f) = \sum_i S_{pp,i}(f)
\]

Frequency grids and units must match exactly. Partial correlation and cross-spectral density matrices are not implemented; requesting another correlation model is an error rather than an implicit independence assumption. Integrated broadband RMS is computed from the one-sided PSD by trapezoidal integration over the declared grid.

## SPL and calibration gate

The reference pressure is 20 µPa RMS. For coherent tonal output, `spl_db` is emitted only when every contributing source amplitude is absolute Pa RMS with measured/derived evidence, both rotor and acoustic phase references are measured/derived, and each receiver transfer path is marked absolute-calibrated with measured/derived complex-gain evidence. Broadband SPL has no phase requirement: it requires absolute Pa²/Hz source PSDs with measured/derived evidence and calibrated receiver transfer paths. Relative or uncalibrated inputs produce `spl_db = null` and must not be presented as dB SPL. Exact zero pressure also yields `null` rather than a non-finite negative-infinity JSON value.

The recording schema captures a WAV hash, sample metadata, microphone position/orientation, gain chain, calibration, room/duct setup, environmental conditions, fan operating points, and analysis settings. WAV ingestion, calibrated SoundFile reading, Welch PSD calculation, repeatability/confidence analysis, microphone calibration tooling, and A/B experiment automation are not yet implemented.

## Advanced browser workbench

The v1 engine is also ported to `site/js/acoustics.js` and exposed in the Advanced-only browser workbench. Its versioned input contract is [`acoustic-workbench-v1.schema.json`](../schemas/acoustic-workbench-v1.schema.json). Inputs include an explicit frequency grid, one or more receiver positions, evidence-tagged tonal sources, optional one-sided broadband PSD sources, and complex transfer samples for each receiver/source pair. Outputs retain receiver-specific tonal lines and broadband spectra as separate result types.

The browser implementation uses the same numerical rules as Python: exact-frequency phasor grouping, no tonal bin rounding, Cartesian complex transfer interpolation bounded to supplied frequencies, strict one-sided PSD grid matching and trapezoidal integration, and an explicit uncorrelated broadband model. The editor starts empty; no synthetic fan source levels, rotor phase calibration, microphone paths, or MI50 acoustic presets are supplied. The former dBA screening budget remains available separately. Shared parity is covered by `tests/fixtures/acoustic_workbench_v1_parity.json` and consumed by Python and Node tests. Browser results are marked `frequency_domain_reduced_order` and `not_physically_validated`.

## Explicit exclusions and next steps

Not implemented in v1: partially correlated broadband sources, motor/electrical tonal families, blade/duct interaction source generation, transient amplitude/frequency modulation, beat-envelope reconstruction, reflections/room response generation, multimodal duct modes, third-octave analysis, tonal prominence/psychoacoustic metrics, A-weighting, and a combined tonal-plus-broadband overall level. The first-order browser dBA budget remains a separate uncorrelated point-source screening estimate; the new Advanced browser workbench does not replace or silently combine it.

Next work should establish repeatable microphone recordings and optical rotor-reference calibration, then derive per-fan harmonic amplitudes, broadband PSDs, and receiver transfer functions from controlled tests. Follow with WAV ingestion/Welch analysis, uncertainty and repeatability analysis, receiver-path model validation, partial-correlation support, and frequency-resolved source generation. Keep multiple receiver positions: a lower tone at one microphone does not establish lower sound at every location. Do not claim universal acoustic cancellation from equal RPM or a nominal mechanical phase offset.
