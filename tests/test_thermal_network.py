import json
import unittest
from pathlib import Path

from analysis.fan_array import ParameterEvidence
from analysis.thermal import (
    THERMAL_MODEL_FIDELITY,
    THERMAL_VALIDATION_STATUS,
    ThermalBoundary,
    ThermalLink,
    ThermalNetworkSimulator,
    ThermalNode,
)


def evidence(value, unit, *, classification="synthetic", source="synthetic thermal test fixture"):
    return ParameterEvidence(
        value=value,
        unit=unit,
        classification=classification,
        source=source,
        operating_conditions="deterministic software test; no physical MI50 thermal measurements",
    )


def node(node_id, *, capacity=100.0, initial=25.0, heat=0.0):
    return ThermalNode(
        node_id=node_id,
        heat_capacity_j_per_k=evidence(capacity, "J/K"),
        initial_temperature_c=evidence(initial, "degC"),
        heat_input_w=evidence(heat, "W"),
    )


def boundary(node_id, *, boundary_id="ambient", temperature=20.0, resistance=2.0):
    return ThermalBoundary(
        node_id=node_id,
        boundary_id=boundary_id,
        temperature_c=evidence(temperature, "degC"),
        resistance_k_per_w=evidence(resistance, "K/W"),
    )


class ThermalNetworkContractTests(unittest.TestCase):
    def test_model_fidelity_is_explicit_and_physical_validation_is_not_claimed(self):
        sim = ThermalNetworkSimulator((node("gpu"),), boundaries=(boundary("gpu"),))
        result = sim.solve_steady_state()
        self.assertEqual(result.model_fidelity, THERMAL_MODEL_FIDELITY)
        self.assertEqual(result.physical_validation_status, THERMAL_VALIDATION_STATUS)
        self.assertEqual(result.physical_validation_status, "not_physically_validated")

    def test_thermal_schema_is_versioned_and_uses_evidence_records(self):
        root = Path(__file__).resolve().parents[1]
        schema = json.loads(
            (root / "schemas" / "thermal-network-v1.schema.json").read_text(encoding="utf-8")
        )
        self.assertEqual(schema["$schema"], "https://json-schema.org/draft/2020-12/schema")
        self.assertEqual(schema["$id"], "urn:mi50-cooling:schemas:thermal-network-v1")
        self.assertIn("nodes", schema["properties"])
        self.assertIn("internal_links", schema["properties"])
        self.assertIn("boundaries", schema["properties"])
        output_schema = json.loads(
            (root / "schemas" / "thermal-network-output-v1.schema.json").read_text(encoding="utf-8")
        )
        self.assertEqual(output_schema["$id"], "urn:mi50-cooling:schemas:thermal-network-output-v1")
        fidelity = json.loads(
            (root / "schemas" / "model-output-fidelity-v1.schema.json").read_text(encoding="utf-8")
        )
        self.assertIn(
            "reduced_order_lumped_thermal_network",
            fidelity["properties"]["model_fidelity"]["enum"],
        )


class ThermalSteadyStateTests(unittest.TestCase):
    def test_single_node_steady_state_matches_q_times_r_plus_boundary(self):
        sim = ThermalNetworkSimulator(
            (node("gpu", initial=25.0, heat=30.0),),
            boundaries=(boundary("gpu", temperature=20.0, resistance=2.0),),
        )
        result = sim.solve_steady_state()
        self.assertAlmostEqual(result.node_states[0].temperature_c, 80.0, places=10)
        self.assertAlmostEqual(result.total_boundary_heat_rejection_w, 30.0, places=10)
        self.assertAlmostEqual(result.energy_balance_residual_w, 0.0, places=10)

    def test_two_node_network_conserves_heat_across_internal_and_boundary_paths(self):
        sim = ThermalNetworkSimulator(
            (node("package", heat=10.0), node("heatsink", heat=0.0)),
            links=(ThermalLink("package", "heatsink", evidence(1.0, "K/W")),),
            boundaries=(
                boundary("package", resistance=2.0),
                boundary("heatsink", resistance=4.0),
            ),
        )
        result = sim.solve_steady_state()
        temperatures = {state.node_id: state.temperature_c for state in result.node_states}
        self.assertAlmostEqual(temperatures["package"], 20.0 + 100.0 / 7.0, places=9)
        self.assertAlmostEqual(temperatures["heatsink"], 20.0 + 80.0 / 7.0, places=9)
        self.assertAlmostEqual(result.internal_heat_flows[0].heat_flow_a_to_b_w, 20.0 / 7.0, places=9)
        self.assertAlmostEqual(result.total_boundary_heat_rejection_w, 10.0, places=9)
        self.assertAlmostEqual(result.energy_balance_residual_w, 0.0, places=9)

    def test_steady_state_rejects_any_component_without_a_boundary_path(self):
        sim = ThermalNetworkSimulator(
            (node("gpu"), node("hbm")),
            boundaries=(boundary("gpu"),),
        )
        with self.assertRaisesRegex(ValueError, "without a fixed-temperature boundary path"):
            sim.solve_steady_state()


