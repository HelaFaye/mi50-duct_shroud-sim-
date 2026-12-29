"""The FreeCAD shroud model (cad/freecad/shroud.py, plan M5.1) against the browser mesh.

* With --polygonal (the mesh's 64-sided throats and 16-sided screw holes) the FreeCAD
  solid has the browser mesh's volume within 0.1 % and its bounds, on valid parameter
  sets covering fan sizes, counts, both row directions and outlet offsets.
* With true circles (the default, for manufacturing) it differs from the polygonal
  solid by exactly the circle-minus-polygon area times the plate thickness.
* Its STEP export reads back as one valid solid of the same volume.

FreeCAD's Python is found from $FREECAD_PYTHON, or next to `freecadcmd` on PATH. Tests
skip without it or without Node.js. The volumes are derived values for these
parameters, not measurements of a printed part.
"""

from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NODE = shutil.which("node")
SCRIPT = ROOT / "cad" / "freecad" / "shroud.py"


def _freecad_python() -> str | None:
    explicit = os.environ.get("FREECAD_PYTHON")
    if explicit:
        return explicit
    freecadcmd = shutil.which("freecadcmd")
    if freecadcmd:
        candidate = Path(freecadcmd).resolve().parent / "python"
        if candidate.exists():
            return str(candidate)
    return None


FREECAD_PYTHON = _freecad_python()

# Valid parameter sets (the editor's validation must accept each).
CASES = (
    {},
    {"fan_count": 2, "fan_size_mm": 60, "outlet_offset_y_mm": 6, "outlet_offset_z_mm": -2},
    {"fan_size_mm": 120, "cooler_height_mm": 110},
    {"fan_count": 4, "fan_size_mm": 40, "wall_thickness_mm": 1.2, "screw_hole_diameter_mm": 3.4},
    {"fan_count": 2, "fan_size_mm": 60, "fan_row_axis": "thickness", "outlet_offset_z_mm": 4},
    {"fan_count": 2, "fan_size_mm": 80, "fan_row_axis": "thickness",
     "wall_thickness_mm": 1.2, "screw_hole_diameter_mm": 3.4},
)


def _browser(overrides: dict) -> dict:
    completed = subprocess.run(
        [NODE, str(ROOT / "site" / "tests" / "export_mesh.mjs")],
        input=json.dumps({"overrides": overrides}), capture_output=True, text=True,
        cwd=ROOT, timeout=60, check=True,
    )
    return json.loads(completed.stdout)


def _freecad(params: dict, tmp: Path, *extra: str) -> dict:
    params_path = tmp / "params.json"
    params_path.write_text(json.dumps(params), encoding="utf-8")
    completed = subprocess.run(
        [FREECAD_PYTHON, str(SCRIPT), "--params", str(params_path), "--report", *extra],
        capture_output=True, text=True, cwd=ROOT, timeout=300, check=True,
    )
    return json.loads(completed.stdout.strip().splitlines()[-1])


def _polygon_area(sides: int, radius: float) -> float:
    return sides / 2 * radius * radius * math.sin(2 * math.pi / sides)


@unittest.skipUnless(NODE and FREECAD_PYTHON, "Node.js and FreeCAD's Python are both required")
class FreecadShroudTests(unittest.TestCase):
    def test_polygonal_solid_matches_the_browser_mesh(self):
        for overrides in CASES:
            with self.subTest(overrides=overrides), tempfile.TemporaryDirectory() as tmp:
                browser = _browser(overrides)
                self.assertEqual(browser["errors"], [], "case must be valid in the editor")
                self.assertTrue(browser["watertight"]["closed"])
                solid = _freecad(browser["params"], Path(tmp), "--polygonal")
                self.assertTrue(
                    math.isclose(solid["volume_mm3"], browser["volume_mm3"], rel_tol=1e-3),
                    f"{solid['volume_mm3']} vs {browser['volume_mm3']}",
                )
                for got, want in zip(solid["bounds"]["min"] + solid["bounds"]["max"],
                                     browser["bounds"]["min"] + browser["bounds"]["max"]):
                    self.assertAlmostEqual(got, want, places=3)

    def test_true_circles_remove_exactly_the_circle_minus_polygon_area(self):
        browser = _browser(CASES[1])
        p = browser["params"]
        with tempfile.TemporaryDirectory() as tmp:
            polygonal = _freecad(p, Path(tmp), "--polygonal")["volume_mm3"]
            circular = _freecad(p, Path(tmp))["volume_mm3"]
        size, wall = p["fan_size_mm"], p["wall_thickness_mm"]
        throat = p["fan_throat_diameter_mm"] if p["fan_throat_diameter_mm"] > 0 else size - 2 * wall - 1.0
        rt, rh = throat / 2, p["screw_hole_diameter_mm"] / 2
        expected = p["plate_thickness_mm"] * p["fan_count"] * (
            (math.pi * rt * rt - _polygon_area(64, rt)) + 4 * (math.pi * rh * rh - _polygon_area(16, rh)))
        self.assertTrue(math.isclose(polygonal - circular, expected, rel_tol=1e-7),
                        f"{polygonal - circular} vs {expected}")

    def test_step_export_reads_back_as_the_same_solid(self):
        browser = _browser(CASES[0])
        with tempfile.TemporaryDirectory() as tmp:
            step = Path(tmp) / "shroud.step"
            solid = _freecad(browser["params"], Path(tmp), "--step", str(step))
            check = (
                "import sys, os, json\n"
                "sys.path.append(os.path.join(sys.prefix, 'lib'))\n"
                "import FreeCAD, Part\n"
                "import json\n"
                f"s = Part.read({str(step)!r})\n"
                "print(json.dumps({'volume': s.Volume, 'solids': len(s.Solids), 'valid': s.isValid()}))\n"
            )
            read = json.loads(subprocess.run([FREECAD_PYTHON, "-c", check], capture_output=True,
                                             text=True, timeout=120, check=True).stdout.strip().splitlines()[-1])
        self.assertEqual(read["solids"], 1)
        self.assertTrue(read["valid"])
        self.assertTrue(math.isclose(read["volume"], solid["volume_mm3"], rel_tol=1e-9))


if __name__ == "__main__":
    unittest.main()
