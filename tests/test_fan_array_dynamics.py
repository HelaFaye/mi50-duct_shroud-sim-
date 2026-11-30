import json
import math
import unittest
from pathlib import Path

from analysis.fan_array import (
    EvidenceClass,
    FanArraySimulator,
    FanCharacterization,
    FanFault,
    FanInstance,
    FanSpeedPoint,
    ParameterEvidence,
    TachometerConfig,
)


def evidence(value, unit, *, classification=EvidenceClass.SYNTHETIC, uncertainty=None):
    return ParameterEvidence(
        value=value,
        unit=unit,
        classification=classification,
        source="synthetic unit-test fixture",
        operating_conditions="deterministic software test; not physical fan data",
        standard_uncertainty=uncertainty,
    )


def characterization(*, rise_tau=0.02, fall_tau=0.25, model_id="synthetic-1200rpm"):
    return FanCharacterization(
        model_id=model_id,
        blade_count=7,
        tach_pulses_per_revolution=2,
        rpm_pwm_points=(
            FanSpeedPoint(0.0, evidence(0.0, "rpm")),
            FanSpeedPoint(25.0, evidence(350.0, "rpm")),
            FanSpeedPoint(100.0, evidence(1200.0, "rpm")),
        ),
        minimum_stable_rpm=evidence(300.0, "rpm"),
        start_pwm_percent=evidence(25.0, "%"),
        minimum_running_pwm_percent=evidence(20.0, "%"),
        rise_time_constant_s=evidence(rise_tau, "s"),
        fall_time_constant_s=evidence(fall_tau, "s"),
    )


class FanCharacterizationTests(unittest.TestCase):
    def test_evidence_preserves_classification_and_uncertainty(self):
        record = evidence(0.2, "s", classification=EvidenceClass.HYPOTHETICAL, uncertainty=0.03)
        self.assertEqual(record.classification, EvidenceClass.HYPOTHETICAL)
        self.assertEqual(record.standard_uncertainty, 0.03)
        self.assertEqual(record.unit, "s")

    def test_rpm_pwm_interpolation_and_domain(self):
        model = characterization()
        self.assertEqual(model.target_rpm_at_pwm(25.0), 350.0)
        self.assertAlmostEqual(model.target_rpm_at_pwm(62.5), 775.0)
        with self.assertRaisesRegex(ValueError, "between 0 and 100"):
            model.target_rpm_at_pwm(101.0)

    def test_requires_complete_pwm_domain_and_monotone_speed_curve(self):
        base = characterization()
        with self.assertRaisesRegex(ValueError, "exact 0% and 100%"):
            FanCharacterization(
                model_id="bad",
                blade_count=7,
                tach_pulses_per_revolution=2,
                rpm_pwm_points=base.rpm_pwm_points[:-1],
                minimum_stable_rpm=base.minimum_stable_rpm,
                start_pwm_percent=base.start_pwm_percent,
                minimum_running_pwm_percent=base.minimum_running_pwm_percent,
                rise_time_constant_s=base.rise_time_constant_s,
                fall_time_constant_s=base.fall_time_constant_s,
            )
        with self.assertRaisesRegex(ValueError, "non-decreasing"):
            FanCharacterization(
                model_id="bad",
                blade_count=7,
                tach_pulses_per_revolution=2,
                rpm_pwm_points=(
                    FanSpeedPoint(0.0, evidence(0.0, "rpm")),
                    FanSpeedPoint(25.0, evidence(500.0, "rpm")),
                    FanSpeedPoint(100.0, evidence(400.0, "rpm")),
                ),
                minimum_stable_rpm=base.minimum_stable_rpm,
                start_pwm_percent=base.start_pwm_percent,
                minimum_running_pwm_percent=base.minimum_running_pwm_percent,
                rise_time_constant_s=base.rise_time_constant_s,
                fall_time_constant_s=base.fall_time_constant_s,
            )

    def test_dynamic_parameters_must_be_explicit_and_positive(self):
        base = characterization()
        with self.assertRaisesRegex(ValueError, "must be positive"):
            FanCharacterization(
                model_id="bad",
                blade_count=7,
                tach_pulses_per_revolution=2,
                rpm_pwm_points=base.rpm_pwm_points,
                minimum_stable_rpm=base.minimum_stable_rpm,
                start_pwm_percent=base.start_pwm_percent,
                minimum_running_pwm_percent=base.minimum_running_pwm_percent,
                rise_time_constant_s=evidence(0.0, "s"),
                fall_time_constant_s=base.fall_time_constant_s,
            )


