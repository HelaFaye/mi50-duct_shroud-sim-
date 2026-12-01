import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createMeasuredFanCurve, solveMeasuredOperatingPoints } from '../js/measured_fan_solver.js';
import { systemCurve } from '../js/solver.js';
const root=resolve(dirname(fileURLToPath(import.meta.url)),'../..');
const input=JSON.parse(readFileSync(0,'utf8'));
const results=input.cases.map(item=>{
 const curve=createMeasuredFanCurve({pwm_percent:item.curve.pwm_percent,points:item.curve.points,source:item.id});
 const options=item.system.type==='table'
  ? {systemCurve:systemCurve(item.system.points,item.id)}
  : {systemPressureMmH2O:item.system.pressure_mmh2o,systemReferenceFlowCfm:item.system.reference_flow_cfm};
 return solveMeasuredOperatingPoints(curve,item.fan_count,options);
});
process.stdout.write(JSON.stringify(results));
