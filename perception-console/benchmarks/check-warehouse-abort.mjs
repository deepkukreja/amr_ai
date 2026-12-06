import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { createBridge } from '../server/bridge.mjs';

const [warehouseNominalFile, warehouseFrozenFile] = process.argv.slice(2);
assert.ok(warehouseNominalFile && warehouseFrozenFile,
  'Usage: node benchmarks/check-warehouse-abort.mjs NOMINAL_ABORT.json STARTUP_FAILURE.json');
const require = createRequire(import.meta.url);
const { chromium } = require(process.env.RBW_PLAYWRIGHT_MODULE || 'playwright');
const bridge = createBridge({ warehouseNominalFile, warehouseFrozenFile });
await new Promise((ready, reject) => {
  bridge.once('error', reject);
  bridge.listen(0, '127.0.0.1', ready);
});
let browser;
try {
  const origin = `http://127.0.0.1:${bridge.address().port}`;
  const { recordings } = await (await fetch(origin + '/api/v1/behavior-replay')).json();
  const [nominal, startup] = recordings;
  const terminal = nominal.samples.find(sample => sample.event === 'mission-interrupted');
  const inhibit = nominal.samples.find(sample => sample.event === 'scan-stale');
  const settled = nominal.samples.at(-1);
  assert.equal(inhibit.simObservedMs, 2082);
  assert.equal(terminal.supervisor.reason, 'LOCAL_INHIBIT_OR_STATUS_LOSS');
  assert.equal(terminal.supervisor.errorCode, 60002);
  assert.equal(terminal.healthReason, 'SCAN_STALE');
  assert.equal(terminal.arrival, null);
  assert.equal(terminal.verification.faultInjected, false);
  assert.equal(settled.terminalSettle.wheel.sourceStampMs, 2250);
  assert.equal(settled.terminalSettle.pose.sourceStampMs, 2393);
  assert.equal(settled.terminalSettle.supervisor.simObservedMs, 2398);
  assert.equal(settled.recentEvents.filter(event => event.kind === 'assistance-requested').length, 1);
  assert.ok(nominal.samples.every(sample => sample.event !== 'input-restored'));
  assert.ok(startup.samples.every(sample => !sample.supervisor && !sample.assistance && !sample.healthReason));
  assert.equal(startup.samples.at(-1).event, 'result-unavailable');
  assert.equal(startup.samples.at(-1).verification.faultInjected, false);

  browser = await chromium.launch({ channel: process.env.RBW_CHROMIUM_CHANNEL || 'msedge' });
  const widths = [1440, 390];
  for (const width of widths) {
    const page = await browser.newPage({ viewport: { width, height: 900 } });
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.goto(origin + '/behavior-replay');
    const operator = page.getByRole('region', { name: 'Operator status' });
    await page.getByRole('button', { name: 'Stale scan' }).click();
    await operator.getByText('2.082 s ROS sim observed by fixture', { exact: true }).waitFor();
    await page.getByRole('button', { name: 'Play', exact: true }).click();
    const aid = operator.getByText('Operator assistance requested', { exact: true });
    await aid.waitFor();
    await page.getByRole('button', { name: 'Recorded outcome' }).click();
    const prompt = page.getByRole('textbox', { name: 'Question' });
    await prompt.fill('आप क्यों रुके?');
    await page.getByRole('button', { name: 'Ask', exact: true }).click();
    assert.match(await page.getByRole('status', { name: 'Robot reply' }).innerText(), /स्थानीय रोक लगी या स्थिति का सिग्नल नहीं मिला/);
    assert.equal(await operator.locator('dt:has-text("Arrival") + dd').innerText(), 'Unknown');
    await page.getByRole('button', { name: 'Terminal settle' }).click();
    const observations = operator.getByRole('region', { name: 'Terminal-settle observations' });
    await observations.getByText('2.398 s ROS sim observed by fixture', { exact: true }).waitFor();
    assert.equal(await observations.getByRole('listitem').count(), 3);
    assert.equal(await aid.count(), 1);
    await page.getByRole('combobox', { name: 'Recording' }).selectOption('warehouse-frozen');
    await operator.getByText('The fixture ended. The guarded action result is unknown.', { exact: false }).waitFor();
    assert.equal(await aid.count(), 0);
    assert.equal(await page.getByRole('button', { name: 'Recorded outcome' }).count(), 0);
    assert.deepEqual(errors, []);
    await page.close();
  }
  console.log(JSON.stringify({
    widths, action: terminal.supervisor, supervisorHealthReason: terminal.healthReason,
    inhibitObservedSimMs: inhibit.simObservedMs, arrival: terminal.arrival, settle: settled.terminalSettle,
    assistanceEvents: 1, startupResult: startup.samples.at(-1).supervisor, startupAssistanceEvents: 0,
  }, null, 2));
} finally {
  await browser?.close();
  await new Promise(resolve => bridge.close(resolve));
}
