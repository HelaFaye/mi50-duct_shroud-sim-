import json
import unittest
from pathlib import Path

from analysis.fan_array import (
    EvidenceClass,
    FanArrayAirflowInput,
    ParameterEvidence,
    solve_fan_array_airflow,
)
from analysis.fan_operating_point import FanCurve
from analysis.thermal import (
    AirflowThermalResistanceCurve,
    AirflowThermalResistancePoint,
    ThermalBoundary,
    ThermalNetworkSimulator,
    ThermalNode,
    airflow_evidence_from_operating_point,
    apply_airflow_thermal_resistance_curve,
)


def evidence(value, unit, *, classification=EvidenceClass.SYNTHETIC, source="synthetic thermal-airflow fixture"):
    return ParameterEvidence(
        value=value,
        unit=unit,
        classification=classification,
        source=source,
        operating_conditions="deterministic software test; no physical MI50 thermal data",
    )


def airflow_result():
    curve = FanCurve(
        points=((0.0, 10.0), (50.0, 5.0), (100.0, 0.0)),
        source="synthetic fan P-Q curve",
    )
    fans = tuple(
        FanArrayAirflowInput(
            fan_id=fan_id,
            model_id="synthetic-fan",
            fan_curve=curve,
            reference_speed_rpm=evidence(1000.0, "rpm"),
            operating_speed_rpm=evidence(1000.0, "rpm", classification=EvidenceClass.HYPOTHETICAL),
        )
        for fan_id in ("fan-a", "fan-b")
    )
    return solve_fan_array_airflow(
        fans,
        system_pressure_mmh2o=2.5,
        system_reference_flow_cfm=100.0,
    )


def thermal_simulator(*, two_nodes=False):
    nodes = [ThermalNode(
        node_id="gpu",
        heat_capacity_j_per_k=evidence(100.0, "J/K"),
        initial_temperature_c=evidence(25.0, "degC"),
        heat_input_w=evidence(30.0, "W"),
    )]
    boundaries = [ThermalBoundary(
        node_id="gpu",
        boundary_id="ambient",
        temperature_c=evidence(20.0, "degC"),
        resistance_k_per_w=evidence(2.0, "K/W"),
    )]
    if two_nodes:
        nodes.append(ThermalNode(
            node_id="hbm",
            heat_capacity_j_per_k=evidence(50.0, "J/K"),
            initial_temperature_c=evidence(24.0, "degC"),
            heat_input_w=evidence(5.0, "W"),
        ))
        boundaries.append(ThermalBoundary(
            node_id="hbm",
            boundary_id="ambient",
            temperature_c=evidence(20.0, "degC"),
            resistance_k_per_w=evidence(3.0, "K/W"),
        ))
    return ThermalNetworkSimulator(nodes, boundaries=boundaries)


def resistance_curve(flow_points, resistance_points, *, classification=EvidenceClass.MEASURED):
    points = tuple(
        AirflowThermalResistancePoint(
            flow_cfm=evidence(
                flow, "CFM", classification=classification,
                source=f"airflow calibration point {flow:g} CFM",
            ),
            resistance_k_per_w=evidence(
                resistance, "K/W", classification=classification,
                source=f"thermal calibration point {flow:g} CFM",
            ),
        )
        for flow, resistance in zip(flow_points, resistance_points)
    )
    return AirflowThermalResistanceCurve(
        curve_id="heatsink-airside-rth-v1",
        source="synthetic Rth-versus-flow calibration table",
        calibration_conditions="synthetic fixture only; not an MI50 heatsink calibration",
        points=points,
    )


