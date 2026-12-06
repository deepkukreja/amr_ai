import assert from 'node:assert/strict';
import { mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { createRequire } from 'node:module';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createBridge } from '../server/bridge.mjs';

const [doorwayFile, crossingFile, guardedOutcomeFile] = process.argv.slice(2);
assert.ok(doorwayFile && crossingFile && guardedOutcomeFile,
  'Usage: node benchmarks/check-behavior-replay.mjs DOORWAY_REPLAY CROSSING_REPLAY GUARDED_GOAL_LOG');
const require = createRequire(import.meta.url);
const { chromium } = require(process.env.RBW_PLAYWRIGHT_MODULE || 'playwright');
const temporary = await mkdtemp(join(tmpdir(), 'rbw-behavior-replay-'));
const readOnlyRequests = [];
const bridges = [];
let browser;

async function start(options) {
  const bridge = createBridge(options);
  await new Promise((ready, reject) => {
    bridge.once('error', reject);
    bridge.listen(0, '127.0.0.1', ready);
  });
  bridges.push(bridge);
  return `http://127.0.0.1:${bridge.address().port}`;
}

const behavior = async origin => {
  const response = await fetch(origin + '/api/v1/behavior-replay');
  assert.equal(response.status, 200);
  const bytes = await response.text();
  assert.ok(!bytes.includes('jpeg') && !bytes.includes('occupancy'));
  return { ...JSON.parse(bytes), bytes: Buffer.byteLength(bytes) };
};

