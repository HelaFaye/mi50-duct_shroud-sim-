import json
import math
import unittest
from pathlib import Path

from analysis.fan_operating_point import FanCurve
from analysis.fan_array.controller import MAX_COMMAND_PWM_PERCENT

from analysis.fan_array import (
    ControllerStatus,
    EvidenceClass,
    FanArrayControlSimulator,
    FanArraySimulator,
    FanCharacterization,
    FanInstance,
    FanSpeedPoint,
    FanRpmController,
    ParameterEvidence,
    RpmControllerConfig,
    TachometerConfig,
    TachometerEdge,
)


def evidence(value, unit):
    return ParameterEvidence(
        value=value, unit=unit, classification="synthetic",
        source="synthetic controller fixture",
        operating_conditions="deterministic software test; not measured fan data",
    )


def characterization(*, rise_tau=0.05, fall_tau=0.1, model_id="synthetic-controller-fan"):
    return FanCharacterization(
        model_id=model_id, blade_count=7, tach_pulses_per_revolution=2,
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


def config(*, target=700.0, delay=0.0, interval=0.05, startup_hold=0.2,
           startup_timeout=1.5, tach_timeout=0.25, watchdog=0.5,
           feed_forward=55.0, kp=50.0, ki=30.0, slew=100.0,
           startup_pwm=99.99):
    values = {
        "target_rpm": target,
        "feed_forward_pwm_percent": feed_forward,
        "kp_percent": kp,
        "ki_percent_per_s": ki,
        "kd_percent_s": 0.0,
        "update_interval_s": interval,
        "startup_delay_s": delay,
        "startup_pwm_percent": startup_pwm,
        "startup_hold_s": startup_hold,
        "startup_timeout_s": startup_timeout,
        "tach_timeout_s": tach_timeout,
        "watchdog_timeout_s": watchdog,
        "recovery_hold_s": 0.05,
        "integral_limit_percent": 100.0,
        "fail_safe_pwm_percent": 99.99,
    }
    units = {
        "target_rpm": "rpm",
        "feed_forward_pwm_percent": "%",
        "kp_percent": "PWM_percent_per_full_scale_error",
        "ki_percent_per_s": "PWM_percent_per_full_scale_error_s",
        "kd_percent_s": "PWM_percent_s_per_full_scale_error_rate",
        "update_interval_s": "s",
        "startup_delay_s": "s",
        "startup_pwm_percent": "%",
        "startup_hold_s": "s",
        "startup_timeout_s": "s",
        "tach_timeout_s": "s",
        "watchdog_timeout_s": "s",
        "recovery_hold_s": "s",
        "integral_limit_percent": "%",
        "fail_safe_pwm_percent": "%",
    }
    values["max_pwm_slew_rate_percent_s"] = slew
    if slew is not None:
        units["max_pwm_slew_rate_percent_s"] = "%/s"
    if "minimum_feedback_rpm" in values:
        units["minimum_feedback_rpm"] = "rpm"
    parameter_evidence = tuple(
        (name, evidence(value, units[name]))
        for name, value in values.items()
        if value is not None
    )
    return RpmControllerConfig(
        **values,
        parameter_evidence=parameter_evidence,
    )


def make_controller(cfg=None):
    return FanRpmController("fan-a", characterization(), cfg or config())


class ControllerConfigurationTests(unittest.TestCase):
    def test_controller_output_exposes_explicit_model_fidelity(self):
        output = make_controller().step(0.05)
        self.assertEqual(output.model_fidelity, "virtual_controller_simulation")

    def test_controller_schemas_are_versioned_and_draft_2020_12(self):
        repo_root = Path(__file__).resolve().parents[1]
        expected = {
            "fan-controller-config-v1.schema.json": "urn:mi50-cooling:schemas:fan-controller-config-v1",
            "fan-controller-output-v1.schema.json": "urn:mi50-cooling:schemas:fan-controller-output-v1",
            "model-output-fidelity-v1.schema.json": "urn:mi50-cooling:schemas:model-output-fidelity-v1",
            "model-output-fidelity-v1.schema.json": "urn:mi50-cooling:schemas:model-output-fidelity-v1",
        }
        for filename, schema_id in expected.items():
            with self.subTest(filename=filename):
                schema = json.loads((repo_root / "schemas" / filename).read_text(encoding="utf-8"))
                self.assertEqual(schema["$schema"], "https://json-schema.org/draft/2020-12/schema")
                self.assertEqual(schema["$id"], schema_id)
                if filename == "model-output-fidelity-v1.schema.json":
                    accepted = set(schema["properties"]["model_fidelity"]["enum"])
                    self.assertTrue({
                        "reduced_order_fan_dynamics",
                        "virtual_controller_simulation",
                        "reduced_order_common_plenum_affinity_law",
                    }.issubset(accepted))
        fidelity = json.loads(
            (repo_root / "schemas" / "model-output-fidelity-v1.schema.json").read_text(encoding="utf-8")
        )
        accepted = set(fidelity["properties"]["model_fidelity"]["enum"])
        self.assertTrue({
            "reduced_order_fan_dynamics",
            "virtual_controller_simulation",
            "reduced_order_common_plenum_affinity_law",
        }.issubset(accepted))

    def test_controller_configuration_requires_parameter_evidence_for_every_setting(self):
        base = config()
        records = dict(base.parameter_evidence)
        self.assertEqual(
            set(records),
            {
                "target_rpm", "feed_forward_pwm_percent", "kp_percent", "ki_percent_per_s",
                "kd_percent_s", "update_interval_s", "startup_delay_s", "startup_pwm_percent",
                "startup_hold_s", "startup_timeout_s", "tach_timeout_s", "watchdog_timeout_s",
                "recovery_hold_s", "integral_limit_percent", "max_pwm_slew_rate_percent_s",
                "fail_safe_pwm_percent",
            },
        )
        bad_records = tuple(
            (name, evidence(123.0, record.unit)) if name == "kp_percent" else (name, record)
            for name, record in base.parameter_evidence
        )
        with self.assertRaisesRegex(ValueError, "must match value"):
            RpmControllerConfig(
                target_rpm=base.target_rpm,
                feed_forward_pwm_percent=base.feed_forward_pwm_percent,
                parameter_evidence=bad_records,
                kp_percent=base.kp_percent,
                ki_percent_per_s=base.ki_percent_per_s,
                kd_percent_s=base.kd_percent_s,
                update_interval_s=base.update_interval_s,
                startup_delay_s=base.startup_delay_s,
                startup_pwm_percent=base.startup_pwm_percent,
                startup_hold_s=base.startup_hold_s,
                startup_timeout_s=base.startup_timeout_s,
                tach_timeout_s=base.tach_timeout_s,
                watchdog_timeout_s=base.watchdog_timeout_s,
                recovery_hold_s=base.recovery_hold_s,
                integral_limit_percent=base.integral_limit_percent,
                max_pwm_slew_rate_percent_s=base.max_pwm_slew_rate_percent_s,
                fail_safe_pwm_percent=base.fail_safe_pwm_percent,
            )

    def test_rejects_setpoints_outside_fan_capability(self):
        with self.assertRaisesRegex(ValueError, "maximum characterized"):
            make_controller(config(target=1300.0))
        with self.assertRaisesRegex(ValueError, "minimum stable RPM"):
            make_controller(config(target=200.0))

    def test_startup_pwm_must_meet_characterized_start_threshold(self):
        with self.assertRaisesRegex(ValueError, "start PWM characterization"):
            make_controller(config(startup_pwm=20.0))

    def test_watchdog_must_exceed_update_interval(self):
        with self.assertRaisesRegex(ValueError, "must exceed update_interval"):
            make_controller(config(interval=0.1, watchdog=0.1))

    def test_invalid_gain_or_time_parameters_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "kp_percent must be a finite"):
            make_controller(RpmControllerConfig(
                target_rpm=700, feed_forward_pwm_percent=55, kp_percent=math.nan,
                parameter_evidence=(),
            ))
        with self.assertRaisesRegex(ValueError, "tach_timeout_s must be positive"):
            make_controller(config(tach_timeout=0.0))


