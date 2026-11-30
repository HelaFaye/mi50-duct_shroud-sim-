import json
import unittest
from pathlib import Path

from analysis.fan_array import (
    EvidenceClass,
    FanArrayAirflowInput,
    FanArraySimulator,
    FanCharacterization,
    FanFault,
    FanInstance,
    FanSnapshot,
    FanSpeedPoint,
    ParameterEvidence,
    TachometerConfig,
    solve_fan_array_airflow,
)
from analysis.fan_operating_point import FanCurve, SystemCurve, solve_operating_point


def evidence(value, unit, *, classification=EvidenceClass.SYNTHETIC):
    return ParameterEvidence(
        value=value,
        unit=unit,
        classification=classification,
        source="synthetic airflow test fixture",
        operating_conditions="deterministic software test; not physical fan data",
    )


def curve(source="synthetic fan curve"):
    return FanCurve(
        points=((0.0, 10.0), (50.0, 5.0), (100.0, 0.0)),
        source=source,
    )


def fan_input(fan_id, *, reference_rpm=1000.0, operating_rpm=1000.0, source="synthetic fan curve"):
    return FanArrayAirflowInput(
        fan_id=fan_id,
        model_id="synthetic-fan",
        fan_curve=curve(source),
        reference_speed_rpm=evidence(reference_rpm, "rpm"),
        operating_speed_rpm=evidence(operating_rpm, "rpm"),
    )


def snapshot(*, fan_id="fan-1", model_id="synthetic-fan", rpm=800.0, fault=FanFault.NONE):
    return FanSnapshot(
        fan_id=fan_id,
        model_id=model_id,
        commanded_pwm_percent=60.0,
        target_rpm=1000.0,
        rpm=rpm,
        rotor_angle_rad=0.0,
        rotor_phase_rad=0.0,
        angular_velocity_rad_s=rpm * 2.0 * 3.141592653589793 / 60.0,
        fault=fault,
        tachometer_available=True,
        dropped_tach_edges=0,
    )


class FanArrayAirflowInputTests(unittest.TestCase):
    def test_speed_evidence_requires_positive_rpm_units(self):
        with self.assertRaisesRegex(ValueError, "unit 'rpm'"):
            FanArrayAirflowInput(
                "fan", "model", curve(),
                evidence(1000.0, "Hz"), evidence(1000.0, "rpm"),
            )
        with self.assertRaisesRegex(ValueError, "greater than zero"):
            FanArrayAirflowInput(
                "fan", "model", curve(),
                evidence(0.0, "rpm"), evidence(1000.0, "rpm"),
            )

    def test_curve_must_be_strictly_decreasing_for_pressure_inversion(self):
        plateau = FanCurve(
            points=((0.0, 10.0), (25.0, 5.0), (50.0, 5.0), (100.0, 0.0)),
            source="synthetic plateau",
        )
        with self.assertRaisesRegex(ValueError, "strictly decreasing"):
            FanArrayAirflowInput(
                "fan", "model", plateau,
                evidence(1000.0, "rpm"), evidence(1000.0, "rpm"),
            )

    def test_snapshot_adapter_uses_explicit_matching_rpm_evidence(self):
        current = snapshot(rpm=800.0)
        adapter = FanArrayAirflowInput.from_snapshot(
            current,
            curve(),
            evidence(1000.0, "rpm", classification=EvidenceClass.MANUFACTURER),
            evidence(800.0, "rpm", classification=EvidenceClass.HYPOTHETICAL),
        )
        self.assertEqual(adapter.fan_id, "fan-1")
        self.assertEqual(adapter.model_id, "synthetic-fan")
        with self.assertRaisesRegex(ValueError, "does not match"):
            FanArrayAirflowInput.from_snapshot(
                current, curve(), evidence(1000.0, "rpm"), evidence(801.0, "rpm")
            )
        with self.assertRaisesRegex(ValueError, "faulted-fan airflow"):
            FanArrayAirflowInput.from_snapshot(
                snapshot(rpm=0.0, fault=FanFault.STALLED),
                curve(), evidence(1000.0, "rpm"), evidence(0.0, "rpm"),
            )