class ThermalTransientTests(unittest.TestCase):
    def test_implicit_euler_single_node_step_has_a_closed_energy_balance(self):
        sim = ThermalNetworkSimulator(
            (node("gpu", initial=20.0, heat=10.0, capacity=100.0),),
            boundaries=(boundary("gpu", temperature=20.0, resistance=2.0),),
        )
        result = sim.advance(10.0)
        expected = 20.0 + 10.0 / (10.0 + 0.5)
        self.assertAlmostEqual(result.node_states[0].temperature_c, expected, places=12)
        self.assertAlmostEqual(result.total_heat_storage_rate_w, 100.0 * (expected - 20.0) / 10.0, places=10)
        self.assertAlmostEqual(result.total_boundary_heat_rejection_w, (expected - 20.0) / 2.0, places=10)
        self.assertAlmostEqual(result.energy_balance_residual_w, 0.0, places=10)
        self.assertEqual(result.solver_method, "implicit_euler")
        self.assertAlmostEqual(result.time_s, 10.0)

    def test_unanchored_transient_node_stores_energy_without_fabricated_cooling(self):
        sim = ThermalNetworkSimulator((node("isolated", initial=30.0, heat=5.0, capacity=50.0),))
        result = sim.advance(4.0)
        self.assertAlmostEqual(result.node_states[0].temperature_c, 30.4, places=12)
        self.assertEqual(result.total_boundary_heat_rejection_w, 0.0)
        self.assertAlmostEqual(result.total_heat_storage_rate_w, 5.0, places=12)
        self.assertAlmostEqual(result.energy_balance_residual_w, 0.0, places=12)

    def test_heat_input_and_boundary_temperature_can_change_with_evidence(self):
        sim = ThermalNetworkSimulator(
            (node("gpu", initial=20.0, heat=10.0),),
            boundaries=(boundary("gpu", temperature=20.0, resistance=1.0),),
        )
        sim.set_heat_input("gpu", evidence(20.0, "W", classification="measured", source="fixture measurement"))
        sim.set_boundary_temperature(
            "ambient",
            evidence(25.0, "degC", classification="measured", source="fixture measurement"),
        )
        result = sim.solve_steady_state()
        self.assertAlmostEqual(result.node_states[0].temperature_c, 45.0, places=10)
        sim.reset()
        self.assertAlmostEqual(sim.temperatures_c["gpu"], 20.0)
        reset_result = sim.solve_steady_state()
        self.assertAlmostEqual(reset_result.node_states[0].temperature_c, 30.0, places=10)

    def test_multiple_steps_are_deterministic_and_timestep_partition_is_explicit(self):
        left = ThermalNetworkSimulator(
            (node("gpu", initial=20.0, heat=15.0),),
            boundaries=(boundary("gpu", resistance=1.5),),
        )
        right = ThermalNetworkSimulator(
            (node("gpu", initial=20.0, heat=15.0),),
            boundaries=(boundary("gpu", resistance=1.5),),
        )
        left.advance(10.0)
        for _ in range(10):
            right.advance(1.0)
        self.assertNotEqual(left.temperatures_c["gpu"], right.temperatures_c["gpu"])
        self.assertAlmostEqual(right.time_s, left.time_s, places=12)
        self.assertTrue(all(abs(result.energy_balance_residual_w) < 1e-10 for result in (
            left.advance(1.0), right.advance(1.0)
        )))

    def test_invalid_steps_unknown_nodes_and_bad_evidence_fail_closed(self):
        sim = ThermalNetworkSimulator(
            (node("gpu"),),
            boundaries=(boundary("gpu"),),
        )
        with self.assertRaisesRegex(ValueError, "duration_s must be positive"):
            sim.advance(0.0)
        with self.assertRaisesRegex(KeyError, "unknown thermal node"):
            sim.set_heat_input("hbm", evidence(10.0, "W"))
        with self.assertRaisesRegex(KeyError, "unknown thermal boundary"):
            sim.set_boundary_temperature("case", evidence(20.0, "degC"))
        with self.assertRaisesRegex(ValueError, "unit 'W'"):
            sim.set_heat_input("gpu", evidence(10.0, "J"))
        with self.assertRaisesRegex(ValueError, "heat_capacity_j_per_k must be positive"):
            node("bad", capacity=0.0)
        with self.assertRaisesRegex(ValueError, "boundary resistance_k_per_w must be positive"):
            boundary("gpu", resistance=0.0)


