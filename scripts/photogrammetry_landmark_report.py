#!/usr/bin/env python3
"""Scale and measure named landmarks picked from one MI50 photogrammetry model."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import sys
from pathlib import Path
from typing import Any

try:
    from .photogrammetry_scale_fit import Constraint, fit_scale
except ImportError:  # direct script invocation
    from photogrammetry_scale_fit import Constraint, fit_scale

ROLES = {"origin", "positive_x", "positive_y", "positive_z"}
METRICS = {"x", "y", "z", "xy", "xz", "yz", "3d"}
YES = {"yes", "true", "1", "independent", "verified"}


def read_rows(path: Path, required: set[str]) -> list[dict[str, str]]:
    try:
        with path.open(newline="", encoding="utf-8-sig") as handle:
            reader = csv.DictReader(handle)
            missing = required - set(reader.fieldnames or [])
            if missing:
                raise ValueError(f"{path}: missing columns {', '.join(sorted(missing))}")
            result = []
            for line, raw in enumerate(reader, 2):
                row = {k: (v or "").strip() for k, v in raw.items() if k is not None}
                if any(row.values()):
                    row["_line"] = str(line)
                    result.append(row)
            return result
    except OSError as exc:
        raise ValueError(f"cannot read {path}: {exc}") from exc


def read_cloudcompare_points(path: Path) -> dict[str, tuple[float, float, float]]:
    """Read CloudCompare's ASCII index,x,y,z point-list export."""
    result = {}
    try:
        with path.open(encoding="utf-8-sig") as handle:
            for line_no, line in enumerate(handle, 1):
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                fields = next(csv.reader([line])) if "," in line else line.split()
                if fields[0].strip().lower() in {"index", "point_index"}:
                    continue
                if len(fields) != 4:
                    raise ValueError(f"{path}: expected index,x,y,z at line {line_no}")
                index = fields[0].strip()
                try:
                    if int(index) < 0:
                        raise ValueError
                    xyz = tuple(float(v) for v in fields[1:])
                except ValueError as exc:
                    raise ValueError(f"{path}: invalid index/coordinate at line {line_no}") from exc
                if not all(math.isfinite(v) for v in xyz) or index in result:
                    raise ValueError(f"{path}: non-finite coordinate or duplicate index at line {line_no}")
                result[index] = xyz
    except OSError as exc:
        raise ValueError(f"cannot read {path}: {exc}") from exc
    if not result:
        raise ValueError(f"{path}: no point picks found")
    return result


def load_landmarks(path: Path, picked_path: Path | None = None) -> dict[str, dict[str, Any]]:
    required = {"feature_id", "feature_name", "component", "point_index", "x_model", "y_model", "z_model",
                "source_cloud", "datum_role", "source_photo_ids", "selection_method", "notes"}
    points = read_cloudcompare_points(picked_path) if picked_path else None
    result = {}
    for row in read_rows(path, required):
        fid, index = row["feature_id"], row["point_index"]
        if not fid or fid in result or not index.isdigit():
            raise ValueError(f"{path}: empty/duplicate feature_id or invalid point_index at line {row['_line']}")
        for key in ("feature_name", "component", "source_cloud", "source_photo_ids", "selection_method"):
            if not row[key]:
                raise ValueError(f"{path}: {key} is required at line {row['_line']}")
        role = row["datum_role"].lower()
        if role and role not in ROLES:
            raise ValueError(f"{path}: invalid datum_role {role!r} at line {row['_line']}")
        if points is not None:
            if index not in points:
                raise ValueError(f"{path}: point_index {index!r} is absent from CloudCompare export")
            xyz = points[index]
        else:
            try:
                xyz = tuple(float(row[k]) for k in ("x_model", "y_model", "z_model"))
            except ValueError as exc:
                raise ValueError(f"{path}: invalid coordinate at line {row['_line']}") from exc
            if not all(math.isfinite(v) for v in xyz):
                raise ValueError(f"{path}: non-finite coordinate at line {row['_line']}")
        result[fid] = {**row, "xyz": xyz, "datum_role": role}
    if not result:
        raise ValueError(f"{path}: no landmarks; a blank template is not measurement data")
    if len({item["source_cloud"] for item in result.values()}) != 1:
        raise ValueError(f"{path}: all landmarks must come from one source cloud/reconstruction")
    return result


