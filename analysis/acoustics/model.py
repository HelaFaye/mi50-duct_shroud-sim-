"""Reduced-order frequency-domain fan-array acoustics.

The model keeps coherent tonal pressure separate from broadband PSD. It does
not infer source spectra from RPM, airflow, or static P-Q curves. Source levels
and propagation transfers are explicit evidence-tagged inputs; calibrated SPL
is emitted only when the complete source and path are marked calibrated.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable

from analysis.fan_array import EvidenceClass, ParameterEvidence

SOUND_PRESSURE_REFERENCE_PA_RMS = 20e-6


def _finite(value: object, name: str, *, minimum: float | None = None) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a finite number")
    parsed = float(value)
    if not math.isfinite(parsed):
        raise ValueError(f"{name} must be a finite number")
    if minimum is not None and parsed < minimum:
        raise ValueError(f"{name} must be greater than or equal to {minimum:g}")
    return parsed


def _identifier(value: str, name: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")


def _level_db(value_rms: float) -> float | None:
    if value_rms <= 0.0:
        return None
    return 20.0 * math.log10(value_rms / SOUND_PRESSURE_REFERENCE_PA_RMS)


def blade_pass_frequency_hz(rpm: float, blade_count: int) -> float:
    """Return blade-pass frequency in Hz for a rotating fan."""
    speed = _finite(rpm, "rpm", minimum=0.0)
    if isinstance(blade_count, bool) or not isinstance(blade_count, int) or blade_count < 1:
        raise ValueError("blade_count must be a positive integer")
    return speed / 60.0 * blade_count


@dataclass(frozen=True)
class AcousticFrequencyGrid:
    """One-sided DFT grid contract defined by sample rate and sample count."""

    sample_rate_hz: float
    sample_count: int

    def __post_init__(self) -> None:
        sample_rate = _finite(self.sample_rate_hz, "sample_rate_hz", minimum=0.0)
        if sample_rate <= 0.0:
            raise ValueError("sample_rate_hz must be positive")
        if isinstance(self.sample_count, bool) or not isinstance(self.sample_count, int) or self.sample_count < 2:
            raise ValueError("sample_count must be an integer greater than or equal to 2")
        object.__setattr__(self, "sample_rate_hz", sample_rate)

    @property
    def frequency_resolution_hz(self) -> float:
        return self.sample_rate_hz / self.sample_count

    @property
    def nyquist_frequency_hz(self) -> float:
        return self.sample_rate_hz / 2.0

    @property
    def duration_s(self) -> float:
        return self.sample_count / self.sample_rate_hz

    @property
    def frequencies_hz(self) -> tuple[float, ...]:
        return tuple(
            index * self.frequency_resolution_hz
            for index in range(self.sample_count // 2 + 1)
        )

    def validate_tone_frequency(self, frequency_hz: float) -> float:
        frequency = _finite(frequency_hz, "frequency_hz", minimum=0.0)
        if frequency > self.nyquist_frequency_hz:
            raise ValueError(
                f"tone frequency {frequency:g} Hz exceeds Nyquist "
                f"({self.nyquist_frequency_hz:g} Hz)"
            )
        return frequency


@dataclass(frozen=True)
class AcousticReceiver:
    """Receiver position in a declared Cartesian coordinate frame (metres)."""

    receiver_id: str
    position_m: tuple[float, float, float]

    def __post_init__(self) -> None:
        _identifier(self.receiver_id, "receiver_id")
        position = tuple(_finite(item, "receiver position coordinate") for item in self.position_m)
        if len(position) != 3:
            raise ValueError("position_m must contain exactly three coordinates")
        object.__setattr__(self, "position_m", position)


@dataclass(frozen=True)
class TransferPoint:
    """One complex pressure-transfer sample H(f), with evidence on both parts."""

    frequency_hz: float
    gain_real: ParameterEvidence
    gain_imag: ParameterEvidence

    def __post_init__(self) -> None:
        frequency = _finite(self.frequency_hz, "frequency_hz", minimum=0.0)
        for field_name, evidence in (("gain_real", self.gain_real), ("gain_imag", self.gain_imag)):
            if not isinstance(evidence, ParameterEvidence) or evidence.unit != "1":
                raise ValueError(f"{field_name} must be ParameterEvidence with unit '1'")
        object.__setattr__(self, "frequency_hz", frequency)

    @property
    def complex_gain(self) -> complex:
        return complex(self.gain_real.value, self.gain_imag.value)


@dataclass(frozen=True)
class AcousticTransferFunction:
    """Receiver/source path transfer function; interpolation is bounded."""

    receiver_id: str
    source_id: str
    points: tuple[TransferPoint, ...]
    calibrated_absolute: bool = False

    def __post_init__(self) -> None:
        _identifier(self.receiver_id, "receiver_id")
        _identifier(self.source_id, "source_id")
        if not isinstance(self.calibrated_absolute, bool):
            raise ValueError("calibrated_absolute must be a boolean")
        points = tuple(self.points)
        if len(points) < 2 or any(not isinstance(point, TransferPoint) for point in points):
            raise ValueError("transfer function needs at least two TransferPoint samples")
        if any(right.frequency_hz <= left.frequency_hz for left, right in zip(points, points[1:])):
            raise ValueError("transfer-function frequencies must be strictly increasing")
        if self.calibrated_absolute:
            evidence = [item for point in points for item in (point.gain_real, point.gain_imag)]
            if any(item.classification not in (EvidenceClass.MEASURED, EvidenceClass.DERIVED) for item in evidence):
                raise ValueError("calibrated transfer functions require measured or derived gain evidence")
        object.__setattr__(self, "points", points)

    @property
    def frequency_range_hz(self) -> tuple[float, float]:
        return self.points[0].frequency_hz, self.points[-1].frequency_hz

    def interpolate(self, frequency_hz: float) -> complex:
        """Interpolate complex H(f) in Cartesian form without extrapolation."""
        frequency = _finite(frequency_hz, "frequency_hz", minimum=0.0)
        low, high = self.frequency_range_hz
        if frequency < low or frequency > high:
            raise ValueError(
                f"frequency {frequency:g} Hz is outside transfer-function range "
                f"({low:g}–{high:g} Hz); extrapolation is disabled"
            )
        for point in self.points:
            if frequency == point.frequency_hz:
                return point.complex_gain
        for left, right in zip(self.points, self.points[1:]):
            if left.frequency_hz < frequency < right.frequency_hz:
                fraction = (frequency - left.frequency_hz) / (right.frequency_hz - left.frequency_hz)
                return left.complex_gain + (right.complex_gain - left.complex_gain) * fraction
        raise RuntimeError("could not locate frequency inside transfer-function range")


@dataclass(frozen=True)
class TonalSource:
    """A fan tonal harmonic with explicit source amplitude and rotor reference.

    The RMS phasor convention is p(t) = sqrt(2) Re{P_rms exp(j 2 pi f t)}.
    Mechanical rotor angle maps to BPF phase through harmonic * blade_count.
    """

    fan_id: str
    rpm: float
    blade_count: int
    rotor_angle_rad: float
    harmonic_number: int
    amplitude: ParameterEvidence
    rotor_reference_offset_rad: ParameterEvidence
    source_phase_offset_rad: ParameterEvidence
    calibrated_absolute_pressure: bool = False

    def __post_init__(self) -> None:
        _identifier(self.fan_id, "fan_id")
        rpm = _finite(self.rpm, "rpm", minimum=0.0)
        if rpm <= 0.0:
            raise ValueError("tonal sources require positive RPM; stopped fans have no BPF tone")
        if isinstance(self.blade_count, bool) or not isinstance(self.blade_count, int) or self.blade_count < 1:
            raise ValueError("blade_count must be a positive integer")
        if isinstance(self.harmonic_number, bool) or not isinstance(self.harmonic_number, int) or self.harmonic_number < 1:
            raise ValueError("harmonic_number must be a positive integer")
        angle = _finite(self.rotor_angle_rad, "rotor_angle_rad")
        if not isinstance(self.amplitude, ParameterEvidence):
            raise ValueError("amplitude must be ParameterEvidence")
        if self.amplitude.unit not in ("Pa_rms", "relative"):
            raise ValueError("amplitude unit must be 'Pa_rms' or 'relative'")
        if self.amplitude.value < 0.0:
            raise ValueError("amplitude must be non-negative")
        if not isinstance(self.rotor_reference_offset_rad, ParameterEvidence) or self.rotor_reference_offset_rad.unit != "rad":
            raise ValueError("rotor_reference_offset_rad must be ParameterEvidence with unit 'rad'")
        if not isinstance(self.source_phase_offset_rad, ParameterEvidence) or self.source_phase_offset_rad.unit != "rad":
            raise ValueError("source_phase_offset_rad must be ParameterEvidence with unit 'rad'")
        if not isinstance(self.calibrated_absolute_pressure, bool):
            raise ValueError("calibrated_absolute_pressure must be a boolean")
        if self.calibrated_absolute_pressure:
            if self.amplitude.unit != "Pa_rms":
                raise ValueError("calibrated absolute source amplitude must use Pa_rms")
            if self.amplitude.classification not in (EvidenceClass.MEASURED, EvidenceClass.DERIVED):
                raise ValueError("calibrated absolute source amplitude requires measured or derived evidence")
            phase_evidence = (self.rotor_reference_offset_rad, self.source_phase_offset_rad)
            if any(item.classification not in (EvidenceClass.MEASURED, EvidenceClass.DERIVED) for item in phase_evidence):
                raise ValueError("calibrated coherent phase requires measured or derived rotor and acoustic phase-reference evidence")
        object.__setattr__(self, "rpm", rpm)
        object.__setattr__(self, "rotor_angle_rad", angle)

    @property
    def blade_pass_frequency_hz(self) -> float:
        return blade_pass_frequency_hz(self.rpm, self.blade_count)

    @property
    def frequency_hz(self) -> float:
        return self.blade_pass_frequency_hz * self.harmonic_number

    @property
    def source_phase_rad(self) -> float:
        return (
            self.harmonic_number * self.blade_count
            * (self.rotor_angle_rad + self.rotor_reference_offset_rad.value)
            + self.source_phase_offset_rad.value
        )


@dataclass(frozen=True)
class TonalBandResult:
    """Receiver-specific coherent sum for one exact tonal frequency."""

    receiver_id: str
    frequency_hz: float
    source_ids: tuple[str, ...]
    complex_amplitude_rms: complex
    amplitude_unit: str
    calibrated_absolute_pressure: bool
    amplitude_magnitude_rms: float
    spl_db: float | None
    model_fidelity: str


def sum_coherent_tones(
    sources: Iterable[TonalSource],
    receiver: AcousticReceiver,
    frequency_grid: AcousticFrequencyGrid,
    transfer_functions: Iterable[AcousticTransferFunction],
) -> tuple[TonalBandResult, ...]:
    """Apply receiver paths and sum coherent equal-frequency RMS phasors.

    Tones at different exact frequencies remain separate spectral lines. This
    routine never treats merely nearby frequencies as phase-locked.
    """
    if not isinstance(receiver, AcousticReceiver):
        raise ValueError("receiver must be an AcousticReceiver")
    if not isinstance(frequency_grid, AcousticFrequencyGrid):
        raise ValueError("frequency_grid must be an AcousticFrequencyGrid")
    path_map: dict[tuple[str, str], AcousticTransferFunction] = {}
    for path in transfer_functions:
        if not isinstance(path, AcousticTransferFunction):
            raise ValueError("transfer_functions must contain AcousticTransferFunction objects")
        key = (path.receiver_id, path.source_id)
        if key in path_map:
            raise ValueError(f"duplicate transfer function for receiver/source pair: {key}")
        path_map[key] = path

    grouped: dict[float, dict[str, object]] = {}
    seen_source_components: set[tuple[str, int]] = set()
    for source in sources:
        if not isinstance(source, TonalSource):
            raise ValueError("sources must contain TonalSource objects")
        frequency = frequency_grid.validate_tone_frequency(source.frequency_hz)
        component_key = (source.fan_id, source.harmonic_number)
        if component_key in seen_source_components:
            raise ValueError(f"duplicate tonal component for fan/harmonic pair: {component_key}")
        seen_source_components.add(component_key)
        source_key = (receiver.receiver_id, source.fan_id)
        if source_key not in path_map:
            raise ValueError(f"missing transfer function for receiver/source pair: {source_key}")
        path = path_map[source_key]
        transfer = path.interpolate(frequency)
        phasor = (
            source.amplitude.value
            * complex(math.cos(source.source_phase_rad), math.sin(source.source_phase_rad))
            * transfer
        )
        unit = source.amplitude.unit
        calibrated = source.calibrated_absolute_pressure and path.calibrated_absolute
        entry = grouped.setdefault(frequency, {
            "phasor": 0j,
            "source_ids": [],
            "unit": unit,
            "calibrated": True,
        })
        if entry["unit"] != unit:
            raise ValueError(f"cannot coherently sum mixed amplitude units at {frequency:g} Hz")
        entry["phasor"] += phasor
        entry["source_ids"].append(source.fan_id)
        entry["calibrated"] = bool(entry["calibrated"]) and calibrated

    results = []
    for frequency in sorted(grouped):
        entry = grouped[frequency]
        phasor = entry["phasor"]
        magnitude = abs(phasor)
        calibrated = bool(entry["calibrated"]) and entry["unit"] == "Pa_rms"
        results.append(TonalBandResult(
            receiver_id=receiver.receiver_id,
            frequency_hz=frequency,
            source_ids=tuple(entry["source_ids"]),
            complex_amplitude_rms=phasor,
            amplitude_unit=str(entry["unit"]),
            calibrated_absolute_pressure=calibrated,
            amplitude_magnitude_rms=magnitude,
            spl_db=_level_db(magnitude) if calibrated else None,
            model_fidelity="frequency_domain_reduced_order",
        ))
    return tuple(results)


@dataclass(frozen=True)
class BroadbandSourceSpectrum:
    """One source PSD on an explicit one-sided frequency grid."""

    source_id: str
    frequency_grid: AcousticFrequencyGrid
    psd_values: tuple[float, ...]
    unit: str
    classification: EvidenceClass | str
    source: str
    operating_conditions: str
    calibrated_absolute: bool = False

    def __post_init__(self) -> None:
        _identifier(self.source_id, "source_id")
        if not isinstance(self.frequency_grid, AcousticFrequencyGrid):
            raise ValueError("frequency_grid must be an AcousticFrequencyGrid")
        values = tuple(_finite(item, "PSD value", minimum=0.0) for item in self.psd_values)
        if len(values) != len(self.frequency_grid.frequencies_hz):
            raise ValueError("PSD value count must match the one-sided frequency grid")
        if self.unit not in ("Pa2_per_Hz", "relative2_per_Hz"):
            raise ValueError("PSD unit must be 'Pa2_per_Hz' or 'relative2_per_Hz'")
        try:
            classification = EvidenceClass(self.classification)
        except (TypeError, ValueError) as exc:
            raise ValueError("invalid broadband evidence classification") from exc
        _identifier(self.source, "source")
        _identifier(self.operating_conditions, "operating_conditions")
        if not isinstance(self.calibrated_absolute, bool):
            raise ValueError("calibrated_absolute must be a boolean")
        if self.calibrated_absolute:
            if self.unit != "Pa2_per_Hz":
                raise ValueError("calibrated broadband PSD must use Pa2_per_Hz")
            if classification not in (EvidenceClass.MEASURED, EvidenceClass.DERIVED):
                raise ValueError("calibrated broadband PSD requires measured or derived evidence")
        object.__setattr__(self, "psd_values", values)
        object.__setattr__(self, "classification", classification)


@dataclass(frozen=True)
class BroadbandSpectrum:
    """Receiver PSD after transfer paths and uncorrelated power summation."""

    receiver_id: str
    frequency_grid: AcousticFrequencyGrid
    psd_values: tuple[float, ...]
    unit: str
    source_ids: tuple[str, ...]
    calibrated_absolute: bool
    mean_square: float
    rms_amplitude: float
    spl_db: float | None
    correlation_model: str
    model_fidelity: str


def sum_uncorrelated_broadband(
    sources: Iterable[BroadbandSourceSpectrum],
    receiver: AcousticReceiver,
    transfer_functions: Iterable[AcousticTransferFunction],
    *,
    correlation_model: str = "uncorrelated",
) -> BroadbandSpectrum:
    """Propagate PSD by |H|² and sum independent source powers.

    Partial cross-spectral correlation is deliberately rejected in v1 rather
    than treated as zero or approximated silently.
    """
    if correlation_model != "uncorrelated":
        raise ValueError("only the explicit 'uncorrelated' broadband model is implemented")
    if not isinstance(receiver, AcousticReceiver):
        raise ValueError("receiver must be an AcousticReceiver")
    source_list = tuple(sources)
    if not source_list:
        raise ValueError("at least one broadband source is required")
    if any(not isinstance(source, BroadbandSourceSpectrum) for source in source_list):
        raise ValueError("sources must contain BroadbandSourceSpectrum objects")
    ids = [source.source_id for source in source_list]
    if len(set(ids)) != len(ids):
        raise ValueError("broadband source_id values must be unique")
    reference_grid = source_list[0].frequency_grid
    reference_unit = source_list[0].unit
    for source in source_list[1:]:
        if source.frequency_grid != reference_grid:
            raise ValueError("broadband sources must use the exact same frequency grid")
        if source.unit != reference_unit:
            raise ValueError("broadband sources must use the same PSD unit")

    paths: dict[str, AcousticTransferFunction] = {}
    for path in transfer_functions:
        if not isinstance(path, AcousticTransferFunction):
            raise ValueError("transfer_functions must contain AcousticTransferFunction objects")
        if path.receiver_id != receiver.receiver_id:
            continue
        if path.source_id in paths:
            raise ValueError(f"duplicate transfer function for receiver/source pair: {path.source_id}")
        paths[path.source_id] = path

    output_psd = [0.0] * len(reference_grid.frequencies_hz)
    all_calibrated = reference_unit == "Pa2_per_Hz"
    for source in source_list:
        if source.source_id not in paths:
            raise ValueError(f"missing transfer function for receiver/source pair: {(receiver.receiver_id, source.source_id)}")
        path = paths[source.source_id]
        all_calibrated = all_calibrated and source.calibrated_absolute and path.calibrated_absolute
        for index, frequency in enumerate(reference_grid.frequencies_hz):
            gain = path.interpolate(frequency)
            output_psd[index] += source.psd_values[index] * (gain.real * gain.real + gain.imag * gain.imag)

    mean_square = 0.0
    frequencies = reference_grid.frequencies_hz
    for index in range(len(frequencies) - 1):
        delta_f = frequencies[index + 1] - frequencies[index]
        mean_square += 0.5 * (output_psd[index] + output_psd[index + 1]) * delta_f
    rms = math.sqrt(mean_square)
    calibrated = bool(all_calibrated)
    return BroadbandSpectrum(
        receiver_id=receiver.receiver_id,
        frequency_grid=reference_grid,
        psd_values=tuple(output_psd),
        unit=reference_unit,
        source_ids=tuple(ids),
        calibrated_absolute=calibrated,
        mean_square=mean_square,
        rms_amplitude=rms,
        spl_db=_level_db(rms) if calibrated else None,
        correlation_model=correlation_model,
        model_fidelity="frequency_domain_reduced_order",
    )
