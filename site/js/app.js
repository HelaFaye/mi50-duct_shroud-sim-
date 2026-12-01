// MI50 shroud editor: wires parameters, geometry, simulation, and exports.
import { buildShroudMesh, meshVolume, toBinarySTL } from './geometry.js';
import {
  GROUPS, PARAMETERS, defaultParameters, normalizeParameters, validateParameters,
} from './params.js';
import { generateScad } from './scad.js';
import { FANS } from './fan_data.js';
import {
  CFM_TO_M3_S, acousticBudget, affinityScale, fanCurve, interpolateElectrical, sampleCurves,
  solveOperatingPoint, systemCurve,
} from './solver.js';
import { drawPQChart } from './chart.js';
import { initDesktopBridge } from './desktop_bridge.js';
import {
  advanceFanArray, createFanArray, setFanFault, setFanPwm,
  setFanTachometerAvailable, snapshotFanArray,
} from './fan_array.js';
import {
  createFanArrayControlSimulator, createSyntheticControllerConfig,
} from './fan_controller.js';
import {
  advanceThermalNetwork, createThermalNetwork, resetThermalNetwork,
  solveThermalSteadyState,
} from './thermal.js';
import {
  createFanArrayAirflowInput, solveCommonPlenumAirflow,
} from './fan_array_airflow.js';
import { applyAirflowThermalResistanceCurve } from './thermal_airflow.js';
import { runAcousticWorkbench } from './acoustics.js';

const STORAGE_KEY = 'mi50-shroud-editor-v1';
const $ = (id) => document.getElementById(id);

const DEFAULT_SIM = {
  fan_id: FANS[0].id, rpm_mode: 'rated', rpm: FANS[0].rpm, system_mode: 'quadratic',
  ref_pressure_mmh2o: 2, ref_flow_cfm: 50, table_text: '', duct_k: 0,
  heat_load_w: 300, density_kg_m3: 1.204, cp_j_kg_k: 1006,
};

const state = { params: defaultParameters(), sim: { ...DEFAULT_SIM }, mesh: null, validation: null, simResult: null };
let viewer = null;
let fanArray = createFanArray();
let fanArrayController = null;
let fanArrayTargets = [700, 700, 700, 700];
let thermalNetwork = null;
let thermalInitialConfigText = '';
let airflowArrayLastResult = null;
let thermalAirflowLastApplication = null;
let thermalAirflowAppliedOperatingPoint = null;
let fanArrayHistory = [];
let fanArrayRecentEvents = [];
const FAN_ARRAY_HISTORY_LIMIT = 80;

// ------------------------------------------------------------ persistence

function encodeState() {
  const json = JSON.stringify({ params: state.params, sim: state.sim });
  return btoa(unescape(encodeURIComponent(json))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}

function decodeState(text) {
  const b64 = text.replace(/-/g, '+').replace(/_/g, '/');
  return JSON.parse(decodeURIComponent(escape(atob(b64))));
}

function applyLoaded(data) {
  if (!data || typeof data !== 'object') return;
  state.params = normalizeParameters(data.params || data);
  const sim = { ...DEFAULT_SIM };
  for (const [k, v] of Object.entries(data.sim || {})) {
    if (!(k in DEFAULT_SIM)) continue;
    sim[k] = typeof DEFAULT_SIM[k] === 'number' ? (Number.isFinite(Number(v)) ? Number(v) : DEFAULT_SIM[k]) : String(v);
  }
  if (!FANS.some((f) => f.id === sim.fan_id)) sim.fan_id = DEFAULT_SIM.fan_id;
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
  $('quick-fan-size').value = state.params.fan_size_mm;
  $('quick-fan-count').value = state.params.fan_count;
  $('quick-fan-axis').value = state.params.fan_row_axis;
  $('quick-fan-model').value = state.sim.fan_id;
  $('sim-fan').value = state.sim.fan_id;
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
  ];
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
    viewer.update(state.mesh, state.mesh.dimensions, state.params);
  }
}


// ------------------------------------------------------ simple experience

function buildQuickControls() {
  const size = $('quick-fan-size');
  const sizeSpec = PARAMETERS.find((spec) => spec.id === 'fan_size_mm');
  for (const value of sizeSpec.options) size.append(new Option(`${value} mm`, String(value)));
  const model = $('quick-fan-model');
  for (const fan of FANS) model.append(new Option(fan.label, fan.id));

  $('quick-controls').addEventListener('change', (event) => {
    const id = event.target.id;
    if (id === 'quick-fan-size') state.params.fan_size_mm = Number(event.target.value);
    if (id === 'quick-fan-count') state.params.fan_count = Number(event.target.value);
    if (id === 'quick-fan-axis') state.params.fan_row_axis = event.target.value;
    if (id === 'quick-fan-model') {
      state.sim.fan_id = event.target.value;
      state.sim.rpm_mode = 'rated';
      state.sim.rpm = currentFan().rpm;
    }
    syncControls();
    update();
  });
  $('quick-controls').addEventListener('submit', (event) => event.preventDefault());
}

function setAdvancedMode(enabled, persist = true) {
  document.body.classList.toggle('advanced-mode', enabled);
  const button = $('mode-toggle');
  button.setAttribute('aria-pressed', String(enabled));
  button.querySelector('.mode-toggle-label').textContent = enabled ? 'Exit advanced mode' : 'Advanced workbench';
  button.setAttribute('aria-label', enabled ? 'Exit advanced workbench and return to simple mode' : 'Open advanced workbench');
  if (persist) {
    try { localStorage.setItem('mi50-interface-mode-v1', enabled ? 'advanced' : 'simple'); } catch { /* storage unavailable */ }
  }
}