class TachometerMeasurementTests(unittest.TestCase):
    def test_rpm_is_derived_from_timestamped_edges_not_loop_ticks(self):
        controller = make_controller()
        controller.observe_tach_edge(TachometerEdge("fan-a", 0, 0.0, 0.0, 0.0))
        self.assertIsNone(controller.measured_rpm)
        controller.observe_tach_edge(TachometerEdge("fan-a", 2, 0.05, 0.05, math.pi))
        self.assertAlmostEqual(controller.measured_rpm, 1200.0)
        self.assertEqual(controller.edge_observations, 2)

    def test_missing_pulses_use_edge_index_delta(self):
        controller = make_controller()
        controller.observe_tach_edge(TachometerEdge("fan-a", 1, 0.0, 0.0, 0.0))
        controller.observe_tach_edge(TachometerEdge("fan-a", 5, 0.1, 0.1, 0.0))
        self.assertAlmostEqual(controller.measured_rpm, 1200.0)

    def test_rejects_duplicate_out_of_order_and_nonmatching_fan_edges(self):
        controller = make_controller()
        first = TachometerEdge("fan-a", 2, 0.1, 0.1, 0.0)
        self.assertTrue(controller.observe_tach_edge(first))
        self.assertFalse(controller.observe_tach_edge(first))
        self.assertFalse(controller.observe_tach_edge(TachometerEdge("fan-a", 1, 0.2, 0.2, 0.0)))
        with self.assertRaisesRegex(ValueError, "does not match"):
            controller.observe_tach_edge(TachometerEdge("fan-b", 3, 0.3, 0.3, 0.0))
        self.assertEqual(controller.rejected_edge_observations, 2)

    def test_nonpositive_observed_interval_is_rejected(self):
        controller = make_controller()
        controller.observe_tach_edge(TachometerEdge("fan-a", 0, 0.1, 0.1, 0.0))
        self.assertFalse(controller.observe_tach_edge(TachometerEdge("fan-a", 1, 0.2, 0.1, 0.0)))
        self.assertIsNone(controller.measured_rpm)


