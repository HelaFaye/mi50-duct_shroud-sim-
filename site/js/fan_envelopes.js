// Source-backed external fan envelopes for the browser's contextual 3D preview.
// These records are separate from aerodynamic curves and shroud parameters.
// No impeller, hub, motor, bearing, airflow passage, or printable fan geometry is defined.
export const DEFAULT_FAN_ENVELOPE_ID = 'arctic_p9_max';
export const FAN_ENVELOPES = Object.freeze([
  Object.freeze({
    id:'arctic_p9_max',manufacturer:'ARCTIC',model:'P9 Max',
    frame_width_mm:92,frame_height_mm:92,depth_mm:25,
    mounting_hole_pitch_mm:82.5,mounting_hole_diameter_mm:4.4,
    evidence_class:'manufacturer_dimensioned_drawing',applicability:'series_drawing',
    source_label:'ARCTIC P9 Series 2D drawing (2024-09-06)',
    source_url:'https://support.arctic.de/products/p9-max/techdocs/2D%20Drawing%2C%20P9%20Series%20%282024-09-06%29.pdf',
    reference_url:'https://support.arctic.de/en/p9-max/docs',
    source_note:'The P9 Max support page lists this P9 Series drawing. Confirm exact revision and product applicability before treating it as a manufacturing drawing.',
    control_wiring:'4-wire PWM + tach',
  }),
  Object.freeze({
    id:'arctic_p8_slim_pwm_pst',manufacturer:'ARCTIC',model:'P8 Slim PWM PST',
    frame_width_mm:80,frame_height_mm:80,depth_mm:15,
    mounting_hole_pitch_mm:71.5,mounting_hole_diameter_mm:4.4,
    evidence_class:'manufacturer_product_dimensioned_drawing',applicability:'product_specific',
    source_label:'ARCTIC P8 Slim PWM PST 2D drawing (2024-05-28)',
    source_url:'https://support.arctic.de/products/p8-slim-pwm-pst/techdocs/20240528_ARCTIC_Tech-Doc_P8-Slim-PWM-PST.pdf',
    reference_url:'https://support.arctic.de/products/p8-slim-pwm-pst/techdocs/20240620_ARCTIC_Tech-Doc_80mm_Fan_Mounting_Hole_Drawing.pdf',
    source_note:'Frame size, thickness, hole pitch, and hole diameter are explicitly dimensioned in ARCTIC drawings.',
    control_wiring:'4-wire PWM with PST daisy-chain',
  }),
  Object.freeze({
    id:'delta_pfb0924dhep0',manufacturer:'Delta',model:'PFB0924DHEP0',
    frame_width_mm:92,frame_height_mm:92,depth_mm:38,
    mounting_hole_pitch_mm:null,mounting_hole_diameter_mm:null,
    evidence_class:'manufacturer_product_specification',applicability:'exact_part_number',
    source_label:'Delta PFB0924DHEP0 product page',
    source_url:'https://www.delta-fan.com/pfb0924dhep0.html',
    reference_url:'https://www.delta-fan.com/Download/3D/PFB0924DHEP0.stp',
    source_note:'Published 92 × 92 × 38 mm external size. STEP is linked but not imported; mounting coordinates are not represented here.',
    control_wiring:'4 leads; PWM + tach',
  }),
  Object.freeze({
    id:'delta_pfb0812uhe_f00',manufacturer:'Delta',model:'PFB0812UHE-F00',
    frame_width_mm:80,frame_height_mm:80,depth_mm:38,
    mounting_hole_pitch_mm:null,mounting_hole_diameter_mm:null,
    evidence_class:'manufacturer_product_specification',applicability:'exact_part_number',
    source_label:'Delta PFB0812UHE-F00 product page',
    source_url:'https://www.delta-fan.com/products/dc-axial-fans/pfb0812uhe-f00.html',
    reference_url:'https://www.delta-fan.com/Download/3D/PFB0812UHE-F00.stp',
    source_note:'Published 80 × 80 × 38 mm external size. Mounting coordinates are not included in this envelope record.',
    control_wiring:'3 leads with tach; not a 4-wire PWM substitute',
  }),
  Object.freeze({
    id:'delta_pfb0612uhe_f00',manufacturer:'Delta',model:'PFB0612UHE-F00',
    frame_width_mm:60,frame_height_mm:60,depth_mm:38,
    mounting_hole_pitch_mm:null,mounting_hole_diameter_mm:null,
    evidence_class:'manufacturer_product_specification',applicability:'exact_part_number',
    source_label:'Delta PFB0612UHE-F00 product page',
    source_url:'https://www.delta-fan.com/products/dc-axial-fans/pfb0612uhe-f00.html',
    reference_url:'https://www.delta-fan.com/Download/3D/PFB0612UHE-F00.stp',
    source_note:'Published 60 × 60 × 38 mm external size. Mounting coordinates are not included in this envelope record.',
    control_wiring:'3 leads with tach; not a 4-wire PWM substitute',
  }),
]);
export function getFanEnvelope(id) {
  return FAN_ENVELOPES.find((envelope)=>envelope.id===id)||null;
}
