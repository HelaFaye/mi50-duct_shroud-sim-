# FreeCAD shroud model (plan M5.1, FC-1)

`shroud.py` rebuilds the browser editor's shroud as a FreeCAD B-rep solid, for STEP
export and the assembly fit checks of M5.2. The editor (`site/js/geometry.js`) stays the
parametric source, and the OpenSCAD export (`site/js/scad.js`) stays beside this model.

```sh
# FreeCAD's Python (pinned: FreeCAD 26.3 from conda-forge)
micromamba create -n freecad -c conda-forge --override-channels freecad=26.3
FC="$(micromamba run -n freecad python -c 'import sys; print(sys.executable)')"

# a complete parameter set: the editor's preset file, or from the browser code
echo '{"overrides": {"fan_count": 2, "fan_size_mm": 60}}' | node site/tests/export_mesh.mjs \
  | python3 -c 'import json, sys; json.dump(json.load(sys.stdin)["params"], open("params.json", "w"))'

"$FC" cad/freecad/shroud.py --params params.json --step shroud.step --stl shroud.stl --report
```

- **Holes.** True circles by default. `--polygonal` uses the browser mesh's 64-sided throats
  and 16-sided screw holes, for volume comparison.
- **Checks** (`tests/test_freecad_shroud.py`, CI job `freecad-geometry`):
  - On six valid parameter sets (fan sizes 40 to 120 mm, one to four fans, both row
    directions, offset outlets), the polygonal solid's volume matches the browser mesh
    within 0.1% and its bounds within 0.001 mm. Locally the largest volume difference was
    3.3e-5 relative.
  - The true-circle solid differs from the polygonal one by exactly the
    circle-minus-polygon area times the plate thickness.
  - The STEP file reads back as one valid solid of the same volume.
- **Outputs** (`.FCStd`, STEP, STL) are build outputs, not committed sources.
- **Material.** The shroud is to be printed in Siraya Tech Blu resin (decided 2026-12-29).
  Its heat deflection temperature and its dielectric properties are open inputs, not
  modelled here.
- **FreeCAD import quirk.** Importing FreeCAD removes the importing module's other module
  names from its globals (all but `sys` and `os`, seen with 26.3). The script therefore
  imports FreeCAD first.

The volumes are derived values for these parameters, not measurements of a printed part.
The cooler inlet height default (100 mm) is still an unmeasured placeholder.
