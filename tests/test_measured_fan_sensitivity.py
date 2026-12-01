from __future__ import annotations

import csv
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from analysis.measured_fan_sensitivity import run_measured_resistance_sweep


COLUMNS = [
    "source_row_index", "pwm_percent", "point_in_setting", "flow_cfm",
    "static_pressure_mmaq", "fan_speed_rpm", "current_a", "power_w",
]


def write_dataset(path: Path, pressure_scale: float = 1.0) -> None:
    rows = []
    source_index = 0
    for pwm, speed, scale in ((50, 750.0, 0.7), (100, 1500.0, 1.0)):
        for point_index, (flow, pressure) in enumerate(((0.0, 10.0), (20.0, 5.0), (40.0, 0.0)), 1):
            source_index += 1
            rows.append({
                "source_row_index": source_index,
                "pwm_percent": pwm,
                "point_in_setting": point_index,
                "flow_cfm": flow,
                "static_pressure_mmaq": pressure * scale * pressure_scale,
                "fan_speed_rpm": speed,
                "current_a": 0.1 + flow / 1000.0,
                "power_w": 1.0 + flow / 100.0,
            })
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)


class MeasuredResistanceSweepTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.source = self.root / "measured.csv"
        write_dataset(self.source)

    def tearDown(self):
        self.temp.cleanup()

    def run_sweep(self, **overrides):
        options = {
            "datasets": [("synthetic", self.source)],
            "pwm_values": [50, 100],
            "fan_counts": [1, 2],
            "resistance_multipliers": [0.5, 1.0, 2.0],
            "system_pressure_mmh2o": 2.0,
            "system_reference_flow_cfm": 50.0,
            "baseline_pwm": 100,
            "baseline_fan_count": 2,
        }
        options.update(overrides)
        return run_measured_resistance_sweep(**options)

    def test_cartesian_product_has_explicit_per_dataset_baseline(self):
        report = self.run_sweep()
        self.assertEqual(report["run"]["dataset_count"], 1)
        self.assertEqual(report["run"]["scenario_count"], 12)
        self.assertEqual(report["run"]["status_counts"]["unique_intersection"], 12)
        dataset = report["datasets"][0]
        self.assertTrue(dataset["baseline"]["relative_comparisons_available"])
        self.assertEqual(dataset["baseline"]["status"], "unique_intersection")
        self.assertEqual(dataset["baseline"]["pwm_percent"], 100)
        self.assertEqual(dataset["baseline"]["fan_count_parallel"], 2)
        self.assertEqual(dataset["baseline"]["resistance_multiplier"], 1.0)

    def test_resistance_multiplier_changes_flow_in_expected_direction(self):
        report = self.run_sweep(
            pwm_values=[100], fan_counts=[1], resistance_multipliers=[0.5, 1.0, 2.0],
            baseline_fan_count=1,
        )
        scenarios = report["scenarios"]
        flows = [item["roots"][0]["total_flow_cfm"] for item in scenarios]
        self.assertGreater(flows[0], flows[1])
        self.assertGreater(flows[1], flows[2])

    def test_baseline_comparison_is_zero_at_baseline(self):
        report = self.run_sweep()
        baseline = next(
            item for item in report["scenarios"]
            if item["pwm_percent"] == 100
            and item["fan_count_parallel"] == 2
            and item["system_resistance_multiplier"] == 1.0
        )
        comparison = baseline["baseline_comparison"]
        self.assertTrue(comparison["available"])
        self.assertAlmostEqual(comparison["changes_from_baseline"]["total_flow_cfm"]["absolute_change"], 0.0)
        self.assertAlmostEqual(comparison["changes_from_baseline"]["total_flow_cfm"]["relative_change_percent"], 0.0)

    def test_report_pins_raw_source_sha256(self):
        report = self.run_sweep()
        expected = hashlib.sha256(self.source.read_bytes()).hexdigest()
        self.assertEqual(report["datasets"][0]["source_sha256"], expected)
        self.assertEqual(report["datasets"][0]["source_measurement_record_count"], 6)

    def test_multiple_datasets_keep_independent_baselines(self):
        second = self.root / "second.csv"
        write_dataset(second, pressure_scale=0.9)
        report = self.run_sweep(datasets=[("first", self.source), ("second", second)])
        self.assertEqual(report["run"]["dataset_count"], 2)
        self.assertEqual(report["run"]["scenario_count"], 24)
        self.assertEqual(report["datasets"][0]["baseline"]["status"], "unique_intersection")
        self.assertEqual(report["datasets"][1]["baseline"]["status"], "unique_intersection")

    def test_non_unique_baseline_disables_relative_comparisons(self):
        path = self.root / "reversal.csv"
        points = ((0.0, 10.0), (20.0, 0.1), (40.0, 2.0), (60.0, 0.0))
        with path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=COLUMNS)
            writer.writeheader()
            for index, (flow, pressure) in enumerate(points, 1):
                writer.writerow({
                    "source_row_index": index, "pwm_percent": 100,
                    "point_in_setting": index, "flow_cfm": flow,
                    "static_pressure_mmaq": pressure, "fan_speed_rpm": 1500.0,
                    "current_a": 0.2, "power_w": 2.0,
                })
        report = self.run_sweep(
            datasets=[("reversal", path)],
            pwm_values=[100], fan_counts=[1],
            resistance_multipliers=[0.5, 1.0, 2.0],
            baseline_pwm=100, baseline_fan_count=1,
        )
        self.assertEqual(report["datasets"][0]["baseline"]["status"], "multiple_intersections")
        self.assertFalse(report["datasets"][0]["baseline"]["relative_comparisons_available"])
        self.assertTrue(all(not row["baseline_comparison"]["available"] for row in report["scenarios"]))

    def test_baseline_must_be_present_in_scenario_grid(self):
        with self.assertRaisesRegex(ValueError, "baseline_pwm"):
            self.run_sweep(pwm_values=[50])

    def test_multiplier_grid_requires_one(self):
        with self.assertRaisesRegex(ValueError, "include 1.0"):
            self.run_sweep(resistance_multipliers=[0.5, 2.0])

    def test_no_duplicate_dataset_ids(self):
        with self.assertRaisesRegex(ValueError, "unique"):
            self.run_sweep(datasets=[("same", self.source), ("same", self.source)])

    def test_report_is_json_serializable_without_nonfinite_numbers(self):
        rendered = json.dumps(self.run_sweep(), allow_nan=False)
        self.assertIn("hypothetical_screening_reference", rendered)
        self.assertIn("pressure_basis_note", rendered)


    def test_all_four_repository_datasets_are_processed_without_repair(self):
        root = Path(__file__).resolve().parents[1]
        datasets = [
            ("nf_a12x25", root / "data/fan_curves/noctua_nf_a12x25_cybenetics_25FN4A_raw.csv"),
            ("nf_a12x25_hs", root / "data/fan_curves/noctua_nf_a12x25_hs_cybenetics_25FN125A_raw.csv"),
            ("nf_a12x25_g2", root / "data/fan_curves/noctua_nf_a12x25_g2_cybenetics_25FN195A_raw.csv"),
            ("nf_a14x25_g2", root / "data/fan_curves/noctua_nf_a14x25_g2_cybenetics_25FN140A_raw.csv"),
        ]
        report = self.run_sweep(
            datasets=datasets,
            pwm_values=[20, 30, 40, 50, 60, 70, 80, 90, 100],
            fan_counts=[1, 2],
            resistance_multipliers=[1.0],
            baseline_pwm=100,
            baseline_fan_count=2,
        )
        self.assertEqual(report["run"]["dataset_count"], 4)
        self.assertEqual(report["run"]["scenario_count"], 72)
        self.assertEqual(
            [item["source_measurement_record_count"] for item in report["datasets"]],
            [80, 80, 80, 72],
        )
        self.assertEqual(report["run"]["status_counts"]["solver_error"], 0)
        self.assertEqual(len({item["source_sha256"] for item in report["datasets"]}), 4)

    def test_cli_emits_valid_json_for_one_dataset(self):
        from contextlib import redirect_stdout
        from io import StringIO
        from analysis.measured_fan_sensitivity import main

        output = StringIO()
        with redirect_stdout(output):
            result = main([
                "--dataset", f"synthetic={self.source}",
                "--pwms", "100",
                "--fan-counts", "1",
                "--system-resistance-multipliers", "1",
                "--system-pressure-mmh2o", "2",
                "--system-reference-flow-cfm", "50",
                "--baseline-pwm", "100",
                "--baseline-fan-count", "1",
            ])
        self.assertEqual(result, 0)
        report = json.loads(output.getvalue())
        self.assertEqual(report["run"]["scenario_count"], 1)
        self.assertEqual(report["datasets"][0]["dataset_id"], "synthetic")


if __name__ == "__main__":
    unittest.main()