class SharedThermalParityTests(unittest.TestCase):
    def test_browser_thermal_network_fixture_matches_python_reference(self):
        fixture_path = Path(__file__).resolve().parent / "fixtures" / "thermal_network_v1_parity.json"
        fixture = json.loads(fixture_path.read_text(encoding="utf-8"))

        def record(item):
            return ParameterEvidence(
                value=item["value"],
                unit=item["unit"],
                classification=item["classification"],
                source=item["source"],
                operating_conditions=item["operating_conditions"],
                standard_uncertainty=item.get("standard_uncertainty"),
            )

        sim = ThermalNetworkSimulator(
            tuple(
                ThermalNode(
                    node_id=item["node_id"],
                    heat_capacity_j_per_k=record(item["heat_capacity_j_per_k"]),
                    initial_temperature_c=record(item["initial_temperature_c"]),
                    heat_input_w=record(item["heat_input_w"]),
                )
                for item in fixture["nodes"]
            ),
            links=tuple(
                ThermalLink(
                    node_a=item["node_a"],
                    node_b=item["node_b"],
                    resistance_k_per_w=record(item["resistance_k_per_w"]),
                )
                for item in fixture["internal_links"]
            ),
            boundaries=tuple(
                ThermalBoundary(
                    node_id=item["node_id"],
                    boundary_id=item["boundary_id"],
                    temperature_c=record(item["temperature_c"]),
                    resistance_k_per_w=record(item["resistance_k_per_w"]),
                )
                for item in fixture["boundaries"]
            ),
        )

        def assert_matches(actual, expected):
            self.assertEqual(actual.solver_method, expected["solver_method"])
            self.assertAlmostEqual(actual.time_s, expected["time_s"], places=10)
            actual_states = {state.node_id: state.temperature_c for state in actual.node_states}
            self.assertEqual(set(actual_states), set(expected["node_temperatures_c"]))
            for node_id, value in expected["node_temperatures_c"].items():
                self.assertAlmostEqual(actual_states[node_id], value, places=9)
            self.assertAlmostEqual(
                actual.internal_heat_flows[0].heat_flow_a_to_b_w,
                expected["internal_heat_flow_w"],
                places=9,
            )
            actual_boundaries = {
                flow.node_id: flow.heat_rejection_w for flow in actual.boundary_heat_flows
            }
            for node_id, value in expected["boundary_heat_rejection_w"].items():
                self.assertAlmostEqual(actual_boundaries[node_id], value, places=9)
            self.assertAlmostEqual(
                actual.total_heat_storage_rate_w,
                expected["total_heat_storage_rate_w"],
                places=9,
            )
            self.assertAlmostEqual(actual.energy_balance_residual_w, 0.0, places=9)

        transient = sim.advance(fixture["transient_duration_s"])
        assert_matches(transient, fixture["expected"]["transient"])
        sim.set_heat_input("package", record(fixture["updates"]["heat_inputs_w"]["package"]))
        sim.set_boundary_temperature(
            "ambient", record(fixture["updates"]["boundary_temperatures_c"]["ambient"])
        )
        steady = sim.solve_steady_state()
        assert_matches(steady, fixture["expected"]["steady_state"])
        resistance_update = fixture["updates"]["boundary_resistances"][0]
        sim.set_boundary_resistance(
            resistance_update["boundary_index"],
            record(resistance_update["resistance_k_per_w"]),
        )
        updated = sim.solve_steady_state()
        assert_matches(updated, fixture["expected"]["boundary_resistance_updated_steady_state"])


if __name__ == "__main__":
    unittest.main()
