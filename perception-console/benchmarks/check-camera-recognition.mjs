import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { createRequire } from 'node:module';
import { resolve } from 'node:path';
import { createBridge } from '../server/bridge.mjs';
import { qualityLabels, recognitionAnswers, recognitionFps, recognitionSchedule } from '../src/camera-recognition.js';

const packDir = process.argv[2];
assert.ok(packDir, 'Usage: node benchmarks/check-camera-recognition.mjs PACK_DIRECTORY');
const require = createRequire(import.meta.url);
const { chromium } = require(process.env.RBW_PLAYWRIGHT_MODULE || 'playwright');
const server = createBridge({ recognitionDirectory: resolve(packDir) });
await new Promise((resolve, reject) => {
  server.once('error', reject);
  server.listen(4198, '127.0.0.1', resolve);
});
const origin = 'http://127.0.0.1:4198';
const endpoint = `${origin}/api/v1/camera-recognition`;
let browser;
try {
  const response = await fetch(endpoint);
  assert.equal(response.status, 200);
  const pack = await response.json();
  assert.equal((await fetch(`${endpoint}/${'0'.repeat(64)}/reverse-dock/full-260.mp4`)).status, 404);
  assert.equal((await fetch(endpoint, { method: 'POST' })).status, 405);
  browser = await chromium.launch({ channel: process.env.RBW_CHROMIUM_CHANNEL || 'msedge' });
  const results = [];
  for (const sequence of [1, 5]) {
    const width = sequence === 1 ? 1440 : 390;
    const page = await browser.newPage({ viewport: { width, height: 900 } });
    const errors = [];
    const mediaRequests = [];
    page.on('pageerror', error => errors.push(error.message));
    page.on('request', request => {
      if (request.url().startsWith(`${endpoint}/`) && request.url().endsWith('.mp4')) mediaRequests.push(request.url());
    });
    await page.goto(`${origin}/cameras`);
    await page.getByRole('heading', { name: 'Camera feeds', exact: true }).waitFor({ timeout: 4000 });
    const tools = page.getByRole('complementary', { name: 'Replay and review' });
    const replay = tools.getByRole('link', { name: 'Camera simulation' });
    assert.equal(await replay.getAttribute('href'), '/cameras/replay');
    await tools.getByRole('link', { name: 'Recognition test' }).click();
    await page.getByRole('heading', { name: 'Recognition test', exact: true }).waitFor();
    assert.equal(await page.locator('main img').count(), 0);
    assert.equal(await page.getByLabel('Sequence').isVisible(), false);
    await page.getByText('Session settings', { exact: true }).click();
    await page.getByLabel('Sequence').selectOption(String(sequence));
    await page.getByRole('button', { name: 'Start session' }).click();
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth));
    const analysis = [];
    for (const [index, { clip, quality }] of recognitionSchedule(pack.clips, sequence).entries()) {
      const watched = page.getByRole('region', { name: `Clip ${index + 1} of 4`, exact: true });
      const start = watched.getByRole('button', { name: 'Play clip' });
      const mark = watched.getByRole('button', { name: 'Mark hazard' });
      await start.click();
      await mark.waitFor();
      assert.ok(!(await watched.innerText()).includes(quality));
      if (clip.id === 'reverse-dock' && sequence === 1) {
        await page.evaluate(() => {
          Object.defineProperty(document, 'hidden', { configurable: true, value: true });
          document.dispatchEvent(new Event('visibilitychange'));
          delete document.hidden;
        });
        assert.match(await page.getByRole('alert').textContent(), /clip left the screen/);
        await watched.getByRole('button', { name: 'Retry clip' }).click();
        await start.click();
        await mark.waitFor();
      }
      const answer = clip.id === 'reverse-dock' ? 'Barrier'
        : clip.id === 'doorway-crossing' ? 'Person'
          : clip.id === 'forecourt-crossing' && sequence === 1 ? 'Moving vehicle' : null;
      if (answer) {
        if (clip.id !== 'doorway-crossing' || sequence === 5) {
          await page.waitForFunction(seconds => document.querySelector('video').currentTime > seconds,
            clip.onsetFrame / 15 + 0.35);
        }
        await mark.click();
        assert.equal(await page.locator('video').isVisible(), false);
        await page.getByRole('button', { name: answer, exact: true }).click();
      }
      const outcome = clip.id === 'clear-view' ? 'clear' : clip.id === 'reverse-dock' ? 'correct'
        : clip.id === 'doorway-crossing' ? (sequence === 1 ? 'early' : 'correct')
          : sequence === 1 ? 'incorrect' : 'missed';
      analysis.push({ clip: clip.id, quality, outcome });
    }
    await page.getByRole('heading', { name: 'Session results' }).waitFor();
    const pending = page.waitForEvent('download');
    await page.getByRole('button', { name: 'Download CSV' }).click();
    const csv = await readFile(await (await pending).path(), 'utf8');
    const rows = csv.trim().split('\n').slice(1).map(line => line.split(','));
    assert.equal(rows.length, 4);
    rows.forEach((row, index) => {
      const { clip, quality, outcome } = analysis[index];
      assert.deepEqual([row[2], row[3], row[5], row[8], row[11]], [pack.id, String(sequence), clip, quality, outcome]);
      if (outcome === 'correct') assert.ok(Number(row[12]) > 0);
      if (['missed', 'clear', 'early'].includes(outcome)) assert.equal(row[12], '');
      assert.ok(Number(row[13]) > 0 && Number(row[13]) <= width);
      assert.equal(Number(row[14]), sequence === 1 && index === 0 ? 1 : 0);
    });
    const review = page.getByRole('region', { name: 'Review clips' });
    await review.waitFor({ timeout: 3000 });
    for (const [index, { clip, quality }] of recognitionSchedule(pack.clips, sequence).entries()) {
      const select = review.getByRole('button', { name: new RegExp(`^Clip ${index + 1}\\b`) });
      await select.click();
      assert.equal(await select.getAttribute('aria-pressed'), 'true');
      const video = review.getByLabel('Recorded clip playback');
      await video.waitFor();
      await page.waitForFunction(() => document.querySelector('video')?.readyState >= 1);
      assert.equal(mediaRequests.at(-1), `${endpoint}/${pack.id}/${clip.id}/${quality}.mp4`);
      assert.equal(await video.evaluate(media => media.controls && media.paused), true);
      assert.ok(await review.getByText(qualityLabels[quality], { exact: true }).count());
      assert.ok(await review.getByText(clip.reference, { exact: true }).count());
      assert.equal(await review.locator('dd').first().textContent(), clip.answer ? recognitionAnswers[clip.answer] : 'No hazard');
      const cue = review.getByRole('button', { name: 'Go to scoring cue' });
      if (clip.onsetFrame === null) assert.equal(await cue.count(), 0);
      else {
        await cue.click();
        const target = clip.onsetFrame / recognitionFps;
        await page.waitForFunction(time => {
          const media = document.querySelector('video');
          return media.paused && !media.seeking && media.readyState >= 2 && Math.abs(media.currentTime - time) < 0.07;
        }, target);
      }
      if (clip.id === 'doorway-crossing') {
        const doorway = review.getByRole('link', { name: 'Open doorway replay in a new tab' });
        assert.equal(await doorway.getAttribute('href'), '/?source=doorway-replay&view=surround');
        assert.equal(await doorway.getAttribute('target'), '_blank');
      }
    }
    await page.setViewportSize({ width: 320, height: 760 });
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth));
    await page.getByRole('button', { name: 'New session' }).click();
    await page.getByRole('button', { name: 'Start session' }).waitFor();
    assert.equal(await review.count(), 0);
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth));
    assert.deepEqual(errors, []);
    results.push({ width, sequence, observations: analysis, reviewed: 4, narrowWidth: 320 });
    await page.close();
  }
  console.log(JSON.stringify({ pack: pack.id, results }, null, 2));
} finally {
  await browser?.close();
  await new Promise(resolve => server.close(resolve));
}
