#!/usr/bin/env python3
"""MI50 fan shroud as a FreeCAD solid, from the browser editor's parameters (plan M5.1, FC-1).

The browser editor (site/js/geometry.js) is the parametric source; this script rebuilds
the same shroud as a B-rep solid for STEP export and fit checks. It sits beside the
OpenSCAD export (site/js/scad.js), which stays. Both are checked against the browser
mesh in tests/test_freecad_shroud.py and tests/test_site_parity.py.

Construction, in the editor's frame (x = airflow, u = along the fan row, v = across it):
a fan plate slab; a ruled loft from the plate's outline to the outlet's outer outline;
a straight sleeve; minus the inner loft, the sleeve bore and the fan throats and screw
holes. Every wall section is the convex hull of two parallel rectangles, which is
exactly a ruled loft between them. The fan row then maps u, v onto the card's height
and thickness (y, z).

Holes are true circles by default (for manufacturing). --polygonal uses the browser
mesh's polygons instead (64-sided throats, 16-sided screw holes), so the volume can be
compared with the mesh.

usage (FreeCAD's Python, for example the conda-forge freecad package):
    python cad/freecad/shroud.py --params params.json [--polygonal]
        [--step out.step] [--stl out.stl] [--report]

params.json is a complete parameter set, as the editor's preset file or
site/tests/export_mesh.mjs writes it. --report prints the solid's volume and bounds as
JSON. Generated .FCStd, STEP and STL files are build outputs, not committed sources.
"""
from __future__ import annotations

import os
import sys

# conda-forge installs FreeCAD's modules in <prefix>/lib.
sys.path.append(os.path.join(sys.prefix, "lib"))

# FreeCAD first: importing it removes the importing module's other module names
# from its globals (all but sys and os, seen with FreeCAD 26.3 from conda-forge),
# so everything else is imported after it.
import FreeCAD  # noqa: E402
import Part  # noqa: E402

import argparse  # noqa: E402
import json  # noqa: E402
import math  # noqa: E402

V = FreeCAD.Vector

# site/js/geometry.js
FAN_SCREW_SPACING_MM = {40: 32, 60: 50, 80: 71.5, 92: 82.5, 120: 105, 140: 124.5}
MIN_WEB_MM = 0.5
THROAT_SIDES = 64      # THROAT_SEGMENTS_PER_OCTANT (8) x 8 octants
HOLE_SIDES = 16        # HOLE_SEGMENTS_PER_HALF (8) x 2
EPS = 1e-9

REQUIRED = (
    "fan_size_mm", "fan_count", "fan_row_axis", "fan_throat_diameter_mm",
    "screw_hole_diameter_mm", "plate_thickness_mm", "wall_thickness_mm",
    "duct_length_mm", "sleeve_length_mm", "cooler_height_mm", "cooler_thickness_mm",
    "fit_clearance_mm", "outlet_offset_y_mm", "outlet_offset_z_mm",
)


def dimensions(p: dict) -> dict:
    """The same derived dimensions as geometry.js deriveDimensions()."""
    missing = [k for k in REQUIRED if k not in p]
    if missing:
        raise ValueError(f"parameters missing: {', '.join(missing)}")
    S = p["fan_size_mm"]
    if S not in FAN_SCREW_SPACING_MM:
        raise ValueError(f"unsupported fan size {S}")
    t = p["wall_thickness_mm"]
    along_height = p["fan_row_axis"] != "thickness"
    throat = p["fan_throat_diameter_mm"] if p["fan_throat_diameter_mm"] > 0 else S - 2 * t - 2 * MIN_WEB_MM
    out_y = p["cooler_height_mm"] + 2 * p["fit_clearance_mm"]
    out_z = p["cooler_thickness_mm"] + 2 * p["fit_clearance_mm"]
    return {
        "S": S, "t": t, "n": int(p["fan_count"]), "along_height": along_height,
        "throat_r": throat / 2, "hole_r": p["screw_hole_diameter_mm"] / 2,
        "hole_offset": FAN_SCREW_SPACING_MM[S] / 2,
        "array_u": p["fan_count"] * S, "array_v": S,
        "out_u": out_y if along_height else out_z,
        "out_v": out_z if along_height else out_y,
        "off_u": p["outlet_offset_y_mm"] if along_height else p["outlet_offset_z_mm"],
        "off_v": p["outlet_offset_z_mm"] if along_height else p["outlet_offset_y_mm"],
        "x_plate": p["plate_thickness_mm"],
        "x_outlet": p["plate_thickness_mm"] + p["duct_length_mm"],
        "x_end": p["plate_thickness_mm"] + p["duct_length_mm"] + p["sleeve_length_mm"],
    }


