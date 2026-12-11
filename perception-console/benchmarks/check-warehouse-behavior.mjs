import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { createBridge } from '../server/bridge.mjs';

const [warehouseNominalFile, warehouseFrozenFile, warehouseBlockedFile] = process.argv.slice(2);
assert.ok(warehouseNominalFile && warehouseFrozenFile,
  'Usage: node benchmarks/check-warehouse-behavior.mjs NOMINAL/integration.json FROZEN/integration.json [BLOCKED/integration.json]');
const require = createRequire(import.meta.url);
const { chromium } = require(process.env.RBW_PLAYWRIGHT_MODULE || 'playwright');
const bridge = createBridge({ warehouseNominalFile, warehouseFrozenFile, warehouseBlockedFile });
await new Promise((ready, reject) => {
  bridge.once('error', reject);
  bridge.listen(0, '127.0.0.1', ready);
});
const origin = `http://127.0.0.1:${bridge.address().port}`;
let browser;
try {
  const response = await fetch(origin + '/api/v1/behavior-replay');
  assert.equal(response.status, 200);
  const { recordings } = await response.json();
  const [nominal, frozen, blocked] = recordings;
  assert.equal(nominal.id, 'warehouse-nominal');
  assert.equal(frozen.id, 'warehouse-frozen');
  assert.notEqual(nominal.samples[0].provenance.session, frozen.samples[0].provenance.session);
  assert.notEqual(nominal.samples[0].provenance.goalId, frozen.samples[0].provenance.goalId);
  assert.deepEqual(nominal.samples[0].provenance.mapAssets, frozen.samples[0].provenance.mapAssets);
  assert.equal(nominal.samples[0].provenance.profileSha256, frozen.samples[0].provenance.profileSha256);
  assert.equal(nominal.samples.at(-1).supervisor.status, 4);
  const abort = frozen.samples.find(sample => sample.event === 'mission-interrupted');
  assert.equal(abort.supervisor.status, 6);
  assert.equal(abort.supervisor.reason, 'SCAN_OCCLUSION_STALE');
  assert.equal(abort.healthReason, 'SCAN_STALE');
  assert.equal(abort.sourceStampMs, null);
  const recovery = frozen.samples.at(-1);
  assert.equal(recovery.event, 'input-restored');
  assert.equal(recovery.phaseTime, 'untimed');
  assert.equal(recovery.mission.phase, 'interrupted');
  assert.equal(recovery.recentEvents.filter(event => event.kind === 'assistance-requested').length, 1);
  let obstacleIncident;
  if (warehouseBlockedFile) {
    assert.equal(blocked?.id, 'warehouse-blocked');
    assert.equal(new Set(recordings.map(run => run.samples[0].provenance.session)).size, 3);
    assert.deepEqual(blocked.samples[0].provenance.mapAssets, frozen.samples[0].provenance.mapAssets);
    assert.equal(blocked.samples[0].obstruction.state, 'confirmed');
    const blockedResult = blocked.samples.find(sample => sample.event === 'mission-interrupted');
    assert.equal(blockedResult.supervisor.status, 6);
    assert.equal(blockedResult.supervisor.errorCode, 60003);
    assert.equal(blockedResult.supervisor.reason, 'INITIAL_NAV2_VELOCITY_TIMEOUT');
    obstacleIncident = blockedResult.assistance.operatorEvent;
    assert.equal(obstacleIncident.incident_id, blockedResult.assistance.id);
    assert.equal(obstacleIncident.observation.identity, 'unknown');
    assert.equal(obstacleIncident.observation.current_occupancy, 'unknown');
    assert.equal(obstacleIncident.observation.clocks.ros_sim_source_ms, blocked.samples[0].sourceStampMs);
    assert.deepEqual(blocked.samples.at(-1).assistance.operatorEvent, obstacleIncident);
    assert.equal(blocked.samples.at(-1).mission.phase, 'interrupted');
    assert.equal(blocked.samples.at(-1).event, 'storage-cleared');
  }

  browser = await chromium.launch({ channel: process.env.RBW_CHROMIUM_CHANNEL || 'msedge' });
  const widths = [1440, 390];
  for (const width of widths) {
    const page = await browser.newPage({ viewport: { width, height: 900 } });
    page.setDefaultTimeout(15000);
    const errors = [], methods = [];
    page.on('pageerror', error => errors.push(error.message));
    page.on('request', request => methods.push(request.method()));
    await page.goto(origin + '/behavior-replay');
    const operator = page.getByRole('region', { name: 'Operator status' });
    const aid = operator.getByText('Operator assistance requested', { exact: true });
    const reply = page.getByRole('status', { name: 'Robot reply' });
    const ask = async (prompt, expected) => {
      await page.getByRole('textbox', { name: 'Question' }).fill(prompt);
      await page.getByRole('button', { name: 'Ask', exact: true }).click();
      assert.match(await reply.innerText(), expected);
    };
    await page.getByRole('button', { name: 'Goal admission' }).click();
    await operator.getByText('Receiving to Storage · Accepted', { exact: true }).waitFor();
    await ask('आप कहाँ जा रहे हैं?', /स्टोरेज/);
    await page.getByRole('button', { name: 'Recorded outcome' }).click();
    await ask('Where are you going?', /reached Storage/);
    assert.equal(await aid.count(), 0);

    await page.getByRole('combobox', { name: 'Recording' }).selectOption('warehouse-frozen');
    await page.getByRole('button', { name: 'Stale scan' }).click();
    await operator.getByText('Unknown · stale sample', { exact: true }).waitFor();
    assert.equal(await aid.count(), 0);
    assert.equal(await reply.innerText(), '');
    await page.getByRole('button', { name: 'Play', exact: true }).click();
    await aid.waitFor();
    await page.getByRole('button', { name: 'Recorded outcome' }).click();
    await ask('Why did you stop?', /scan-occlusion status was stale/);
    assert.ok((await operator.getByText(await reply.innerText(), { exact: false }).innerText()).includes(abort.supervisor.reason));
    await page.getByRole('button', { name: 'Input restored' }).click();
    await ask('Abhi kya hua?', /resume nahi hua/);
    assert.equal(await operator.getByRole('listitem').filter({ hasText: 'I requested operator assistance.' }).count(), 1);
    if (blocked) {
      await page.getByRole('combobox', { name: 'Recording' }).selectOption('warehouse-blocked');
      await operator.getByText('Confirmed · identity unknown', { exact: true }).waitFor();
      await operator.getByText('Receiving to Storage · Planned', { exact: true }).waitFor();
      await page.getByRole('button', { name: 'Recorded outcome' }).click();
      await operator.getByText('INITIAL_NAV2_VELOCITY_TIMEOUT', { exact: true }).waitFor();
      await ask('Why did you stop?', /first velocity command in time/);
      await operator.getByText(await reply.innerText(), { exact: false }).waitFor();
      assert.equal(await aid.count(), 1);
      await operator.getByText(obstacleIncident.incident_id, { exact: true }).waitFor();
      await operator.getByText(obstacleIncident.text, { exact: true }).waitFor();
      await page.getByRole('button', { name: 'Storage cleared' }).click();
      await ask('What happened just now?', /interrupted goal stayed stopped/);
      await operator.getByText('Receiving to Storage · Interrupted', { exact: true }).waitFor();
      assert.equal(await operator.getByRole('listitem').filter({ hasText: 'I requested operator assistance.' }).count(), 1);
      assert.equal(await operator.getByText(obstacleIncident.incident_id, { exact: true }).count(), 1);
    }
    await page.getByRole('button', { name: 'Reset replay' }).click();
    assert.equal(await aid.count(), 0);
    assert.equal(await reply.innerText(), '');
    assert.deepEqual(errors, []);
    assert.ok(methods.length > 0 && methods.every(method => method === 'GET'));
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await page.close();
  }
  console.log(JSON.stringify({
    widths,
    runs: recordings.map(({ id, samples }) => ({
      id, session: samples[0].provenance.session, goalId: samples[0].provenance.goalId,
      source: samples[0].provenance.captureSha256, outcome: samples.at(-1).supervisor,
      verification: samples.at(-1).verification,
    })),
    healthReason: abort.healthReason, assistanceEvents: 1, recoveryTime: recovery.phaseTime,
    blockedAssistanceEvents: blocked?.samples.at(-1).recentEvents.filter(event => event.kind === 'assistance-requested').length,
    obstacleIncident,
  }, null, 2));
} finally {
  await browser?.close();
  await new Promise(resolve => bridge.close(resolve));
}