class ControllerStartupTests(unittest.TestCase):
    def test_startup_delay_keeps_pwm_off_until_activation(self):
        controller = make_controller(config(delay=0.2))
        self.assertEqual(controller.step(0.05).status, ControllerStatus.OFF)
        self.assertEqual(controller.commanded_pwm_percent, 0.0)
        self.assertEqual(controller.step(0.2).status, ControllerStatus.STARTING)
        self.assertEqual(controller.commanded_pwm_percent, MAX_COMMAND_PWM_PERCENT)

    def test_startup_waits_for_tach_derived_speed_and_hold_period(self):
        # Firmware contract: two qualifying tach intervals, and the hold is timed
        # from spin-up detection (the first qualifying interval), not activation.
        controller = make_controller(config(startup_hold=0.2))
        controller.step(0.05)
        controller.observe_tach_edge(TachometerEdge("fan-a", 0, 0.05, 0.05, 0.0))
        controller.observe_tach_edge(TachometerEdge("fan-a", 2, 0.1, 0.1, 0.0))
        self.assertEqual(controller.step(0.25).status, ControllerStatus.STARTING,
                         "one qualifying interval is not enough")
        controller.observe_tach_edge(TachometerEdge("fan-a", 4, 0.15, 0.15, 0.0))
        self.assertEqual(controller.step(0.28).status, ControllerStatus.STARTING,
                         "hold of 0.2 s from spin-up at 0.1 s not yet elapsed")
        output = controller.step(0.30)
        self.assertEqual(output.status, ControllerStatus.RUNNING)
        self.assertAlmostEqual(output.measured_rpm, 1200.0)
        self.assertLess(output.commanded_pwm_percent, MAX_COMMAND_PWM_PERCENT)

    def test_reading_below_threshold_restarts_startup_qualification(self):
        controller = make_controller(config(startup_hold=0.0))
        controller.step(0.05)
        controller.observe_tach_edge(TachometerEdge("fan-a", 0, 0.05, 0.05, 0.0))
        controller.observe_tach_edge(TachometerEdge("fan-a", 2, 0.1, 0.1, 0.0))     # 1200 RPM
        controller.observe_tach_edge(TachometerEdge("fan-a", 3, 0.3, 0.3, 0.0))     # 150 RPM
        controller.observe_tach_edge(TachometerEdge("fan-a", 5, 0.35, 0.35, 0.0))   # 1200 RPM
        self.assertEqual(controller.step(0.35).status, ControllerStatus.STARTING)
        controller.observe_tach_edge(TachometerEdge("fan-a", 7, 0.4, 0.4, 0.0))
        self.assertEqual(controller.step(0.4).status, ControllerStatus.RUNNING)

    def test_startup_without_tach_feedback_enters_fail_safe(self):
        controller = make_controller(config(startup_hold=0.1, startup_timeout=0.3))
        controller.step(0.05)
        output = controller.step(0.4)
        self.assertEqual(output.status, ControllerStatus.TACH_TIMEOUT)
        self.assertEqual(output.commanded_pwm_percent, MAX_COMMAND_PWM_PERCENT)

    def test_target_zero_disables_controller(self):
        controller = make_controller(config(target=0.0))
        output = controller.step(0.05)
        self.assertEqual(output.status, ControllerStatus.OFF)
        self.assertEqual(output.commanded_pwm_percent, 0.0)


