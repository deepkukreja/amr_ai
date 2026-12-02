import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { setTimeout as delay } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';
import { createServer } from 'vite';
import { liveCameraSlots } from '../server/live-camera.mjs';
import { openCameraUdpLink } from './camera-udp-link.mjs';
import { launch, publish, readiness } from './camera-gateway-tools.mjs';

const require = createRequire(import.meta.url);
const { chromium } = require(process.env.RBW_PLAYWRIGHT_MODULE || 'playwright');
const config = fileURLToPath(new URL('./camera-gateway.yml', import.meta.url));
const origin = 'http://127.0.0.1:4198';
const gatewayHost = 'http://127.0.0.1:19889';
const icePort = 19189;
const rtspPort = 19554;
const slots = ['front', 'rear'];
const full = { width: 640, height: 360, fps: 15, kbps: 260 };
const preview = { width: 320, height: 180, fps: 7, kbps: 85 };
const constrained = { rateKbps: 420, delayMs: 65 };
const profiles = [
  { id: 'unshaped', link: {}, encoders: [full, full] },
  { id: 'two-full', link: constrained, encoders: [full, full] },
  { id: 'front-focused', link: constrained, encoders: [full, preview], focus: 'front' },
  { id: 'rear-focused', link: constrained, encoders: [preview, full], focus: 'rear' },
];
const mediaEnv = Object.fromEntries(Object.entries(process.env).filter(([name]) => !/^MTX_/i.test(name)));
const fixtures = Object.fromEntries(slots.map(id => [id, { source: 'fixture', whep: `${gatewayHost}/${id}-fixture/whep` }]));
const liveCameras = liveCameraSlots(fixtures);
const sampleMs = 8_000;

async function openConsole() {
  const server = await createServer({
    root: fileURLToPath(new URL('../', import.meta.url)), configFile: false, logLevel: 'error',
    server: { host: '127.0.0.1', port: 4198, strictPort: true },
    plugins: [{ name: 'camera-shared-link-fixture', configureServer({ middlewares }) {
      middlewares.use('/api/v1/config', (_request, response) => {
        response.setHeader('Content-Type', 'application/json');
        response.end(JSON.stringify({ version: 1, liveCameras }));
      });
    } }],
  });
  await server.listen();
  return server;
}

async function routeThroughLink(page, linkPort) {
  await page.addInitScript(() => {
    const NativePeer = window.RTCPeerConnection;
    window.cameraBenchPeers = [];
    window.RTCPeerConnection = class extends NativePeer {
      constructor(options) { super(options); window.cameraBenchPeers.push(this); }
    };
  });

  await page.route(`${gatewayHost}/*-fixture/whep`, async route => {
    const request = route.request();
    if (request.method() !== 'POST') return route.continue();
    // The browser initiates ICE through the relay. Omit direct return candidates.
    const offer = request.postData().replace(/^a=candidate:[^\r\n]+\r?\n/gm, '');
    const response = await route.fetch({ postData: offer });
    if (response.status() !== 201) return route.fulfill({ response });
    const answer = await response.text();
    const proxied = answer.replace(/^(a=candidate:[^\r\n]+? 127\.0\.0\.1 )19189(?= )/gm, (_match, prefix) => `${prefix}${linkPort}`);
    assert.notEqual(proxied, answer, 'No matching gateway ICE candidate to route through the relay.');
    await route.fulfill({ response, body: proxied });
  });
}

function observePresentation(page) {
  return page.evaluate(() => {
    window.cameraBenchPresentations = {};
    for (const camera of document.querySelectorAll('[data-camera]')) {
      const video = camera.querySelector('video');
      const entry = { frames: [], interruptions: [] };
      window.cameraBenchPresentations[camera.dataset.camera] = entry;
      const observer = new MutationObserver(() => {
        if (camera.dataset.state === 'interrupted') entry.interruptions.push(performance.now());
      });
      observer.observe(camera, { attributes: true, attributeFilter: ['data-state'] });
      function count(now) {
        entry.frames.push(now);
        video.requestVideoFrameCallback(count);
      }
      video.requestVideoFrameCallback(count);
    }
  });
}

async function selectedRoutes(page) {
  return page.evaluate(async () => {
    const connected = window.cameraBenchPeers.filter(peer => peer.connectionState === 'connected');
    return Promise.all(connected.map(async peer => {
      const stats = await peer.getStats();
      const transport = [...stats.values()].find(row => row.type === 'transport' && row.selectedCandidatePairId);
      const pair = stats.get(transport?.selectedCandidatePairId);
      const remote = stats.get(pair?.remoteCandidateId);
      return { protocol: remote?.protocol, port: remote?.port,
        rttMs: pair?.currentRoundTripTime == null ? null : Math.round(pair.currentRoundTripTime * 1000) };
    }));
  });
}

