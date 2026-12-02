import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { createRequire } from 'node:module';
import { setTimeout as delay } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';

const require = createRequire(import.meta.url);
const { chromium } = require(process.env.RBW_PLAYWRIGHT_MODULE || 'playwright');
const channel = process.env.RBW_CHROMIUM_CHANNEL || 'msedge';
const config = fileURLToPath(new URL('./camera-gateway.yml', import.meta.url));
const player = 'http://127.0.0.1:18889/front-fixture/';
const consolePlayer = 'http://127.0.0.1:4197/cameras/live';
const dual = process.argv.includes('--dual');
const inConsole = dual || process.argv.includes('--console');

function launch(binary, args, env = process.env) {
  const child = spawn(binary, args, { env, stdio: ['ignore', 'pipe', 'pipe'], windowsHide: true });
  let output = '';
  let ended;
  const collect = chunk => { output = (output + String(chunk)).slice(-12_000); };
  child.stdout.on('data', collect);
  child.stderr.on('data', collect);
  const done = new Promise(resolve => {
    child.once('error', error => resolve(ended = error.message));
    child.once('close', (code, signal) => resolve(ended = `exit ${code ?? signal}`));
  });
  return {
    diagnostics: () => `${binary}: ${ended ?? 'running'}\n${output}`,
    hasOutput: pattern => pattern.test(output) && !ended,
    async stop() {
      if (!ended) child.kill();
      await done;
    },
  };
}

function publish(id, [width, height]) {
  return launch(process.env.RBW_FFMPEG || 'ffmpeg', ['-nostdin', '-hide_banner', '-loglevel', 'warning',
    '-re', '-f', 'lavfi', '-i', `testsrc2=size=${width}x${height}:rate=15`, '-an', '-c:v', 'libx264',
    '-threads:v', '1', '-preset', 'ultrafast', '-tune', 'zerolatency', '-profile:v', 'baseline',
    '-pix_fmt', 'yuv420p', '-g', '15', '-bf', '0', '-f', 'rtsp', '-rtsp_transport', 'tcp', '-pkt_size', '1200',
    `rtsp://127.0.0.1:18554/${id}-fixture`]);
}

async function readiness(listener, pattern) {
  for (let attempt = 0; attempt < 40; attempt++) {
    if (listener.hasOutput(pattern)) return;
    await delay(100);
  }
  throw new Error(`Timed out waiting for gateway event ${pattern}`);
}

function cameraPanel(page, id) {
  return inConsole ? page.locator(`[data-camera="${id}"]`) : page;
}

async function monitor(page, id) {
  const panel = cameraPanel(page, id);
  const selector = inConsole ? `[data-camera="${id}"] video` : 'video';
  const video = page.locator(selector);
  await video.evaluate(element => {
    const frames = { total: 0, width: 0, height: 0, run: 0 };
    element.fixtureFrames = frames;
    function count(_now, { width, height }) {
      frames.run = frames.width === width && frames.height === height ? frames.run + 1 : 1;
      Object.assign(frames, { total: frames.total + 1, width, height });
      element.requestVideoFrameCallback(count);
    }
    element.requestVideoFrameCallback(count);
  });
  return {
    id, panel, video,
    frames: () => video.evaluate(element => element.fixtureFrames),
    streamId: () => video.evaluate(element => element.srcObject instanceof MediaStream ? element.srcObject.id : null),
    async expectFrames([width, height], timeout = 8000) {
      await page.waitForFunction(({ selector, width, height }) => {
        const frames = document.querySelector(selector)?.fixtureFrames;
        return frames?.width === width && frames.height === height && frames.run >= 5;
      }, { selector, width, height }, { timeout });
      assert.ok(await this.streamId());
      if (inConsole) await panel.getByText('Receiving video', { exact: true }).waitFor();
    },
  };
}

