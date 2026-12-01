import json
import math
import unittest
from pathlib import Path

from analysis.acoustics import (
    AcousticFrequencyGrid,
    AcousticReceiver,
    AcousticTransferFunction,
    BroadbandSourceSpectrum,
    TonalSource,
    TransferPoint,
    blade_pass_frequency_hz,
    sum_coherent_tones,
    sum_uncorrelated_broadband,
)
from analysis.fan_array import EvidenceClass, ParameterEvidence


def evidence(value, unit, *, classification=EvidenceClass.SYNTHETIC):
    return ParameterEvidence(
        value=value,
        unit=unit,
        classification=classification,
        source="synthetic acoustic unit-test fixture",
        operating_conditions="deterministic software test; no measured acoustic data",
    )


def measured(value, unit):
    return evidence(value, unit, classification=EvidenceClass.MEASURED)


def path(receiver_id, source_id, *, gain=1.0 + 0.0j, calibrated=False, frequencies=(0.0, 2000.0)):
    classification = EvidenceClass.MEASURED if calibrated else EvidenceClass.SYNTHETIC
    return AcousticTransferFunction(
        receiver_id=receiver_id,
        source_id=source_id,
        points=tuple(
            TransferPoint(
                frequency_hz=f,
                gain_real=ParameterEvidence(gain.real, "1", classification, "synthetic transfer fixture", "test path"),
                gain_imag=ParameterEvidence(gain.imag, "1", classification, "synthetic transfer fixture", "test path"),
            )
            for f in frequencies
        ),
        calibrated_absolute=calibrated,
    )


def tone(fan_id, *, rpm=1200.0, blade_count=7, angle=0.0, harmonic=1, amplitude=1.0,
         unit="relative", calibrated=False, phase=0.0):
    amplitude_evidence = (
        measured(amplitude, "Pa_rms") if calibrated
        else evidence(amplitude, unit)
    )
    phase_evidence = measured(phase, "rad") if calibrated else evidence(phase, "rad")
    rotor_reference = measured(0.0, "rad") if calibrated else evidence(0.0, "rad")
    return TonalSource(
        fan_id=fan_id,
        rpm=rpm,
        blade_count=blade_count,
        rotor_angle_rad=angle,
        harmonic_number=harmonic,
        amplitude=amplitude_evidence,
        rotor_reference_offset_rad=rotor_reference,
        source_phase_offset_rad=phase_evidence,
        calibrated_absolute_pressure=calibrated,
    )


class AcousticSchemaTests(unittest.TestCase):
    def test_all_acoustic_schemas_parse_and_have_versioned_ids(self):
        repo_root = Path(__file__).resolve().parents[1]
        expected = {
            "acoustic-frequency-grid-v1.schema.json": "urn:mi50-cooling:schemas:acoustic-frequency-grid-v1",
            "acoustic-tonal-source-v1.schema.json": "urn:mi50-cooling:schemas:acoustic-tonal-source-v1",
            "acoustic-transfer-function-v1.schema.json": "urn:mi50-cooling:schemas:acoustic-transfer-function-v1",
            "acoustic-recording-v1.schema.json": "urn:mi50-cooling:schemas:acoustic-recording-v1",
            "acoustic-broadband-source-v1.schema.json": "urn:mi50-cooling:schemas:acoustic-broadband-source-v1",
            "acoustic-workbench-v1.schema.json": "urn:mi50-cooling:schemas:acoustic-workbench-v1",
            "model-output-fidelity-v1.schema.json": "urn:mi50-cooling:schemas:model-output-fidelity-v1",
        }
        for filename, schema_id in expected.items():
            with self.subTest(filename=filename):
                parsed = json.loads((repo_root / "schemas" / filename).read_text(encoding="utf-8"))
                self.assertEqual(parsed["$schema"], "https://json-schema.org/draft/2020-12/schema")
                self.assertEqual(parsed["$id"], schema_id)