class AirflowThermalResistanceCurveTests(unittest.TestCase):
    def test_curve_requires_two_points_strictly_increasing_flow_and_positive_resistance(self):
        point = AirflowThermalResistancePoint(
            flow_cfm=evidence(0.0, "CFM"),
            resistance_k_per_w=evidence(2.0, "K/W"),
        )
        with self.assertRaisesRegex(ValueError, "at least two valid points"):
            AirflowThermalResistanceCurve(
                "single", "fixture", "synthetic", (point,)
            )
        with self.assertRaisesRegex(ValueError, "strictly increasing"):
            resistance_curve((0.0, 0.0), (2.0, 1.0))
        with self.assertRaisesRegex(ValueError, "must be positive"):
            AirflowThermalResistancePoint(
                flow_cfm=evidence(0.0, "CFM"),
                resistance_k_per_w=evidence(0.0, "K/W"),
            )
        with self.assertRaisesRegex(ValueError, "unit 'CFM'"):
            AirflowThermalResistancePoint(
                flow_cfm=evidence(100.0, "rpm"),
                resistance_k_per_w=evidence(2.0, "K/W"),
            )

    def test_curve_requires_source_and_calibration_conditions(self):
        points = resistance_curve((0.0, 100.0), (4.0, 2.0)).points
        with self.assertRaisesRegex(ValueError, "source must be a non-empty string"):
            AirflowThermalResistanceCurve("curve", "", "test", points)
        with self.assertRaisesRegex(ValueError, "calibration_conditions"):
            AirflowThermalResistanceCurve("curve", "source", "", points)