class FanDynamicsTests(unittest.TestCase):
    def test_shared_python_browser_parity_vector(self):
        repo_root = Path(__file__).resolve().parents[1]
        vector = json.loads(
            (repo_root / "tests/fixtures/fan_array_v1_parity.json").read_text(encoding="utf-8")
        )
        fan = self.make_fan(angle=vector["input"]["initial_rotor_angle_rad"])
        fan.command_pwm(vector["input"]["pwm_percent"])
        events = fan.advance(vector["input"]["advance_duration_s"])
        snapshot = fan.snapshot()
        expected = vector["expected"]
        self.assertAlmostEqual(snapshot.rpm, expected["rpm"], places=7)
        self.assertAlmostEqual(snapshot.rotor_angle_rad, expected["rotor_angle_rad"], places=9)
        self.assertEqual(len(events), expected["tach_edge_count"])
        self.assertEqual(events[-1].edge_index, expected["last_tach_edge_index"])

    def make_fan(self, fan_id="fan-1", *, angle=0.0, tach=None, model=None):
        return FanInstance(
            fan_id,
            model or characterization(),
            tachometer=tach,
            initial_rotor_angle_rad=angle,
        )

    def test_four_fans_have_independent_pwm_rpm_and_rotor_states(self):
        fans = [self.make_fan(f"fan-{i}", angle=i * 0.2) for i in range(4)]
        array = FanArraySimulator(fans)
        for fan_id, pwm in zip(array.fans, (25.0, 50.0, 75.0, 100.0)):
            array.command_pwm(fan_id, pwm)
        array.advance(1.0)
        snapshots = array.snapshots()
        self.assertEqual([item.commanded_pwm_percent for item in snapshots], [25.0, 50.0, 75.0, 100.0])
        self.assertTrue(all(snapshots[i].rpm < snapshots[i + 1].rpm for i in range(3)))
        self.assertEqual(len({round(item.rotor_phase_rad, 8) for item in snapshots}), 4)
        self.assertEqual(len({item.model_id for item in snapshots}), 1)

    def test_first_order_spinup_matches_analytic_solution(self):
        fan = self.make_fan()
        fan.command_pwm(100.0)
        elapsed = 0.5
        fan.advance_to(elapsed)
        expected = 1200.0 * (1.0 - math.exp(-elapsed / 0.02))
        self.assertAlmostEqual(fan.rpm, expected, places=9)
        expected_angle = (1200.0 * elapsed - 1200.0 * 0.02 * (1.0 - math.exp(-elapsed / 0.02))) * (2.0 * math.pi / 60.0)
        self.assertAlmostEqual(fan.rotor_angle_rad, expected_angle, places=9)

    def test_start_threshold_and_running_hysteresis_are_distinct(self):
        fan = self.make_fan()
        fan.command_pwm(24.0)
        fan.advance(1.0)
        self.assertEqual(fan.rpm, 0.0)
        fan.command_pwm(25.0)
        fan.advance(0.5)
        self.assertGreater(fan.rpm, 300.0)
        fan.command_pwm(21.0)
        fan.advance(0.5)
        self.assertGreater(fan.rpm, 300.0)
        fan.command_pwm(19.0)
        fan.advance(2.0)
        self.assertEqual(fan.rpm, 0.0)

    def test_minimum_stable_speed_is_enforced_while_running(self):
        fan = self.make_fan()
        fan.command_pwm(25.0)
        fan.advance(1.0)
        fan.command_pwm(20.0)
        fan.advance(1.0)
        self.assertGreaterEqual(fan.rpm, 300.0)

    def test_tach_edges_follow_rotor_speed_and_pulses_per_revolution(self):
        fan = self.make_fan()
        fan.command_pwm(100.0)
        fan.advance(0.5)
        edges = fan.advance(0.5)
        self.assertEqual(len(edges), 20)
        intervals = [right.time_s - left.time_s for left, right in zip(edges, edges[1:])]
        self.assertTrue(all(abs(interval - 0.025) < 1e-6 for interval in intervals))
        self.assertTrue(all(edge.fan_id == "fan-1" for edge in edges))
        self.assertTrue(all(edge.edge_index > 0 for edge in edges))

    def test_tach_phase_offset_is_reduced_to_one_pulse_period(self):
        fan = self.make_fan(tach=TachometerConfig(phase_offset_rad=5.9))
        fan.command_pwm(100.0)
        events = fan.advance(0.5)
        self.assertTrue(events)
        self.assertTrue(all(event.edge_index >= 0 for event in events))
        self.assertAlmostEqual(events[0].rotor_angle_rad, 5.9 % math.pi, places=10)

    def test_rotor_phase_is_integrated_independently_of_tachometer_edges(self):
        first = self.make_fan("a", angle=0.0, tach=TachometerConfig(enabled=False))
        second = self.make_fan("b", angle=math.pi / 2.0, tach=TachometerConfig(enabled=False))
        first.command_pwm(100.0)
        second.command_pwm(100.0)
        array = FanArraySimulator((first, second))
        array.advance(0.4)
        phase_difference = (second.rotor_angle_rad - first.rotor_angle_rad) % (2.0 * math.pi)
        self.assertAlmostEqual(phase_difference, math.pi / 2.0, places=10)
        self.assertGreater(first.rotor_angle_rad, 0.0)

    def test_stall_stops_rotor_and_recovery_restarts_from_zero(self):
        fan = self.make_fan()
        fan.command_pwm(100.0)
        fan.advance(0.5)
        angle_before_stall = fan.rotor_angle_rad
        fan.inject_fault(FanFault.STALLED)
        self.assertEqual(fan.rpm, 0.0)
        self.assertEqual(fan.advance(1.0), ())
        self.assertEqual(fan.rotor_angle_rad, angle_before_stall)
        fan.inject_fault(FanFault.NONE)
        fan.advance(0.5)
        self.assertGreater(fan.rpm, 0.0)
        self.assertGreater(fan.rotor_angle_rad, angle_before_stall)

    def test_disconnection_coasts_down_with_explicit_fall_time_constant(self):
        fan = self.make_fan()
        fan.command_pwm(100.0)
        fan.advance(0.5)
        starting_rpm = fan.rpm
        fan.inject_fault(FanFault.DISCONNECTED)
        fan.advance(0.1)
        self.assertGreater(fan.rpm, 0.0)
        self.assertLess(fan.rpm, starting_rpm)
        fan.advance(5.0)
        self.assertEqual(fan.rpm, 0.0)

    def test_missing_tachometer_drops_edges_without_stopping_fan(self):
        fan = self.make_fan(tach=TachometerConfig(enabled=False))
        fan.command_pwm(100.0)
        events = fan.advance(1.0)
        self.assertEqual(events, ())
        self.assertGreater(fan.dropped_tach_edges, 0)
        self.assertGreater(fan.rpm, 0.0)

    def test_probabilistic_tach_dropout_and_jitter_are_seeded(self):
        config = TachometerConfig(drop_probability=0.15, timestamp_jitter_std_s=0.0002, random_seed=91)
        left = self.make_fan("same", tach=config)
        right = self.make_fan("same", tach=config)
        left.command_pwm(100.0)
        right.command_pwm(100.0)
        left_events = left.advance(1.25)
        right_events = right.advance(1.25)
        self.assertEqual(left_events, right_events)
        self.assertEqual(left.dropped_tach_edges, right.dropped_tach_edges)
        self.assertTrue(any(abs(item.time_s - item.observed_time_s) > 0.0 for item in left_events))

    def test_invalid_pwm_and_backward_time_are_rejected(self):
        fan = self.make_fan()
        with self.assertRaisesRegex(ValueError, "between 0 and 100"):
            fan.command_pwm(101.0)
        with self.assertRaisesRegex(ValueError, "negative"):
            fan.advance_to(-0.1)
        fan.advance(1.0)
        with self.assertRaisesRegex(ValueError, "backwards"):
            fan.advance_to(0.5)