class PidAndSafetyTests(unittest.TestCase):
    def test_pid_output_respects_pwm_saturation(self):
        controller = make_controller(config(feed_forward=MAX_COMMAND_PWM_PERCENT, kp=100.0, ki=100.0))
        controller.step(0.05)
        controller.observe_tach_edge(TachometerEdge("fan-a", 0, 0.05, 0.05, 0.0))
        controller.observe_tach_edge(TachometerEdge("fan-a", 2, 0.1, 0.1, 0.0))
        controller.observe_tach_edge(TachometerEdge("fan-a", 4, 0.15, 0.15, 0.0))
        output = controller.step(0.30)
        self.assertEqual(output.status, ControllerStatus.RUNNING)
        self.assertLessEqual(output.commanded_pwm_percent, MAX_COMMAND_PWM_PERCENT)
        self.assertGreaterEqual(output.commanded_pwm_percent, 20.0)

    def test_anti_windup_holds_integrator_when_error_pushes_into_upper_saturation(self):
        controller = make_controller(config(feed_forward=MAX_COMMAND_PWM_PERCENT, kp=100.0, ki=200.0, slew=None))
        controller.step(0.05)
        controller.observe_tach_edge(TachometerEdge("fan-a", 0, 0.05, 0.05, 0.0))
        controller.observe_tach_edge(TachometerEdge("fan-a", 2, 0.25, 0.25, 0.0))
        controller.observe_tach_edge(TachometerEdge("fan-a", 4, 0.45, 0.45, 0.0))
        output = controller.step(0.45)
        self.assertEqual(output.status, ControllerStatus.RUNNING)
        self.assertEqual(output.measured_rpm, 300.0)
        self.assertEqual(output.commanded_pwm_percent, MAX_COMMAND_PWM_PERCENT)
        self.assertEqual(output.integral_percent, 0.0)
        self.assertTrue(output.output_saturated)

    def test_tach_timeout_enters_fail_safe(self):
        controller = make_controller(config(startup_hold=0.0, startup_timeout=1.0, tach_timeout=0.1))
        controller.step(0.05)
        controller.observe_tach_edge(TachometerEdge("fan-a", 0, 0.05, 0.05, 0.0))
        controller.observe_tach_edge(TachometerEdge("fan-a", 2, 0.1, 0.1, 0.0))
        controller.observe_tach_edge(TachometerEdge("fan-a", 4, 0.15, 0.15, 0.0))
        self.assertEqual(controller.step(0.15).status, ControllerStatus.RUNNING)
        output = controller.step(0.3)
        self.assertEqual(output.status, ControllerStatus.TACH_TIMEOUT)
        self.assertEqual(output.commanded_pwm_percent, MAX_COMMAND_PWM_PERCENT)

    def test_watchdog_latches_fail_safe_after_update_gap(self):
        controller = make_controller(config(watchdog=0.2))
        controller.step(0.05)
        output = controller.step(0.3)
        self.assertEqual(output.status, ControllerStatus.WATCHDOG)
        self.assertEqual(output.commanded_pwm_percent, MAX_COMMAND_PWM_PERCENT)
        self.assertEqual(controller.step(0.35).status, ControllerStatus.WATCHDOG)

    def test_reset_clears_watchdog_and_restarts_startup(self):
        controller = make_controller(config(watchdog=0.2))
        controller.step(0.05)
        controller.step(0.3)
        controller.reset(time_s=0.3)
        output = controller.step(0.35)
        self.assertEqual(output.status, ControllerStatus.STARTING)

    def _running(self):
        controller = make_controller(config(startup_hold=0.0))
        controller.step(0.05)
        for index, time_s in ((0, 0.05), (2, 0.1), (4, 0.15)):
            controller.observe_tach_edge(TachometerEdge("fan-a", index, time_s, time_s, 0.0))
        self.assertEqual(controller.step(0.15).status, ControllerStatus.RUNNING)
        return controller

    def test_nonzero_target_change_is_bumpless(self):
        controller = self._running()
        before = controller.step(0.2)
        controller.set_target_rpm(800, time_s=0.2, evidence=evidence(800, "rpm"))
        self.assertAlmostEqual(controller.measured_rpm, 1200.0, msg="tach history kept")
        self.assertEqual(controller.status, ControllerStatus.RUNNING)
        self.assertEqual(controller.commanded_pwm_percent, before.commanded_pwm_percent)
        controller.observe_tach_edge(TachometerEdge("fan-a", 6, 0.2, 0.2, 0.0))
        after = controller.step(0.22)
        self.assertEqual(after.status, ControllerStatus.RUNNING)
        self.assertEqual(after.target_rpm, 800)

    def test_target_change_from_or_to_zero_restarts_startup(self):
        controller = self._running()
        controller.set_target_rpm(0, time_s=0.2, evidence=evidence(0, "rpm"))
        self.assertEqual(controller.measured_rpm, None)
        self.assertEqual(controller.step(0.25).status, ControllerStatus.OFF)
        controller.set_target_rpm(700, time_s=0.3, evidence=evidence(700, "rpm"))
        self.assertEqual(controller.step(0.35).status, ControllerStatus.STARTING)


