"""Checks for the Cybenetics NF-A12x25 (standard, HS, G2) raw imports."""

from __future__ import annotations

import csv
import hashlib
import unittest
from pathlib import Path

from analysis.measured_fan_operating_point import load_measured_fan_curves, run_measured_sweep
from scripts.extract_cybenetics_fan_reports import REPORTS, cross_check, render

DATA = Path(__file__).resolve().parents[1] / "data" / "fan_curves"
PINNED = {
    "25FN4A": "8fb1ce62f6727b48af6a89e282f1f3399544c82e6bd48db0c97511d5a96584f4",
    "25FN125A": "9e31e096fb3dc33def38cde5ec2f10ca20d64f4828cd0e9a470783f266622475",
    "25FN195A": "49c33c1c5dfe23b582b67adffa1bb965302d3fab2ff30868e140385d1bb6bb3f",
}
# Section E summary maxima at 100% PWM, as printed in each report.
SUMMARY_100 = {"25FN4A": (56.11, 2.26), "25FN125A": (64.64, 2.91), "25FN195A": (60.24, 2.75)}


def _tables(path):
    tables = {}
    with path.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            tables.setdefault(int(row["pwm_percent"]), []).append(
                (row["flow_cfm"], row["static_pressure_mmaq"], row["fan_speed_rpm"], row["current_a"], row["power_w"]))
    return tables


class CybeneticsNfA12x25Tests(unittest.TestCase):
    def test_files_match_pinned_hashes_and_round_trip(self):
        for report_id, digest in PINNED.items():
            with self.subTest(report=report_id):
                path = DATA / REPORTS[report_id]["output"]
                self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), digest)
                self.assertEqual(render(_tables(path)), path.read_bytes())

    def test_each_file_has_ten_settings_of_eight_points(self):
        for report_id in PINNED:
            with self.subTest(report=report_id):
                tables = _tables(DATA / REPORTS[report_id]["output"])
                self.assertEqual(sorted(tables), list(range(10, 101, 10)))
                self.assertTrue(all(len(rows) == 8 for rows in tables.values()))

    def test_100_percent_tables_match_printed_summary(self):
        for report_id, (max_flow, max_pressure) in SUMMARY_100.items():
            with self.subTest(report=report_id):
                rows = _tables(DATA / REPORTS[report_id]["output"])[100]
                self.assertEqual(max(float(r[0]) for r in rows), max_flow)
                self.assertEqual(max(float(r[1]) for r in rows), max_pressure)

    def test_cross_check_rejects_a_summary_mismatch(self):
        rows = _tables(DATA / REPORTS["25FN4A"]["output"])
        summary = {pwm: {"max_flow": str(max(float(r[0]) for r in v)),
                         "max_pressure": str(max(float(r[1]) for r in v)),
                         "rpm": (min(int(r[2]) for r in v), max(int(r[2]) for r in v)),
                         "max_power": str(max(float(r[4]) for r in v))} for pwm, v in rows.items()}
        cross_check(summary, rows)
        summary[100]["max_flow"] = "99.99"
        with self.assertRaisesRegex(ValueError, "max airflow"):
            cross_check(summary, rows)

    def test_stalled_10_percent_table_blocks_only_when_requested(self):
        path = DATA / REPORTS["25FN4A"]["output"]
        with self.assertRaisesRegex(ValueError, "PWM 10%"):
            load_measured_fan_curves(path)  # unrestricted load stays strict
        with self.assertRaisesRegex(ValueError, "PWM 10%"):
            load_measured_fan_curves(path, [10])
        self.assertEqual(sorted(load_measured_fan_curves(path, [100, 50])), [50, 100])

    def test_measured_solver_runs_on_all_three_at_full_speed(self):
        for report_id in PINNED:
            with self.subTest(report=report_id):
                report = run_measured_sweep(DATA / REPORTS[report_id]["output"], pwm_values=[100], fan_counts=[1],
                                            system_pressure_mmh2o=2.0, system_reference_flow_cfm=50.0)
                self.assertGreaterEqual(report["scenarios"][0]["mathematical_intersection_count"], 1)


if __name__ == "__main__":
    unittest.main()
