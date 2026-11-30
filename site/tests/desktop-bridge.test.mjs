import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, resolve } from 'node:path';
import test from 'node:test';

const here = dirname(fileURLToPath(import.meta.url));
const root = resolve(here, '../..');
const html = readFileSync(resolve(root, 'site/index.html'), 'utf8');
const bridge = readFileSync(resolve(root, 'site/js/desktop_bridge.js'), 'utf8');
const app = readFileSync(resolve(root, 'site/js/app.js'), 'utf8');
const rust = readFileSync(resolve(root, 'apps/desktop/src-tauri/src/serial.rs'), 'utf8');
const config = JSON.parse(readFileSync(resolve(root, 'apps/desktop/src-tauri/tauri.conf.json'), 'utf8'));

test('desktop serial controls are hidden outside the native advanced workbench', () => {
  assert.match(html, /class="desktop-serial panel desktop-only advanced-only"/);
  assert.match(html, /id="serial-port"/);
  assert.match(html, /id="serial-connect"/);
  assert.match(html, /Connect read-only/);
  assert.match(html, /does not transmit commands/);
  assert.match(bridge, /document\.body\.classList\.add\('desktop-app'\)/);
  assert.match(bridge, /if \(!tauri\?\.core\?\.invoke \|\| !tauri\?\.event\?\.listen\) return false/);
  assert.match(app, /await initDesktopBridge\(\)/);
});

test('native backend exposes discovery, read capture, and logging only', () => {
  for (const command of [
    'list_serial_ports',
    'connect_serial',
    'disconnect_serial',
    'get_serial_status',
    'start_serial_log',
    'stop_serial_log',
  ]) {
    assert.match(rust, new RegExp(`pub fn ${command}\\b`));
  }
  assert.doesNotMatch(rust, /#\[tauri::command\]\s*pub fn (send|write|set_fan|set_rpm|update_firmware)/i);
  assert.match(rust, /direction: "device_to_host"/);
  assert.match(rust, /mi50-serial-capture-v1/);
});

test('Tauri app reuses the existing site and injects the native API', () => {
  assert.equal(config.build.frontendDist, '../../../site');
  assert.equal(config.app.withGlobalTauri, true);
  assert.equal(config.app.windows[0].label, 'main');
  assert.deepEqual(config.app.security.capabilities ?? [], []);
});
