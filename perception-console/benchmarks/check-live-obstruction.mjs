import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { writeFile } from 'node:fs/promises';

const [port, output, clearWaitMs = 10000] = process.argv.slice(2);
assert.ok(port && output, 'Usage: node benchmarks/check-live-obstruction.mjs PORT RECEIPT.json [CLEAR_WAIT_MS]');
const { chromium } = createRequire(import.meta.url)(process.env.RBW_PLAYWRIGHT_MODULE || 'playwright');
const browser = await chromium.launch({ channel: process.env.RBW_CHROMIUM_CHANNEL || 'msedge' });
try {
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  const methods = [], errors = [];
  page.on('request', request => methods.push(request.method()));
  page.on('pageerror', error => errors.push(error.message));
  await page.addInitScript(() => {
    const NativeEventSource = window.EventSource;
    window.fleetWorld = [];
    window.EventSource = class extends NativeEventSource {
      constructor(...args) {
        super(...args);
        this.addEventListener('world', event => {
          const frame = JSON.parse(event.data);
          if (frame.scenario === 'ros-world') window.fleetWorld.push({
            sequence: frame.sequence, incident: frame.obstructionIncident, source: frame.source,
            cameraStampMs: frame.obstruction?.cameraStampMs, lidarStampMs: frame.obstruction?.lidarStampMs,
          });
        });
      }
    };
  });
  await page.goto(`http://127.0.0.1:${port}/?source=ros-world`);
  await page.getByRole('combobox', { name: 'Source' }).getByText('ROS sensor stream').waitFor({ state: 'attached' });
  console.log('Fleet browser subscribed. Start the isolated sensor producer.');
  const card = page.getByRole('region', { name: 'Live obstacle assistance' });
  await card.getByRole('heading', { name: 'Operator assistance requested' }).waitFor({ timeout: Math.max(95000, Number(clearWaitMs)*2) });
  const firstFrames = await page.evaluate(() => window.fleetWorld);
  assert.ok(firstFrames.some(frame => !frame.incident), 'Expected advancing quiet frames before the alert');
  const first = firstFrames.find(frame => frame.incident);
  assert.equal(first.source, 'ROS_SENSOR_FIXTURE');
  assert.equal(first.cameraStampMs, first.lidarStampMs);
  await card.getByText(first.incident.text, { exact: true }).waitFor();
  await card.getByRole('img').waitFor();
  await card.getByText(first.incident.incident_id, { exact: true }).waitFor();
  assert.equal(await card.count(), 1);

  await page.reload();
  await card.getByText(first.incident.incident_id, { exact: true }).waitFor({ timeout: 8000 });
  const afterReconnect = await page.evaluate(() => window.fleetWorld.find(frame => frame.incident));
  assert.deepEqual(afterReconnect.incident, first.incident);
  assert.equal(await card.count(), 1);
  await card.waitFor({ state: 'detached', timeout: Number(clearWaitMs) });
  const reconnected = await page.evaluate(() => window.fleetWorld);
  assert.ok(reconnected.some(frame => frame.sequence > afterReconnect.sequence && !frame.incident), 'Expected an advancing clear frame');
  assert.ok(reconnected.filter(frame => frame.incident).every(frame => frame.incident.incident_id === first.incident.incident_id));
  assert.ok(methods.every(method => method === 'GET'));
  assert.deepEqual(errors, []);
  const evidence = { ...first, reconnectSequence: afterReconnect.sequence, oneAlert: true, cleared: true,
    methods: [...new Set(methods)] };
  await writeFile(output, JSON.stringify(evidence, null, 2) + '\n', { flag: 'wx' });
  console.log(JSON.stringify(evidence, null, 2));
} finally {
  await browser.close();
}
