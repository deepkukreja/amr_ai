import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { resolve } from 'node:path';
import { createBridge } from '../server/bridge.mjs';
import { actorInRoute } from '../src/surround-replay.js';

const [capture, screenshots] = process.argv.slice(2);
assert.ok(capture, 'Usage: node benchmarks/check-doorway-workspace.mjs CAPTURE_OR_PREVIEW_URL [SCREENSHOTS]');
const currentPreview = /^http:\/\/127\.0\.0\.1:\d+$/.test(capture);
const bridge = currentPreview ? null : createBridge({ doorwayFile: resolve(capture) });
if (bridge) await new Promise((ready, reject) => {
  bridge.once('error', reject);
  bridge.listen(0, '127.0.0.1', ready);
});
const origin = currentPreview ? capture : `http://127.0.0.1:${bridge.address().port}`;
const require = createRequire(import.meta.url);
const { chromium } = require(process.env.RBW_PLAYWRIGHT_MODULE || 'playwright');
const source = '/?source=doorway-replay';
const endpoint = `${origin}/api/v1/replay?scenario=doorway-replay`;
let browser;
try {
  const recorded = await (await fetch(endpoint)).json();
  const crossing = recorded.frames.find(frame => frame.camera && frame.cloud && actorInRoute(frame));
  const gap = recorded.frames.find(frame => !frame.camera && frame.cloud && frame.actor);
  const confirmed = recorded.frames.find(frame => frame.obstruction?.state === 'confirmed');
  const tentative = recorded.frames.find(frame => frame.stampMs < confirmed?.stampMs && frame.obstruction?.state === 'tentative');
  assert.ok(crossing && gap);
  browser = await chromium.launch({ channel: process.env.RBW_CHROMIUM_CHANNEL || 'msedge', args: ['--enable-unsafe-swiftshader'] });
  const results = [];
  for (const width of [1440, 390, 320]) {
    const page = await browser.newPage({ viewport: { width, height: 900 } });
    page.setDefaultTimeout(7000);
    const errors = [];
    let recordings = 0;
    page.on('pageerror', error => errors.push(error.message));
    page.on('request', request => { if (request.url() === endpoint) recordings++; });
    await page.goto(origin + source);
    const views = page.getByRole('group', { name: 'Workspace view' });
    const select = label => views.getByRole('button', { name: label, exact: true });
    await select('Map').waitFor({ timeout: 3500 });
    const timeline = page.getByRole('region', { name: 'Scenario timeline' });
    const seek = timeline.getByRole('slider', { name: 'Seek recording' });
    await seek.fill(String(crossing.stampMs));
    const map = page.getByRole('region', { name: 'World view', exact: true });
    const surround = page.getByRole('region', { name: 'Surround view', exact: true });
    const camera = page.getByRole('region', { name: 'Recorded camera', exact: true });
    const evidence = page.getByRole('status', { name: 'Obstruction evidence' });
    const marker = camera.locator('[data-obstruction-box] rect');
    assert.equal(await map.getAttribute('data-source-stamp'), String(crossing.sourceStampMs));
    assert.equal(await map.getAttribute('data-view'), 'occupancy');
    await map.getByText('Simulator person', { exact: true }).waitFor();
    for (const [label, surface, attribute, stamp] of [
      ['Map', map, 'data-source-stamp', crossing.sourceStampMs],
      ['Surround', surround, 'data-source-stamp', crossing.sourceStampMs],
      ['Cameras', camera, 'data-camera-stamp', crossing.camera.stampMs],
    ]) {
      await select(label).click();
      await surface.waitFor();
      assert.equal(await surface.getAttribute(attribute), String(stamp), label);
      assert.equal(await select(label).getAttribute('aria-pressed'), 'true');
      assert.equal(await seek.inputValue(), String(crossing.stampMs));
      assert.equal(await timeline.count(), 1);
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
      if (screenshots && width !== 320) {
        await page.screenshot({ path: resolve(screenshots, `doorway-${label.toLowerCase()}-${width}.png`) });
      }
    }
    if (confirmed) {
      assert.ok(tentative);
      await seek.fill(String(tentative.stampMs));
      await evidence.getByText('Confirming obstruction', { exact: true }).waitFor();
      assert.equal(await marker.count(), 0);
      await seek.fill(String(confirmed.stampMs));
      await evidence.getByText('Obstruction confirmed', { exact: true }).waitFor();
      await marker.waitFor();
      assert.equal(await camera.getAttribute('data-camera-stamp'), String(confirmed.obstruction.marker.stampMs));
      const [left, top, right, bottom] = confirmed.obstruction.marker.box;
      for (const [attribute, value] of Object.entries({ x: left, y: top, width: right - left, height: bottom - top })) {
        assert.equal(Number(await marker.getAttribute(attribute)), value);
      }
      if (screenshots) await page.screenshot({ path: resolve(screenshots, `doorway-obstruction-${width}.png`) });
      for (const label of ['Map', 'Surround', 'Cameras']) {
        await select(label).click();
        await evidence.getByText('Obstruction confirmed', { exact: true }).waitFor();
        assert.equal(await seek.inputValue(), String(confirmed.stampMs));
      }
      await marker.waitFor();
      await seek.fill(String(tentative.stampMs));
      await evidence.getByText('Confirming obstruction', { exact: true }).waitFor();
      assert.equal(await marker.count(), 0);
    }
    assert.equal(recordings, 1);
    await seek.fill(String(gap.stampMs));
    await camera.getByText('Front camera unavailable', { exact: true }).waitFor();
    const gapStatus = confirmed ? 'No obstruction observed by LiDAR' : 'Obstruction evidence unavailable';
    await evidence.getByText(gapStatus, { exact: true }).waitFor();
    assert.equal(await marker.count(), 0);
    assert.equal(await camera.locator('img').count(), 0);
    await select('Surround').click();
    await surround.locator('canvas[data-person-models="1"]').waitFor();
    assert.equal(await surround.getAttribute('data-source-stamp'), String(gap.sourceStampMs));
    assert.equal(await surround.getAttribute('data-lidar'), 'available');
    await page.getByRole('button', { name: 'Jump to crossing' }).click();
    const beforePlay = Number(await seek.inputValue());
    await timeline.getByRole('button', { name: 'Play playback' }).click();
    await select('Cameras').click();
    await page.waitForFunction(previous => Number(document.querySelector('[aria-label="Seek recording"]').value) > previous, beforePlay);
    assert.equal(await timeline.getByRole('button', { name: 'Pause playback' }).count(), 1);
    await timeline.getByRole('button', { name: 'Pause playback' }).click();
    assert.equal(recordings, 1);

    await page.goto(origin + '/cameras/scene?source=doorway');
    await page.waitForURL(`**${source}&view=surround`);
    await select('Surround').waitFor();
    assert.equal(await select('Surround').getAttribute('aria-pressed'), 'true');

    await page.goto(origin + '/cameras/scene');
    await page.getByRole('combobox', { name: 'Scene source' }).selectOption('doorway');
    await page.waitForURL(`**${source}&view=surround`);
    if (width === 1440) {
      await page.goto(origin + '/cameras/replay');
      await page.getByLabel('Maneuver').selectOption('crossing');
      await page.getByRole('link', { name: 'Review recorded crossing' }).click();
      await page.waitForURL(`**${source}&view=surround`);
      await select('Surround').waitFor();
    }
    assert.deepEqual(errors, []);
    results.push({ width, crossing: crossing.sourceStampMs, cameraGap: gap.sourceStampMs, singleRecordingRequest: true,
      confirmedObstruction: confirmed?.sourceStampMs ?? null });
    await page.close();
  }
  const page = await browser.newPage();
  await page.route(`${origin}/api/v1/config`, async route => {
    const response = await route.fetch();
    const config = await response.json();
    config.scenarios = config.scenarios.filter(scenario => scenario.id !== 'doorway-replay');
    await route.fulfill({ response, json: config });
  });
  await page.goto(origin + source);
  await page.getByText('Doorway recording unavailable', { exact: true }).waitFor();
  assert.equal(await page.getByRole('slider', { name: 'Seek recording' }).count(), 0);
  console.log(JSON.stringify({ origin, results, missingRecording: true,
    confirmedFrames: recorded.frames.filter(frame => frame.obstruction?.state === 'confirmed').length }, null, 2));
} finally {
  await browser?.close();
  if (bridge) await new Promise(resolve => bridge.close(resolve));
}