class FrequencyGridTests(unittest.TestCase):
    def test_resolution_bins_and_nyquist_are_explicit(self):
        grid = AcousticFrequencyGrid(sample_rate_hz=48_000.0, sample_count=48_000)
        self.assertEqual(grid.frequency_resolution_hz, 1.0)
        self.assertEqual(grid.nyquist_frequency_hz, 24_000.0)
        self.assertEqual(grid.duration_s, 1.0)
        self.assertEqual(grid.frequencies_hz[0], 0.0)
        self.assertEqual(grid.frequencies_hz[-1], 24_000.0)
        self.assertEqual(len(grid.frequencies_hz), 24_001)

    def test_invalid_grid_parameters_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "positive"):
            AcousticFrequencyGrid(0.0, 1024)
        with self.assertRaisesRegex(ValueError, "greater than or equal to 2"):
            AcousticFrequencyGrid(48_000.0, 1)

    def test_tone_above_nyquist_is_rejected(self):
        grid = AcousticFrequencyGrid(1000.0, 1000)
        with self.assertRaisesRegex(ValueError, "exceeds Nyquist"):
            grid.validate_tone_frequency(500.01)

    def test_bpf_uses_rpm_and_blade_count(self):
        self.assertEqual(blade_pass_frequency_hz(1800.0, 7), 210.0)
        with self.assertRaisesRegex(ValueError, "positive integer"):
            blade_pass_frequency_hz(1800.0, 0)


class TransferFunctionTests(unittest.TestCase):
    def test_complex_transfer_interpolation_is_bounded(self):
        transfer = AcousticTransferFunction(
            receiver_id="mic-a",
            source_id="fan-a",
            points=(
                TransferPoint(100.0, evidence(0.0, "1"), evidence(0.0, "1")),
                TransferPoint(300.0, evidence(1.0, "1"), evidence(2.0, "1")),
            ),
        )
        self.assertEqual(transfer.interpolate(200.0), complex(0.5, 1.0))
        with self.assertRaisesRegex(ValueError, "extrapolation is disabled"):
            transfer.interpolate(99.0)

    def test_transfer_requires_strictly_increasing_frequency(self):
        p1 = TransferPoint(100.0, evidence(1.0, "1"), evidence(0.0, "1"))
        p2 = TransferPoint(100.0, evidence(1.0, "1"), evidence(0.0, "1"))
        with self.assertRaisesRegex(ValueError, "strictly increasing"):
            AcousticTransferFunction("mic", "fan", (p1, p2))

    def test_calibrated_path_requires_measured_or_derived_transfer(self):
        with self.assertRaisesRegex(ValueError, "measured or derived"):
            AcousticTransferFunction(
                "mic", "fan",
                (TransferPoint(0, evidence(1, "1"), evidence(0, "1")),
                 TransferPoint(100, evidence(1, "1"), evidence(0, "1"))),
                calibrated_absolute=True,
            )


