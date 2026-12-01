import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import test from 'node:test';
const root = resolve(dirname(fileURLToPath(import.meta.url)), '../..');
const html = readFileSync(resolve(root, 'site/index.html'), 'utf8');
const app = readFileSync(resolve(root, 'site/js/app.js'), 'utf8');
const engine = readFileSync(resolve(root, 'site/js/acoustics.js'), 'utf8');

test('frequency-domain engine is Advanced-only and no acoustic presets are preloaded', () => {
  assert.match(html, /class="acoustics-card panel advanced-only"/);
  assert.match(html, /class="frequency-acoustics-workbench"/);
  assert.match(html, /id="acoustic-config"/);
  assert.match(html, /id="acoustic-run"/);
  assert.match(html, /id="acoustic-output"/);
  assert.match(html, /No fan acoustic source spectra or receiver transfer functions are preloaded/i);
  assert.match(html, /No synthetic preset or MI50 acoustic values are preloaded/i);
  assert.ok(html.includes('acoustic-workbench-v1.schema.json'));
  assert.ok(app.includes("from './acoustics.js'"));
  assert.match(app, /runAcousticWorkbench/);
  assert.ok(app.includes('bindAcousticWorkbenchActions()'));
  assert.match(engine, /frequency_domain_reduced_order/);
  assert.match(engine, /not_physically_validated/);
});