function loadInterfaceMode() {
  try {
    setAdvancedMode(localStorage.getItem('mi50-interface-mode-v1') === 'advanced', false);
  } catch {
    setAdvancedMode(false, false);
  }
}

function updateQuickResults(errorMessage = '') {
  const status = $('quick-sim-status');
  const result = state.simResult;
  if (!result) {
    status.className = 'sim-status warning';
    status.textContent = errorMessage || 'No estimate is available. Check the advanced inputs and geometry warnings.';
    renderMetrics($('quick-metrics'), []);
    return;
  }
  const fan = currentFan();
  renderMetrics($('quick-metrics'), [
    ['Estimated total airflow', `${fmt(result.total_flow_cfm)} CFM`],
    ['Airflow per fan', `${fmt(result.per_fan_flow_cfm)} CFM`],
    ['Ideal air-stream rise', `${fmt(result.ideal_bulk_air_temperature_rise_c)} °C`],
    ['Selected fan', `${fan.label} · ${fmt(result.rpm, 0)} RPM`],
  ]);
  status.className = 'sim-status warning';
  const mismatch = fan.frame_mm !== state.params.fan_size_mm;
  status.textContent = 'Screening estimate using the selected fan curve and the default hypothetical cooler resistance.'
    + (mismatch ? ` The selected ${fan.frame_mm} mm fan curve does not match the ${state.params.fan_size_mm} mm shroud setting.` : '')
    + ' Replace assumptions with measurements before making hardware decisions.';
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

function currentFan() { return FANS.find((f) => f.id === state.sim.fan_id) || FANS[0]; }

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

function updateSimulation() {
  const s = state.sim;
  const fanData = currentFan();
  $('sim-rpm-row').hidden = s.rpm_mode !== 'affinity';
  $('sim-quadratic').hidden = s.system_mode !== 'quadratic';
  $('sim-table').hidden = s.system_mode !== 'table';
  const note = $('sim-fan-note');
  const mismatch = fanData.frame_mm !== state.params.fan_size_mm;
  note.textContent = `${fanData.frame_mm} mm frame, rated ${fanData.rpm} RPM. ${fanData.provenance}`;
  if (mismatch) {
    const btn = Object.assign(document.createElement('button'), { type: 'button', className: 'btn btn-quiet', textContent: `Use ${fanData.frame_mm} mm shroud` });
    btn.addEventListener('click', () => { state.params.fan_size_mm = fanData.frame_mm; syncControls(); update(); });
    note.append(document.createElement('br'), `Shroud is set to ${state.params.fan_size_mm} mm fans. `, btn);
  }

  const status = $('sim-status');
  const metrics = $('sim-metrics');
  let inputs;
  try {
    inputs = buildSimInputs();
    if (!state.validation || state.validation.errors.length) throw new Error('Fix the geometry errors first; the shroud outlet area is needed.');
    const fanCount = state.params.fan_count;
    const common = { fan: inputs.fan, system: inputs.system, heatLoadW: s.heat_load_w, densityKgM3: s.density_kg_m3, cpJkgK: s.cp_j_kg_k, ductLoss: inputs.ductLoss };
    const r = solveOperatingPoint({ ...common, fanCount });
    state.simResult = { ...r, rpm: fanData.rpm * inputs.ratio, rpm_mode: s.rpm_mode, fan_id: fanData.id };
    updateQuickResults();
    const velocity = (r.total_flow_cfm * CFM_TO_M3_S) / inputs.areaM2;
    const elec = fanData.electrical ? interpolateElectrical(fanData.electrical.points, fanData.rpm * inputs.ratio) : null;
    const rows = [
      ['Total airflow', `${fmt(r.total_flow_cfm)} CFM (${fmt(r.total_flow_cfm * CFM_TO_M3_S * 3600, 0)} m³/h)`],
      ['Per fan', `${fmt(r.per_fan_flow_cfm)} CFM`],
      ['Static pressure', `${fmt(r.fan_static_pressure_mmh2o, 2)} mmH₂O`],
      ['of which shroud loss', `${fmt(r.duct_loss_mmh2o, 3)} mmH₂O`],
      ['Bulk-air ΔT', `${fmt(r.ideal_bulk_air_temperature_rise_c)} °C`],
      ['Mean sleeve velocity', `${fmt(velocity, 2)} m/s`],
    ];
    if (elec) rows.push(['Fan electrical (12 V)', `${fmt(elec.power_w * fanCount, 2)} W, ${fmt(elec.current_a * fanCount, 2)} A total`]);
    else if (fanData.electrical) rows.push(['Fan electrical', 'outside measured RPM range']);
    renderMetrics(metrics, rows);
    const flags = [];
    if (mismatch) flags.push(`fan curve frame (${fanData.frame_mm} mm) differs from the shroud (${state.params.fan_size_mm} mm)`);
    if (s.rpm_mode === 'affinity' && inputs.ratio !== 1) flags.push('fan curve is affinity-law scaled, not measured at this speed');
    if (s.system_mode === 'quadratic') flags.push('system resistance is a one-point quadratic, hypothetical unless measured');
    status.className = `sim-status ${flags.length ? 'warning' : 'ok'}`;
    status.textContent = flags.length ? `Solved, with caveats: ${flags.join('; ')}.` : 'Solved with tabulated system data.';
    const curves = sampleCurves({ ...common, fanCount });
    drawPQChart($('pq-chart'), { ...curves, point: [r.total_flow_cfm, r.fan_static_pressure_mmh2o] });

    const body = $('sweep-body');
    body.replaceChildren(...[1, 2, 3, 4].map((n) => {
      const tr = document.createElement('tr');
      if (n === fanCount) tr.className = 'current';
      let cells;
      try {
        const x = solveOperatingPoint({ ...common, fanCount: n });
        cells = [n, `${fmt(x.total_flow_cfm)} CFM`, `${fmt(x.fan_static_pressure_mmh2o, 2)} mmH₂O`, `${fmt(x.ideal_bulk_air_temperature_rise_c)} °C`];
      } catch (e) {
        cells = [n, '—', '—', e.message.split(';')[0]];
      }
      tr.append(...cells.map((c) => Object.assign(document.createElement('td'), { textContent: c })));
      return tr;
    }));
  } catch (err) {
    state.simResult = null;
    updateQuickResults(err.message);
    status.className = 'sim-status error';
    status.textContent = err.message;
    renderMetrics(metrics, []);
    $('sweep-body').replaceChildren();
    if (inputs) {
      try { drawPQChart($('pq-chart'), sampleCurves({ fan: inputs.fan, fanCount: state.params.fan_count, system: inputs.system, densityKgM3: s.density_kg_m3, ductLoss: inputs.ductLoss })); } catch { /* nothing drawable */ }
    }
  }
}

function bindSimControls() {
  const select = $('sim-fan');
  for (const f of FANS) select.append(new Option(f.label, f.id));
  const map = {
    'sim-fan': ['fan_id', String], 'sim-rpm-mode': ['rpm_mode', String], 'sim-rpm': ['rpm', Number],
    'sim-system-mode': ['system_mode', String], 'sim-ref-p': ['ref_pressure_mmh2o', Number], 'sim-ref-q': ['ref_flow_cfm', Number],
    'sim-table-text': ['table_text', String], 'sim-duct-k': ['duct_k', Number], 'sim-heat': ['heat_load_w', Number],
    'sim-rho': ['density_kg_m3', Number], 'sim-cp': ['cp_j_kg_k', Number],
  };
  $('sim-controls').addEventListener('input', (e) => {
    const entry = map[e.target.id];
    if (!entry) return;
    state.sim[entry[0]] = entry[1](e.target.value);
    if (e.target.id === 'sim-fan') { state.sim.rpm = currentFan().rpm; $('sim-rpm').value = state.sim.rpm; }
    updateSimulation();
    save();
  });
  $('sim-controls').addEventListener('submit', (e) => e.preventDefault());
}

// ------------------------------------------------------ dynamic fan array

function fanArrayElement(tag, attributes = {}, text = null) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attributes)) {
    if (key === 'className') node.className = value;
    else if (key === 'checked') node.checked = Boolean(value);
    else if (key === 'disabled') node.disabled = Boolean(value);
    else node.setAttribute(key, String(value));
  }
  if (text !== null) node.textContent = text;
  return node;
}