class AirflowThermalApplicationTests(unittest.TestCase):
    def test_common_plenum_flow_is_derived_evidence_not_a_measurement(self):
        flow = airflow_evidence_from_operating_point(airflow_result())
        self.assertEqual(flow.unit, "CFM")
        self.assertEqual(flow.classification, EvidenceClass.DERIVED)
        self.assertIn("solve_fan_array_airflow", flow.source)
        self.assertIn("not a direct airflow measurement", flow.operating_conditions)

    def test_interpolated_resistance_updates_selected_boundary_and_preserves_energy_balance(self):
        operating_point = airflow_result()
        simulator = thermal_simulator()
        curve = resistance_curve((0.0, 200.0), (4.0, 2.0))
        applied = apply_airflow_thermal_resistance_curve(
            simulator,
            boundary_index=0,
            operating_point=operating_point,
            curve=curve,
        )
        expected_resistance = 4.0 + (
            operating_point.total_flow_cfm / 200.0
        ) * (2.0 - 4.0)
        self.assertAlmostEqual(applied.resistance_k_per_w.value, expected_resistance, places=12)
        self.assertEqual(applied.resistance_k_per_w.classification, EvidenceClass.DERIVED)
        self.assertAlmostEqual(applied.airflow_cfm.value, operating_point.total_flow_cfm, places=12)
        self.assertEqual(applied.lower_calibration_flow_cfm, 0.0)
        self.assertEqual(applied.upper_calibration_flow_cfm, 200.0)
        self.assertGreater(applied.interpolation_fraction, 0.0)
        self.assertLess(applied.interpolation_fraction, 1.0)
        self.assertEqual(applied.model_fidelity, "user_calibrated_airflow_thermal_resistance_map")
        self.assertEqual(applied.physical_validation_status, "not_physically_validated")
        self.assertEqual(applied.uncertainty_propagation, "not_propagated")
        self.assertIsNone(applied.resistance_k_per_w.standard_uncertainty)
        self.assertAlmostEqual(simulator.boundary_resistances[0].value, expected_resistance)

        result = simulator.solve_steady_state()
        self.assertAlmostEqual(result.node_states[0].temperature_c, 20.0 + 30.0 * expected_resistance)
        self.assertAlmostEqual(result.total_boundary_heat_rejection_w, 30.0, places=10)
        self.assertAlmostEqual(result.energy_balance_residual_w, 0.0, places=10)

    def test_exact_calibration_point_preserves_source_evidence_without_interpolation(self):
        operating_point = airflow_result()
        flow = operating_point.total_flow_cfm
        curve = resistance_curve(
            (0.0, flow, flow * 2.0),
            (5.0, 2.25, 1.0),
            classification=EvidenceClass.MEASURED,
        )
        simulator = thermal_simulator()
        applied = apply_airflow_thermal_resistance_curve(
            simulator,
            boundary_index=0,
            operating_point=operating_point,
            curve=curve,
        )
        self.assertEqual(applied.resistance_k_per_w.value, 2.25)
        self.assertEqual(applied.resistance_k_per_w.classification, EvidenceClass.MEASURED)
        self.assertEqual(applied.lower_calibration_flow_cfm, flow)
        self.assertEqual(applied.upper_calibration_flow_cfm, flow)
        self.assertEqual(applied.interpolation_fraction, 0.0)

    def test_flow_outside_calibration_domain_fails_instead_of_extrapolating(self):
        simulator = thermal_simulator()
        curve = resistance_curve((0.0, 1.0), (4.0, 2.0))
        with self.assertRaisesRegex(ValueError, "extrapolation is disabled"):
            apply_airflow_thermal_resistance_curve(
                simulator,
                boundary_index=0,
                operating_point=airflow_result(),
                curve=curve,
            )
        self.assertEqual(simulator.boundary_resistances[0].value, 2.0)

    def test_boundary_index_targets_one_of_multiple_links_sharing_a_reservoir(self):
        simulator = thermal_simulator(two_nodes=True)
        curve = resistance_curve((0.0, 200.0), (4.0, 2.0))
        applied = apply_airflow_thermal_resistance_curve(
            simulator,
            boundary_index=1,
            operating_point=airflow_result(),
            curve=curve,
        )
        self.assertEqual(applied.node_id, "hbm")
        self.assertEqual(applied.boundary_id, "ambient")
        self.assertEqual(simulator.boundary_resistances[0].value, 2.0)
        self.assertNotEqual(simulator.boundary_resistances[1].value, 3.0)

    def test_invalid_simulator_curve_and_boundary_index_fail_closed(self):
        curve = resistance_curve((0.0, 200.0), (4.0, 2.0))
        with self.assertRaisesRegex(ValueError, "ThermalNetworkSimulator"):
            apply_airflow_thermal_resistance_curve(
                object(), boundary_index=0, operating_point=airflow_result(), curve=curve
            )
        with self.assertRaisesRegex(IndexError, "boundary link index"):
            apply_airflow_thermal_resistance_curve(
                thermal_simulator(), boundary_index=2, operating_point=airflow_result(), curve=curve
            )
        with self.assertRaisesRegex(ValueError, "must be a FanArrayAirflowOperatingPoint"):
            airflow_evidence_from_operating_point(object())

    def test_dynamic_boundary_resistance_resets_and_invalid_values_are_rejected(self):
        simulator = thermal_simulator()
        simulator.set_boundary_resistance(0, evidence(1.5, "K/W", classification=EvidenceClass.DERIVED))
        self.assertEqual(simulator.boundary_resistances[0].value, 1.5)
        with self.assertRaisesRegex(ValueError, "boundary_index must be an integer"):
            simulator.set_boundary_resistance(True, evidence(1.0, "K/W"))
        with self.assertRaisesRegex(IndexError, "boundary link index"):
            simulator.set_boundary_resistance(3, evidence(1.0, "K/W"))
        with self.assertRaisesRegex(ValueError, "unit 'K/W'"):
            simulator.set_boundary_resistance(0, evidence(1.0, "W"))
        with self.assertRaisesRegex(ValueError, "must be positive"):
            simulator.set_boundary_resistance(0, evidence(0.0, "K/W"))
        simulator.reset()
        self.assertEqual(simulator.boundary_resistances[0].value, 2.0)

    def test_schema_contract_describes_flow_and_resistance_evidence(self):
        root = Path(__file__).resolve().parents[1]
        schema = json.loads(
            (root / "schemas" / "airflow-thermal-resistance-v1.schema.json").read_text(encoding="utf-8")
        )
        self.assertEqual(schema["$id"], "urn:mi50-cooling:schemas:airflow-thermal-resistance-v1")
        self.assertIn("points", schema["properties"])
        self.assertIn("CFM", schema["$defs"]["evidence"]["properties"]["unit"]["enum"])
        output = json.loads(
            (root / "schemas" / "airflow-thermal-resistance-output-v1.schema.json").read_text(encoding="utf-8")
        )
        self.assertEqual(
            output["properties"]["model_fidelity"]["const"],
            "user_calibrated_airflow_thermal_resistance_map",
        )


if __name__ == "__main__":
    unittest.main()
