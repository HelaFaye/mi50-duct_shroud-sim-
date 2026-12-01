#!/usr/bin/env python3
"""Generate site/js/fan_data.js from the repository's validated fan datasets.

The browser editor cannot read files outside site/, so the solver-ready fan
curves and the P9 Max electrical table are embedded as a generated ES module.
Each entry records its source path and SHA-256 so the embedded data stays
traceable. Curves are loaded through the same validators the Python solvers
use; nothing is smoothed, rescaled, or repaired.

    python3 scripts/build_site_data.py          # write the module
    python3 scripts/build_site_data.py --check  # fail if it is out of date
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from analysis.fan_electrical import load_fan_electrical_dataset  # noqa: E402
from analysis.fan_operating_point import FanCurve  # noqa: E402

OUTPUT = ROOT / "site" / "js" / "fan_data.js"
MEASURED_OUTPUT = ROOT / "site" / "js" / "measured_fan_data.js"

FANS = [
    {
        "id": "arctic_p9_max_mfr",
        "label": "ARCTIC P9 Max @ 4300 RPM (manufacturer CFD table)",
        "frame_mm": 92,
        "rpm": 4300,
        "path": "data/fan_curves/arctic_p9_max_4300rpm_manufacturer_cfd.csv",
        "provenance": "Manufacturer CFD workbook table; no published pointwise uncertainty. See docs/ARCTIC_P9_MAX_CURVE_PROVENANCE.md.",
        "electrical": {"path": "data/fan_curves/arctic_p9_max_pwm_electrical.csv", "voltage_v": 12.0},
    },
    {
        "id": "arctic_p9_max_digitized",
        "label": "ARCTIC P9 Max @ 4300 RPM (historical chart digitization)",
        "frame_mm": 92,
        "rpm": 4300,
        "path": "data/fan_curves/arctic_p9_max_4300rpm_digitized.csv",
        "provenance": "Approximate manual digitization of the published chart; kept for comparison.",
        "electrical": {"path": "data/fan_curves/arctic_p9_max_pwm_electrical.csv", "voltage_v": 12.0},
    },
    {
        "id": "arctic_p8_max_mfr",
        "label": "ARCTIC P8 Max @ 3000 RPM (manufacturer CFD table)",
        "frame_mm": 80,
        "rpm": 3000,
        "path": "data/fan_curves/arctic_p8_max_3000rpm_manufacturer_cfd.csv",
        "provenance": "Manufacturer CFD workbook; one exact duplicate row removed. See docs/ARCTIC_CFD_WORKBOOK_PROVENANCE.md.",
        "electrical": None,
    },
    {
        "id": "arctic_p12_max_mfr",
        "label": "ARCTIC P12 Max @ 3300 RPM (manufacturer CFD table)",
        "frame_mm": 120,
        "rpm": 3300,
        "path": "data/fan_curves/arctic_p12_max_3300rpm_manufacturer_cfd.csv",
        "provenance": "Manufacturer CFD workbook; terminal 0.02 mmH2O set to 0. Differs from ARCTIC's own P12 Max chart. See docs/ARCTIC_CFD_WORKBOOK_PROVENANCE.md.",
        "electrical": None,
    },
    {
        "id": "arctic_p14_max_mfr",
        "label": "ARCTIC P14 Max @ 2800 RPM (manufacturer CFD table)",
        "frame_mm": 140,
        "rpm": 2800,
        "path": "data/fan_curves/arctic_p14_max_2800rpm_manufacturer_cfd.csv",
        "provenance": "Manufacturer CFD workbook, unmodified. See docs/ARCTIC_CFD_WORKBOOK_PROVENANCE.md.",
        "electrical": None,
    },
    {
        "id": "noctua_nf_a14_1500",
        "label": "Noctua NF-A14 PWM @ 1500 RPM (manufacturer)",
        "frame_mm": 140,
        "rpm": 1500,
        "path": "data/fan_curves/noctua_nf_a14_pwm_1500rpm_manufacturer.csv",
        "provenance": "Manufacturer five-point curve converted from m³/h. See docs/NOCTUA_FAN_DATA_PROVENANCE.md.",
        "electrical": None,
    },
]



MEASURED_FAN_DATASETS = [
    {
        "id": "noctua_nf_a12x25_25FN4A",
        "label": "Noctua NF-A12x25 (Cybenetics 25FN4A)",
        "model": "NF-A12x25",
        "frame_mm": 120,
        "report_id": "25FN4A",
        "report_issue_date": "2023-04-27",
        "source": "data/fan_curves/noctua_nf_a12x25_cybenetics_25FN4A_raw.csv",
        "report_url": "https://www.cybenetics.com/evaluations/fans/4/pdf/",
        "provenance": "Cybenetics Section E raw measurements; 10 PWM settings × 8 points. The 10% setting is stalled with repeated flow coordinates and remains intact; it cannot be interpolated.",
    },
    {
        "id": "noctua_nf_a12x25_hs_25FN125A",
        "label": "Noctua NF-A12x25 High Speed Edition (Cybenetics 25FN125A)",
        "model": "NF-A12x25 HS",
        "frame_mm": 120,
        "report_id": "25FN125A",
        "report_issue_date": "2024-08-02",
        "source": "data/fan_curves/noctua_nf_a12x25_hs_cybenetics_25FN125A_raw.csv",
        "report_url": "https://www.cybenetics.com/evaluations/fans/125/pdf/",
        "provenance": "Cybenetics Section E raw measurements; 10 PWM settings × 8 points. Signed terminal pressures and point-level RPM/current/power are preserved.",
    },
    {
        "id": "noctua_nf_a12x25_g2_25FN195A",
        "label": "Noctua NF-A12x25 G2 (Cybenetics 25FN195A)",
        "model": "NF-A12x25 G2",
        "frame_mm": 120,
        "report_id": "25FN195A",
        "report_issue_date": "2025-07-29",
        "source": "data/fan_curves/noctua_nf_a12x25_g2_cybenetics_25FN195A_raw.csv",
        "report_url": "https://www.cybenetics.com/evaluations/fans/195/pdf/",
        "provenance": "Cybenetics Section E raw measurements; 10 PWM settings × 8 points. The 80% PWM pressure reversal (1.14 → 1.22 mmAq) is retained without smoothing.",
    },
    {
        "id": "noctua_nf_a14x25_g2_25FN140A",
        "label": "Noctua NF-A14x25 G2 (Cybenetics 25FN140A)",
        "model": "NF-A14x25 G2",
        "frame_mm": 140,
        "report_id": "25FN140A",
        "report_issue_date": "2024-10-15",
        "source": "data/fan_curves/noctua_nf_a14x25_g2_cybenetics_25FN140A_raw.csv",
        "report_url": "https://www.cybenetics.com/evaluations/fans/140/pdf/",
        "provenance": "Cybenetics Section E raw measurements; 9 PWM settings × 8 points. Pressure reversals and signed terminal values are retained without smoothing.",
    },
]


def build_measured() -> str:
    datasets = []
    required = [
        "source_row_index", "pwm_percent", "point_in_setting", "flow_cfm",
        "static_pressure_mmaq", "fan_speed_rpm", "current_a", "power_w",
    ]
    integer_fields = {"source_row_index", "pwm_percent", "point_in_setting"}
    for spec in MEASURED_FAN_DATASETS:
        path = ROOT / spec["source"]
        raw = path.read_bytes()
        with path.open("r", newline="", encoding="utf-8-sig") as handle:
            reader = csv.DictReader(handle)
            if reader.fieldnames != required:
                raise ValueError(f"{path}: unexpected measured CSV columns")
            points = []
            for expected_index, row in enumerate(reader, start=1):
                point = {
                    "source_row_index": int(row["source_row_index"]),
                    "pwm_percent": int(row["pwm_percent"]),
                    "point_in_setting": int(row["point_in_setting"]),
                    "flow_cfm": float(row["flow_cfm"]),
                    "static_pressure_mmaq": float(row["static_pressure_mmaq"]),
                    "fan_speed_rpm": float(row["fan_speed_rpm"]),
                    "current_a": float(row["current_a"]),
                    "power_w": float(row["power_w"]),
                }
                if point["source_row_index"] != expected_index:
                    raise ValueError(f"{path}: source row order is not sequential")
                if not 0 <= point["pwm_percent"] <= 100 or point["point_in_setting"] < 1:
                    raise ValueError(f"{path}: invalid PWM or point index")
                if not all(math.isfinite(point[key]) for key in (
                    "flow_cfm", "static_pressure_mmaq", "fan_speed_rpm", "current_a", "power_w"
                )):
                    raise ValueError(f"{path}: non-finite measured coordinate")
                if point["flow_cfm"] < 0 or point["fan_speed_rpm"] <= 0 or point["current_a"] < 0 or point["power_w"] < 0:
                    raise ValueError(f"{path}: invalid measured flow, RPM, current, or power")
                points.append(point)
        by_pwm = {}
        for point in points:
            by_pwm.setdefault(point["pwm_percent"], []).append(point)
        for pwm, setting in by_pwm.items():
            if [point["point_in_setting"] for point in setting] != list(range(1, len(setting) + 1)):
                raise ValueError(f"{path}: PWM {pwm}% point numbering/order is invalid")
        datasets.append({
            **spec,
            "sha256": hashlib.sha256(raw).hexdigest(),
            "source_row_count": len(points),
            "pwm_settings": sorted(by_pwm),
            "points": points,
        })
    body = json.dumps(datasets, indent=2, sort_keys=True, allow_nan=False)
    return (
        "// GENERATED by scripts/build_site_data.py — do not edit by hand.\n"
        "// Raw Cybenetics measurements are retained; selected-PWM interpolation checks happen in the browser solver.\n"
        f"export const MEASURED_FANS = {body};\n"
    )




def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build() -> str:
    fans = []
    for spec in FANS:
        path = ROOT / spec["path"]
        curve = FanCurve.from_csv(path)
        entry = {
            "id": spec["id"],
            "label": spec["label"],
            "frame_mm": spec["frame_mm"],
            "rpm": spec["rpm"],
            "source": spec["path"],
            "sha256": _sha256(path),
            "provenance": spec["provenance"],
            "points": [[flow, pressure] for flow, pressure in curve.points],
            "electrical": None,
        }
        if spec["electrical"]:
            epath = ROOT / spec["electrical"]["path"]
            dataset = load_fan_electrical_dataset(epath)
            table = dataset.curves[spec["electrical"]["voltage_v"]]
            entry["electrical"] = {
                "source": spec["electrical"]["path"],
                "sha256": dataset.source_sha256,
                "voltage_v": spec["electrical"]["voltage_v"],
                "points": [
                    {"rpm": p.fan_speed_rpm, "current_a": p.current_a, "power_w": p.power_w}
                    for p in table.points
                ],
            }
        fans.append(entry)
    body = json.dumps(fans, indent=2, sort_keys=True, allow_nan=False)
    return (
        "// GENERATED by scripts/build_site_data.py — do not edit by hand.\n"
        "// Regenerate after changing any source CSV listed below.\n"
        f"export const FANS = {body};\n"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="exit 1 if the generated file is stale")
    args = parser.parse_args(argv)
    content = build()
    measured_content = build_measured()
    if args.check:
        current = OUTPUT.read_text(encoding="utf-8") if OUTPUT.exists() else ""
        measured_current = MEASURED_OUTPUT.read_text(encoding="utf-8") if MEASURED_OUTPUT.exists() else ""
        expected_json = json.loads(measured_content.split("=", 1)[1].strip().rstrip(";"))
        actual_json = json.loads(measured_current.split("=", 1)[1].strip().rstrip(";")) if measured_current else None
        if current != content or actual_json != expected_json:
            print("generated browser fan data is out of date; run scripts/build_site_data.py", file=sys.stderr)
            return 1
        return 0
    OUTPUT.write_text(content, encoding="utf-8")
    MEASURED_OUTPUT.write_text(measured_content, encoding="utf-8")
    print(f"wrote {OUTPUT.relative_to(ROOT)} and {MEASURED_OUTPUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