function buildFanArrayControls() {
  const container = $('fan-array-controls');
  const targetContainer = $('fan-array-targets');
  if (!container || !targetContainer) return;
  container.replaceChildren();
  targetContainer.replaceChildren();
  targetContainer.hidden = !fanArrayController;
  for (let index = 0; index < fanArray.fans.length; index += 1) {
    const fanId = `fan-${index + 1}`;
    const fieldset = fanArrayElement('fieldset', { className: 'fan-array-control' });
    fieldset.append(fanArrayElement('legend', {}, `Fan ${index + 1}`));

    const pwmLabel = fanArrayElement('label', {}, 'Manual PWM command');
    const pwmRow = fanArrayElement('div', { className: 'fan-array-pwm-row' });
    const pwm = fanArrayElement('input', {
      id: `fan-array-pwm-${index}`, type: 'range', min: 0, max: 100, step: 1, value: 0,
      disabled: Boolean(fanArrayController),
      'aria-label': `Fan ${index + 1} manual PWM command`,
    });
    const pwmValue = fanArrayElement('output', {
      className: 'fan-array-pwm-value', id: `fan-array-pwm-value-${index}`,
      for: `fan-array-pwm-${index}`,
    }, '0%');
    pwm.addEventListener('input', () => {
      setFanPwm(fanArray, fanId, Number(pwm.value));
      pwmValue.textContent = `${pwm.value}%`;
      updateFanArrayPanel([]);
    });
    pwmRow.append(pwm, pwmValue);
    pwmLabel.append(pwmRow);
    fieldset.append(pwmLabel);

    const faultLabel = fanArrayElement('label', {}, 'Fault injection');
    const fault = fanArrayElement('select', {
      id: `fan-array-fault-${index}`,
      'aria-label': `Fan ${index + 1} fault state`,
    });
    for (const [value, label] of [
      ['none', 'No fault'],
      ['stalled', 'Stalled rotor'],
      ['disconnected', 'Disconnected / coast-down'],
    ]) fault.append(new Option(label, value));
    fault.addEventListener('change', () => {
      setFanFault(fanArray, fanId, fault.value);
      updateFanArrayPanel([]);
    });
    faultLabel.append(fault);
    fieldset.append(faultLabel);

    const tachLabel = fanArrayElement('label', { className: 'fan-array-sensor' });
    const tach = fanArrayElement('input', {
      id: `fan-array-tach-${index}`, type: 'checkbox', checked: true,
      'aria-label': `Fan ${index + 1} tachometer available`,
    });
    tach.addEventListener('change', () => {
      setFanTachometerAvailable(fanArray, fanId, tach.checked);
      updateFanArrayPanel([]);
    });
    tachLabel.append(tach, document.createTextNode('Tachometer signal available'));
    fieldset.append(tachLabel);
    container.append(fieldset);

    const targetLabel = fanArrayElement('label', {}, `Fan ${index + 1} RPM target`);
    const target = fanArrayElement('input', {
      id: `fan-array-target-${index}`, type: 'number', min: 300, max: 1200, step: 10,
      value: fanArrayTargets[index], disabled: !fanArrayController,
      'aria-label': `Fan ${index + 1} closed-loop RPM target`,
    });
    target.addEventListener('change', () => {
      if (!fanArrayController) return;
      try {
        const targetRpm = Number(target.value);
        fanArrayController.setTargetRpm(fanId, targetRpm);
        fanArrayTargets[index] = targetRpm;
        updateFanArrayPanel([]);
      } catch (error) {
        $('fan-array-status').className = 'sim-status error';
        $('fan-array-status').textContent = error.message;
      }
    });
    targetLabel.append(target);
    targetContainer.append(targetLabel);
  }
}