def sub(a, b):
    return tuple(x - y for x, y in zip(a, b))


def dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def norm(a):
    return math.sqrt(dot(a, a))


def mul(a, f):
    return tuple(x * f for x in a)


def unit(a, name):
    length = norm(a)
    if not math.isfinite(length) or length <= 1e-12:
        raise ValueError(f"datum picks do not define {name}")
    return mul(a, 1 / length)


def cross(a, b):
    return (a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0])


def scale_references(path: Path, landmarks: dict[str, dict[str, Any]],
                     frame_axes: tuple[tuple[float, float, float], ...]):
    required = {"reference_id", "feature_a_id", "feature_b_id", "known_distance_mm", "uncertainty_mm",
                "axis_or_plane", "source_photo_ids", "independent_check", "notes"}
    refs, seen, pairs, axes, metrics = [], set(), set(), set(), set()
    for row in read_rows(path, required):
        rid, a, b = row["reference_id"], row["feature_a_id"], row["feature_b_id"]
        if not rid or rid in seen or a == b or a not in landmarks or b not in landmarks:
            raise ValueError(f"{path}: missing/duplicate reference ID or invalid landmark pair at line {row['_line']}")
        seen.add(rid)
        pair = frozenset((a, b))
        if pair in pairs:
            raise ValueError(f"{path}: duplicate scale reference pair {a}/{b}")
        pairs.add(pair)
        try:
            known, uncertainty = float(row["known_distance_mm"]), float(row["uncertainty_mm"])
        except ValueError as exc:
            raise ValueError(f"{path}: invalid distance/uncertainty for {rid}") from exc
        if not math.isfinite(known) or not math.isfinite(uncertainty) or min(known, uncertainty) <= 0:
            raise ValueError(f"{path}: reference {rid} requires positive finite distance and uncertainty")
        axis = row["axis_or_plane"].lower()
        independent = row["independent_check"].lower() in YES
        if not independent:
            raise ValueError(f"{path}: scale reference {rid} is not independently checked; do not use it to fit scale")
        if axis not in METRICS:
            raise ValueError(f"{path}: unsupported axis_or_plane {axis!r} in reference {rid}")

        # A reference labelled X, XY, etc. must be compared with that same
        # projection in the reconstructed card frame, not its 3D chord length.
        delta = sub(landmarks[b]["xyz"], landmarks[a]["xyz"])
        frame_delta = tuple(dot(delta, basis) for basis in frame_axes)
        projected_distance = {
            "x": abs(frame_delta[0]), "y": abs(frame_delta[1]), "z": abs(frame_delta[2]),
            "xy": math.hypot(frame_delta[0], frame_delta[1]),
            "xz": math.hypot(frame_delta[0], frame_delta[2]),
            "yz": math.hypot(frame_delta[1], frame_delta[2]),
            "3d": norm(frame_delta),
        }[axis]
        if projected_distance <= 0:
            raise ValueError(f"{path}: reference {rid} has zero reconstructed {axis} distance")
        metrics.add(axis)
        if axis in {"x", "y", "z"}:
            axes.add(axis)
        refs.append({**row, "model_distance": projected_distance,
                     "model_distance_3d": norm(delta), "known": known, "uncertainty": uncertainty,
                     "independent": independent, "projected_metric": axis})
    if len(refs) < 2 or len(metrics) < 2:
        raise ValueError(f"{path}: at least two independently checked scale references on different axes/planes are required")
    return refs, axes, metrics