class FanArraySimulatorTests(unittest.TestCase):
    def make_array(self, *, tach=None):
        return FanArraySimulator(
            FanInstance(f"fan-{i}", characterization(), tachometer=tach or TachometerConfig())
            for i in range(4)
        )

    def test_chunked_and_single_step_advancement_produce_same_trace(self):
        one_step = self.make_array(tach=TachometerConfig(timestamp_jitter_std_s=0.0001, random_seed=7))
        chunked = self.make_array(tach=TachometerConfig(timestamp_jitter_std_s=0.0001, random_seed=7))
        for fan_id in one_step.fans:
            one_step.command_pwm(fan_id, 100.0)
            chunked.command_pwm(fan_id, 100.0)
        left = one_step.advance(3.0)
        right = []
        for _ in range(30):
            right.extend(chunked.advance(0.1))
        self.assertEqual(len(left), len(right))
        for a, b in zip(left, right):
            self.assertEqual(a.fan_id, b.fan_id)
            self.assertEqual(a.edge_index, b.edge_index)
            self.assertAlmostEqual(a.time_s, b.time_s, places=9)
            self.assertAlmostEqual(a.observed_time_s, b.observed_time_s, places=9)
        for a, b in zip(one_step.snapshots(), chunked.snapshots()):
            self.assertAlmostEqual(a.rpm, b.rpm, places=9)
            self.assertAlmostEqual(a.rotor_angle_rad, b.rotor_angle_rad, places=9)

    def test_global_event_order_is_chronological_and_stable_for_ties(self):
        array = FanArraySimulator(
            self.make_array().fans.values()
        )
        for fan_id in array.fans:
            array.command_pwm(fan_id, 100.0)
        events = array.advance(1.0)
        self.assertEqual(events, tuple(sorted(events, key=lambda event: (event.time_s, event.fan_id, event.edge_index))))

    def test_duplicate_ids_and_empty_array_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "at least one"):
            FanArraySimulator(())
        with self.assertRaisesRegex(ValueError, "unique"):
            FanArraySimulator((FanInstance("dup", characterization()), FanInstance("dup", characterization())))

    def test_startup_staggering_uses_independent_command_times(self):
        array = FanArraySimulator(
            FanInstance(
                f"fan-{index}", characterization(rise_tau=0.5),
                tachometer=TachometerConfig(enabled=False),
            )
            for index in range(4)
        )
        for index in range(4):
            array.command_pwm(f"fan-{index}", 100.0)
            array.advance(0.25)
        rpm = [array.snapshot(f"fan-{index}").rpm for index in range(4)]
        self.assertTrue(all(left > right for left, right in zip(rpm, rpm[1:])))
        self.assertTrue(all(value > 0.0 for value in rpm))

    def test_unknown_fan_id_is_rejected(self):
        array = self.make_array()
        with self.assertRaisesRegex(KeyError, "unknown fan_id"):
            array.command_pwm("missing", 50.0)
        with self.assertRaisesRegex(KeyError, "unknown fan_id"):
            array.snapshot("missing")


if __name__ == "__main__":
    unittest.main()