class CoherentToneTests(unittest.TestCase):
    def setUp(self):
        self.receiver = AcousticReceiver("mic-center", (0.0, 0.0, 1.0))
        self.grid = AcousticFrequencyGrid(4000.0, 4000)

    def test_equal_in_phase_sources_double_pressure_not_db(self):
        sources = (tone("fan-a"), tone("fan-b"))
        transfers = (path("mic-center", "fan-a"), path("mic-center", "fan-b"))
        result = sum_coherent_tones(sources, self.receiver, self.grid, transfers)
        self.assertEqual(len(result), 1)
        self.assertAlmostEqual(result[0].amplitude_magnitude_rms, 2.0, places=12)
        self.assertAlmostEqual(abs(result[0].complex_amplitude_rms), 2.0, places=12)
        self.assertIsNone(result[0].spl_db)
        self.assertEqual(result[0].model_fidelity, "frequency_domain_reduced_order")

    def test_mechanical_blade_pitch_offset_produces_bpf_antiphase(self):
        sources = (tone("fan-a"), tone("fan-b", angle=math.pi / 7.0))
        transfers = (path("mic-center", "fan-a"), path("mic-center", "fan-b"))
        result = sum_coherent_tones(sources, self.receiver, self.grid, transfers)
        self.assertEqual(len(result), 1)
        self.assertLess(result[0].amplitude_magnitude_rms, 1e-12)
        self.assertIsNone(result[0].spl_db)

    def test_same_rpm_does_not_force_same_rotor_phase(self):
        sources = (tone("fan-a", angle=0), tone("fan-b", angle=math.pi / 14.0))
        transfers = (path("mic-center", "fan-a"), path("mic-center", "fan-b"))
        result = sum_coherent_tones(sources, self.receiver, self.grid, transfers)[0]
        self.assertAlmostEqual(result.amplitude_magnitude_rms, math.sqrt(2.0), places=12)

    def test_different_rpm_tones_remain_separate_lines(self):
        sources = (tone("fan-a", rpm=1200), tone("fan-b", rpm=1210))
        transfers = (path("mic-center", "fan-a"), path("mic-center", "fan-b"))
        result = sum_coherent_tones(sources, self.receiver, self.grid, transfers)
        self.assertEqual(len(result), 2)
        self.assertAlmostEqual(result[0].frequency_hz, 140.0)
        self.assertAlmostEqual(result[1].frequency_hz, 141.1666666667)

    def test_harmonic_frequency_and_phase_scale_by_harmonic_number(self):
        first = tone("fan-a", harmonic=1)
        second = tone("fan-b", harmonic=2, angle=math.pi / 28.0)
        self.assertEqual(first.frequency_hz, 140.0)
        self.assertEqual(second.frequency_hz, 280.0)
        self.assertAlmostEqual(second.source_phase_rad, math.pi / 2.0)

    def test_receiver_transfer_changes_complex_pressure(self):
        source = tone("fan-a", amplitude=2.0)
        transfer = path("mic-center", "fan-a", gain=0.0 + 0.5j)
        result = sum_coherent_tones((source,), self.receiver, self.grid, (transfer,))[0]
        self.assertAlmostEqual(result.amplitude_magnitude_rms, 1.0)
        self.assertAlmostEqual(result.complex_amplitude_rms.real, 0.0, places=12)
        self.assertAlmostEqual(result.complex_amplitude_rms.imag, 1.0, places=12)

    def test_receiver_positions_use_independent_transfer_paths(self):
        source = tone("fan-a", amplitude=1.0)
        receiver_a = AcousticReceiver("mic-near", (0.0, 0.0, 0.5))
        receiver_b = AcousticReceiver("mic-far", (2.0, 0.0, 0.5))
        near = sum_coherent_tones(
            (source,), receiver_a, self.grid,
            (path("mic-near", "fan-a", gain=1.0 + 0j),),
        )[0]
        far = sum_coherent_tones(
            (source,), receiver_b, self.grid,
            (path("mic-far", "fan-a", gain=0.25 + 0j),),
        )[0]
        self.assertAlmostEqual(near.amplitude_magnitude_rms, 1.0)
        self.assertAlmostEqual(far.amplitude_magnitude_rms, 0.25)

    def test_calibrated_source_and_path_allow_absolute_spl(self):
        sources = (tone("fan-a", amplitude=0.002, unit="Pa_rms", calibrated=True),)
        transfers = (path("mic-center", "fan-a", calibrated=True),)
        result = sum_coherent_tones(sources, self.receiver, self.grid, transfers)[0]
        self.assertTrue(result.calibrated_absolute_pressure)
        self.assertAlmostEqual(result.spl_db, 40.0, places=12)

    def test_absolute_coherent_pressure_requires_calibrated_rotor_reference(self):
        with self.assertRaisesRegex(ValueError, "rotor and acoustic phase-reference"):
            TonalSource(
                fan_id="fan-a", rpm=1200.0, blade_count=7, rotor_angle_rad=0.0,
                harmonic_number=1, amplitude=measured(0.001, "Pa_rms"),
                rotor_reference_offset_rad=evidence(0.0, "rad"),
                source_phase_offset_rad=measured(0.0, "rad"),
                calibrated_absolute_pressure=True,
            )

    def test_uncalibrated_or_relative_source_never_emits_spl(self):
        sources = (tone("fan-a", amplitude=2.0),)
        transfers = (path("mic-center", "fan-a"),)
        result = sum_coherent_tones(sources, self.receiver, self.grid, transfers)[0]
        self.assertFalse(result.calibrated_absolute_pressure)
        self.assertIsNone(result.spl_db)

    def test_duplicate_source_harmonic_and_missing_path_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "duplicate tonal component"):
            sum_coherent_tones((tone("fan-a"), tone("fan-a")), self.receiver, self.grid, (path("mic-center", "fan-a"),))
        with self.assertRaisesRegex(ValueError, "missing transfer function"):
            sum_coherent_tones((tone("fan-missing"),), self.receiver, self.grid, ())

    def test_mixed_amplitude_units_at_same_frequency_are_rejected(self):
        sources = (tone("fan-a", unit="relative"), tone("fan-b", unit="Pa_rms"))
        transfers = (path("mic-center", "fan-a"), path("mic-center", "fan-b"))
        with self.assertRaisesRegex(ValueError, "mixed amplitude units"):
            sum_coherent_tones(sources, self.receiver, self.grid, transfers)