class FanArrayAirflowSolverTests(unittest.TestCase):
    def test_single_fan_matches_legacy_quadratic_solver(self):
        fan = fan_input("fan-1")
        result = solve_fan_array_airflow(
            (fan,),
            system_pressure_mmh2o=2.5,
            system_reference_flow_cfm=50.0,
        )
        legacy = solve_operating_point(
            curve(), 1, system_pressure_mmh2o=2.5,
            system_reference_flow_cfm=50.0,
        )
        self.assertAlmostEqual(result.total_flow_cfm, legacy.total_flow_cfm, places=7)
        self.assertAlmostEqual(
            result.common_static_pressure_mmh2o,
            legacy.system_pressure_drop_mmh2o,
            places=7,
        )

    def test_identical_parallel_fans_match_legacy_equal_sharing_baseline(self):
        inputs = (fan_input("a"), fan_input("b"))
        result = solve_fan_array_airflow(
            inputs,
            system_pressure_mmh2o=2.5,
            system_reference_flow_cfm=50.0,
        )
        legacy = solve_operating_point(
            curve(), 2, system_pressure_mmh2o=2.5,
            system_reference_flow_cfm=50.0,
        )
        self.assertAlmostEqual(result.total_flow_cfm, legacy.total_flow_cfm, places=7)
        self.assertAlmostEqual(
            result.common_static_pressure_mmh2o,
            legacy.system_pressure_drop_mmh2o,
            places=7,
        )
        self.assertAlmostEqual(result.fans[0].flow_cfm, result.fans[1].flow_cfm, places=9)

    def test_same_speed_identical_curves_share_flow_equally(self):
        result = solve_fan_array_airflow(
            (fan_input("a"), fan_input("b"), fan_input("c"), fan_input("d")),
            system_pressure_mmh2o=1.0,
            system_reference_flow_cfm=80.0,
        )
        self.assertEqual(len(result.fans), 4)
        self.assertTrue(
            all(abs(item.flow_cfm - result.fans[0].flow_cfm) < 1e-9 for item in result.fans)
        )
        self.assertAlmostEqual(sum(item.flow_cfm for item in result.fans), result.total_flow_cfm)

    def test_unequal_speeds_produce_individual_flow_at_one_common_pressure(self):
        result = solve_fan_array_airflow(
            (
                fan_input("slow", operating_rpm=1000.0),
                fan_input("fast", operating_rpm=2000.0),
            ),
            system_pressure_mmh2o=2.5,
            system_reference_flow_cfm=100.0,
        )
        self.assertGreater(result.fans[1].flow_cfm, result.fans[0].flow_cfm)
        self.assertAlmostEqual(
            result.common_static_pressure_mmh2o,
            result.system_pressure_drop_mmh2o,
            places=7,
        )
        self.assertEqual(result.fan_flow_model, "common_plenum_parallel_fans")
        self.assertEqual(result.model_fidelity, "reduced_order_common_plenum_affinity_law")

    def test_affinity_scaling_applies_flow_and_pressure_speed_ratios(self):
        fan = fan_input("fast", operating_rpm=2000.0)
        self.assertEqual(
            fan.speed_scaled_curve_points(),
            ((0.0, 40.0), (100.0, 20.0), (200.0, 0.0)),
        )
        self.assertEqual(fan.speed_ratio, 2.0)

    def test_tabulated_system_curve_is_supported_without_extrapolation(self):
        system = SystemCurve(
            points=((0.0, 0.0), (20.0, 0.5), (40.0, 2.0), (60.0, 4.5), (80.0, 8.0)),
            source="synthetic tabulated system curve",
        )
        result = solve_fan_array_airflow((fan_input("one"),), system_curve=system)
        self.assertAlmostEqual(
            result.common_static_pressure_mmh2o,
            result.system_pressure_drop_mmh2o,
            places=7,
        )
        self.assertEqual(result.system_curve_source, system.source)

    def test_short_system_curve_is_rejected_instead_of_extrapolated(self):
        short = SystemCurve(
            points=((0.0, 0.0), (15.0, 0.2), (30.0, 0.5)),
            source="synthetic short system curve",
        )
        with self.assertRaisesRegex(RuntimeError, "system curve range is too short"):
            solve_fan_array_airflow((fan_input("one"),), system_curve=short)

    def test_operating_point_requiring_reverse_flow_is_rejected(self):
        with self.assertRaisesRegex(RuntimeError, "reverse-flow"):
            solve_fan_array_airflow(
                (fan_input("slow"), fan_input("fast", operating_rpm=2000.0)),
                system_pressure_mmh2o=2.5,
                system_reference_flow_cfm=50.0,
            )

    def test_duplicate_fan_ids_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "unique"):
            solve_fan_array_airflow(
                (fan_input("duplicate"), fan_input("duplicate")),
                system_pressure_mmh2o=1.0,
                system_reference_flow_cfm=100.0,
            )

    def test_exactly_one_system_model_must_be_supplied(self):
        with self.assertRaisesRegex(ValueError, "provide system_curve"):
            solve_fan_array_airflow((fan_input("one"),))
        with self.assertRaisesRegex(ValueError, "not both"):
            solve_fan_array_airflow(
                (fan_input("one"),),
                system_curve=SystemCurve(((0.0, 0.0), (100.0, 2.0))),
                system_pressure_mmh2o=2.0,
                system_reference_flow_cfm=50.0,
            )

    def test_stopped_fan_snapshot_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "positive RPM"):
            FanArrayAirflowInput.from_snapshot(
                snapshot(rpm=0.0),
                curve(), evidence(1000.0, "rpm"), evidence(0.0, "rpm"),
            )

    def test_flow_outputs_retain_curve_and_speed_evidence(self):
        result = solve_fan_array_airflow(
            (fan_input("one", source="source-table.csv"),),
            system_pressure_mmh2o=1.0,
            system_reference_flow_cfm=100.0,
        )
        self.assertEqual(result.fans[0].fan_curve_source, "source-table.csv")
        self.assertEqual(result.fans[0].operating_speed_rpm.classification, EvidenceClass.SYNTHETIC)
        self.assertEqual(result.speed_scaling_model, "fan_affinity_laws_v1")


