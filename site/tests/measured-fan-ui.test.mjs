import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import test from 'node:test';
const root=resolve(dirname(fileURLToPath(import.meta.url)),'../..');
const html=readFileSync(resolve(root,'site/index.html'),'utf8');
const app=readFileSync(resolve(root,'site/js/app.js'),'utf8');
const data=readFileSync(resolve(root,'site/js/measured_fan_data.js'),'utf8');
const chart=readFileSync(resolve(root,'site/js/chart.js'),'utf8');
test('measured fan controls use a separate raw-data solver path',()=>{
 assert.match(html,/id="sim-measured-pwm-row" hidden/);
 assert.match(html,/id="sim-measured-pwm"/);
 assert.match(html,/id="sim-blade-count"/);
 assert.match(app,/loadMeasuredFanCurve/);
 assert.match(app,/solveMeasuredOperatingPoints/);
 assert.match(app,/currentFanIsMeasured/);
 assert.match(app,/Measured-curve v1 does not include the separate shroud-loss coefficient/);
 assert.match(app,/coincident_segment/);
 assert.match(app,/renderMeasuredSimulation/);
 assert.match(app,/bladePassPitch/);
 assert.match(app,/source_sha256/);
 assert.match(data,/export const MEASURED_FANS/);
});
test('pressure–flow chart includes signed measurements and multiple intersections',()=>{
 assert.match(chart,/Math\.min\(0,\.\.\.allPressure\)/);
 assert.match(chart,/points=null/);
 assert.match(chart,/op-point/);
});