function resetFanArrayDemo() {
  fanArray = createFanArray({ fanCount: 4 });
  const enabled = Boolean($('fan-array-controller-enabled')?.checked);
  fanArrayController = enabled
    ? createFanArrayControlSimulator(fanArray, Object.fromEntries(fanArray.fans.map((fan, index) => [
      fan.fanId,
      createSyntheticControllerConfig({
        startupDelayS: index * 0.15,
        targetRpm: fanArrayTargets[index],
      }),
    ])))
    : null;
  fanArrayHistory = [{ timeS: 0, fans: snapshotFanArray(fanArray) }];
  fanArrayRecentEvents = [];
  buildFanArrayControls();
  updateFanArrayPanel([]);
}

function advanceFanArrayDemo() {
  const step = Number($('fan-array-step')?.value ?? 0.5);
  try {
    fanArrayRecentEvents = fanArrayController
      ? fanArrayController.advance(step)
      : advanceFanArray(fanArray, step);
    fanArrayHistory.push({ timeS: fanArray.timeS, fans: snapshotFanArray(fanArray) });
    if (fanArrayHistory.length > FAN_ARRAY_HISTORY_LIMIT) {
      fanArrayHistory.splice(0, fanArrayHistory.length - FAN_ARRAY_HISTORY_LIMIT);
    }
    updateFanArrayPanel(fanArrayRecentEvents);
  } catch (error) {
    const status = $('fan-array-status');
    status.className = 'sim-status error';
    status.textContent = error.message;
  }
}

function drawFanArrayChart() {
  const svg = $('fan-array-chart');
  if (!svg) return;
  const ns = 'http://www.w3.org/2000/svg';
  const node = (tag, attributes = {}, text = null) => {
    const element = document.createElementNS(ns, tag);
    for (const [key, value] of Object.entries(attributes)) element.setAttribute(key, String(value));
    if (text !== null) element.textContent = text;
    return element;
  };
  const width = 640;
  const height = 300;
  const margin = { left: 58, right: 16, top: 16, bottom: 38 };
  const plotWidth = width - margin.left - margin.right;
  const plotHeight = height - margin.top - margin.bottom;
  const points = fanArrayHistory;
  const firstTime = points[0]?.timeS ?? 0;
  const lastTime = points.at(-1)?.timeS ?? 1;
  const timeSpan = Math.max(lastTime - firstTime, 1);
  const maxRpm = Math.max(1200, ...points.flatMap((point) => point.fans.map((fan) => fan.rpm)));
  const yMax = Math.ceil(maxRpm / 200) * 200;
  const x = (time) => margin.left + ((time - firstTime) / timeSpan) * plotWidth;
  const y = (rpm) => margin.top + plotHeight - (rpm / yMax) * plotHeight;

  svg.replaceChildren(node('title', {}, 'Simulated fan RPM versus virtual time'));
  const grid = node('g', { class: 'chart-grid' });
  const axis = node('g', { class: 'chart-axis' });
  for (let tick = 0; tick <= 4; tick += 1) {
    const value = yMax * tick / 4;
    const yy = y(value);
    grid.append(node('line', { x1: margin.left, x2: width - margin.right, y1: yy, y2: yy }));
    axis.append(node('text', { x: margin.left - 8, y: yy + 4, 'text-anchor': 'end' }, Math.round(value)));
  }
  axis.append(
    node('line', { x1: margin.left, x2: width - margin.right, y1: height - margin.bottom, y2: height - margin.bottom }),
    node('line', { x1: margin.left, x2: margin.left, y1: margin.top, y2: height - margin.bottom }),
    node('text', { x: (width + margin.left) / 2, y: height - 8, 'text-anchor': 'middle' }, 'Virtual time (s)'),
    node('text', {
      x: 14, y: (height - margin.bottom + margin.top) / 2,
      'text-anchor': 'middle',
      transform: `rotate(-90 14 ${(height - margin.bottom + margin.top) / 2})`,
    }, 'Fan speed (RPM)'),
  );
  svg.append(grid, axis);

  for (let fanIndex = 0; fanIndex < 4; fanIndex += 1) {
    const path = points.map((point, index) => {
      const rpm = point.fans[fanIndex]?.rpm ?? 0;
      return `${index === 0 ? 'M' : 'L'}${x(point.timeS).toFixed(2)},${y(rpm).toFixed(2)}`;
    }).join(' ');
    svg.append(node('path', { d: path, class: `rpm-series series-${fanIndex}` }));
  }
}

