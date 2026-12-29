// Prints the complete parameter set for given overrides, with the browser mesh's
// volume and bounds. Used by tests/test_freecad_shroud.py to feed the same
// parameters to cad/freecad/shroud.py.
import { buildShroudMesh, checkWatertight, meshVolume } from '../js/geometry.js';
import { defaultParameters, validateParameters } from '../js/params.js';

let input = '';
process.stdin.setEncoding('utf8');
for await (const chunk of process.stdin) input += chunk;
const { overrides } = JSON.parse(input);
const params = { ...defaultParameters(), ...overrides };
const mesh = buildShroudMesh(params);
process.stdout.write(JSON.stringify({
  params,
  volume_mm3: meshVolume(mesh.positions),
  bounds: mesh.bounds,
  watertight: checkWatertight(mesh.positions),
  errors: validateParameters(params).errors,
}));
