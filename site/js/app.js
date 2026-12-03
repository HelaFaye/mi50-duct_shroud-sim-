// MI50 shroud editor: wires parameters, geometry, simulation, and exports.
import { FAN_SCREW_SPACING_MM, buildShroudMesh, meshVolume, toBinarySTL } from './geometry.js';
import { DEFAULT_FAN_ENVELOPE_ID, FAN_ENVELOPES, getFanEnvelope } from './fan_envelopes.js';
import {
  GROUPS, PARAMETERS, defaultParameters, normalizeParameters, validateParameters,
} from './params.js';
import { generateScad } from './scad.js';
import { FANS } from './fan_data.js';
import { MEASURED_FANS } from './measured_fan_data.js';
import { loadMeasuredFanCurve, solveMeasuredOperatingPoints } from './measured_fan_solver.js';
import { runMeasuredFanSensitivitySweep, summarizeMeasuredFanSensitivity } from './measured_fan_sensitivity.js';
import { selectMeasuredFanResponse } from './measured_fan_response.js';
import { drawMeasuredFanResponseChart } from './measured_fan_response_chart.js';
import {
  CFM_TO_M3_S, acousticBudget, affinityScale, fanCurve, interpolateElectrical, sampleCurves,
  solveOperatingPoint, systemCurve,
} from './solver.js';
import { drawPQChart } from './chart.js';

const FAN_CATALOG = [...FANS, ...MEASURED_FANS.map((fan) => ({...fan,curve_type:'measured'}))];
const STORAGE_KEY = 'mi50-shroud-editor-v1';
const $ = (id) => document.getElementById(id);

const DEFAULT_SIM = {
  fan_id: FANS[0].id, rpm_mode: 'rated', rpm: FANS[0].rpm, system_mode: 'quadratic',
  ref_pressure_mmh2o: 2, ref_flow_cfm: 50, table_text: '', duct_k: 0, measured_pwm_percent: 100,
  heat_load_w: 300, density_kg_m3: 1.204, cp_j_kg_k: 1006,
};

const state = { params: defaultParameters(), sim: { ...DEFAULT_SIM }, fanEnvelopeId: DEFAULT_FAN_ENVELOPE_ID, mesh: null, validation: null, simResult: null };
let viewer = null;
let lastSensitivityReport = null;

// ------------------------------------------------------------ persistence