function updateFanArrayPanel(events = []) {
  const snapshots = snapshotFanArray(fanArray);
  const edgeCounts = new Map(fanArray.fans.map((fan) => [fan.fanId, 0]));
  for (const event of events) edgeCounts.set(event.fanId, (edgeCounts.get(event.fanId) ?? 0) + 1);
  $('fan-array-time').textContent = `t = ${fanArray.timeS.toFixed(2)} s`;
  const rows = $('fan-array-rows');
  rows.replaceChildren(...snapshots.map((fan, index) => {
    const control = fanArrayController?.controllerOutput(fan.fanId);
    const values = [
      `Fan ${index + 1}`,
      `${fan.commandedPwmPercent.toFixed(0)}%`,
      control?.status ?? 'manual',
      control ? `${control.targetRpm.toFixed(0)}` : '—',
      control?.measuredRpm === null || control?.measuredRpm === undefined
        ? '—' : control.measuredRpm.toFixed(1),
      `${fan.rpm.toFixed(1)}`,
      `${fan.rotorPhaseDeg.toFixed(1)}°`,
      `${fan.bladePassFrequencyHz.toFixed(1)} Hz`,
      fan.fault,
      fan.tachometerAvailable ? 'available' : 'missing',
      String(edgeCounts.get(fan.fanId) ?? 0),
    ];
    const row = document.createElement('tr');
    row.append(...values.map((value) => fanArrayElement('td', {}, value)));
    return row;
  }));
  const totalEdges = events.length;
  const faulted = snapshots.filter((fan) => fan.fault !== 'none').length;
  const tachMissing = snapshots.filter((fan) => !fan.tachometerAvailable).length;
  const eventLog = $('fan-array-events');
  if (eventLog) {
    const recent = events.slice(-16);
    eventLog.textContent = recent.length
      ? recent.map((event) =>
        `t=${event.timeS.toFixed(4)} s  ${event.fanId}  edge #${event.edgeIndex}  rotor=${(event.rotorAngleRad * 180 / Math.PI).toFixed(1)}°`
      ).join('\n')
      : 'No tachometer edges generated in this time step.';
  }
  const status = $('fan-array-status');
  status.className = 'sim-status warning';
  status.textContent = fanArrayController
    ? `Synthetic closed loop · ${totalEdges} tach edges this step · ${faulted} faulted fan(s) · ${tachMissing} unavailable tachometer(s). Control settings are not hardware-tuned.`
    : `Synthetic open-loop plant · ${totalEdges} tach edges this step · ${faulted} faulted fan(s) · ${tachMissing} unavailable tachometer(s). Not a physical measurement.`;
  drawFanArrayChart();
}

function bindFanArrayActions() {
  $('fan-array-advance')?.addEventListener('click', advanceFanArrayDemo);
  $('fan-array-reset')?.addEventListener('click', resetFanArrayDemo);
  $('fan-array-controller-enabled')?.addEventListener('change', resetFanArrayDemo);
  resetFanArrayDemo();
}





// ------------------------------------------------------ common-plenum airflow
function buildAirflowArrayControls() {
  const container = $('airflow-array-controls');
  if (!container) return;
  container.replaceChildren();
  for (let index = 0; index < 4; index += 1) {
    const fanId = 'fan-' + (index + 1);
    const fieldset = fanArrayElement('fieldset', { className: 'airflow-array-fan' });
    fieldset.append(fanArrayElement('legend', {}, 'Fan ' + (index + 1)));

    const modelLabel = fanArrayElement('label', {}, 'Manufacturer P–Q curve');
    const model = fanArrayElement('select', {
      id: 'airflow-fan-model-' + index,
      'aria-label': 'Fan ' + (index + 1) + ' manufacturer P-Q curve',
    });
    for (const fan of FANS) model.append(new Option(fan.label, fan.id));
    model.value = FANS[0].id;

    const rpmLabel = fanArrayElement('label', {}, 'Operating speed');
    const rpm = fanArrayElement('input', {
      id: 'airflow-fan-rpm-' + index,
      type: 'number', min: 1, max: 10000, step: 10,
      value: FANS[0].rpm,
      'aria-label': 'Fan ' + (index + 1) + ' operating RPM',
    });
    rpmLabel.append(rpm);

    const uncertaintyLabel = fanArrayElement('label', {}, 'Operating RPM standard uncertainty (optional)');
    const uncertainty = fanArrayElement('input', {
      id: 'airflow-fan-uncertainty-' + index,
      type: 'number', min: 0, step: 0.1, value: '',
      'aria-label': 'Fan ' + (index + 1) + ' operating RPM standard uncertainty in RPM',
    });
    uncertaintyLabel.append(uncertainty);

    model.addEventListener('change', () => {
      const selected = FANS.find((fan) => fan.id === model.value);
      if (selected) rpm.value = selected.rpm;
    });
    modelLabel.append(model);
    fieldset.append(modelLabel, rpmLabel, uncertaintyLabel);

    const classificationLabel = fanArrayElement('label', {}, 'Operating RPM evidence');
    const classification = fanArrayElement('select', {
      id: 'airflow-fan-class-' + index,
      'aria-label': 'Fan ' + (index + 1) + ' RPM evidence classification',
    });
    for (const [value, label] of [
      ['hypothetical', 'Hypothetical / assumed'],
      ['measured', 'Measured'],
      ['derived', 'Derived'],
      ['manufacturer', 'Manufacturer'],
    ]) classification.append(new Option(label, value));
    classificationLabel.append(classification);
    fieldset.append(classificationLabel);

    const sourceLabel = fanArrayElement('label', {}, 'RPM source');
    const source = fanArrayElement('input', {
      id: 'airflow-fan-source-' + index,
      type: 'text',
      value: 'User-entered operating RPM assumption',
      'aria-label': 'Fan ' + (index + 1) + ' RPM evidence source',
    });
    sourceLabel.append(source);
    fieldset.append(sourceLabel);

    const conditionsLabel = fanArrayElement('label', {}, 'RPM operating conditions');
    const conditions = fanArrayElement('input', {
      id: 'airflow-fan-conditions-' + index,
      type: 'text',
      value: 'Common-plenum scenario; not physical tach feedback',
      'aria-label': 'Fan ' + (index + 1) + ' RPM operating conditions',
    });
    conditionsLabel.append(conditions);
    fieldset.append(conditionsLabel);

    container.append(fieldset);
  }
}

function syncAirflowSystemMode() {
  const tableMode = $('airflow-system-mode').value === 'table';
  $('airflow-system-quadratic').hidden = tableMode;
  $('airflow-system-table').hidden = !tableMode;
}