class SharedBrowserAirflowParityTests(unittest.TestCase):
    def test_browser_common_plenum_matches_python_reference_vector(self):
        fixture_path = Path(__file__).resolve().parent / "fixtures" / "fan_array_airflow_v1_parity.json"
        fixture = json.loads(fixture_path.read_text(encoding="utf-8"))

        def evidence(record):
            return ParameterEvidence(
                value=record["value"],
                unit=record["unit"],
                classification=record["classification"],
                source=record["source"],
                operating_conditions=record["operating_conditions"],
                standard_uncertainty=record.get("standard_uncertainty"),
            )

        fans = tuple(
            FanArrayAirflowInput(
                fan_id=item["fan_id"],
                model_id=item["model_id"],
                fan_curve=FanCurve(
                    points=tuple(tuple(point) for point in item["curve_points"]),
                    source=item["curve_source"],
                ),
                reference_speed_rpm=evidence(item["reference_speed_evidence"]),
                operating_speed_rpm=evidence(item["operating_speed_evidence"]),
            )
            for item in fixture["fans"]
        )
        system = fixture["system"]
        result = solve_fan_array_airflow(
            fans,
            system_pressure_mmh2o=system["pressure_mmh2o"],
            system_reference_flow_cfm=system["reference_flow_cfm"],
        )
        expected = fixture["expected"]
        self.assertAlmostEqual(result.total_flow_cfm, expected["total_flow_cfm"], places=8)
        self.assertAlmostEqual(
            result.common_static_pressure_mmh2o,
            expected["common_static_pressure_mmh2o"],
            places=9,
        )
        self.assertAlmostEqual(
            result.system_pressure_drop_mmh2o,
            expected["system_pressure_drop_mmh2o"],
            places=9,
        )
        self.assertAlmostEqual(result.pressure_residual_mmh2o, 0.0, places=9)
        self.assertEqual(result.model_fidelity, "reduced_order_common_plenum_affinity_law")
        self.assertEqual(len(result.fans), len(expected["fans"]))
        for actual, wanted in zip(result.fans, expected["fans"]):
            self.assertEqual(actual.fan_id, wanted["fan_id"])
            self.assertAlmostEqual(actual.speed_ratio, wanted["speed_ratio"], places=12)
            self.assertAlmostEqual(actual.flow_cfm, wanted["flow_cfm"], places=8)


if __name__ == "__main__":
    unittest.main()