def establish_frame(landmarks: dict[str, dict[str, Any]]):
    by_role = {role: [fid for fid, item in landmarks.items() if item["datum_role"] == role] for role in ROLES}
    if any(len(ids) != 1 for ids in by_role.values()):
        raise ValueError("exactly one origin, positive_x, positive_y, and positive_z datum landmark is required")
    o_id, x_id, y_id, z_id = (by_role[k][0] for k in ("origin", "positive_x", "positive_y", "positive_z"))
    o = landmarks[o_id]["xyz"]
    ex = unit(sub(landmarks[x_id]["xyz"], o), "+X")
    yr = sub(landmarks[y_id]["xyz"], o)
    ey = unit(sub(yr, mul(ex, dot(yr, ex))), "+Y orthogonal to +X")
    ez = unit(cross(ex, ey), "+Z")
    zvec = sub(landmarks[z_id]["xyz"], o)
    if dot(zvec, ez) <= max(1e-12, norm(zvec) * 1e-9):
        raise ValueError("positive_z datum is coplanar or opposite the right-handed +X/+Y normal")
    return o, (ex, ey, ez), {"origin_feature_id": o_id, "positive_x_feature_id": x_id,
        "positive_y_feature_id": y_id, "positive_z_feature_id": z_id, "handedness": "right-handed",
        "positive_x_definition": "toward selected positive_x datum",
        "positive_y_definition": "toward selected positive_y datum, orthogonalized against +X",
        "positive_z_definition": "+X cross +Y; confirmed by positive_z datum",
        "axes_in_reconstruction_coordinates": {"x": ex, "y": ey, "z": ez}}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def build_report(scale_path: Path, landmark_path: Path, dimension_path: Path,
                 source_cloud_path: Path, model_unit: str = "model unit",
                 picked_path: Path | None = None) -> dict[str, Any]:
    landmarks = load_landmarks(landmark_path, picked_path)
    if not source_cloud_path.is_file():
        raise ValueError(f"source cloud does not exist or is not a file: {source_cloud_path}")
    expected_cloud = source_cloud_path.resolve()
    recorded_clouds = {Path(item["source_cloud"]).expanduser().resolve() for item in landmarks.values()}
    if recorded_clouds != {expected_cloud}:
        raise ValueError("landmark source_cloud paths must all match --source-cloud exactly")
    origin, frame_axes, frame_info = establish_frame(landmarks)
    refs, axes, reference_metrics = scale_references(scale_path, landmarks, frame_axes)
    constraints = [Constraint(r["reference_id"], r["model_distance"], r["known"], r["uncertainty"]) for r in refs]
    factor, residuals, weighted_rms, max_percent = fit_scale(constraints)
    coordinates, output_landmarks = {}, []
    for fid, item in landmarks.items():
        rel = sub(item["xyz"], origin)
        xyz = tuple(dot(rel, axis) * factor for axis in frame_axes)
        coordinates[fid] = xyz
        output_landmarks.append({"feature_id": fid, "feature_name": item["feature_name"], "component": item["component"],
            "point_index": item["point_index"], "reconstruction_xyz": item["xyz"],
            "coordinate_mm": dict(zip(("x", "y", "z"), xyz)), "source_cloud": item["source_cloud"],
            "datum_role": item["datum_role"] or None, "source_photo_ids": item["source_photo_ids"],
            "selection_method": item["selection_method"], "notes": item["notes"]})

    required = {"dimension_id", "dimension_name", "feature_a_id", "feature_b_id", "component", "axis_or_plane", "notes"}
    dimension_rows, dimension_ids = [], set()
    for row in read_rows(dimension_path, required):
        did, a, b, metric = row["dimension_id"], row["feature_a_id"], row["feature_b_id"], row["axis_or_plane"].lower()
        if not did or did in dimension_ids or a == b or a not in coordinates or b not in coordinates or metric not in METRICS:
            raise ValueError(f"{dimension_path}: duplicate dimension ID, invalid feature pair, or metric at line {row['_line']}")
        dimension_ids.add(did)
        delta = sub(coordinates[b], coordinates[a])
        needed = set(metric) if metric != "3d" else {"x", "y", "z"}
        value = {"x": abs(delta[0]), "y": abs(delta[1]), "z": abs(delta[2]),
                 "xy": math.hypot(delta[0], delta[1]), "xz": math.hypot(delta[0], delta[2]),
                 "yz": math.hypot(delta[1], delta[2]), "3d": norm(delta)}[metric]
        dimension_rows.append({"dimension_id": did, "dimension_name": row["dimension_name"], "component": row["component"],
            "feature_a_id": a, "feature_b_id": b, "axis_or_plane": metric,
            "delta_mm": dict(zip(("x", "y", "z"), delta)), "distance_mm": value,
            "euclidean_3d_distance_mm": norm(delta), "declared_independent_reference_axes": sorted(needed & axes),
            "reference_axis_coverage_complete": needed.issubset(axes), "notes": row["notes"]})
    if not dimension_rows:
        raise ValueError(f"{dimension_path}: no dimension pairs supplied")

    ref_output = []
    for r, fit in zip(refs, residuals):
        ref_output.append({"reference_id": r["reference_id"], "feature_a_id": r["feature_a_id"],
            "feature_b_id": r["feature_b_id"], "model_distance_projected": r["model_distance"],
            "model_distance_3d": r["model_distance_3d"], "projected_metric": r["projected_metric"],
            "known_distance_mm": r["known"], "uncertainty_mm": r["uncertainty"],
            "axis_or_plane": r["axis_or_plane"], "independent_check": r["independent"],
            "residual_mm": fit["residual_mm"], "residual_percent": fit["residual_percent"], "notes": r["notes"]})
    inputs = {"scale_constraints_csv": scale_path, "landmarks_csv": landmark_path,
              "dimension_pairs_csv": dimension_path, "source_cloud": source_cloud_path}
    if picked_path:
        inputs["cloudcompare_picks"] = picked_path
    return {"schema_version": 1, "result_status": "reconstruction_derived_unvalidated",
        "interpretation": "Derived from manually picked reconstruction points and a uniform scale fit. Point-picking and reconstruction uncertainty are not quantified; physically verify fit-critical dimensions.",
        "scale": {"model_unit": model_unit, "mm_per_model_unit": factor, "reference_count": len(refs),
            "declared_independent_reference_axes": sorted(axes),
            "declared_independent_reference_metrics": sorted(reference_metrics),
            "all_three_axes_have_declared_independent_references": {"x", "y", "z"}.issubset(axes),
            "weighted_rms_scale_residual_mm": weighted_rms, "maximum_absolute_scale_residual_percent": max_percent,
            "references": ref_output}, "coordinate_frame": frame_info,
        "inputs": {name: {"path": str(path), "sha256": sha256(path)} for name, path in inputs.items()},
        "landmarks": output_landmarks, "dimensions": dimension_rows,
        "limitations": ["One uniform scale is assumed; anisotropic distortion is not corrected.",
            "Datum quality and coordinate-picking uncertainty are not estimated.",
            "Reference-axis coverage is based on operator declarations in the CSV, not an automatic direction check.",
            "A dimension's reference_axis_coverage_complete flag must be true before relying on all its axes.",
            "Reflective, occluded, repeated, or sub-resolution details require direct physical metrology.",
            "This report is not manufacturing CAD, a fluid mesh, CFD input, or a thermal result."]}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scale-constraints", required=True, type=Path)
    parser.add_argument("--landmarks", required=True, type=Path)
    parser.add_argument("--dimensions", required=True, type=Path)
    parser.add_argument("--source-cloud", required=True, type=Path,
                        help="exact dense cloud used for all landmark picks; recorded and SHA-256 hashed")
    parser.add_argument("--picked-points", type=Path, help="CloudCompare ASCII point list: index,x,y,z")
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--model-unit", default="model unit")
    args = parser.parse_args(argv)
    try:
        report = build_report(args.scale_constraints, args.landmarks, args.dimensions,
                              args.source_cloud, args.model_unit, args.picked_points)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(f"Wrote {args.output}; scale={report['scale']['mm_per_model_unit']:.9g} mm/{args.model_unit}; "
          f"landmarks={len(report['landmarks'])}; dimensions={len(report['dimensions'])}")
    print("Status: reconstruction_derived_unvalidated (physical checks still required)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
