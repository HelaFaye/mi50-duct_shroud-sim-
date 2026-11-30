import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, resolve } from 'node:path';
import test from 'node:test';

const here = dirname(fileURLToPath(import.meta.url));
const root = resolve(here, '../..');
const html = readFileSync(resolve(root, 'site/index.html'), 'utf8');
const css = readFileSync(resolve(root, 'site/style.css'), 'utf8');
const app = readFileSync(resolve(root, 'site/js/app.js'), 'utf8');

test('simple configurator is the static default and exposes quick controls', () => {
  assert.match(html, /<title>MI50 Active Cooling Configurator<\/title>/);
  assert.match(html, /id="quick-controls"/);
  assert.match(html, /id="quick-fan-size"/);
  assert.match(html, /id="quick-fan-count"/);
  assert.match(html, /id="quick-fan-axis"/);
  assert.match(html, /id="quick-fan-model"/);
  assert.match(html, /class="quick-results panel basic-only"/);
  assert.doesNotMatch(html.match(/<body[^>]*>/)?.[0] ?? '', /advanced-mode/);
});

test('detailed workbench sections are opt-in', () => {
  assert.match(html, /id="mode-toggle"[^>]*aria-pressed="false"/);
  assert.match(html, /class="controls-card panel advanced-only"/);
  assert.match(html, /class="sim-card panel advanced-only"/);
  assert.match(html, /class="acoustics-card panel advanced-only"/);
  assert.match(html, /class="notes-grid advanced-only"/);
  assert.match(css, /\.advanced-only\s*\{\s*display:\s*none;\s*\}/);
  assert.match(css, /body\.advanced-mode \.advanced-only\s*\{\s*display:\s*block;\s*\}/);
  assert.match(css, /repeating-linear-gradient\(135deg/);
});

test('mode toggle is accessible and remembers only an explicit user choice', () => {
  assert.match(app, /button\.setAttribute\('aria-pressed', String\(enabled\)\)/);
  assert.match(app, /button\.setAttribute\('aria-label'/);
  assert.match(app, /localStorage\.setItem\('mi50-interface-mode-v1'/);
  assert.match(app, /localStorage\.getItem\('mi50-interface-mode-v1'\) === 'advanced'/);
  assert.match(app, /setAdvancedMode\(false, false\)/);
  assert.match(app, /buildQuickControls\(\)/);
  assert.match(app, /updateQuickResults\(\)/);
});


test('virtual fan-array demonstration is advanced-only and visibly synthetic', () => {
  assert.match(html, /class="fan-array-card panel advanced-only"/);
  assert.match(html, /id="fan-array-controls"/);
  assert.match(html, /id="fan-array-advance"/);
  assert.match(html, /id="fan-array-reset"/);
  assert.match(html, /id="fan-array-events"/);
  assert.match(html, /scope="col">Fault/);
  assert.match(html, /scope="col">Tach/);
  assert.match(html, /Synthetic demonstration model/);
  assert.match(html, /not a physical fan characterization/i);
  assert.match(css, /\.fan-array-layout/);
});

test('browser fan dynamics module is wired only into the Advanced application controls', () => {
  assert.match(app, /from '\.\/fan_array\.js'/);
  assert.match(app, /function buildFanArrayControls\(\)/);
  assert.match(app, /function advanceFanArrayDemo\(\)/);
  assert.match(app, /function drawFanArrayChart\(\)/);
  assert.match(app, /bindFanArrayActions\(\)/);
  assert.match(app, /setFanFault\(fanArray, fanId, fault\.value\)/);
  assert.match(app, /setFanTachometerAvailable\(fanArray, fanId, tach\.checked\)/);
});


test('closed-loop browser controls are explicit, opt-in and Advanced-only', () => {
  assert.match(html, /id="fan-array-controller-enabled"/);
  assert.match(html, /id="fan-array-targets"/);
  assert.match(html, /scope="col">Control/);
  assert.match(html, /scope="col">Tach RPM/);
  assert.match(html, /simulated tach-edge events/i);
  assert.match(app, /createFanArrayControlSimulator/);
  assert.match(app, /createSyntheticControllerConfig/);
  assert.ok(app.includes('fanArrayController.advance(step)'));
  assert.ok(app.includes('fanArrayController.setTargetRpm'));
  assert.match(app, /fanArrayTargets/);
  assert.ok(css.includes('.fan-array-targets'));
});