function solveAirflowArrayDemo() {
  const status = $('airflow-array-status');
  try {
    const fans = Array.from({ length: 4 }, (_, index) => {
      const fanId = 'fan-' + (index + 1);
      const model = FANS.find((item) => item.id === $('airflow-fan-model-' + index).value);
      if (!model) throw new Error('Fan ' + (index + 1) + ' has no selected manufacturer curve');
      const operatingRpm = Number($('airflow-fan-rpm-' + index).value);
      if (!Number.isFinite(operatingRpm) || operatingRpm <= 0) {
        throw new Error(fanId + ' operating RPM must be greater than zero');
      }
      const classification = $('airflow-fan-class-' + index).value;
      const uncertaintyText = $('airflow-fan-uncertainty-' + index).value.trim();
      const standardUncertainty = uncertaintyText === '' ? undefined : Number(uncertaintyText);
      if (standardUncertainty !== undefined
          && (!Number.isFinite(standardUncertainty) || standardUncertainty < 0)) {
        throw new Error(fanId + ' RPM standard uncertainty must be finite and non-negative');
      }
      const source = $('airflow-fan-source-' + index).value.trim();
      const conditions = $('airflow-fan-conditions-' + index).value.trim();
      if (!source || !conditions) {
        throw new Error(fanId + ' operating RPM requires a source and operating conditions');
      }
      const referenceClassification = model.id.includes('digitized') ? 'derived' : 'manufacturer';
      return createFanArrayAirflowInput({
        fanId,
        modelId: model.id,
        curvePoints: model.points,
        curveSource: model.source,
        curveSha256: model.sha256,
        referenceSpeedRpm: model.rpm,
        referenceSpeedEvidence: {
          value: model.rpm,
          unit: 'rpm',
          classification: referenceClassification,
          source: model.source,
          operating_conditions: model.label + '; reference P-Q curve stated at ' + model.rpm + ' RPM',
        },
        operatingSpeedRpm: operatingRpm,
        operatingSpeedEvidence: {
          value: operatingRpm,
          unit: 'rpm',
          classification,
          source,
          operating_conditions: conditions,
          ...(standardUncertainty === undefined ? {} : { standard_uncertainty: standardUncertainty }),
        },
      });
    });

    let options;
    if ($('airflow-system-mode').value === 'table') {
      options = {
        systemCurve: {
          points: parseTable($('airflow-system-table-text').value),
          source: 'User-entered tabulated system curve',
        },
      };
    } else {
      options = {
        systemPressureMmH2O: Number($('airflow-ref-pressure').value),
        systemReferenceFlowCfm: Number($('airflow-ref-flow').value),
        systemSource: 'User-supplied quadratic system reference point (default is hypothetical)',
      };
    }

    const result = solveCommonPlenumAirflow(fans, options);
    airflowArrayLastResult = result;
    syncThermalAirflowAvailability();
    if (thermalAirflowLastApplication
        && thermalAirflowAppliedOperatingPoint !== airflowArrayLastResult) {
      $('thermal-airflow-status').textContent =
        'The latest common-plenum airflow result changed. Reapply the user calibration map before the next thermal solve.';
    }
    renderMetrics($('airflow-array-metrics'), [
      ['Total array flow', fmt(result.total_flow_cfm, 3) + ' CFM'],
      ['Common static pressure', fmt(result.common_static_pressure_mmh2o, 4) + ' mmH₂O'],
      ['System pressure drop', fmt(result.system_pressure_drop_mmh2o, 4) + ' mmH₂O'],
      ['Pressure residual', fmt(result.pressure_residual_mmh2o, 9) + ' mmH₂O'],
      ['System model', result.system_model],
      ['System curve source', result.system_curve_source],
    ]);
    const rows = $('airflow-array-rows');
    rows.replaceChildren(...result.fans.map((fan) => {
      const row = document.createElement('tr');
      const values = [
        fan.fan_id,
        fan.model_id,
        fmt(fan.operating_speed_rpm.value, 0) + ' RPM',
        fmt(fan.speed_ratio, 4) + '×',
        fmt(fan.flow_cfm, 3) + ' CFM',
      ];
      row.append(...values.map((value) => fanArrayElement('td', {}, value)));
      return row;
    }));
    $('airflow-array-evidence').textContent = result.fans.map((fan) => [
      fan.fan_id + ' · ' + fan.model_id,
      'P-Q source: ' + fan.fan_curve_source,
      'P-Q SHA-256: ' + (fan.fan_curve_sha256 ?? 'not supplied'),
      'Reference RPM: ' + fan.reference_speed_rpm.value + ' (' + fan.reference_speed_rpm.classification + ')',
      'Operating RPM: ' + fan.operating_speed_rpm.value + ' (' + fan.operating_speed_rpm.classification + ')',
      'Operating RPM standard uncertainty: ' + (
        fan.operating_speed_rpm.standard_uncertainty === undefined
          ? 'not supplied'
          : '±' + fmt(fan.operating_speed_rpm.standard_uncertainty, 3) + ' RPM'
      ),
      'RPM source: ' + fan.operating_speed_rpm.source,
      'Conditions: ' + fan.operating_speed_rpm.operating_conditions,
    ].join('\n')).join('\n\n');
    status.className = 'sim-status warning';
    status.textContent = 'Solved with ' + result.fans.length
      + ' independent fan curves at one common static pressure. '
      + 'Affinity-law speed scaling is a reduced-order assumption; this is not a measured MI50 operating point.';
  } catch (error) {
    airflowArrayLastResult = null;
    syncThermalAirflowAvailability();
    status.className = 'sim-status error';
    status.textContent = 'Common-plenum airflow solve failed: ' + error.message;
    renderMetrics($('airflow-array-metrics'), []);
    $('airflow-array-rows').replaceChildren();
    $('airflow-array-evidence').textContent = 'No airflow result available.';
  }
}