class FanArrayControlTests(unittest.TestCase):
    def make_controlled_array(self, *, delays=(0.0, 0.0, 0.0, 0.0), startup_hold=0.2, tach=True):
        fans = [
            FanInstance(
                f"fan-{index}", characterization(),
                tachometer=TachometerConfig(enabled=tach, random_seed=100 + index),
            )
            for index in range(4)
        ]
        plant = FanArraySimulator(fans)
        configs = {
            f"fan-{index}": config(delay=delays[index], startup_hold=startup_hold)
            for index in range(4)
        }
        return FanArrayControlSimulator(plant, configs)

    def test_four_fans_have_independent_control_setpoints_and_traces(self):
        controlled = self.make_controlled_array()
        for index, target in enumerate((400.0, 600.0, 800.0, 1000.0)):
            controlled.set_target_rpm(f"fan-{index}", target, evidence=evidence(target, "rpm"))
        controlled.advance(2.0)
        snapshots = controlled.snapshots()
        self.assertEqual(len(snapshots), 4)
        self.assertTrue(all(output.fan_id == fan.fan_id for fan, output in snapshots))
        self.assertEqual(len({round(output.target_rpm, 6) for _, output in snapshots}), 4)
        self.assertTrue(all(output.status is ControllerStatus.RUNNING for _, output in snapshots))

    def test_startup_staggering_applies_commands_at_independent_delays(self):
        controlled = self.make_controlled_array(delays=(0.0, 0.2, 0.4, 0.6))
        controlled.advance(0.25)
        pwm = [controlled.fan_snapshot(f"fan-{i}").commanded_pwm_percent for i in range(4)]
        self.assertGreater(pwm[0], 0.0)
        self.assertGreater(pwm[1], 0.0)
        self.assertEqual(pwm[2], 0.0)
        self.assertEqual(pwm[3], 0.0)

    def test_tach_loss_fails_safe_and_auto_recovers_from_new_edges(self):
        controlled = self.make_controlled_array(startup_hold=0.1)
        controlled.advance(1.0)
        self.assertEqual(controlled.controller_output("fan-0").status, ControllerStatus.RUNNING)
        controlled.set_tachometer_available("fan-0", False)
        controlled.advance(0.5)
        self.assertEqual(controlled.controller_output("fan-0").status, ControllerStatus.TACH_TIMEOUT)
        self.assertEqual(controlled.controller_output("fan-0").commanded_pwm_percent, MAX_COMMAND_PWM_PERCENT)
        controlled.set_tachometer_available("fan-0", True)
        controlled.advance(1.0)
        self.assertEqual(controlled.controller_output("fan-0").status, ControllerStatus.RUNNING)

    def test_stalled_rotor_is_detected_as_tach_timeout_not_assumed_stall_diagnosis(self):
        controlled = self.make_controlled_array(startup_hold=0.1)
        controlled.advance(1.0)
        controlled.inject_fault("fan-0", "stalled")
        controlled.advance(0.5)
        output = controlled.controller_output("fan-0")
        self.assertEqual(output.status, ControllerStatus.TACH_TIMEOUT)
        self.assertEqual(output.commanded_pwm_percent, MAX_COMMAND_PWM_PERCENT)

    def test_chunked_and_single_advance_produce_deterministic_control_traces(self):
        left = self.make_controlled_array()
        right = self.make_controlled_array()
        left.advance(3.0)
        for _ in range(30):
            right.advance(0.1)
        self.assertEqual(len(left.control_trace), len(right.control_trace))
        for a, b in zip(left.control_trace, right.control_trace):
            self.assertEqual(a.fan_id, b.fan_id)
            self.assertEqual(a.status, b.status)
            self.assertAlmostEqual(a.commanded_pwm_percent, b.commanded_pwm_percent, places=9)
            self.assertAlmostEqual(a.measured_rpm or 0.0, b.measured_rpm or 0.0, places=9)

    def test_current_fan_snapshots_couple_to_per_fan_common_plenum_airflow(self):
        controlled = self.make_controlled_array(startup_hold=0.1)
        controlled.advance(2.0)
        curves = {
            fan_id: FanCurve(
                points=((0.0, 10.0), (50.0, 5.0), (100.0, 0.0)),
                source=f"synthetic reference curve for {fan_id}",
            )
            for fan_id in controlled.plant.fans
        }
        reference_speeds = {
            fan_id: evidence(1200.0, "rpm")
            for fan_id in controlled.plant.fans
        }
        result = controlled.solve_airflow(
            curves,
            reference_speeds,
            system_pressure_mmh2o=2.5,
            system_reference_flow_cfm=50.0,
        )
        self.assertEqual(len(result.fans), 4)
        self.assertGreater(result.total_flow_cfm, 0.0)
        self.assertAlmostEqual(
            result.common_static_pressure_mmh2o,
            result.system_pressure_drop_mmh2o,
            places=7,
        )
        for contribution in result.fans:
            self.assertEqual(
                contribution.operating_speed_rpm.classification,
                EvidenceClass.DERIVED,
            )
            self.assertIn("not a physical tach measurement",
                          contribution.operating_speed_rpm.operating_conditions)
            self.assertAlmostEqual(
                contribution.operating_speed_rpm.value,
                controlled.fan_snapshot(contribution.fan_id).rpm,
                places=9,
            )

    def test_airflow_coupling_rejects_stopped_fan_instead_of_ignoring_blockage(self):
        controlled = self.make_controlled_array()
        curves = {
            fan_id: FanCurve(
                points=((0.0, 10.0), (50.0, 5.0), (100.0, 0.0)),
                source=f"synthetic curve {fan_id}",
            )
            for fan_id in controlled.plant.fans
        }
        reference_speeds = {
            fan_id: evidence(1200.0, "rpm")
            for fan_id in controlled.plant.fans
        }
        with self.assertRaisesRegex(ValueError, "positive RPM"):
            controlled.solve_airflow(
                curves,
                reference_speeds,
                system_pressure_mmh2o=2.5,
                system_reference_flow_cfm=50.0,
            )

    def test_airflow_coupling_requires_exact_mapping_inputs(self):
        controlled = self.make_controlled_array(startup_hold=0.1)
        controlled.advance(2.0)
        fan_ids = tuple(controlled.plant.fans)
        curves = {
            fan_id: FanCurve(
                points=((0.0, 10.0), (50.0, 5.0), (100.0, 0.0)),
                source=f"synthetic curve {fan_id}",
            )
            for fan_id in fan_ids
        }
        rpm_evidence = {fan_id: evidence(1200.0, "rpm") for fan_id in fan_ids}
        with self.assertRaisesRegex(ValueError, "fan_curves must be a mapping"):
            controlled.solve_airflow(
                None, rpm_evidence,
                system_pressure_mmh2o=2.5,
                system_reference_flow_cfm=50.0,
            )
        with self.assertRaisesRegex(ValueError, "exactly one curve"):
            controlled.solve_airflow(
                {fan_ids[0]: curves[fan_ids[0]]}, rpm_evidence,
                system_pressure_mmh2o=2.5,
                system_reference_flow_cfm=50.0,
            )
        with self.assertRaisesRegex(ValueError, "exactly one RPM record"):
            controlled.solve_airflow(
                curves, {fan_ids[0]: rpm_evidence[fan_ids[0]]},
                system_pressure_mmh2o=2.5,
                system_reference_flow_cfm=50.0,
            )

    def test_nonidentical_controller_keys_are_rejected(self):
        plant = FanArraySimulator([FanInstance(f"fan-{i}", characterization()) for i in range(4)])
        with self.assertRaisesRegex(ValueError, "exactly one entry"):
            FanArrayControlSimulator(plant, {"fan-0": config()})

    def test_closed_loop_tracks_target_without_assuming_constant_rpm_per_tick(self):
        controlled = self.make_controlled_array(startup_hold=0.15)
        controlled.advance(8.0)
        outputs = [controlled.controller_output(f"fan-{i}") for i in range(4)]
        for output in outputs:
            self.assertEqual(output.status, ControllerStatus.RUNNING)
            self.assertIsNotNone(output.measured_rpm)
            self.assertLess(abs(output.measured_rpm - output.target_rpm), 100.0)


