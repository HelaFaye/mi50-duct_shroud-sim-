#!/usr/bin/env python3
"""Parametric system-resistance screening for raw measured fan P-Q datasets.

System resistance is a caller-supplied hypothetical quadratic reference
multiplied by explicit scenario factors. This is not MI50 system characterization
and does not perform uncertainty propagation.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import re
import sys
from pathlib import Path
from typing import Any, Iterable

from analysis.measured_fan_operating_point import (
    REPOSITORY_ROOT,
    _atomic_write_text,
    _resolve_safe_output_path,
    load_measured_fan_curves,
    solve_measured_operating_points,
)


def _validate_unique_list(values: Iterable[Any], label: str) -> tuple[Any, ...]:
    result = tuple(values)
    if not result:
        raise ValueError(f"{label} must not be empty")
    if len(set(result)) != len(result):
        raise ValueError(f"{label} must not contain duplicates")
    return result


def _relative_change(value: float, baseline: float) -> float | None:
    if baseline == 0.0:
        return None
    return (value - baseline) / abs(baseline) * 100.0


def _comparison(
    scenario: dict[str, Any],
    baseline: dict[str, Any] | None,
) -> dict[str, Any]:
    if baseline is None:
        return {
            "available": False,
            "reason": "baseline did not produce exactly one isolated intersection",
        }
    if scenario["status"] != "unique_intersection" or len(scenario["roots"]) != 1:
        return {
            "available": False,
            "reason": "scenario did not produce exactly one isolated intersection",
        }

    root = scenario["roots"][0]
    base_root = baseline["roots"][0]
    fields = {
        "total_flow_cfm": "total_flow_cfm",
        "fan_static_pressure_mmh2o": "fan_static_pressure_mmh2o",
        "interpolated_fan_speed_rpm": "interpolated_fan_speed_rpm",
        "array_power_w_estimate": "array_power_w_estimate",
        "array_current_a_estimate": "array_current_a_estimate",
    }
    changes: dict[str, Any] = {}
    for output_name, key in fields.items():
        current = root[key]
        reference = base_root[key]
        changes[output_name] = {
            "absolute_change": current - reference,
            "relative_change_percent": _relative_change(current, reference),
        }
    return {"available": True, "changes_from_baseline": changes}


def run_measured_resistance_sweep(
    datasets: Iterable[tuple[str, str | Path]],
    *,
    pwm_values: Iterable[int],
    fan_counts: Iterable[int],
    resistance_multipliers: Iterable[float],
    system_pressure_mmh2o: float,
    system_reference_flow_cfm: float,
    baseline_pwm: int,
    baseline_fan_count: int,
) -> dict[str, Any]:
    """Evaluate measured PWM/fan-count/system-resistance combinations.

    The multiplier scales a hypothetical quadratic reference pressure at fixed
    reference flow. Each dataset has its own baseline. Relative changes are
    reported only when both compared cases have exactly one isolated root.
    """
    dataset_specs = tuple(datasets)
    if not dataset_specs:
        raise ValueError("at least one dataset is required")
    dataset_ids = [item[0] for item in dataset_specs]
    if len(set(dataset_ids)) != len(dataset_ids):
        raise ValueError("dataset IDs must be unique")
    for dataset_id, _ in dataset_specs:
        if not isinstance(dataset_id, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", dataset_id):
            raise ValueError(f"invalid dataset ID: {dataset_id!r}")

    pwms = _validate_unique_list(pwm_values, "pwm_values")
    counts = _validate_unique_list(fan_counts, "fan_counts")
    multipliers = _validate_unique_list(resistance_multipliers, "resistance_multipliers")

    if any(not isinstance(value, int) or isinstance(value, bool) or not 0 <= value <= 100 for value in pwms):
        raise ValueError("pwm_values must contain integers in 0..100")
    if any(not isinstance(value, int) or isinstance(value, bool) or value < 1 for value in counts):
        raise ValueError("fan_counts must contain positive integers")
    if any(not isinstance(value, (int, float)) or isinstance(value, bool)
           or not math.isfinite(value) or value <= 0 for value in multipliers):
        raise ValueError("resistance_multipliers must be finite and positive")
    if baseline_pwm not in pwms:
        raise ValueError("baseline_pwm must be included in pwm_values")
    if baseline_fan_count not in counts:
        raise ValueError("baseline_fan_count must be included in fan_counts")
    if not any(math.isclose(float(value), 1.0, rel_tol=0.0, abs_tol=1e-12) for value in multipliers):
        raise ValueError("resistance_multipliers must include 1.0")
    for name, value in (
        ("system_pressure_mmh2o", system_pressure_mmh2o),
        ("system_reference_flow_cfm", system_reference_flow_cfm),
    ):
        if not math.isfinite(value) or value <= 0:
            raise ValueError(f"{name} must be finite and positive")

    base_k = system_pressure_mmh2o / (system_reference_flow_cfm ** 2)
    results: list[dict[str, Any]] = []
    dataset_reports: list[dict[str, Any]] = []
    status_counts = {
        "unique_intersection": 0,
        "multiple_intersections": 0,
        "no_positive_intersection": 0,
        "coincident_segment": 0,
        "solver_error": 0,
    }

    for dataset_id, raw_path_value in dataset_specs:
        raw_path = Path(raw_path_value)
        raw_bytes = raw_path.read_bytes()
        curves = load_measured_fan_curves(raw_path, pwms)
        with raw_path.open("r", encoding="utf-8-sig", newline="") as handle:
            source_record_count = sum(1 for _ in csv.DictReader(handle))
        dataset_scenarios: list[dict[str, Any]] = []

        for pwm in pwms:
            curve = curves[pwm]
            rpm_min, rpm_max = curve.rpm_range
            for fan_count in counts:
                for multiplier in multipliers:
                    reference_pressure = system_pressure_mmh2o * float(multiplier)
                    scenario: dict[str, Any] = {
                        "dataset_id": dataset_id,
                        "pwm_percent": pwm,
                        "fan_count_parallel": fan_count,
                        "system_resistance_multiplier": float(multiplier),
                        "system_reference_pressure_mmh2o": reference_pressure,
                        "system_reference_flow_cfm": system_reference_flow_cfm,
                        "system_resistance_k_mmh2o_per_cfm2": base_k * float(multiplier),
                        "measured_curve_rpm_range": [rpm_min, rpm_max],
                    }
                    try:
                        solved = solve_measured_operating_points(
                            curve,
                            fan_count,
                            system_pressure_mmh2o=reference_pressure,
                            system_reference_flow_cfm=system_reference_flow_cfm,
                        )
                    except (ArithmeticError, RuntimeError, ValueError) as exc:
                        scenario.update({
                            "status": "solver_error",
                            "mathematical_intersection_count": 0,
                            "roots": [],
                            "error": str(exc),
                        })
                    else:
                        scenario.update(solved)
                    status_counts[scenario["status"]] += 1
                    dataset_scenarios.append(scenario)

        baseline_scenario = next(
            (
                item for item in dataset_scenarios
                if item["pwm_percent"] == baseline_pwm
                and item["fan_count_parallel"] == baseline_fan_count
                and math.isclose(
                    item["system_resistance_multiplier"], 1.0,
                    rel_tol=0.0, abs_tol=1e-12,
                )
            ),
            None,
        )
        baseline_root = (
            baseline_scenario
            if baseline_scenario is not None
            and baseline_scenario["status"] == "unique_intersection"
            and len(baseline_scenario["roots"]) == 1
            else None
        )
        for scenario in dataset_scenarios:
            scenario["baseline_comparison"] = _comparison(scenario, baseline_root)
        dataset_status_counts = {key: 0 for key in status_counts}
        for item in dataset_scenarios:
            dataset_status_counts[item["status"]] += 1
        dataset_reports.append({
            "dataset_id": dataset_id,
            "source_path": str(raw_path),
            "source_sha256": hashlib.sha256(raw_bytes).hexdigest(),
            "source_measurement_record_count": source_record_count,
            "selected_measurement_record_count": sum(len(curve.points) for curve in curves.values()),
            "selected_pwm_settings": list(pwms),
            "pwm_curve_diagnostics": [
                {
                    "pwm_percent": pwm,
                    "measurement_points": len(curves[pwm].points),
                    "rpm_min": curves[pwm].rpm_range[0],
                    "rpm_max": curves[pwm].rpm_range[1],
                    "maximum_adjacent_pressure_increase_mmaq": curves[pwm].max_adjacent_pressure_increase_mmaq,
                    "flow_domain_cfm": [curves[pwm].min_flow_cfm, curves[pwm].max_flow_cfm],
                }
                for pwm in pwms
            ],
            "scenario_status_counts": dataset_status_counts,
            "baseline": {
                "pwm_percent": baseline_pwm,
                "fan_count_parallel": baseline_fan_count,
                "resistance_multiplier": 1.0,
                "status": baseline_scenario["status"] if baseline_scenario else "missing",
                "unique_root": baseline_scenario["roots"][0] if baseline_root else None,
                "relative_comparisons_available": baseline_root is not None,
            },
        })
        results.extend(dataset_scenarios)

    return {
        "report_version": "1.0",
        "analysis": "measured_fan_parametric_system_resistance_sensitivity",
        "interpretation": (
            "Conditional deterministic screening across raw measured fan curves and caller-selected "
            "hypothetical quadratic system-resistance scenarios. This is not an MI50 system measurement."
        ),
        "inputs": {
            "datasets": [
                {"dataset_id": dataset_id, "path": str(path)}
                for dataset_id, path in dataset_specs
            ],
            "pwm_settings_percent": list(pwms),
            "fan_counts_parallel": list(counts),
            "system_resistance_multipliers": [float(value) for value in multipliers],
            "base_quadratic_reference": {
                "pressure_mmh2o": system_pressure_mmh2o,
                "flow_cfm": system_reference_flow_cfm,
                "resistance_k_mmh2o_per_cfm2": base_k,
                "classification": "hypothetical_screening_reference",
            },
            "baseline_definition": {
                "pwm_percent": baseline_pwm,
                "fan_count_parallel": baseline_fan_count,
                "resistance_multiplier": 1.0,
                "scope": "one independent baseline per measured fan dataset",
            },
            "fan_speed_treatment": "actual point-level RPM from each measured PWM table; no affinity-law scaling",
            "pressure_basis_note": "mathematical comparison assumes compatible fan/system static-pressure reference conventions; compatibility with a specific MI50 fixture is not established",
        },
        "run": {
            "dataset_count": len(dataset_specs),
            "scenario_count": len(results),
            "status_counts": status_counts,
            "relative_comparison_rule": "available only when both scenario and that dataset baseline have exactly one isolated mathematical intersection",
        },
        "datasets": dataset_reports,
        "global_limitations": [
            "the quadratic reference and every resistance multiplier are caller-selected hypothetical screening inputs, not measured MI50 resistance",
            "relative changes are conditional on the selected baseline and are not uncertainty intervals or confidence intervals",
            "raw fan measurements are retained in source order; signed values and pressure reversals are not repaired",
            "the solver reports every positive mathematical intersection in the common measured flow domain; multiple roots are not assumed to be distinct stable physical states",
            "fan counts assume identical fans with equal flow sharing; electrical array current and power remain per-fan telemetry multiplied by fan count estimates",
            "no affinity-law RPM scaling, separate shroud-loss coefficient, CFD, thermal network, or component-temperature prediction is included",
            "the intersection assumes compatible static-pressure measurement bases and reference planes; the Cybenetics report label alone does not establish compatibility with a future MI50 fixture",
            "no measurement uncertainty distribution, covariance model, or M2 uncertainty sidecar is inferred",
        ],
        "scenarios": results,
    }


def _parse_int_list(value: str, label: str, minimum: int, maximum: int) -> list[int]:
    try:
        items = [int(item.strip()) for item in value.split(",") if item.strip()]
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"{label} must be a comma-separated integer list") from exc
    if not items or len(set(items)) != len(items):
        raise argparse.ArgumentTypeError(f"{label} must be non-empty and contain no duplicates")
    if any(item < minimum or item > maximum for item in items):
        raise argparse.ArgumentTypeError(f"{label} values must be in {minimum}..{maximum}")
    return items


def _parse_float_list(value: str) -> list[float]:
    try:
        items = [float(item.strip()) for item in value.split(",") if item.strip()]
    except ValueError as exc:
        raise argparse.ArgumentTypeError("--system-resistance-multipliers must be a comma-separated number list") from exc
    if not items or len(set(items)) != len(items):
        raise argparse.ArgumentTypeError("--system-resistance-multipliers must be non-empty and contain no duplicates")
    if any(not math.isfinite(item) or item <= 0 for item in items):
        raise argparse.ArgumentTypeError("--system-resistance-multipliers must be finite and positive")
    if not any(math.isclose(item, 1.0, rel_tol=0.0, abs_tol=1e-12) for item in items):
        raise argparse.ArgumentTypeError("--system-resistance-multipliers must include 1.0")
    return items


def _parse_dataset(value: str) -> tuple[str, str]:
    if "=" not in value:
        raise argparse.ArgumentTypeError("--dataset must use ID=PATH")
    dataset_id, path = value.split("=", 1)
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", dataset_id) or not path.strip():
        raise argparse.ArgumentTypeError("--dataset must use a valid ID=PATH pair")
    return dataset_id, path


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Sweep measured fan datasets across explicit hypothetical system-resistance scenarios."
    )
    parser.add_argument(
        "--dataset", action="append", required=True, type=_parse_dataset,
        metavar="ID=PATH", help="measured fan CSV; repeat once per dataset",
    )
    parser.add_argument(
        "--pwms", required=True,
        type=lambda value: _parse_int_list(value, "--pwms", 0, 100),
        help="actual measured PWM settings shared by every selected dataset",
    )
    parser.add_argument(
        "--fan-counts", required=True,
        type=lambda value: _parse_int_list(value, "--fan-counts", 1, 4),
        help="identical parallel fan counts to evaluate (1..4)",
    )
    parser.add_argument(
        "--system-resistance-multipliers", required=True, type=_parse_float_list,
        help="explicit positive multipliers for the hypothetical quadratic reference; must include 1.0",
    )
    parser.add_argument(
        "--system-pressure-mmh2o", required=True, type=float,
        help="base hypothetical quadratic reference pressure",
    )
    parser.add_argument(
        "--system-reference-flow-cfm", required=True, type=float,
        help="flow at which the base hypothetical reference pressure applies",
    )
    parser.add_argument("--baseline-pwm", type=int, default=100)
    parser.add_argument("--baseline-fan-count", type=int, default=2)
    parser.add_argument("--output", help="JSON report path; repository outputs must be under results/")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        report = run_measured_resistance_sweep(
            args.dataset,
            pwm_values=args.pwms,
            fan_counts=args.fan_counts,
            resistance_multipliers=args.system_resistance_multipliers,
            system_pressure_mmh2o=args.system_pressure_mmh2o,
            system_reference_flow_cfm=args.system_reference_flow_cfm,
            baseline_pwm=args.baseline_pwm,
            baseline_fan_count=args.baseline_fan_count,
        )
        rendered = json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n"
        if args.output:
            protected_inputs = [path for _, path in args.dataset]
            protected_inputs.append(Path(__file__))
            output_path = _resolve_safe_output_path(
                args.output,
                repo_root=REPOSITORY_ROOT,
                input_paths=protected_inputs,
            )
            _atomic_write_text(output_path, rendered)
        else:
            sys.stdout.write(rendered)
        return 0
    except (OSError, ValueError, RuntimeError, ArithmeticError) as exc:
        parser.error(str(exc))
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