function encodeState() {
  const json = JSON.stringify({ params: state.params, sim: state.sim, fanEnvelopeId: state.fanEnvelopeId });
  return btoa(unescape(encodeURIComponent(json))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}

function decodeState(text) {
  const b64 = text.replace(/-/g, '+').replace(/_/g, '/');
  return JSON.parse(decodeURIComponent(escape(atob(b64))));
}

function applyLoaded(data) {
  if (!data || typeof data !== 'object') return;
  state.params = normalizeParameters(data.params || data);
  state.fanEnvelopeId = getFanEnvelope(data.fanEnvelopeId)?.id || DEFAULT_FAN_ENVELOPE_ID;
  const sim = { ...DEFAULT_SIM };
  for (const [k, v] of Object.entries(data.sim || {})) {
    if (!(k in DEFAULT_SIM)) continue;
    sim[k] = typeof DEFAULT_SIM[k] === 'number' ? (Number.isFinite(Number(v)) ? Number(v) : DEFAULT_SIM[k]) : String(v);
  }
  if (!FAN_CATALOG.some((f) => f.id === sim.fan_id)) sim.fan_id = DEFAULT_SIM.fan_id;
  state.sim = sim;
}

function save() {
  try { localStorage.setItem(STORAGE_KEY, JSON.stringify({ params: state.params, sim: state.sim })); } catch { /* storage unavailable */ }
}

function loadInitial() {
  try {
    if (location.hash.length > 1) { applyLoaded(decodeState(location.hash.slice(1))); return; }
  } catch { /* ignore malformed link */ }
  try {
    const stored = localStorage.getItem(STORAGE_KEY);
    if (stored) applyLoaded(JSON.parse(stored));
  } catch { /* storage unavailable */ }
}

function download(name, data, type) {
  const blob = data instanceof Blob ? data : new Blob([data], { type });
  const url = URL.createObjectURL(blob);
  const a = Object.assign(document.createElement('a'), { href: url, download: name });
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

// --------------------------------------------------------------- controls

function bindFanEnvelopeControl() {
  const select = $('fan-envelope');
  select.replaceChildren(...FAN_ENVELOPES.map((e) => new Option(
    `${e.manufacturer} ${e.model} — ${e.frame_width_mm} × ${e.frame_height_mm} × ${e.depth_mm} mm`, e.id,
  )));
  select.value = state.fanEnvelopeId;
  select.addEventListener('change', () => {
    state.fanEnvelopeId = getFanEnvelope(select.value)?.id || DEFAULT_FAN_ENVELOPE_ID;
    update();
  });
}

function renderFanEnvelopeNote() {
  const e = getFanEnvelope(state.fanEnvelopeId) || getFanEnvelope(DEFAULT_FAN_ENVELOPE_ID);
  const hole = Number.isFinite(e.mounting_hole_pitch_mm)
    ? `${e.mounting_hole_pitch_mm} mm pitch, Ø${e.mounting_hole_diameter_mm} mm holes`
    : 'mounting-hole coordinates not represented';
  const note = $('fan-envelope-note');
  note.replaceChildren(
    document.createTextNode(`${e.source_note} Published envelope: ${e.frame_width_mm} × ${e.frame_height_mm} × ${e.depth_mm} mm; ${hole}. ${e.control_wiring}. Preview only: no rotor, hub, motor, or airflow geometry. Source: `),
    Object.assign(document.createElement('a'), {href:e.source_url,target:'_blank',rel:'noopener',textContent:e.source_label}),
  );
  if (e.reference_url) note.append(
    document.createTextNode(' · '),
    Object.assign(document.createElement('a'), {
      href:e.reference_url,target:'_blank',rel:'noopener',
      textContent:e.reference_url.endsWith('.stp')?'manufacturer STEP download':'mounting drawing / product documentation',
    }),
  );
}

function fanEnvelopeWarnings() {
  const e = getFanEnvelope(state.fanEnvelopeId);
  if (!e) return [];
  const warnings = [];
  if (e.frame_width_mm !== state.params.fan_size_mm || e.frame_height_mm !== state.params.fan_size_mm) {
    warnings.push(`Selected ${e.manufacturer} ${e.model} frame (${e.frame_width_mm} × ${e.frame_height_mm} mm) does not match the ${state.params.fan_size_mm} mm shroud fan-cell setting; check the actual interface.`);
  }
  if (Number.isFinite(e.mounting_hole_pitch_mm)) {
    const shroudPitch = FAN_SCREW_SPACING_MM[state.params.fan_size_mm];
    if (Math.abs(e.mounting_hole_pitch_mm - shroudPitch) > 1e-9) {
      warnings.push(`Fan mounting pitch (${e.mounting_hole_pitch_mm} mm) differs from shroud hole pitch (${shroudPitch} mm).`);
    }
    if (Number.isFinite(e.mounting_hole_diameter_mm) &&
        Math.abs(e.mounting_hole_diameter_mm - state.params.screw_hole_diameter_mm) > 1e-9) {
      warnings.push(`Fan mounting-hole diameter (Ø${e.mounting_hole_diameter_mm} mm) differs from shroud hole diameter (Ø${state.params.screw_hole_diameter_mm} mm).`);
    }
  } else {
    warnings.push(`No mounting-hole dimensions are included for ${e.manufacturer} ${e.model}; screw alignment is unverified.`);
  }
  return warnings;
}

function buildControls() {
  const form = $('controls');
  form.replaceChildren();
  for (const group of GROUPS) {
    const fs = document.createElement('fieldset');
    fs.append(Object.assign(document.createElement('legend'), { textContent: group.label }));
    for (const spec of PARAMETERS.filter((s) => s.group === group.id)) {
      const label = document.createElement('label');
      const title = document.createElement('span');
      title.textContent = spec.label;
      if (spec.provenance) {
        const badge = document.createElement('span');
        badge.className = `badge badge-${spec.provenance}`;
        badge.textContent = spec.provenance === 'unmeasured' ? 'UNMEASURED' : 'ESTIMATE';
        title.append(badge);
      }
      label.append(title);
      let input;
      if (spec.type === 'select') {
        input = document.createElement('select');
        for (const opt of spec.options) input.append(new Option(spec.unit ? `${opt} ${spec.unit}` : opt, opt));
      } else {
        input = Object.assign(document.createElement('input'), { type: 'number', min: spec.min, max: spec.max, step: spec.step, inputMode: 'decimal' });
      }
      input.id = `p-${spec.id}`;
      input.name = spec.id;
      input.value = state.params[spec.id];
      if (spec.unit && spec.type !== 'select') {
        const wrap = Object.assign(document.createElement('span'), { className: 'input-unit' });
        wrap.append(input, Object.assign(document.createElement('span'), { textContent: spec.unit }));
        label.append(wrap);
      } else {
        label.append(input);
      }
      if (spec.help) label.append(Object.assign(document.createElement('span'), { className: 'field-note', textContent: spec.help }));
      fs.append(label);
    }
    form.append(fs);
  }
  form.addEventListener('input', onParamInput);
  form.addEventListener('submit', (e) => e.preventDefault());
}

function syncControls() {
  for (const spec of PARAMETERS) $(`p-${spec.id}`).value = state.params[spec.id];
  $('fan-envelope').value = state.fanEnvelopeId;
  $('sim-fan').value = state.sim.fan_id;
  syncMeasuredPwmOptions();
  $('sim-rpm-mode').value = state.sim.rpm_mode;
  $('sim-rpm').value = state.sim.rpm;
  $('sim-system-mode').value = state.sim.system_mode;
  $('sim-ref-p').value = state.sim.ref_pressure_mmh2o;
  $('sim-ref-q').value = state.sim.ref_flow_cfm;
  $('sim-table-text').value = state.sim.table_text;
  $('sim-duct-k').value = state.sim.duct_k;
  $('sim-heat').value = state.sim.heat_load_w;
  $('sim-rho').value = state.sim.density_kg_m3;
  $('sim-cp').value = state.sim.cp_j_kg_k;
}

let rebuildTimer = 0;
function onParamInput(event) {
  const spec = PARAMETERS.find((s) => s.id === event.target.name);
  if (!spec) return;
  const raw = event.target.value;
  if (spec.type === 'select') {
    state.params[spec.id] = spec.options.find((o) => String(o) === raw);
  } else {
    const n = Number(raw);
    state.params[spec.id] = raw === '' ? NaN : (spec.type === 'int' ? Math.round(n) : n);
  }
  clearTimeout(rebuildTimer);
  rebuildTimer = setTimeout(update, 60);
}

// --------------------------------------------------------------- geometry

const fmt = (v, digits = 1) => (Number.isFinite(v) ? v.toFixed(digits) : '—');

function renderMetrics(target, rows) {
  target.replaceChildren(...rows.map(([k, v]) => {
    const div = document.createElement('div');
    div.append(Object.assign(document.createElement('dt'), { textContent: k }), Object.assign(document.createElement('dd'), { textContent: v }));
    return div;
  }));
}

function updateGeometry() {
  const validation = validateParameters(state.params);
  state.validation = validation;
  const list = $('validation');
  const items = [
    ...validation.errors.map((m) => ['error', m]),
    ...validation.warnings.map((m) => ['warning', m]),
    ...fanEnvelopeWarnings().map((m) => ['warning', m]),
  ];
  renderFanEnvelopeNote();
  if (!items.length) items.push(['ok', 'Geometry is valid and within the dual-slot, full-height envelope.']);
  list.replaceChildren(...items.map(([cls, m]) => Object.assign(document.createElement('li'), { className: cls, textContent: m })));
  for (const spec of PARAMETERS) {
    const v = state.params[spec.id];
    const bad = spec.type !== 'select' && (!Number.isFinite(v) || v < spec.min || v > spec.max);
    $(`p-${spec.id}`).setAttribute('aria-invalid', bad ? 'true' : 'false');
  }

  const message = $('preview-message');
  if (validation.errors.length) {
    state.mesh = null;
    message.hidden = false;
    message.textContent = 'Fix the highlighted parameter errors to rebuild the geometry.';
    $('export-stl').disabled = true;
    $('export-scad').disabled = true;
    renderMetrics($('geometry-metrics'), []);
    return;
  }
  try {
    state.mesh = buildShroudMesh(state.params);
  } catch (err) {
    state.mesh = null;
    message.hidden = false;
    message.textContent = `Geometry could not be built: ${err.message}`;
    $('export-stl').disabled = true;
    return;
  }
  $('export-stl').disabled = false;
  $('export-scad').disabled = false;
  const m = validation.metrics;
  const volumeCm3 = meshVolume(state.mesh.positions) / 1000;
  renderMetrics($('geometry-metrics'), [
    ['Outer size (L × H × T)', `${fmt(m.outer_extent_mm.length)} × ${fmt(m.outer_extent_mm.height)} × ${fmt(m.outer_extent_mm.thickness)} mm`],
    ['Sleeve inner opening', `${fmt(m.outlet_inner_mm[0])} × ${fmt(m.outlet_inner_mm[1])} mm`],
    ['Outlet / fan-end area', `${fmt(m.area_ratio_outlet_to_fan, 2)}`],
    ['Steepest wall angle', `${fmt(m.max_wall_angle_deg)}°`],
    ['Card + shroud length', `${fmt(m.total_length_with_card_mm)} mm`],
    ['Solid volume', `${fmt(volumeCm3)} cm³`],
  ]);
  $('export-summary').textContent = `${state.mesh.triangleCount.toLocaleString()} triangles, closed and consistently wound. OpenSCAD model renders to the same solid.`;
  if (viewer) {
    message.hidden = true;
    viewer.update(state.mesh, state.mesh.dimensions, state.params, state.fanEnvelopeId);
  }
}

// -------------------------------------------------------------- simulation

function parseTable(text) {
  const rows = text.split(/\r?\n/).map((l) => l.trim()).filter((l) => l && !l.startsWith('#') && !/^[a-z_]/i.test(l));
  return rows.map((line, i) => {
    const parts = line.split(/[,;\s\t]+/).filter(Boolean).map(Number);
    if (parts.length !== 2 || !parts.every(Number.isFinite)) throw new Error(`table line ${i + 1}: expected two numbers`);
    return parts;
  });
}

function currentFan() { return FAN_CATALOG.find((fan) => fan.id === state.sim.fan_id) || FANS[0]; }

function currentFanIsMeasured() { return currentFan().curve_type === 'measured'; }

function syncMeasuredPwmOptions() {
  const select = $('sim-measured-pwm');
  if (!select) return;
  const fan = currentFan();
  const values = currentFanIsMeasured() ? fan.pwm_settings : [];
  select.replaceChildren(...values.map((pwm) => new Option(pwm + '% PWM', String(pwm))));
  if (values.length && !values.includes(state.sim.measured_pwm_percent)) {
    state.sim.measured_pwm_percent = values[values.length - 1];
  }
  if (values.length) select.value = String(state.sim.measured_pwm_percent);
}

function buildSimInputs() {
  const s = state.sim;
  const fanData = currentFan();
  const ratio = s.rpm_mode === 'affinity' ? s.rpm / fanData.rpm : 1;
  const points = ratio === 1 ? fanData.points : affinityScale(fanData.points, ratio);
  const fan = fanCurve(points, fanData.label);
  const system = s.system_mode === 'table'
    ? { type: 'table', curve: systemCurve(parseTable(s.table_text), 'entered system table') }
    : { type: 'quadratic', pressureMmH2O: s.ref_pressure_mmh2o, flowCfm: s.ref_flow_cfm };
  const m = state.validation?.metrics;
  const areaM2 = m ? (m.outlet_inner_mm[0] * m.outlet_inner_mm[1]) / 1e6 : NaN;
  const ductLoss = s.duct_k > 0 ? { k: s.duct_k, areaM2 } : null;
  return { fanData, ratio, fan, system, ductLoss, areaM2 };
}

function renderMeasuredSimulation(fanData) {
  const s=state.sim,status=$('sim-status'),metrics=$('sim-metrics');
  try{
    if(s.duct_k>0)throw new Error('Measured-curve v1 does not include the separate shroud-loss coefficient. Set shroud loss K to 0 for this solve; the value has not been silently ignored.');
    if(!state.validation||state.validation.errors.length)throw new Error('Fix the geometry errors first; the shroud outlet area is needed for sleeve velocity.');
    const curve=loadMeasuredFanCurve(fanData,s.measured_pwm_percent);
    const system=s.system_mode==='table'
      ? {type:'table',curve:systemCurve(parseTable(s.table_text),'entered system table')}
      : {type:'quadratic',pressureMmH2O:s.ref_pressure_mmh2o,flowCfm:s.ref_flow_cfm};
    const options=system.type==='table'
      ? {systemCurve:system.curve}
      : {systemPressureMmH2O:system.pressureMmH2O,systemReferenceFlowCfm:system.flowCfm};
    const fanCount=state.params.fan_count;
    const solveCount=(count)=>solveMeasuredOperatingPoints(curve,count,options);
    const result=solveCount(fanCount);
    const areaM2=(state.validation.metrics.outlet_inner_mm[0]*state.validation.metrics.outlet_inner_mm[1])/1e6;
    const rows=[
      ['Dataset',fanData.model+' · report '+fanData.report_id],
      ['Selected setting',result.pwm_percent+'% PWM'],
      ['Point-level RPM envelope',fmt(curve.rpmMin,0)+'–'+fmt(curve.rpmMax,0)+' RPM'],
      ['Maximum adjacent pressure rise',fmt(curve.maxAdjacentPressureIncreaseMmaq,4)+' mmAq'],
      ['Common flow domain',fmt(result.common_flow_domain_cfm[0],3)+'–'+fmt(result.common_flow_domain_cfm[1],3)+' CFM'],
      ['Mathematical intersections',result.mathematical_intersection_count+' ('+result.status+')'],
    ];
    for(let index=0;index<result.roots.length;index+=1){
      const root=result.roots[index],flowM3S=root.total_flow_cfm*CFM_TO_M3_S;
      const deltaT=s.heat_load_w/(s.density_kg_m3*s.cp_j_kg_k*flowM3S);
      const velocity=flowM3S/areaM2,prefix='Root '+(index+1)+' — ';
      rows.push(
        [prefix+'Total airflow',fmt(root.total_flow_cfm,3)+' CFM'],
        [prefix+'Per-fan flow',fmt(root.per_fan_flow_cfm,3)+' CFM'],
        [prefix+'Static pressure',fmt(root.fan_static_pressure_mmh2o,4)+' mmH₂O'],
        [prefix+'Interpolated fan RPM',fmt(root.interpolated_fan_speed_rpm,1)+' RPM per fan'],
        [prefix+'Array current estimate',fmt(root.array_current_a_estimate,3)+' A'],
        [prefix+'Array power estimate',fmt(root.array_power_w_estimate,3)+' W'],
        [prefix+'Ideal bulk-air ΔT',fmt(deltaT,2)+' °C'],
        [prefix+'Mean sleeve velocity',fmt(velocity,2)+' m/s'],
        [prefix+'Pressure residual',fmt(root.pressure_residual_mmh2o,8)+' mmH₂O'],
      );
    }
    if(result.coincident_segments_total_flow_cfm.length){
      rows.push(['Coincident intervals',result.coincident_segments_total_flow_cfm
        .map((range)=>fmt(range[0],3)+'–'+fmt(range[1],3)+' CFM').join('; ')]);
    }
    renderMetrics(metrics,rows);
    const caveats=[
      'raw measured points retained in source order; no smoothing, clipping, or pressure projection',
      'selected PWM data used directly; no affinity-law RPM scaling',
      'interpolated electrical telemetry is an estimate, not a multi-fan measurement',
      'multiple roots are mathematical intersections, not proof of multiple stable operating states',
      'mmAq is treated as nominally equivalent to mmH₂O for pressure comparison',
    ];
    if(system.type==='quadratic')caveats.push('system resistance remains the hypothetical one-point quadratic');
    if(fanData.frame_mm!==state.params.fan_size_mm)caveats.push('fan frame '+fanData.frame_mm+' mm differs from shroud '+state.params.fan_size_mm+' mm');
    if(curve.maxAdjacentPressureIncreaseMmaq>0)caveats.push('raw pressure reversals are retained; inspect source-report and uncertainty context');
    if(result.status==='coincident_segment')caveats.push('coincident interval: the intersection is not isolated');
    status.className='sim-status warning';
    status.textContent=result.status+': '+result.mathematical_intersection_count
      +' isolated mathematical intersection(s) in the common supplied domain. '+caveats.join('; ')+'.';
    const maxFlow=fanCount*curve.maxFlowCfm;
    const fanPts=curve.points.map((point)=>[point.flowCfm*fanCount,point.staticPressureMmaq]);
    const systemPts=system.type==='table'?system.curve.points:Array.from({length:65},(_,index)=>{
      const flow=maxFlow*index/64;
      return [flow,system.pressureMmH2O*(flow/system.flowCfm)**2];
    });
    const rootPoints=result.roots.map((root)=>[root.total_flow_cfm,root.fan_static_pressure_mmh2o]);
    drawPQChart($('pq-chart'),{fanPts,sysPts:systemPts,points:rootPoints});
    state.simResult={
      model:'measured_fan_segment_solver_v1',fan_id:fanData.id,source:fanData.source,
      source_sha256:fanData.sha256,report_id:fanData.report_id,pwm_percent:result.pwm_percent,
      result,physical_validation_status:'not_validated_for_installed_mi50',
    };
    const body=$('sweep-body');
    body.replaceChildren(...[1,2,3,4].map((count)=>{
      const row=document.createElement('tr');
      if(count===fanCount)row.className='current';
      let cells;
      try{
        const swept=solveCount(count);
        const flowText=swept.roots.length?swept.roots.map((root)=>fmt(root.total_flow_cfm,2)).join(' / ')+' CFM':'—';
        const pressureText=swept.roots.length?swept.roots.map((root)=>fmt(root.fan_static_pressure_mmh2o,3)).join(' / ')+' mmH₂O':'—';
        const tempText=swept.roots.length?swept.roots.map((root)=>fmt(
          s.heat_load_w/(s.density_kg_m3*s.cp_j_kg_k*root.total_flow_cfm*CFM_TO_M3_S),2)).join(' / ')+' °C':'—';
        cells=[count,(swept.roots.length>1?swept.roots.length+' roots: ':'')+(swept.roots.length?flowText:swept.status),pressureText,tempText];
      }catch(error){cells=[count,'—','—',error.message.split(';')[0]];}
      row.append(...cells.map((value)=>Object.assign(document.createElement('td'),{textContent:value})));
      return row;
    }));
  }catch(error){
    state.simResult=null;status.className='sim-status error';status.textContent=error.message;
    renderMetrics(metrics,[]);$('sweep-body').replaceChildren();
  }
}

function parseSensitivityList(id, label) {
  const raw = $(id).value.trim();
  if (!raw) throw new Error(label + ' must not be empty.');
  const entries = raw.split(',').map((item) => item.trim());
  if (entries.some((item) => item.length === 0)) throw new Error(label + ' contains an empty list entry.');
  const values = entries.map(Number);
  if (values.some((value) => !Number.isFinite(value))) throw new Error(label + ' must contain comma-separated numbers.');
  return values;
}

function populateMeasuredFanResponseControls(report) {
  const datasetSelect = $('sensitivity-response-dataset');
  const pwmSelect = $('sensitivity-response-pwm');
  const fanSelect = $('sensitivity-response-fans');
  datasetSelect.replaceChildren(...report.datasets.map((dataset) => new Option(dataset.label, dataset.dataset_id)));
  pwmSelect.replaceChildren(...report.inputs.pwm_settings_percent.map((pwm) => new Option(pwm + '% PWM', String(pwm))));
  fanSelect.replaceChildren(...report.inputs.fan_counts_parallel.map((count) => new Option(count + ' fan' + (count === 1 ? '' : 's'), String(count))));
  datasetSelect.value = report.datasets[0].dataset_id;
  pwmSelect.value = String(report.inputs.baseline_definition.pwm_percent);
  fanSelect.value = String(report.inputs.baseline_definition.fan_count_parallel);
  $('sensitivity-response-panel').hidden = false;
  renderMeasuredFanResponse();
}

function renderMeasuredFanResponse() {
  if (!lastSensitivityReport) return;
  const response = selectMeasuredFanResponse(lastSensitivityReport, {
    datasetId: $('sensitivity-response-dataset').value,
    pwmPercent: Number($('sensitivity-response-pwm').value),
    fanCount: Number($('sensitivity-response-fans').value),
  });
  drawMeasuredFanResponseChart($('sensitivity-response-flow-chart'), response, 'flow');
  drawMeasuredFanResponseChart($('sensitivity-response-power-chart'), response, 'power');
  const body = $('sensitivity-response-body');
  body.replaceChildren(...response.points.map((point) => {
    const values = [
      point.resistance_multiplier + '×', point.status, point.mathematical_intersection_count,
      point.total_flow_cfm === null ? '—' : fmt(point.total_flow_cfm, 3) + ' CFM',
      point.array_power_w_estimate === null ? '—' : fmt(point.array_power_w_estimate, 3) + ' W',
      point.relative_flow_change_percent === null ? '—' : (point.relative_flow_change_percent >= 0 ? '+' : '') + fmt(point.relative_flow_change_percent, 1) + '%',
      point.relative_power_change_percent === null ? '—' : (point.relative_power_change_percent >= 0 ? '+' : '') + fmt(point.relative_power_change_percent, 1) + '%',
      point.interpolated_fan_speed_rpm === null ? '—' : fmt(point.interpolated_fan_speed_rpm, 0) + ' RPM',
    ];
    const row = document.createElement('tr');
    row.append(...values.map((value) => Object.assign(document.createElement('td'), { textContent: String(value) })));
    return row;
  }));
  const baseline = lastSensitivityReport.inputs.baseline_definition;
  const status = $('sensitivity-response-status');
  status.className = 'sim-status warning';
  status.textContent = response.unique_intersection_count + ' of ' + response.points.length
    + ' resistance scenarios have one isolated intersection for ' + response.dataset_label + ', '
    + response.pwm_percent + '% PWM, ' + response.fan_count_parallel + ' fan(s). '
    + 'Baseline comparison uses ' + baseline.pwm_percent + '% PWM / ' + baseline.fan_count_parallel
    + ' fan(s) / 1.0× resistance for each dataset. Unavailable cases are left as gaps; no root is selected from multiple-root cases.';
}
function runBrowserMeasuredSensitivity() {
  const status = $('sensitivity-status');
  const body = $('sensitivity-summary-body');
  $('sensitivity-download').disabled = true;
  lastSensitivityReport = null;
  try {
    const report = runMeasuredFanSensitivitySweep(MEASURED_FANS, {
      pwmValues: parseSensitivityList('sensitivity-pwms', 'PWM settings'),
      fanCounts: parseSensitivityList('sensitivity-fan-counts', 'Fan counts'),
      resistanceMultipliers: parseSensitivityList('sensitivity-multipliers', 'Resistance multipliers'),
      systemPressureMmH2O: Number($('sensitivity-pressure').value),
      systemReferenceFlowCfm: Number($('sensitivity-flow').value),
      baselinePwm: Number($('sensitivity-baseline-pwm').value),
      baselineFanCount: Number($('sensitivity-baseline-fans').value),
    });
    const summaries = summarizeMeasuredFanSensitivity(report);
    const rows = summaries.map((dataset) => {
      const counts = dataset.status_counts;
      const baseline = dataset.baseline_total_flow_cfm === null
        ? dataset.baseline_status : fmt(dataset.baseline_total_flow_cfm, 2) + ' CFM';
      const flowSpan = dataset.grid_total_flow_min_cfm === null
        ? '—' : fmt(dataset.grid_total_flow_min_cfm, 2) + '–' + fmt(dataset.grid_total_flow_max_cfm, 2) + ' CFM';
      const relativeSpan = dataset.relative_flow_change_min_percent === null
        ? 'unavailable'
        : fmt(dataset.relative_flow_change_min_percent, 1) + '% to '
          + (dataset.relative_flow_change_max_percent >= 0 ? '+' : '')
          + fmt(dataset.relative_flow_change_max_percent, 1) + '%';
      const values = [
        dataset.label, baseline, flowSpan, relativeSpan,
        counts.unique_intersection, counts.multiple_intersections,
        counts.no_positive_intersection, counts.coincident_segment,
        counts.solver_error, dataset.baseline_comparison_count + ' / ' + dataset.scenario_count,
      ];
      const row = document.createElement('tr');
      row.append(...values.map((value) => Object.assign(document.createElement('td'), { textContent: String(value) })));
      return row;
    });
    body.replaceChildren(...rows);
    lastSensitivityReport = report;
    populateMeasuredFanResponseControls(report);
    $('sensitivity-download').disabled = false;
    status.className = 'sim-status warning';
    status.textContent = 'Completed ' + report.run.scenario_count.toLocaleString() + ' deterministic scenarios across '
      + report.run.dataset_count + ' datasets. System resistance is hypothetical; this is not an MI50 performance prediction.';
  } catch (error) {
    $('sensitivity-response-panel').hidden = true;
    const row = document.createElement('tr');
    const cell = document.createElement('td');
    cell.colSpan = 10;
    cell.textContent = error.message;
    row.append(cell);
    body.replaceChildren(row);
    status.className = 'sim-status error';
    status.textContent = 'Sweep not run: ' + error.message;
  }
}

function updateSimulation() {
  const s=state.sim,fanData=currentFan(),measured=currentFanIsMeasured();
  $('measured-sensitivity-panel').hidden = !measured;
  $('sim-rpm-mode-row').hidden=measured;
  $('sim-rpm-row').hidden=measured||s.rpm_mode!=='affinity';
  $('sim-measured-pwm-row').hidden=!measured;
  $('sim-quadratic').hidden=s.system_mode!=='quadratic';
  $('sim-table').hidden=s.system_mode!=='table';
  const note=$('sim-fan-note'),mismatch=fanData.frame_mm!==state.params.fan_size_mm;
  if(measured){
    note.textContent=fanData.frame_mm+' mm frame · '+fanData.label+' · report '+fanData.report_id+' ('+fanData.report_issue_date+'). Raw signed pressure and per-point RPM/current/power are retained.';
    try{const curve=loadMeasuredFanCurve(fanData,s.measured_pwm_percent);note.textContent+=' Selected '+curve.pwmPercent+'%: '+curve.rpmMin+'–'+curve.rpmMax+' RPM.';}
    catch(error){note.textContent+=' Selected PWM validation: '+error.message;}
    if(mismatch){
      const button=Object.assign(document.createElement('button'),{type:'button',className:'btn btn-quiet',textContent:'Use '+fanData.frame_mm+' mm shroud'});
      button.addEventListener('click',()=>{state.params.fan_size_mm=fanData.frame_mm;syncControls();update();});
      note.append(document.createElement('br'),button);
    }
    renderMeasuredSimulation(fanData);
    return;
  }
  note.textContent=fanData.frame_mm+' mm frame, rated '+fanData.rpm+' RPM. '+fanData.provenance;
  if(mismatch){
    const button=Object.assign(document.createElement('button'),{type:'button',className:'btn btn-quiet',textContent:'Use '+fanData.frame_mm+' mm shroud'});
    button.addEventListener('click',()=>{state.params.fan_size_mm=fanData.frame_mm;syncControls();update();});
    note.append(document.createElement('br'),'Shroud is set to '+state.params.fan_size_mm+' mm fans. ',button);
  }
  const status=$('sim-status'),metrics=$('sim-metrics');
  let inputs;
  try{
    inputs=buildSimInputs();
    if(!state.validation||state.validation.errors.length)throw new Error('Fix the geometry errors first; the shroud outlet area is needed.');
    const fanCount=state.params.fan_count;
    const common={fan:inputs.fan,system:inputs.system,heatLoadW:s.heat_load_w,densityKgM3:s.density_kg_m3,cpJkgK:s.cp_j_kg_k,ductLoss:inputs.ductLoss};
    const result=solveOperatingPoint({...common,fanCount});
    state.simResult={...result,rpm:fanData.rpm*inputs.ratio,rpm_mode:s.rpm_mode,fan_id:fanData.id};
    const velocity=(result.total_flow_cfm*CFM_TO_M3_S)/inputs.areaM2;
    const electrical=fanData.electrical?interpolateElectrical(fanData.electrical.points,fanData.rpm*inputs.ratio):null;
    const metricRows=[
      ['Total airflow',fmt(result.total_flow_cfm)+' CFM ('+fmt(result.total_flow_cfm*CFM_TO_M3_S*3600,0)+' m³/h)'],
      ['Per fan',fmt(result.per_fan_flow_cfm)+' CFM'],
      ['Static pressure',fmt(result.fan_static_pressure_mmh2o,2)+' mmH₂O'],
      ['of which shroud loss',fmt(result.duct_loss_mmh2o,3)+' mmH₂O'],
      ['Bulk-air ΔT',fmt(result.ideal_bulk_air_temperature_rise_c)+' °C'],
      ['Mean sleeve velocity',fmt(velocity,2)+' m/s'],
    ];
    if(electrical)metricRows.push(['Fan electrical (12 V)',fmt(electrical.power_w*fanCount,2)+' W, '+fmt(electrical.current_a*fanCount,2)+' A total']);
    else if(fanData.electrical)metricRows.push(['Fan electrical','outside measured RPM range']);
    renderMetrics(metrics,metricRows);
    const flags=[];
    if(mismatch)flags.push('fan curve frame ('+fanData.frame_mm+' mm) differs from the shroud ('+state.params.fan_size_mm+' mm)');
    if(s.rpm_mode==='affinity'&&inputs.ratio!==1)flags.push('fan curve is affinity-law scaled, not measured at this speed');
    if(s.system_mode==='quadratic')flags.push('system resistance is a one-point quadratic, hypothetical unless measured');
    status.className='sim-status '+(flags.length?'warning':'ok');
    status.textContent=flags.length?'Solved, with caveats: '+flags.join('; ')+'.':'Solved with tabulated system data.';
    const curves=sampleCurves({...common,fanCount});
    drawPQChart($('pq-chart'),{...curves,point:[result.total_flow_cfm,result.fan_static_pressure_mmh2o]});
    const body=$('sweep-body');
    body.replaceChildren(...[1,2,3,4].map((count)=>{
      const row=document.createElement('tr');if(count===fanCount)row.className='current';
      let cells;
      try{
        const swept=solveOperatingPoint({...common,fanCount:count});
        cells=[count,fmt(swept.total_flow_cfm)+' CFM',fmt(swept.fan_static_pressure_mmh2o,2)+' mmH₂O',fmt(swept.ideal_bulk_air_temperature_rise_c)+' °C'];
      }catch(error){cells=[count,'—','—',error.message.split(';')[0]];}
      row.append(...cells.map((value)=>Object.assign(document.createElement('td'),{textContent:value})));
      return row;
    }));
  }catch(error){
    state.simResult=null;status.className='sim-status error';status.textContent=error.message;
    renderMetrics(metrics,[]);$('sweep-body').replaceChildren();
    if(inputs){
      try{drawPQChart($('pq-chart'),sampleCurves({fan:inputs.fan,fanCount:state.params.fan_count,system:inputs.system,densityKgM3:s.density_kg_m3,ductLoss:inputs.ductLoss}));}
      catch{/* no fallback plot */}
    }
  }
}

function bindSimControls() {
  const select=$('sim-fan'),standard=document.createElement('optgroup'),measured=document.createElement('optgroup');
  standard.label='Manufacturer / solver-ready curves';
  for(const fan of FANS)standard.append(new Option(fan.label,fan.id));
  measured.label='Noctua laboratory-measured curves (Cybenetics)';
  for(const fan of MEASURED_FANS)measured.append(new Option(fan.label,fan.id));
  select.replaceChildren(standard,measured);
  syncMeasuredPwmOptions();
  const map={
    'sim-fan':['fan_id',String],'sim-rpm-mode':['rpm_mode',String],'sim-rpm':['rpm',Number],
    'sim-measured-pwm':['measured_pwm_percent',Number],
    'sim-system-mode':['system_mode',String],'sim-ref-p':['ref_pressure_mmh2o',Number],'sim-ref-q':['ref_flow_cfm',Number],
    'sim-table-text':['table_text',String],'sim-duct-k':['duct_k',Number],'sim-heat':['heat_load_w',Number],
    'sim-rho':['density_kg_m3',Number],'sim-cp':['cp_j_kg_k',Number],
  };
  $('sim-controls').addEventListener('input',(event)=>{
    const entry=map[event.target.id];if(!entry)return;
    state.sim[entry[0]]=entry[1](event.target.value);
    if(event.target.id==='sim-fan'){
      const fan=currentFan();
      if(fan.curve_type==='measured'){state.sim.rpm_mode='rated';syncMeasuredPwmOptions();}
      else{state.sim.rpm=fan.rpm;state.sim.rpm_mode='rated';}
      $('sim-rpm-mode').value=state.sim.rpm_mode;
    }
    updateSimulation();save();
  });
  $('sim-controls').addEventListener('submit',(event)=>event.preventDefault());
  $('sensitivity-run').addEventListener('click', runBrowserMeasuredSensitivity);
  $('sensitivity-download').addEventListener('click', () => {
    if (!lastSensitivityReport) return;
    download('measured_fan_resistance_screening.json', JSON.stringify(lastSensitivityReport, null, 2), 'application/json');
  });
  $('measured-sensitivity-panel').addEventListener('input', (event) => {
    if (!event.target.closest('.sensitivity-controls')) return;
    lastSensitivityReport = null;
    $('sensitivity-download').disabled = true;
    $('sensitivity-response-panel').hidden = true;
    $('sensitivity-status').className = 'sim-status';
    $('sensitivity-status').textContent = 'Inputs changed. Run the sweep again to refresh the report.';
  });
  for (const id of ['sensitivity-response-dataset', 'sensitivity-response-pwm', 'sensitivity-response-fans']) {
    $(id).addEventListener('change', renderMeasuredFanResponse);
  }
}

// -------------------------------------------------------------- acoustics

function updateAcoustics() {
  const num = (id) => { const v = $(id).value; return v === '' ? null : Number(v); };
  const r = acousticBudget({
    fanCount: num('noise-fan-count') ?? 1, fanSplDb: num('noise-fan-spl'), refDistanceM: num('noise-ref-distance'),
    listenerDistanceM: num('noise-listener-distance'), targetDb: num('noise-target') ?? 0,
    ambientDb: num('noise-ambient') ?? 0, systemDb: num('noise-system'),
  });
  const status = $('noise-status');
  if (!r) {
    for (const id of ['noise-fans', 'noise-margin', 'noise-max', 'noise-distance']) $(id).textContent = '—';
    $('noise-total').textContent = 'Enter fan SPL';
    status.className = 'noise-status';
    status.textContent = "Enter the fan's published or measured SPL.";
    return;
  }
  $('noise-total').textContent = `${fmt(r.total_db)} dBA`;
  $('noise-fans').textContent = `${fmt(r.fans_only_db)} dBA`;
  $('noise-margin').textContent = `${r.margin_db >= 0 ? '+' : ''}${fmt(r.margin_db)} dB`;
  $('noise-max').textContent = r.max_one_fan_spl_at_ref_db === null ? 'none' : `${fmt(r.max_one_fan_spl_at_ref_db)} dBA`;
  $('noise-distance').textContent = `${r.distance_correction_db >= 0 ? '+' : ''}${fmt(r.distance_correction_db)} dB`;
  status.className = `noise-status ${r.within_target ? 'ok' : 'error'}`;
  status.textContent = r.max_one_fan_spl_at_ref_db === null
    ? 'Background noise alone already reaches the target.'
    : r.within_target ? 'Within the target.' : 'Over the target: use quieter or slower fans, fewer fans, or more distance.';
}

// ---------------------------------------------------------------- exports

function bindActions() {
  $('export-stl').addEventListener('click', () => {
    if (!state.mesh) return;
    download('mi50_shroud.stl', new Blob([toBinarySTL(state.mesh.positions, 'MI50 shroud (mm)')], { type: 'model/stl' }));
  });
  $('export-scad').addEventListener('click', () => download('mi50_shroud.scad', generateScad(state.params), 'text/plain'));
  $('save-preset').addEventListener('click', () => {
    const report = {
      format: 'mi50-shroud-preset', version: 1, params: state.params, sim: state.sim,
      geometry_metrics: state.validation?.metrics ?? null,
      simulation_result: state.simResult,
      fan_curve_source: currentFanIsMeasured()
        ? { kind: 'measured', path: currentFan().source, sha256: currentFan().sha256, report_id: currentFan().report_id, pwm_percent: state.sim.measured_pwm_percent }
        : { kind: 'manufacturer_curve', path: currentFan().source, sha256: currentFan().sha256 },
    };
    download('mi50_shroud_preset.json', JSON.stringify(report, null, 2), 'application/json');
  });
  $('load-preset').addEventListener('change', async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    try {
      applyLoaded(JSON.parse(await file.text()));
      syncControls();
      update();
    } catch (err) {
      alert(`Could not load preset: ${err.message}`);
    }
    e.target.value = '';
  });
  $('copy-link').addEventListener('click', async () => {
    const url = `${location.origin}${location.pathname}#${encodeState()}`;
    history.replaceState(null, '', url);
    try { await navigator.clipboard.writeText(url); $('copy-link').textContent = 'Link copied'; } catch { $('copy-link').textContent = 'Link in address bar'; }
    setTimeout(() => { $('copy-link').textContent = 'Copy link'; }, 2000);
  });
  $('reset').addEventListener('click', () => {
    state.params = defaultParameters();
    state.sim = { ...DEFAULT_SIM };
    state.fanEnvelopeId = DEFAULT_FAN_ENVELOPE_ID;
    history.replaceState(null, '', location.pathname);
    syncControls();
    update();
  });
  $('show-context').addEventListener('change', (e) => viewer?.setContextVisible(e.target.checked));
  $('noise-form').addEventListener('input', updateAcoustics);
  $('noise-form').addEventListener('submit', (e) => e.preventDefault());
}

function update() {
  updateGeometry();
  updateSimulation();
  save();
}

async function init() {
  loadInitial();
  bindFanEnvelopeControl();
  buildControls();
  bindSimControls();
  syncControls();
  bindActions();
  try {
    const { ShroudViewer } = await import('./viewer.js');
    viewer = new ShroudViewer($('preview'));
    window.mi50Viewer = viewer; // debugging handle
  } catch (err) {
    const message = $('preview-message');
    message.hidden = false;
    message.textContent = `3D preview unavailable (${err.message}). Exports and simulation still work.`;
  }
  update();
  updateAcoustics();
}

init();
