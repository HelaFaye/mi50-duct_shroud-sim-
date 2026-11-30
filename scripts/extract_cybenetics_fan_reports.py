#!/usr/bin/env python3
"""Extract Section E P-Q tables from Cybenetics fan test reports (PDF).

Reports are not redistributed. Download them and run:

    python3 scripts/extract_cybenetics_fan_reports.py --source-dir DIR

DIR must contain ``<report_id>.pdf`` files (for example ``25FN4A.pdf``). The
script needs ``pdftotext`` (poppler-utils), and refuses any PDF whose SHA-256
differs from the pinned value.

Each detailed table row is written verbatim to the long-form schema used by
analysis/measured_fan_operating_point.py. Rows are not sorted, smoothed,
clipped or filtered. Every speed setting is cross-checked against the
report's own Section E summary (max airflow, max pressure, RPM range, max
power) so a parsing error cannot pass silently.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "data" / "fan_curves"

REPORTS = {
    "25FN4A": {
        "model": "Noctua NF-A12x25",
        "url": "https://www.cybenetics.com/evaluations/fans/4/pdf/",
        "sha256": "0593d71733e319532ff3be9a0f6b64eef9de9578f3bf346a8a14708f7bddaba6",
        "output": "noctua_nf_a12x25_cybenetics_25FN4A_raw.csv",
    },
    "25FN125A": {
        "model": "Noctua NF-A12x25 High Speed Edition",
        "url": "https://www.cybenetics.com/evaluations/fans/125/pdf/",
        "sha256": "94547bb39cb30eb6a07c5bd777654eb742806891d1340379bcb148cac9732692",
        "output": "noctua_nf_a12x25_hs_cybenetics_25FN125A_raw.csv",
    },
    "25FN195A": {
        "model": "Noctua NF-A12x25 G2",
        "url": "https://www.cybenetics.com/evaluations/fans/195/pdf/",
        "sha256": "3d24671afe09528a050271d1c0f3b448669a613892178cc9828c0396f1ec940c",
        "output": "noctua_nf_a12x25_g2_cybenetics_25FN195A_raw.csv",
    },
}

HEADER = ["source_row_index", "pwm_percent", "point_in_setting", "flow_cfm",
          "static_pressure_mmaq", "fan_speed_rpm", "current_a", "power_w"]
_NUM = r"-?\d+(?:\.\d+)?"
_ROW = re.compile(rf"({_NUM})\s+({_NUM})\s+(\d+)\s+(\d\.\d{{3}})\s+(\d+\.\d{{2}})\s*$")
_SUMMARY = re.compile(rf"^\s*(?:.*?\s)?(\d+)%\s+({_NUM})\s+({_NUM})\s+(\d+)\s*-\s*(\d+)\s+(\d+\.\d{{2}})\s*$")


def parse_section_e(text: str) -> tuple[dict[int, dict], dict[int, list[tuple[str, ...]]]]:
    """Return (summary by PWM, detailed rows by PWM) from pdftotext -layout output."""
    try:
        section = text[text.index("SECTION E"):text.index("SECTION F")]
    except ValueError as exc:
        raise ValueError("report text lacks SECTION E/F markers") from exc
    summary: dict[int, dict] = {}
    tables: dict[int, list[tuple[str, ...]]] = {}
    current = None
    for line in section.splitlines():
        heading = re.search(r"PQ Chart (\d+)%", line)
        if heading:
            current = int(heading.group(1))
            if current in tables:
                raise ValueError(f"duplicate table for {current}%")
            tables[current] = []
            continue
        match = _SUMMARY.match(line)
        if match:
            summary[int(match.group(1))] = {
                "max_flow": match.group(2), "max_pressure": match.group(3),
                "rpm": (int(match.group(4)), int(match.group(5))), "max_power": match.group(6),
            }
            continue
        row = _ROW.search(line)
        if row and current is not None:
            tables[current].append(row.groups())
    return summary, tables


def cross_check(summary: dict[int, dict], tables: dict[int, list[tuple[str, ...]]]) -> None:
    if not tables or sorted(summary) != sorted(tables):
        raise ValueError(f"summary settings {sorted(summary)} != table settings {sorted(tables)}")
    for pwm, rows in tables.items():
        s = summary[pwm]
        if len(rows) < 2:
            raise ValueError(f"{pwm}%: fewer than two rows parsed")
        flows = [float(r[0]) for r in rows]
        pressures = [float(r[1]) for r in rows]
        rpms = [int(r[2]) for r in rows]
        powers = [float(r[4]) for r in rows]
        checks = {
            "max airflow": max(flows) == float(s["max_flow"]),
            "max pressure": max(pressures) == float(s["max_pressure"]),
            "rpm range": (min(rpms), max(rpms)) == s["rpm"],
            "max power": max(powers) == float(s["max_power"]),
        }
        failed = [name for name, ok in checks.items() if not ok]
        if failed:
            raise ValueError(f"{pwm}%: parsed rows disagree with the report summary on {failed}")


def render(tables: dict[int, list[tuple[str, ...]]]) -> bytes:
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(HEADER)
    index = 0
    for pwm in sorted(tables):
        for point, (flow, pressure, rpm, current, power) in enumerate(tables[pwm], start=1):
            index += 1
            writer.writerow([index, pwm, point, flow, pressure, rpm, current, power])
    return stream.getvalue().encode("utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--source-dir", type=Path, required=True)
    args = parser.parse_args(argv)
    status = 0
    for report_id, spec in REPORTS.items():
        pdf = args.source_dir / f"{report_id}.pdf"
        if not pdf.is_file():
            print(f"skip {report_id}: {pdf} not found")
            status = 2
            continue
        digest = hashlib.sha256(pdf.read_bytes()).hexdigest()
        if digest != spec["sha256"]:
            print(f"ERROR {report_id}: PDF SHA-256 {digest} != pinned {spec['sha256']}", file=sys.stderr)
            status = 2
            continue
        text = subprocess.run(["pdftotext", "-layout", str(pdf), "-"], check=True,
                              capture_output=True, text=True).stdout
        if spec["model"] not in text or report_id not in text:
            print(f"ERROR {report_id}: model or report ID not found in PDF text", file=sys.stderr)
            status = 2
            continue
        summary, tables = parse_section_e(text)
        cross_check(summary, tables)
        data = render(tables)
        (OUT_DIR / spec["output"]).write_bytes(data)
        print(f"{report_id} {spec['model']}: {sum(map(len, tables.values()))} rows, "
              f"settings {sorted(tables)}; CSV SHA-256 {hashlib.sha256(data).hexdigest()}")
    return status


if __name__ == "__main__":
    raise SystemExit(main())