def build_shroud(params: dict, polygonal: bool = False) -> Part.Shape:
    d = dimensions(params)

    def at(x: float, u: float, w: float) -> FreeCAD.Vector:
        # (x, u, v) -> (x, y, z): the fan row runs along the card height or thickness
        return V(x, u, w) if d["along_height"] else V(x, w, u)

    def rect(x: float, wu: float, wv: float, cu: float = 0.0, cv: float = 0.0) -> Part.Wire:
        pts = [at(x, cu - wu / 2, cv - wv / 2), at(x, cu + wu / 2, cv - wv / 2),
               at(x, cu + wu / 2, cv + wv / 2), at(x, cu - wu / 2, cv + wv / 2)]
        return Part.makePolygon(pts + [pts[0]])

    def prism(x0: float, x1: float, wu: float, wv: float, cu: float = 0.0, cv: float = 0.0) -> Part.Shape:
        return Part.Face(rect(x0, wu, wv, cu, cv)).extrude(V(x1 - x0, 0, 0))

    def loft(x0: float, a: tuple, x1: float, b: tuple) -> Part.Shape:
        return Part.makeLoft([rect(x0, *a), rect(x1, *b)], True, True)

    def hole(cu: float, cv: float, r: float, sides: int) -> Part.Shape:
        x0, length = -1.0, d["x_plate"] + 2.0
        if polygonal:
            # vertices at angle 0 and every 360/sides degrees, as the mesh and OpenSCAD $fn
            pts = [at(x0, cu + r * math.cos(2 * math.pi * k / sides), cv + r * math.sin(2 * math.pi * k / sides))
                   for k in range(sides)]
            return Part.Face(Part.makePolygon(pts + [pts[0]])).extrude(V(length, 0, 0))
        return Part.makeCylinder(r, length, at(x0, cu, cv), V(1, 0, 0))

    t, xp, xo, xe = d["t"], d["x_plate"], d["x_outlet"], d["x_end"]
    au, av, ou, ov, fu, fv = d["array_u"], d["array_v"], d["out_u"], d["out_v"], d["off_u"], d["off_v"]

    solid = prism(0.0, xp, au, av)
    solid = solid.fuse(loft(xp, (au, av), xo, (ou + 2 * t, ov + 2 * t, fu, fv)))
    solid = solid.fuse(prism(xo, xe, ou + 2 * t, ov + 2 * t, fu, fv))
    cavity = loft(xp, (au - 2 * t, av - 2 * t), xo, (ou, ov, fu, fv))
    cavity = cavity.fuse(prism(xo - EPS, xe + 1.0, ou, ov, fu, fv))
    for i in range(d["n"]):
        cu = -au / 2 + d["S"] / 2 + i * d["S"]
        cavity = cavity.fuse(hole(cu, 0.0, d["throat_r"], THROAT_SIDES))
        for su in (-1, 1):
            for sv in (-1, 1):
                cavity = cavity.fuse(hole(cu + su * d["hole_offset"], sv * d["hole_offset"],
                                          d["hole_r"], HOLE_SIDES))
    shape = solid.cut(cavity).removeSplitter()
    solids = shape.Solids
    if len(solids) != 1 or not shape.isValid():
        raise RuntimeError(f"expected one valid solid, got {len(solids)} (valid={shape.isValid()})")
    return solids[0]


def report(shape: Part.Shape) -> dict:
    b = shape.BoundBox
    return {"volume_mm3": shape.Volume,
            "bounds": {"min": [b.XMin, b.YMin, b.ZMin], "max": [b.XMax, b.YMax, b.ZMax]},
            "freecad": ".".join(FreeCAD.Version()[:3])}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--params", required=True, help="complete parameter set (JSON)")
    parser.add_argument("--polygonal", action="store_true",
                        help="holes as the browser mesh's polygons, for volume parity")
    parser.add_argument("--step", help="write a STEP file")
    parser.add_argument("--stl", help="write an STL file")
    parser.add_argument("--stl-deviation", type=float, default=0.01,
                        help="STL linear deflection in mm (default 0.01)")
    parser.add_argument("--report", action="store_true", help="print volume and bounds as JSON")
    args = parser.parse_args()
    with open(args.params, encoding="utf-8") as handle:
        params = json.load(handle)
    params = params.get("params", params)   # an editor preset nests them
    shape = build_shroud(params, polygonal=args.polygonal)
    if args.step:
        shape.exportStep(args.step)
    if args.stl:
        import Mesh  # noqa: E402
        import MeshPart  # noqa: E402
        mesh = MeshPart.meshFromShape(Shape=shape, LinearDeflection=args.stl_deviation,
                                      AngularDeflection=math.radians(5), Relative=False)
        Mesh.Mesh(mesh).write(args.stl)
    if args.report:
        print(json.dumps(report(shape)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
