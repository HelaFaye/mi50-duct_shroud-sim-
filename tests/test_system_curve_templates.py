"""Contract tests for the physical-measurement capture templates."""

from __future__ import annotations

import csv
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SYSTEM_CURVES = ROOT / "data" / "system_curves"


class SystemCurveTemplateTests(unittest.TestCase):
    def test_solver_curve_template_is_header_only(self):
        path = SYSTEM_CURVES / "mi50_system_curve_template.csv"
        with path.open("r", encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            self.assertEqual(reader.fieldnames, ["flow_cfm", "static_pressure_mmh2o"])
            self.assertEqual(list(reader), [])

    def test_raw_system_measurement_log_schema_and_empty_state(self):
        path = SYSTEM_CURVES / "mi50_system_curve_measurement_log_template.csv"
        expected = [
            "run_id", "configuration_id", "sequence_index", "sweep_direction",
            "repeat_index", "timestamp_utc", "flow_reading", "flow_unit",
            "flow_basis", "differential_static_pressure_reading", "pressure_unit",
            "upstream_pressure_tap_id", "downstream_pressure_tap_id",
            "auxiliary_flow_source_setting", "ambient_temperature_c",
            "barometric_pressure_pa", "relative_humidity_percent", "steady_state",
            "zero_check_state", "observation_status", "notes",
        ]
        with path.open("r", encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            self.assertEqual(reader.fieldnames, expected)
            self.assertEqual(list(reader), [])

    def test_run_metadata_template_is_valid_and_fail_closed(self):
        path = SYSTEM_CURVES / "mi50_system_curve_run_metadata_template.json"
        metadata = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(metadata["schema_version"], "mi50-system-curve-run-metadata-v1")
        self.assertEqual(metadata["status"], "template")
        self.assertEqual(metadata["system_boundary"]["fan_curve_reference_compatibility"], "unverified")
        self.assertEqual(metadata["flow_measurement"]["flow_basis"], "unknown")
        self.assertEqual(metadata["uncertainty_evaluation"]["status"], "not_assessed")
        self.assertIsNone(metadata["uncertainty_evaluation"]["known_dependencies"])
        self.assertIsNone(metadata["uncertainty_evaluation"]["known_shared_effects"])

    def test_physical_measurement_template_exists_and_is_linked(self):
        path = ROOT / "data" / "mi50_measurement_template.csv"
        with path.open("r", encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            self.assertIn("specimen_id", reader.fieldnames)
            self.assertIn("measurement_value", reader.fieldnames)
            self.assertIn("method", reader.fieldnames)
            self.assertEqual(list(reader), [])
        guide = (ROOT / "docs" / "PHYSICAL_MEASUREMENT_GUIDE.md").read_text(encoding="utf-8")
        self.assertIn("data/mi50_measurement_template.csv", guide)

    def test_protocol_preserves_raw_data_and_blocks_double_counting(self):
        protocol = (ROOT / "docs" / "MI50_SYSTEM_CURVE_MEASUREMENT.md").read_text(encoding="utf-8")
        self.assertIn("Do not sort, clip, smooth, isotonic-regress", protocol)
        self.assertIn("K = 0", protocol)
        self.assertIn("fan-curve reference compatibility", protocol)
        self.assertIn("Do not create an M2 system-curve sidecar from guessed distributions", protocol)


if __name__ == "__main__":
    unittest.main()