async function checkOutage(feed, size, other) {
  const initial = await feed.frames();
  const otherId = await other?.streamId();
  await publishers[feed.id].stop();
  const interruptedAt = performance.now();
  let detectionMs = null;
  if (inConsole) {
    await feed.panel.getByText('Feed interrupted', { exact: true }).waitFor({ timeout: 2250 });
    detectionMs = Math.round(performance.now() - interruptedAt);
    assert.equal(await feed.video.evaluate(element => element.srcObject), null);
    assert.ok(await feed.panel.getByText('Reconnecting…', { exact: true }).isVisible());
  } else await delay(1000);
  const quietFrom = (await feed.frames()).total;
  const otherBefore = (await other?.frames())?.total;
  await delay(1500);
  assert.equal((await feed.frames()).total - quietFrom, 0, 'Video advanced with the sender stopped.');
  const unaffectedFrames = other ? (await other.frames()).total - otherBefore : null;
  if (other) {
    assert.ok(unaffectedFrames >= 8, 'The unaffected feed must continue presenting video.');
    assert.equal(await other.panel.getAttribute('data-state'), 'receiving');
    assert.equal(await other.streamId(), otherId, 'The unaffected feed must keep its stream during an outage.');
  }

  const start = performance.now();
  publishers[feed.id] = publish(feed.id, size);
  await feed.expectFrames(size, inConsole ? 8000 : 35_000);
  const recovery = await feed.frames();
  assert.ok(recovery.total >= quietFrom + 5);
  if (other) assert.equal(await other.streamId(), otherId, 'Recovery must only affect the interrupted feed.');
  return { id: feed.id, initial, detectionMs, quietWindowMs: 1500, presentedDuringQuietWindow: 0,
    unaffectedFrames, recovery, processStartToFiveNewFramesMs: Math.round(performance.now() - start) };
}

const mediaEnv = Object.fromEntries(Object.entries(process.env).filter(([name]) => !/^MTX_/i.test(name)));
const gateway = launch(process.env.RBW_MEDIAMTX || 'mediamtx', [config], mediaEnv);
const publishers = {};
let browser;
try {
  await readiness(gateway, /\[WebRTC\] started with listeners on 127\.0\.0\.1:18889/);
  browser = await chromium.launch({ channel });
  const page = await browser.newPage({ viewport: process.argv.includes('--mobile')
    ? { width: 390, height: 844 } : { width: 1440, height: 900 } });
  if (inConsole) {
    assert.ok((await page.goto(consolePlayer))?.ok(), 'Start the built console on port 4197 with the fixture feed configured.');
    for (const id of dual ? ['front', 'rear'] : ['front']) {
      await cameraPanel(page, id).getByText('Waiting for video', { exact: true }).waitFor({ timeout: 7500 });
    }
    await page.getByText('Test footage streamed in real time').waitFor();
  }
  const frontSize = [640, 360];
  const rearSize = [512, 288];
  publishers.front = publish('front', frontSize);
  if (dual) publishers.rear = publish('rear', rearSize);
  await readiness(gateway, /\[path front-fixture\] stream is available and online, 1 track \(H264\)/);
  if (!inConsole) await page.goto(player);
  const front = await monitor(page, 'front');
  const rear = dual ? await monitor(page, 'rear') : null;
  await front.expectFrames(frontSize, 15_000);
  if (rear) {
    await rear.expectFrames(rearSize);
    const frontId = await front.streamId();
    const rearId = await rear.streamId();
    assert.notEqual(frontId, rearId);
    const focus = page.getByRole('group', { name: 'Focus camera' });
    assert.equal(await focus.getByRole('button', { name: 'Front camera' }).getAttribute('aria-pressed'), 'true');
    await focus.getByRole('button', { name: 'Rear camera' }).click();
    assert.equal(await rear.panel.getAttribute('data-focused'), 'true');
    assert.equal(await front.panel.getAttribute('data-focused'), 'false');
    await Promise.all([front.expectFrames(frontSize), rear.expectFrames(rearSize)]);
    assert.equal(await front.streamId(), frontId);
    assert.equal(await rear.streamId(), rearId);
  }
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  const frontOutage = await checkOutage(front, [480, 270], rear);
  const result = rear
    ? { focusSwitchPreservedStreams: true, outages: [frontOutage, await checkOutage(rear, [320, 180], front)] }
    : frontOutage;
  console.log(JSON.stringify({ source: 'ffmpeg-testsrc2', link: 'RTSP/TCP → MediaMTX → WebRTC, loopback',
    browserView: inConsole ? 'camera-bench' : 'gateway-stock-player', viewport: page.viewportSize(), ...result }, null, 2));
} catch (error) {
  console.error(gateway.diagnostics());
  for (const publisher of Object.values(publishers)) console.error(publisher.diagnostics());
  throw error;
} finally {
  await Promise.allSettled([browser?.close(), ...Object.values(publishers).map(publisher => publisher.stop()), gateway.stop()]);
}