function summarizeVideo(records, from, until) {
  const frames = records.frames.filter(time => time >= from && time < until);
  const points = [from, ...frames, until];
  return { presentedFrames: frames.length, fps: Number((frames.length * 1000 / (until - from)).toFixed(1)),
    maxGapMs: Math.round(Math.max(...points.slice(1).map((time, index) => time - points[index]))),
    interruptions: records.interruptions.filter(time => time >= from && time < until).length };
}

async function measure(browser, profile) {
  const relay = await openCameraUdpLink(icePort);
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  const senders = [];
  try {
    await routeThroughLink(page, relay.port);
    for (const [index, id] of slots.entries()) {
      const { width, height, fps, kbps } = profile.encoders[index];
      senders.push(publish(id, [width, height], { fps, kbps, port: rtspPort }));
    }
    await page.goto(`${origin}/cameras/live`);
    for (const camera of liveCameras) {
      await page.getByRole('region', { name: camera.label }).getByText('Receiving video', { exact: true }).waitFor({ timeout: 18_000 });
    }
    if (profile.focus) await page.getByRole('button', { name: `${profile.focus} camera` }).click();
    const routes = await selectedRoutes(page);
    assert.equal(routes.length, 2);
    assert.ok(routes.every(route => route.protocol === 'udp' && route.port === relay.port), 'Both feeds must use the UDP relay.');
    await observePresentation(page);
    relay.apply(profile.link);
    await delay(2000);
    const start = relay.read();
    const from = await page.evaluate(() => performance.now());
    const startedAt = performance.now();
    await delay(sampleMs);
    const { until, video } = await page.evaluate(() => ({ until: performance.now(), video: window.cameraBenchPresentations }));
    const elapsed = performance.now() - startedAt;
    const end = relay.read();
    const offered = end.offeredPackets - start.offeredPackets;
    const offeredKbps = (end.offeredBytes - start.offeredBytes) * 8 / elapsed;
    const forwardedKbps = (end.forwardedBytes - start.forwardedBytes) * 8 / elapsed;
    const dropped = end.droppedPackets - start.droppedPackets;
    const waits = end.waits.sort((a, b) => a - b);
    assert.ok(offered > 50 && end.reversePackets > start.reversePackets);
    assert.equal(end.errors, 0);
    if (profile.link.rateKbps) assert.ok(forwardedKbps <= profile.link.rateKbps * 1.05, 'Measured rate exceeded the shared budget.');
    const finalRoutes = await selectedRoutes(page);
    assert.ok(finalRoutes.every(route => route.port === relay.port), 'A feed bypassed the relay after reconnecting.');
    return { id: profile.id, link: profile.link, encoders: profile.encoders, focused: profile.focus ?? 'front',
      offeredKbps: Math.round(offeredKbps), forwardedKbps: Math.round(forwardedKbps), offeredPackets: offered, droppedPackets: dropped,
      p95QueueWaitMs: Math.round(waits[Math.floor((waits.length - 1) * 0.95)] ?? 0), routesAfter: finalRoutes,
      feeds: Object.fromEntries(slots.map(id => [id, summarizeVideo(video[id], from, until)])) };
  } catch (error) {
    for (const sender of senders) console.error(sender.diagnostics());
    throw error;
  } finally {
    await page.close();
    relay.close();
    await Promise.all(senders.map(sender => sender.stop()));
  }
}

let server;
let browser;
const gateway = launch(process.env.RBW_MEDIAMTX || 'mediamtx', [config], {
  ...mediaEnv, MTX_RTSPADDRESS: `127.0.0.1:${rtspPort}`, MTX_WEBRTCADDRESS: '127.0.0.1:19889',
  MTX_WEBRTCLOCALUDPADDRESS: `127.0.0.1:${icePort}`, MTX_WEBRTCALLOWORIGINS: origin,
});
try {
  await readiness(gateway, /\[WebRTC\] started with listeners on 127\.0\.0\.1:19889/);
  server = await openConsole();
  browser = await chromium.launch({ channel: process.env.RBW_CHROMIUM_CHANNEL || 'msedge' });
  const results = [];
  for (const profile of profiles) {
    console.error(`Measuring ${profile.id}`);
    results.push(await measure(browser, profile));
  }
  assert.ok(Object.values(results[0].feeds).every(feed => feed.fps >= 12), 'Unshaped baseline did not present both streams.');
  console.log(JSON.stringify({ source: 'ffmpeg-testsrc2', sampleMs, browser: browser.version(), results }, null, 2));
} catch (error) {
  console.error(gateway.diagnostics());
  throw error;
} finally {
  await Promise.allSettled([browser?.close(), server?.close(), gateway.stop()]);
}
