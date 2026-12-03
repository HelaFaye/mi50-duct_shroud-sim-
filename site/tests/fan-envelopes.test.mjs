import test from 'node:test';
import assert from 'node:assert/strict';
import { DEFAULT_FAN_ENVELOPE_ID, FAN_ENVELOPES, getFanEnvelope } from '../js/fan_envelopes.js';

test('default P9 Max envelope preserves manufacturer drawing dimensions',()=>{
  const e=getFanEnvelope(DEFAULT_FAN_ENVELOPE_ID);
  assert.equal(e.id,'arctic_p9_max');
  assert.deepEqual([e.frame_width_mm,e.frame_height_mm,e.depth_mm],[92,92,25]);
  assert.deepEqual([e.mounting_hole_pitch_mm,e.mounting_hole_diameter_mm],[82.5,4.4]);
  assert.equal(e.evidence_class,'manufacturer_dimensioned_drawing');
  assert.equal(e.applicability,'series_drawing');
});
test('P8 Slim envelope preserves its 15 mm depth and 80 mm mount datums',()=>{
  const e=getFanEnvelope('arctic_p8_slim_pwm_pst');
  assert.deepEqual([e.frame_width_mm,e.frame_height_mm,e.depth_mm],[80,80,15]);
  assert.deepEqual([e.mounting_hole_pitch_mm,e.mounting_hole_diameter_mm],[71.5,4.4]);
  assert.match(e.source_url,/support\.arctic\.de/);
});
test('Delta product records preserve exact part-number envelopes and unknown mount datums',()=>{
  for(const [id,size] of [['delta_pfb0924dhep0',92],['delta_pfb0812uhe_f00',80],['delta_pfb0612uhe_f00',60]]){
    const e=getFanEnvelope(id);
    assert.deepEqual([e.frame_width_mm,e.frame_height_mm,e.depth_mm],[size,size,38]);
    assert.equal(e.applicability,'exact_part_number');
    assert.equal(e.mounting_hole_pitch_mm,null);
    assert.equal(e.mounting_hole_diameter_mm,null);
    assert.ok(e.reference_url.endsWith('.stp'));
  }
});
test('records have unique IDs, positive dimensions, and explicit HTTPS provenance',()=>{
  assert.equal(new Set(FAN_ENVELOPES.map(e=>e.id)).size,FAN_ENVELOPES.length);
  for(const e of FAN_ENVELOPES){
    assert.ok(e.frame_width_mm>0&&e.frame_height_mm>0&&e.depth_mm>0);
    assert.match(e.source_url,/^https:\/\//);
    assert.ok(e.source_note&&e.control_wiring&&e.evidence_class);
  }
});
test('unknown identifiers fail closed',()=>assert.equal(getFanEnvelope('not-a-fan'),null));