class SharedBrowserControllerParityTests(unittest.TestCase):
    def test_browser_controller_trace_matches_python_reference(self):
        fixture_path = Path(__file__).resolve().parent / "fixtures" / "fan_controller_v1_parity.json"
        fixture = json.loads(fixture_path.read_text(encoding="utf-8"))
        raw_characterization = fixture["characterization"]
        fan_characterization = FanCharacterization(
            model_id=raw_characterization["model_id"],
            blade_count=raw_characterization["blade_count"],
            tach_pulses_per_revolution=raw_characterization["tach_pulses_per_revolution"],
            rpm_pwm_points=tuple(
                FanSpeedPoint(pwm, evidence(rpm, "rpm"))
                for pwm, rpm in raw_characterization["rpm_pwm_points"]
            ),
            minimum_stable_rpm=evidence(raw_characterization["minimum_stable_rpm"], "rpm"),
            start_pwm_percent=evidence(raw_characterization["start_pwm_percent"], "%"),
            minimum_running_pwm_percent=evidence(
                raw_characterization["minimum_running_pwm_percent"], "%"
            ),
            rise_time_constant_s=evidence(raw_characterization["rise_time_constant_s"], "s"),
            fall_time_constant_s=evidence(raw_characterization["fall_time_constant_s"], "s"),
        )
        field_names = {
            "targetRpm": "target_rpm",
            "feedForwardPwmPercent": "feed_forward_pwm_percent",
            "kpPercent": "kp_percent",
            "kiPercentPerS": "ki_percent_per_s",
            "kdPercentS": "kd_percent_s",
            "updateIntervalS": "update_interval_s",
            "startupDelayS": "startup_delay_s",
            "startupPwmPercent": "startup_pwm_percent",
            "startupHoldS": "startup_hold_s",
            "startupTimeoutS": "startup_timeout_s",
            "tachTimeoutS": "tach_timeout_s",
            "watchdogTimeoutS": "watchdog_timeout_s",
            "recoveryHoldS": "recovery_hold_s",
            "integralLimitPercent": "integral_limit_percent",
            "maxPwmSlewRatePercentS": "max_pwm_slew_rate_percent_s",
            "failSafePwmPercent": "fail_safe_pwm_percent",
        }
        raw_config = dict(fixture["config"])
        raw_evidence = raw_config.pop("parameterEvidence")
        kwargs = {
            field_names[name]: raw_config[name]
            for name in field_names
            if name in raw_config
        }
        parameter_evidence = tuple(
            (
                field_names[name],
                ParameterEvidence(
                    value=record["value"],
                    unit=record["unit"],
                    classification=record["classification"],
                    source=record["source"],
                    operating_conditions=record["operatingConditions"],
                ),
            )
            for name, record in raw_evidence.items()
        )
        controller = FanRpmController(
            "fan-1",
            fan_characterization,
            RpmControllerConfig(**kwargs, parameter_evidence=parameter_evidence),
        )
        outputs = []
        for action in fixture["actions"]:
            if action["type"] == "edge":
                edge = action["edge"]
                controller.observe_tach_edge(TachometerEdge(
                    fan_id=edge["fanId"],
                    edge_index=edge["edgeIndex"],
                    time_s=edge["timeS"],
                    observed_time_s=edge["observedTimeS"],
                    rotor_angle_rad=edge["rotorAngleRad"],
                ))
            elif action["type"] == "step":
                outputs.append(controller.step(action["timeS"]))
            elif action["type"] == "reset":
                controller.reset(time_s=action["timeS"])
            elif action["type"] == "setTarget":
                controller.set_target_rpm(
                    action["targetRpm"],
                    time_s=action["timeS"],
                    evidence=ParameterEvidence(
                        value=action["targetRpm"], unit="rpm", classification="synthetic",
                        source="shared controller parity fixture",
                        operating_conditions="deterministic software trace; not measured",
                    ),
                )
            else:
                self.fail(f"unknown parity action {action['type']!r}")

        self.assertEqual(len(outputs), len(fixture["expected"]))
        for actual, expected in zip(outputs, fixture["expected"]):
            with self.subTest(time_s=expected["timeS"]):
                self.assertEqual(actual.status.value, expected["status"])
                self.assertEqual(actual.tach_edge_count, expected["tachEdgeCount"])
                self.assertEqual(actual.output_saturated, expected["outputSaturated"])
                for actual_value, key in (
                    (actual.time_s, "timeS"),
                    (actual.target_rpm, "targetRpm"),
                    (actual.measured_rpm, "measuredRpm"),
                    (actual.rpm_error, "rpmError"),
                    (actual.commanded_pwm_percent, "commandedPwmPercent"),
                    (actual.integral_percent, "integralPercent"),
                    (actual.last_tach_edge_time_s, "lastTachEdgeTimeS"),
                ):
                    expected_value = expected[key]
                    if expected_value is None:
                        self.assertIsNone(actual_value)
                    else:
                        self.assertAlmostEqual(actual_value, expected_value, places=9)
                self.assertEqual(actual.model_fidelity, "virtual_controller_simulation")

    def test_parity_fixture_is_generated_from_the_reference_controller(self):
        import subprocess
        import sys
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run(
            [sys.executable, str(root / "scripts" / "generate_fan_controller_parity.py"), "--check"],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
