import csv
import hashlib
import tempfile
import unittest
from pathlib import Path

from scripts.photogrammetry_landmark_report import build_report, load_landmarks


class PhotogrammetryLandmarkReportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.landmarks = self.root / "landmarks.csv"
        self.constraints = self.root / "scale.csv"
        self.dimensions = self.root / "dimensions.csv"
        self.cloud = self.root / "dense.ply"
        self.cloud.write_bytes(b"synthetic dense-cloud fixture; not a real point cloud")
        self._write_landmarks()
        self._write_constraints()
        self._write_dimensions()

    def tearDown(self):
        self.tmp.cleanup()

    def _write_csv(self, path, fields, rows):
        with path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)

    def _write_landmarks(self):
        fields = ["feature_id", "feature_name", "component", "point_index", "x_model", "y_model", "z_model",
                  "source_cloud", "datum_role", "source_photo_ids", "selection_method", "notes"]
        rows = [
            dict(feature_id="o", feature_name="origin", component="pcb", point_index="0", x_model="1", y_model="2", z_model="3", source_cloud=str(self.cloud), datum_role="origin", source_photo_ids="a;b", selection_method="CloudCompare", notes=""),
            dict(feature_id="x", feature_name="positive X", component="pcb", point_index="1", x_model="11", y_model="2", z_model="3", source_cloud=str(self.cloud), datum_role="positive_x", source_photo_ids="a;b", selection_method="CloudCompare", notes=""),
            dict(feature_id="y", feature_name="positive Y", component="pcb", point_index="2", x_model="1", y_model="6", z_model="3", source_cloud=str(self.cloud), datum_role="positive_y", source_photo_ids="a;b", selection_method="CloudCompare", notes=""),
            dict(feature_id="z", feature_name="positive Z", component="cooler", point_index="3", x_model="1", y_model="2", z_model="5", source_cloud=str(self.cloud), datum_role="positive_z", source_photo_ids="a;b", selection_method="CloudCompare", notes=""),
            dict(feature_id="far", feature_name="far board edge", component="pcb", point_index="4", x_model="21", y_model="2", z_model="3", source_cloud=str(self.cloud), datum_role="", source_photo_ids="a;b", selection_method="CloudCompare", notes=""),
            dict(feature_id="top", feature_name="top edge", component="pcb", point_index="5", x_model="1", y_model="10", z_model="3", source_cloud=str(self.cloud), datum_role="", source_photo_ids="a;b", selection_method="CloudCompare", notes=""),
        ]
        self._write_csv(self.landmarks, fields, rows)

    def _write_constraints(self):
        fields = ["reference_id", "feature_a_id", "feature_b_id", "known_distance_mm", "uncertainty_mm",
                  "axis_or_plane", "source_photo_ids", "independent_check", "notes"]
        rows = [
            dict(reference_id="length", feature_a_id="o", feature_b_id="far", known_distance_mm="200", uncertainty_mm="0.2", axis_or_plane="x", source_photo_ids="a;b", independent_check="yes", notes="physical caliper"),
            dict(reference_id="height", feature_a_id="o", feature_b_id="top", known_distance_mm="80", uncertainty_mm="0.2", axis_or_plane="y", source_photo_ids="a;b", independent_check="yes", notes="physical caliper"),
        ]
        self._write_csv(self.constraints, fields, rows)

    def _write_dimensions(self):
        fields = ["dimension_id", "dimension_name", "feature_a_id", "feature_b_id", "component", "axis_or_plane", "notes"]
        rows = [
            dict(dimension_id="board_length", dimension_name="board length", feature_a_id="o", feature_b_id="far", component="pcb", axis_or_plane="x", notes=""),
            dict(dimension_id="board_height", dimension_name="board height", feature_a_id="o", feature_b_id="top", component="pcb", axis_or_plane="y", notes=""),
            dict(dimension_id="diagonal", dimension_name="diagonal", feature_a_id="o", feature_b_id="far", component="pcb", axis_or_plane="3d", notes=""),
        ]
        self._write_csv(self.dimensions, fields, rows)

    def test_fits_scale_transforms_landmarks_and_reports_dimensions(self):
        report = build_report(self.constraints, self.landmarks, self.dimensions, self.cloud)
        self.assertAlmostEqual(report["scale"]["mm_per_model_unit"], 10.0)
        self.assertEqual(report["result_status"], "reconstruction_derived_unvalidated")
        self.assertEqual(report["inputs"]["source_cloud"]["sha256"], hashlib.sha256(self.cloud.read_bytes()).hexdigest())
        points = {item["feature_id"]: item["coordinate_mm"] for item in report["landmarks"]}
        self.assertEqual(points["o"], {"x": 0.0, "y": 0.0, "z": 0.0})
        self.assertAlmostEqual(points["far"]["x"], 200.0)
        self.assertAlmostEqual(points["top"]["y"], 80.0)
        dimensions = {item["dimension_id"]: item for item in report["dimensions"]}
        self.assertAlmostEqual(dimensions["board_length"]["distance_mm"], 200.0)
        self.assertAlmostEqual(dimensions["board_height"]["distance_mm"], 80.0)
        self.assertFalse(dimensions["diagonal"]["reference_axis_coverage_complete"])
        self.assertEqual(report["scale"]["declared_independent_reference_axes"], ["x", "y"])

    def test_imports_cloudcompare_point_list_and_hashes_it(self):
        picks = self.root / "picked_points.txt"
        picks.write_text("index,x,y,z\n0,1,2,3\n1,11,2,3\n2,1,6,3\n3,1,2,5\n4,21,2,3\n5,1,10,3\n", encoding="utf-8")
        with self.landmarks.open(newline="", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
        for row in rows:
            row["x_model"] = row["y_model"] = row["z_model"] = ""
        self._write_csv(self.landmarks, list(rows[0].keys()), rows)
        report = build_report(self.constraints, self.landmarks, self.dimensions, self.cloud, picked_path=picks)
        self.assertAlmostEqual(report["scale"]["mm_per_model_unit"], 10.0)
        self.assertEqual(report["inputs"]["cloudcompare_picks"]["sha256"], hashlib.sha256(picks.read_bytes()).hexdigest())

    def test_axis_reference_uses_projection_not_3d_chord(self):
        with self.landmarks.open(newline="", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
        # Add an intentional out-of-plane offset to the X reference pair.
        # The X-axis physical reference remains 200 mm and must not be fit
        # against the longer 3D chord.
        rows[4]["z_model"] = "13"
        self._write_csv(self.landmarks, list(rows[0].keys()), rows)
        report = build_report(self.constraints, self.landmarks, self.dimensions, self.cloud)
        self.assertAlmostEqual(report["scale"]["mm_per_model_unit"], 10.0)
        x_ref = next(r for r in report["scale"]["references"] if r["reference_id"] == "length")
        self.assertAlmostEqual(x_ref["model_distance_projected"], 20.0)
        self.assertGreater(x_ref["model_distance_3d"], x_ref["model_distance_projected"])
        dimensions = {item["dimension_id"]: item for item in report["dimensions"]}
        self.assertAlmostEqual(dimensions["board_length"]["distance_mm"], 200.0)

    def test_rejects_source_cloud_path_mismatch(self):
        other = self.root / "other.ply"
        other.write_bytes(b"different cloud")
        with self.assertRaisesRegex(ValueError, "must all match --source-cloud"):
            build_report(self.constraints, self.landmarks, self.dimensions, other)

    def test_rejects_missing_source_cloud_file(self):
        missing = self.root / "missing.ply"
        with self.assertRaisesRegex(ValueError, "does not exist"):
            build_report(self.constraints, self.landmarks, self.dimensions, missing)

    def test_rejects_missing_cloudcompare_point_index(self):
        picks = self.root / "picked_points.txt"
        picks.write_text("index,x,y,z\n0,1,2,3\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "absent from CloudCompare"):
            build_report(self.constraints, self.landmarks, self.dimensions, self.cloud, picked_path=picks)

    def test_rejects_single_axis_scale_references(self):
        with self.constraints.open(newline="", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
        rows[1]["axis_or_plane"] = "x"
        self._write_csv(self.constraints, list(rows[0].keys()), rows)
        with self.landmarks.open(newline="", encoding="utf-8") as handle:
            landmark_rows = list(csv.DictReader(handle))
        landmark_rows[5]["x_model"] = "2"
        self._write_csv(self.landmarks, list(landmark_rows[0].keys()), landmark_rows)
        with self.assertRaisesRegex(ValueError, "different axes/planes"):
            build_report(self.constraints, self.landmarks, self.dimensions, self.cloud)

    def test_plane_reference_does_not_claim_individual_axis_coverage(self):
        with self.constraints.open(newline="", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
        rows[1]["axis_or_plane"] = "xy"
        self._write_csv(self.constraints, list(rows[0].keys()), rows)
        report = build_report(self.constraints, self.landmarks, self.dimensions, self.cloud)
        self.assertEqual(report["scale"]["declared_independent_reference_axes"], ["x"])
        self.assertEqual(report["scale"]["declared_independent_reference_metrics"], ["x", "xy"])
        dimensions = {item["dimension_id"]: item for item in report["dimensions"]}
        self.assertFalse(dimensions["board_height"]["reference_axis_coverage_complete"])

    def test_rejects_scale_references_not_independently_checked(self):
        with self.constraints.open(newline="", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
        for row in rows:
            row["independent_check"] = "no"
        self._write_csv(self.constraints, list(rows[0].keys()), rows)
        with self.assertRaisesRegex(ValueError, "not independently checked"):
            build_report(self.constraints, self.landmarks, self.dimensions, self.cloud)

    def test_rejects_wrong_positive_z_datum(self):
        with self.landmarks.open(newline="", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
        rows[3]["z_model"] = "1"
        self._write_csv(self.landmarks, list(rows[0].keys()), rows)
        with self.assertRaisesRegex(ValueError, "positive_z datum"):
            build_report(self.constraints, self.landmarks, self.dimensions, self.cloud)

    def test_rejects_dimension_unknown_feature(self):
        with self.dimensions.open(newline="", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
        rows[0]["feature_b_id"] = "missing"
        self._write_csv(self.dimensions, list(rows[0].keys()), rows)
        with self.assertRaisesRegex(ValueError, "invalid feature pair"):
            build_report(self.constraints, self.landmarks, self.dimensions, self.cloud)

    def test_rejects_duplicate_landmark_ids(self):
        with self.landmarks.open(newline="", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
        rows[-1]["feature_id"] = "o"
        self._write_csv(self.landmarks, list(rows[0].keys()), rows)
        with self.assertRaisesRegex(ValueError, "duplicate feature_id"):
            load_landmarks(self.landmarks)


    def test_rejects_landmarks_from_multiple_source_clouds(self):
        with self.landmarks.open(newline="", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
        rows[-1]["source_cloud"] = "different-state.ply"
        self._write_csv(self.landmarks, list(rows[0].keys()), rows)
        with self.assertRaisesRegex(ValueError, "one source cloud"):
            load_landmarks(self.landmarks)

    def test_rejects_bad_datum_geometry(self):
        with self.landmarks.open(newline="", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
        rows[2]["x_model"] = "11"
        rows[2]["y_model"] = "2"
        rows[2]["z_model"] = "3"
        self._write_csv(self.landmarks, list(rows[0].keys()), rows)
        with self.assertRaisesRegex(ValueError, r"\+Y orthogonal"):
            build_report(self.constraints, self.landmarks, self.dimensions, self.cloud)


if __name__ == "__main__":
    unittest.main()