class BroadbandPsdTests(unittest.TestCase):
    def setUp(self):
        self.receiver = AcousticReceiver("mic", (0.1, 0.2, 0.3))
        self.grid = AcousticFrequencyGrid(8.0, 4)

    def source(self, source_id, values, *, unit="relative2_per_Hz", calibrated=False):
        classification = EvidenceClass.MEASURED if calibrated else EvidenceClass.SYNTHETIC
        return BroadbandSourceSpectrum(
            source_id=source_id,
            frequency_grid=self.grid,
            psd_values=tuple(values),
            unit=unit,
            classification=classification,
            source="synthetic PSD test data",
            operating_conditions="software-only PSD summation test",
            calibrated_absolute=calibrated,
        )

    def test_uncorrelated_psds_sum_after_squared_transfer_gain(self):
        sources = (
            self.source("fan-a", (1.0, 1.0, 1.0)),
            self.source("fan-b", (2.0, 2.0, 2.0)),
        )
        transfers = (
            path("mic", "fan-a", gain=1.0 + 0j, frequencies=(0.0, 4.0)),
            path("mic", "fan-b", gain=2.0 + 0j, frequencies=(0.0, 4.0)),
        )
        result = sum_uncorrelated_broadband(sources, self.receiver, transfers)
        self.assertEqual(result.psd_values, (9.0, 9.0, 9.0))
        self.assertAlmostEqual(result.mean_square, 36.0)
        self.assertAlmostEqual(result.rms_amplitude, 6.0)
        self.assertIsNone(result.spl_db)
        self.assertEqual(result.correlation_model, "uncorrelated")
        self.assertEqual(result.model_fidelity, "frequency_domain_reduced_order")

    def test_calibrated_broadband_inputs_and_paths_allow_spl(self):
        sources = (self.source("fan-a", (1e-12, 1e-12, 1e-12), unit="Pa2_per_Hz", calibrated=True),)
        transfers = (path("mic", "fan-a", calibrated=True, frequencies=(0.0, 4.0)),)
        result = sum_uncorrelated_broadband(sources, self.receiver, transfers)
        self.assertTrue(result.calibrated_absolute)
        self.assertIsNotNone(result.spl_db)

    def test_different_grids_and_units_are_rejected(self):
        mismatch_grid = AcousticFrequencyGrid(16.0, 4)
        mismatch = BroadbandSourceSpectrum(
            "fan-b", mismatch_grid, (1.0, 1.0, 1.0), "relative2_per_Hz",
            EvidenceClass.SYNTHETIC, "synthetic", "test",
        )
        with self.assertRaisesRegex(ValueError, "exact same frequency grid"):
            sum_uncorrelated_broadband((self.source("fan-a", (1, 1, 1)), mismatch), self.receiver,
                                       (path("mic", "fan-a", frequencies=(0, 4)), path("mic", "fan-b", frequencies=(0, 8))))
        unit_mismatch = self.source("fan-b", (1, 1, 1), unit="Pa2_per_Hz")
        with self.assertRaisesRegex(ValueError, "same PSD unit"):
            sum_uncorrelated_broadband((self.source("fan-a", (1, 1, 1)), unit_mismatch), self.receiver,
                                       (path("mic", "fan-a", frequencies=(0, 4)), path("mic", "fan-b", frequencies=(0, 4))))

    def test_partial_correlation_is_not_silently_assumed_zero(self):
        with self.assertRaisesRegex(ValueError, "only the explicit 'uncorrelated'"):
            sum_uncorrelated_broadband((self.source("fan-a", (1, 1, 1)),), self.receiver,
                                       (path("mic", "fan-a", frequencies=(0, 4)),),
                                       correlation_model="partially_correlated")

    def test_transfer_range_must_cover_complete_spectrum(self):
        with self.assertRaisesRegex(ValueError, "outside transfer-function range"):
            sum_uncorrelated_broadband((self.source("fan-a", (1, 1, 1)),), self.receiver,
                                       (path("mic", "fan-a", frequencies=(1.0, 4.0)),))

    def test_duplicate_source_ids_are_rejected(self):
        source = self.source("fan-a", (1, 1, 1))
        with self.assertRaisesRegex(ValueError, "unique"):
            sum_uncorrelated_broadband((source, source), self.receiver, (path("mic", "fan-a", frequencies=(0, 4)),))