try {
  const origin = await start({ doorwayFile, crossingFile, guardedOutcomeFile });
  const payload = await behavior(origin);
  const [doorway, crossing] = payload.recordings;
  assert.equal(doorway.id, 'doorway-replay');
  assert.equal(crossing.id, 'crossing-slam');
  assert.notEqual(doorway.samples[0].provenance.captureSha256, crossing.samples[0].provenance.captureSha256);
  assert.equal(doorway.samples.length, 120);
  assert.equal(crossing.samples.length, 53);
  const confirmed = doorway.samples.filter(sample => sample.obstruction.state === 'confirmed');
  const loss = doorway.samples.find(sample => sample.recentEvents.some(event => event.kind === 'camera-lost'));
  const restoration = doorway.samples.find(sample => sample.recentEvents.some(event => event.kind === 'camera-restored'));
  assert.equal(confirmed.length, 5);
  assert.equal(confirmed[0].sourceStampMs, 18800);
  assert.equal(confirmed[0].obstruction.identity, 'unknown');
  assert.equal(loss.sourceStampMs, 24200);
  assert.equal(restoration.sourceStampMs, 25400);
  assert.equal(loss.sensors.camera.state, 'unknown');
  assert.equal(loss.sensors.lidar.state, 'observed');
  assert.ok(doorway.samples.every(sample => sample.assistance === null && sample.supervisor === null));
  assert.ok(crossing.samples.slice(0, -1).every(sample => sample.assistance === null && sample.supervisor === null));
  const terminal = crossing.samples.at(-1);
  assert.equal(terminal.sourceStampMs, null);
  assert.equal(terminal.assistance.sourceStampMs, null);
  assert.equal(terminal.supervisor.reason, 'LOCAL_INHIBIT_OR_STATUS_LOSS');
  assert.equal(terminal.recentEvents.filter(event => event.kind === 'assistance-requested').length, 1);

  const invalidResult = join(temporary, 'other-goal.log');
  const otherCapture = join(temporary, 'other-crossing.json');
  await writeFile(invalidResult, JSON.stringify({
    accepted: true, status: 6, error_code: 60002, reason: 'LOCAL_INHIBIT_OR_STATUS_LOSS',
  }));
  await writeFile(otherCapture, Buffer.concat([await readFile(crossingFile), Buffer.from('\n')]));
  const fallbacks = await Promise.all([
    start({ crossingFile, guardedOutcomeFile: join(temporary, 'missing.log') }),
    start({ crossingFile, guardedOutcomeFile: invalidResult }),
    start({ crossingFile: otherCapture, guardedOutcomeFile }),
  ]);
  for (const alternate of fallbacks) {
    const { recordings } = await behavior(alternate);
    assert.equal(recordings[0].samples.length, 52);
    assert.ok(recordings[0].samples.every(sample => sample.assistance === null && sample.supervisor === null));
  }

  browser = await chromium.launch({ channel: process.env.RBW_CHROMIUM_CHANNEL || 'msedge' });
  const layouts = [];
  const answers = [];
  for (const width of [1440, 390, 320]) {
    const page = await browser.newPage({ viewport: { width, height: 900 } });
    page.setDefaultTimeout(7000);
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    page.on('request', request => readOnlyRequests.push(request.method()));
    await page.goto(origin + '/behavior-replay');
    const box = page.getByRole('textbox', { name: 'Question' });
    const reply = page.getByRole('status', { name: 'Robot reply' });
    const ask = async (prompt, expected, lang) => {
      await box.fill(prompt);
      await page.getByRole('button', { name: 'Ask', exact: true }).click();
      assert.match(await reply.innerText(), expected);
      assert.equal(await reply.getAttribute('lang'), lang);
      if (width === 1440) answers.push({ prompt, reply: await reply.innerText() });
    };
    const operator = page.getByRole('region', { name: 'Operator status' });
    const aid = operator.getByText('Operator assistance requested', { exact: true });
    const select = page.getByRole('combobox', { name: 'Recording' });
    await ask('Where are you going?', /far side of the doorway/, 'en');
    await ask('आप कहाँ जा रहे हैं?', /दरवाज़े के उस पार/, 'hi');
    await ask('Tum kahan ja rahe ho?', /doorway ke us paar/, 'hi-Latn');
    await page.getByRole('button', { name: 'First confirmed obstruction' }).click();
    await operator.getByText('Confirmed · identity unknown', { exact: true }).waitFor();
    await ask('Why did you stop?', /unknown/, 'en');
    await page.getByRole('button', { name: 'Camera loss', exact: true }).click();
    await operator.getByText('Unknown · sample unavailable', { exact: true }).first().waitFor();
    await ask('What happened just now?', /camera feed went missing/, 'en');
    await ask('अभी क्या हुआ?', /कैमरे का फ़ीड/, 'hi');
    await ask('Abhi kya hua?', /camera feed gayab/, 'hi-Latn');
    assert.equal(await aid.count(), 0);

    await select.selectOption('crossing-slam');
    assert.equal(await box.inputValue(), '');
    assert.equal(await reply.innerText(), '');
    const slider = page.getByRole('slider', { name: 'Playback position' });
    await slider.fill(String(crossing.samples.length - 2));
    assert.equal(await aid.count(), 0);
    await page.getByRole('button', { name: 'Play', exact: true }).click();
    await aid.waitFor();
    assert.equal(await aid.count(), 1);
    const reason = operator.getByText('The supervisor stopped the mission because of a local inhibit or loss of the status signal.', { exact: false });
    await reason.waitFor();
    await ask('Why did you stop?', /local inhibit or loss of the status signal/, 'en');
    assert.ok((await reason.innerText()).startsWith(await reply.innerText()));
    await ask('आप क्यों रुके?', /स्थानीय रोक लगी या स्थिति का सिग्नल नहीं मिला/, 'hi');
    await ask('Aap kyun ruke?', /local inhibit laga ya status signal nahi mila/, 'hi-Latn');
    await ask('What happened just now?', /requested operator assistance/, 'en');
    await page.getByRole('button', { name: 'Recorded outcome', exact: true }).click();
    assert.equal(await aid.count(), 1);
    assert.equal(await operator.getByRole('listitem').filter({ hasText: 'I requested operator assistance.' }).count(), 1);
    await page.getByRole('button', { name: 'Reset replay' }).click();
    assert.equal(await aid.count(), 0);
    assert.equal(await reply.innerText(), '');
    await select.selectOption('doorway-replay');
    assert.equal(await operator.getByText('No recent events.', { exact: true }).count(), 1);
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    assert.deepEqual(errors, []);
    layouts.push(width);
    await page.close();
  }
  assert.ok(readOnlyRequests.length);
  assert.ok(readOnlyRequests.every(method => method === 'GET'));
  console.log(JSON.stringify({
    layouts, answers, payloadBytes: payload.bytes, confirmed: confirmed.length,
    firstConfirmedSourceMs: confirmed[0].sourceStampMs, cameraLossSourceMs: loss.sourceStampMs,
    cameraRestoredSourceMs: restoration.sourceStampMs, supervisor: terminal.supervisor,
    assistanceEvents: 1, missingAndMismatchedInputs: fallbacks.length,
  }, null, 2));
} finally {
  await browser?.close();
  await Promise.all(bridges.map(bridge => new Promise(resolve => bridge.close(resolve))));
  await rm(temporary, { recursive: true, force: true });
}