function bindAirflowArrayActions() {
  buildAirflowArrayControls();
  $('airflow-system-mode')?.addEventListener('change', syncAirflowSystemMode);
  $('airflow-array-solve')?.addEventListener('click', solveAirflowArrayDemo);
  syncAirflowSystemMode();
}


function syncThermalAirflowAvailability() {
  const applyButton = $('thermal-airflow-apply');
  if (applyButton) {
    applyButton.disabled = !thermalNetwork || !airflowArrayLastResult;
  }
}

function applyThermalAirflowMap() {
  const status = $('thermal-airflow-status');
  try {
    if (!thermalNetwork) throw new Error('Load and validate a thermal network first');
    if (!airflowArrayLastResult) throw new Error('Solve the common-plenum airflow panel first');
    const boundaryIndex = Number($('thermal-airflow-boundary-index').value);
    if (!Number.isInteger(boundaryIndex) || boundaryIndex < 0) {
      throw new Error('Boundary link index must be a non-negative integer');
    }
    const curveConfig = JSON.parse($('thermal-airflow-map').value);
    const applied = applyAirflowThermalResistanceCurve(thermalNetwork, {
      boundaryIndex,
      operatingPoint: airflowArrayLastResult,
      curveConfig,
    });
    thermalAirflowLastApplication = applied;
    thermalAirflowAppliedOperatingPoint = airflowArrayLastResult;
    status.className = 'sim-status warning';
    status.textContent = [
      'Applied user calibration map ' + applied.curve_id + ' to thermal boundary #'
        + applied.boundary_index + ' (' + applied.node_id + ' → ' + applied.boundary_id + ').',
      'Total airflow: ' + fmt(applied.airflow_cfm.value, 3) + ' CFM (derived from the common-plenum model).',
      'Effective resistance: ' + fmt(applied.resistance_k_per_w.value, 5) + ' K/W ('
        + applied.resistance_k_per_w.classification + ').',
      'Calibration bracket: ' + fmt(applied.lower_calibration_flow_cfm, 3) + '–'
        + fmt(applied.upper_calibration_flow_cfm, 3) + ' CFM; interpolation fraction '
        + fmt(applied.interpolation_fraction, 6) + '.',
      'Curve source: ' + applied.curve_source,
      'Model fidelity: ' + applied.model_fidelity,
      'Physical validation: ' + applied.physical_validation_status,
      'Uncertainty propagation: ' + applied.uncertainty_propagation,
      'Resistance updated. Run a new thermal steady-state or transient solve to use it.',
    ].join('\n');
    $('thermal-status').className = 'sim-status warning';
    $('thermal-status').textContent =
      'Airflow-indexed thermal boundary resistance updated. Previous thermal results are stale; solve again.';
    renderThermalOutput();
  } catch (error) {
    status.className = 'sim-status error';
    status.textContent = 'Airflow-to-thermal coupling failed: ' + error.message;
  }
}

// ------------------------------------------------------ thermal network
function renderThermalOutput(output = null) {
  const metrics = $('thermal-metrics');
  const rows = $('thermal-rows');
  const flows = $('thermal-flows');
  $('thermal-time').textContent = 't = ' + (thermalNetwork ? thermalNetwork.timeS : 0).toFixed(2) + ' s';
  if (!thermalNetwork || !output) {
    renderMetrics(metrics, []);
    rows.replaceChildren();
    flows.textContent = 'No thermal solution yet. Load a model and solve steady state or advance virtual time.';
    return;
  }
  renderMetrics(metrics, [
    ['Solver', output.solver_method === 'implicit_euler' ? 'Implicit Euler' : 'Linear steady state'],
    ['Maximum node temperature', fmt(output.maximum_node_temperature_c, 2) + ' °C'],
    ['Total heat input', fmt(output.total_heat_input_w, 3) + ' W'],
    ['Boundary heat rejection', fmt(output.total_boundary_heat_rejection_w, 3) + ' W'],
    ['Heat stored', fmt(output.total_heat_storage_rate_w, 3) + ' W'],
    ['Energy residual', fmt(output.energy_balance_residual_w, 9) + ' W'],
  ]);
  rows.replaceChildren(...output.node_states.map((state) => {
    const row = document.createElement('tr');
    row.append(
      fanArrayElement('td', {}, state.node_id),
      fanArrayElement('td', {}, fmt(state.temperature_c, 3) + ' °C'),
      fanArrayElement('td', {}, fmt(state.heat_input_w, 3) + ' W'),
      fanArrayElement('td', {}, fmt(state.heat_storage_rate_w, 3) + ' W'),
    );
    return row;
  }));
  const internal = output.internal_heat_flows.map((flow) =>
    flow.node_a + ' → ' + flow.node_b + ': ' + fmt(flow.heat_flow_a_to_b_w, 6) + ' W'
  );
  const boundary = output.boundary_heat_flows.map((flow) =>
    flow.node_id + ' → ' + flow.boundary_id + ': ' + fmt(flow.heat_rejection_w, 6) + ' W'
  );
  flows.textContent = [
    'Internal link heat flows (positive in the declared node_a → node_b direction):',
    ...(internal.length ? internal : ['None']),
    '',
    'Boundary heat flows (positive means heat leaves the modelled node):',
    ...(boundary.length ? boundary : ['None']),
    '',
    'Model fidelity: ' + output.model_fidelity,
    'Physical validation: ' + output.physical_validation_status,
  ].join('\n');
}