class AcousticBrowserParityTests(unittest.TestCase):
    def test_browser_workbench_fixture_matches_python_reference_for_each_receiver(self):
        repo_root = Path(__file__).resolve().parents[1]
        fixture = json.loads(
            (repo_root / "tests" / "fixtures" / "acoustic_workbench_v1_parity.json")
            .read_text(encoding="utf-8")
        )
        config = fixture["config"]
        grid = AcousticFrequencyGrid(
            sample_rate_hz=config["frequency_grid"]["sample_rate_hz"],
            sample_count=config["frequency_grid"]["sample_count"],
        )
        receivers = tuple(
            AcousticReceiver(item["receiver_id"], tuple(item["position_m"]))
            for item in config["receivers"]
        )
        def parameter(record):
            return ParameterEvidence(**record)
        tones = tuple(TonalSource(
            fan_id=item["fan_id"], rpm=item["rpm"], blade_count=item["blade_count"],
            rotor_angle_rad=item["rotor_angle_rad"], harmonic_number=item["harmonic_number"],
            amplitude=parameter(item["amplitude"]),
            rotor_reference_offset_rad=parameter(item["rotor_reference_offset_rad"]),
            source_phase_offset_rad=parameter(item["source_phase_offset_rad"]),
            calibrated_absolute_pressure=item["calibrated_absolute_pressure"],
        ) for item in config["tonal_sources"])
        paths = tuple(AcousticTransferFunction(
            receiver_id=item["receiver_id"], source_id=item["source_id"],
            calibrated_absolute=item["calibrated_absolute"],
            points=tuple(TransferPoint(
                frequency_hz=point["frequency_hz"],
                gain_real=parameter(point["gain_real"]),
                gain_imag=parameter(point["gain_imag"]),
            ) for point in item["points"]),
        ) for item in config["transfer_functions"])
        broadband = tuple(BroadbandSourceSpectrum(
            source_id=item["source_id"], frequency_grid=grid,
            psd_values=tuple(item["psd_values"]), unit=item["unit"],
            classification=item["classification"], source=item["source"],
            operating_conditions=item["operating_conditions"],
            calibrated_absolute=item["calibrated_absolute"],
        ) for item in config["broadband_sources"])
        for receiver in receivers:
            with self.subTest(receiver=receiver.receiver_id):
                expected = fixture["expected"][receiver.receiver_id]
                tonal = sum_coherent_tones(tones, receiver, grid, paths)
                self.assertEqual(len(tonal), len(expected["tonal_lines"]))
                for actual, wanted in zip(tonal, expected["tonal_lines"]):
                    self.assertAlmostEqual(actual.frequency_hz, wanted["frequency_hz"], places=11)
                    self.assertEqual(actual.source_ids, tuple(wanted["source_ids"]))
                    self.assertAlmostEqual(actual.complex_amplitude_rms.real, wanted["real"], places=11)
                    self.assertAlmostEqual(actual.complex_amplitude_rms.imag, wanted["imag"], places=11)
                    self.assertAlmostEqual(actual.amplitude_magnitude_rms, wanted["magnitude"], places=11)
                    self.assertIsNone(actual.spl_db)
                    self.assertFalse(actual.calibrated_absolute_pressure)
                spectrum = sum_uncorrelated_broadband(broadband, receiver, paths)
                self.assertEqual(spectrum.psd_values, tuple(expected["broadband"]["psd_values"]))
                self.assertAlmostEqual(spectrum.mean_square, expected["broadband"]["mean_square"], places=10)
                self.assertAlmostEqual(spectrum.rms_amplitude, expected["broadband"]["rms_amplitude"], places=10)
                self.assertFalse(spectrum.calibrated_absolute)
                self.assertIsNone(spectrum.spl_db)


if __name__ == "__main__":
    unittest.main()
