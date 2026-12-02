import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { createRequire } from 'node:module';
import { setTimeout as delay } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';

const require = createRequire(import.meta.url);
const { chromium } = require(process.env.RBW_PLAYWRIGHT_MODULE || 'playwright');
const channel = process.env.RBW_CHROMIUM_CHANNEL || 'msedge';
const config = fileURLToPath(new URL('./camera-gateway.yml', import.meta.url));
const ingest = 'rtsp://127.0.0.1:18554/front-fixture';
const player = 'http://127.0.0.1:18889/front-fixture/';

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

function publish(size) {
  return launch(process.env.RBW_FFMPEG || 'ffmpeg', ['-nostdin', '-hide_banner', '-loglevel', 'warning',
    '-re', '-f', 'lavfi', '-i', `testsrc2=size=${size}:rate=15`, '-an', '-c:v', 'libx264',
    '-threads:v', '1', '-preset', 'ultrafast', '-tune', 'zerolatency', '-profile:v', 'baseline',
    '-pix_fmt', 'yuv420p', '-g', '15', '-bf', '0', '-f', 'rtsp', '-rtsp_transport', 'tcp', '-pkt_size', '1200', ingest]);
}

async function readiness(listener, pattern) {
  for (let attempt = 0; attempt < 40; attempt++) {
    if (listener.hasOutput(pattern)) return;
    await delay(100);
  }
  throw new Error(`Timed out waiting for gateway event ${pattern}`);
}

const mediaEnv = Object.fromEntries(Object.entries(process.env).filter(([name]) => !/^MTX_/i.test(name)));
const gateway = launch(process.env.RBW_MEDIAMTX || 'mediamtx', [config], mediaEnv);
let browser;
let publisher;
try {
  await readiness(gateway, /\[WebRTC\] started with listeners on 127\.0\.0\.1:18889/);
  publisher = publish('640x360');
  await readiness(gateway, /\[path front-fixture\] stream is available and online, 1 track \(H264\)/);
  browser = await chromium.launch({ channel });
  const page = await browser.newPage();
  await page.goto(player);
  const video = page.locator('video');
  await video.evaluate(element => {
    window.fixtureFrames = { total: 0, width: 0, height: 0, run: 0 };
    function count(_now, { width, height }) {
      const frames = window.fixtureFrames;
      frames.run = frames.width === width && frames.height === height ? frames.run + 1 : 1;
      Object.assign(frames, { total: frames.total + 1, width, height });
      element.requestVideoFrameCallback(count);
    }
    element.requestVideoFrameCallback(count);
  });
  const readFrames = () => page.evaluate(() => window.fixtureFrames);
  const expectFrames = (width, height, timeout) => page.waitForFunction(({ width, height }) => {
    const frames = window.fixtureFrames;
    return frames.width === width && frames.height === height && frames.run >= 5;
  }, { width, height }, { timeout });

  await expectFrames(640, 360, 15_000);
  const initial = await readFrames();
  assert.equal(await video.evaluate(element => element.srcObject instanceof MediaStream), true);
  await publisher.stop();
  await delay(1000);
  const quietFrom = (await readFrames()).total;
  await delay(1500);
  assert.equal((await readFrames()).total - quietFrom, 0, 'Video advanced with the sender stopped.');

  const start = performance.now();
  publisher = publish('480x270');
  await expectFrames(480, 270, 35_000);
  const recovery = await readFrames();
  assert.ok(recovery.total >= quietFrom + 5);
  assert.equal(await video.evaluate(element => element.srcObject instanceof MediaStream), true);
  console.log(JSON.stringify({ source: 'ffmpeg-testsrc2', link: 'RTSP/TCP → MediaMTX → WebRTC, loopback',
    initial, quietWindowMs: 1500, presentedDuringQuietWindow: 0,
    recovery, processStartToFiveNewFramesMs: Math.round(performance.now() - start) }, null, 2));
} catch (error) {
  console.error(gateway.diagnostics());
  if (publisher) console.error(publisher.diagnostics());
  throw error;
} finally {
  await Promise.allSettled([browser?.close(), publisher?.stop(), gateway.stop()]);
}