function applyThermalConfig() {
  const status = $('thermal-status');
  try {
    const parsed = JSON.parse($('thermal-config').value);
    const candidate = createThermalNetwork(parsed);
    thermalNetwork = candidate;
    thermalInitialConfigText = $('thermal-config').value;
    thermalAirflowLastApplication = null;
    thermalAirflowAppliedOperatingPoint = null;
    syncThermalAirflowAvailability();
    $('thermal-steady').disabled = false;
    $('thermal-advance').disabled = false;
    $('thermal-reset').disabled = false;
    status.className = 'sim-status warning';
    status.textContent = 'Loaded ' + candidate.nodes.length + ' node(s), '
      + candidate.links.length + ' internal link(s), and '
      + candidate.boundaries.length + ' boundary link(s). Inputs remain user-supplied and unvalidated physically.';
    renderThermalOutput();
  } catch (error) {
    thermalNetwork = null;
    thermalInitialConfigText = '';
    thermalAirflowLastApplication = null;
    thermalAirflowAppliedOperatingPoint = null;
    syncThermalAirflowAvailability();
    for (const id of ['thermal-steady', 'thermal-advance', 'thermal-reset']) $(id).disabled = true;
    status.className = 'sim-status error';
    status.textContent = 'Thermal model could not be loaded: ' + error.message;
    renderThermalOutput();
  }
}

function solveThermalDemo() {
  if (!thermalNetwork) return;
  try {
    const output = solveThermalSteadyState(thermalNetwork);
    $('thermal-status').className = 'sim-status warning';
    $('thermal-status').textContent = 'Steady-state solution calculated. This is a reduced-order result, not a physical MI50 temperature prediction.';
    renderThermalOutput(output);
  } catch (error) {
    $('thermal-status').className = 'sim-status error';
    $('thermal-status').textContent = error.message;
  }
}

function advanceThermalDemo() {
  if (!thermalNetwork) return;
  try {
    const duration = Number($('thermal-step').value);
    const output = advanceThermalNetwork(thermalNetwork, duration);
    $('thermal-status').className = 'sim-status warning';
    $('thermal-status').textContent = 'Transient state advanced with implicit Euler. Thermal parameters remain user-supplied and are not physically validated.';
    renderThermalOutput(output);
  } catch (error) {
    $('thermal-status').className = 'sim-status error';
    $('thermal-status').textContent = error.message;
  }
}

function resetThermalDemo() {
  if (!thermalInitialConfigText) return;
  try {
    thermalNetwork = createThermalNetwork(JSON.parse(thermalInitialConfigText));
    resetThermalNetwork(thermalNetwork);
    thermalAirflowLastApplication = null;
    thermalAirflowAppliedOperatingPoint = null;
    syncThermalAirflowAvailability();
    $('thermal-airflow-status').textContent = 'Thermal network reset. Reapply the user calibration map before the next solve.';
    $('thermal-status').className = 'sim-status warning';
    $('thermal-status').textContent = 'Thermal network reset to the supplied initial temperatures, heat inputs, boundary temperatures and t = 0.';
    renderThermalOutput();
  } catch (error) {
    $('thermal-status').className = 'sim-status error';
    $('thermal-status').textContent = error.message;
  }
}

function bindThermalActions() {
  $('thermal-apply')?.addEventListener('click', applyThermalConfig);
  $('thermal-airflow-apply')?.addEventListener('click', applyThermalAirflowMap);
  syncThermalAirflowAvailability();
  $('thermal-steady')?.addEventListener('click', solveThermalDemo);
  $('thermal-advance')?.addEventListener('click', advanceThermalDemo);
  $('thermal-reset')?.addEventListener('click', resetThermalDemo);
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


function runFrequencyAcousticAnalysis() {
  const status = $('acoustic-status');
  const output = $('acoustic-output');
  try {
    const result = runAcousticWorkbench(JSON.parse($('acoustic-config').value));
    output.textContent = JSON.stringify(result, null, 2);
    const lineCount = result.receivers.reduce((sum, receiver) => sum + receiver.tonal_lines.length, 0);
    const psdCount = result.receivers.filter((receiver) => receiver.broadband_spectrum !== null).length;
    status.className = 'sim-status warning';
    status.textContent = 'Calculated ' + lineCount + ' receiver-specific tonal line(s) across '
      + result.receivers.length + ' receiver(s); broadband PSD evaluated for ' + psdCount
      + ' receiver(s). Fidelity: ' + result.model_fidelity
      + '. Physical validation: ' + result.physical_validation_status + '.';
  } catch (error) {
    output.textContent = 'No valid result. ' + error.message;
    status.className = 'sim-status error';
    status.textContent = 'Frequency-domain analysis failed: ' + error.message;
  }
}
function clearFrequencyAcousticAnalysis() {
  $('acoustic-config').value = '';
  $('acoustic-output').textContent = 'No frequency-domain result generated.';
  $('acoustic-status').className = 'sim-status warning';
  $('acoustic-status').textContent = 'Inputs and results cleared. No source spectra or receiver transfer functions are preloaded.';
}
function bindAcousticWorkbenchActions() {
  $('acoustic-run')?.addEventListener('click', runFrequencyAcousticAnalysis);
  $('acoustic-clear')?.addEventListener('click', clearFrequencyAcousticAnalysis);
}

// ---------------------------------------------------------------- exports

function bindActions() {
  $('mode-toggle').addEventListener('click', () => {
    setAdvancedMode(!document.body.classList.contains('advanced-mode'));
  });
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
      fan_curve_source: { path: currentFan().source, sha256: currentFan().sha256 },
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
    history.replaceState(null, '', location.pathname);
    syncControls();
    update();
    resetFanArrayDemo();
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
  loadInterfaceMode();
  buildControls();
  buildQuickControls();
  bindSimControls();
  syncControls();
  bindActions();
  bindFanArrayActions();
  bindAirflowArrayActions();
  bindThermalActions();
  bindAcousticWorkbenchActions();
  await initDesktopBridge();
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
