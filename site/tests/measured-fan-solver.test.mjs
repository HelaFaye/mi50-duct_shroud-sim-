import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import test from 'node:test';
import { loadMeasuredFanCurve, createMeasuredFanCurve, solveMeasuredOperatingPoints } from '../js/measured_fan_solver.js';
import { MEASURED_FANS } from '../js/measured_fan_data.js';
const root=resolve(dirname(fileURLToPath(import.meta.url)),'../..');
const fixture=JSON.parse(readFileSync(resolve(root,'tests/fixtures/measured_fan_solver_v1.json'),'utf8'));
function system(points){
 return {points,maxFlow:points.at(-1)[0],pressureAt(flow){
  if(!Number.isFinite(flow)||flow<points[0][0]-1e-10||flow>points.at(-1)[0]+1e-10)throw new RangeError('system flow extrapolation is disabled');
  const q=Math.min(Math.max(flow,points[0][0]),points.at(-1)[0]);
  for(let i=0;i<points.length-1;i++){const [q0,p0]=points[i],[q1,p1]=points[i+1];if(q<=q1)return p0+(q-q0)/(q1-q0)*(p1-p0);}
  return points.at(-1)[1];
 }};
}
function solve(item){
 const fan=createMeasuredFanCurve({pwm_percent:item.curve.pwm_percent,points:item.curve.points,source:item.id});
 const options=item.system.type==='table'?{systemCurve:system(item.system.points)}:{systemPressureMmH2O:item.system.pressure_mmh2o,systemReferenceFlowCfm:item.system.reference_flow_cfm};
 return solveMeasuredOperatingPoints(fan,item.fan_count,options);
}
test('measured solver reports each root and preserves pressure-reversal topology',()=>{
 const results=Object.fromEntries(fixture.cases.map(item=>[item.id,solve(item)]));
 assert.equal(results['linear-quadratic-unique'].status,'unique_intersection');
 assert.equal(results['pressure-reversal-multiple'].status,'multiple_intersections');
 assert.equal(results['pressure-reversal-multiple'].roots.length,3);
 assert.equal(results['coincident-tabulated-segment'].status,'coincident_segment');
 assert.deepEqual(results['coincident-tabulated-segment'].coincident_segments_total_flow_cfm,[[20,100]]);
 assert.equal(results['signed-pressure-no-root'].status,'no_positive_intersection');
 assert.equal(results['short-system-domain'].common_flow_domain_cfm[1],40);
 assert.equal(results['short-system-domain'].status,'no_positive_intersection');
 assert.deepEqual(results['nonzero-minimum-flow-two-fans'].common_flow_domain_cfm,[10,30]);
 assert.equal(results['nonzero-minimum-flow-two-fans'].roots.length,1);
 assert.ok(Math.abs(results['nonzero-minimum-flow-two-fans'].roots[0].total_flow_cfm-25)<1e-10);
});
test('the four measured Noctua datasets load selected PWM tables without normalizing raw data',()=>{
 assert.equal(MEASURED_FANS.length,4);
 for(const dataset of MEASURED_FANS){
  const curve=loadMeasuredFanCurve(dataset,100);
  assert.equal(curve.points.length,8);
  assert.equal(curve.points[0].pointInSetting,1);
  assert.equal(curve.points.at(-1).pointInSetting,8);
  assert.ok(curve.points.every(point=>Number.isFinite(point.fanSpeedRpm)));
  assert.ok(curve.points.every(point=>Number.isFinite(point.currentA)&&Number.isFinite(point.powerW)));
  assert.match(dataset.sha256,/^[0-9a-f]{64}$/);
 }
 const a12=MEASURED_FANS.find(item=>item.id==='noctua_nf_a12x25_25FN4A');
 assert.throws(()=>loadMeasuredFanCurve(a12,10),/flow must be strictly increasing/);
 const a14=MEASURED_FANS.find(item=>item.id==='noctua_nf_a14x25_g2_25FN140A');
 const curve=loadMeasuredFanCurve(a14,100);
 assert.equal(curve.points[4].staticPressureMmaq,1.34);
 assert.equal(curve.points[7].staticPressureMmaq,-0.01);
});
test('measured interpolation is bounded and never repairs or extrapolates points',()=>{
 const curve=createMeasuredFanCurve(fixture.cases[0].curve);
 const interpolated=curve.interpolate(50);
 assert.equal(interpolated.static_pressure_mmaq,5);
 assert.equal(interpolated.fan_speed_rpm,1500);
 assert.throws(()=>curve.interpolate(-.01),/extrapolation is disabled/);
 assert.throws(()=>loadMeasuredFanCurve(MEASURED_FANS[0],11),/no PWM 11% setting/);
});
