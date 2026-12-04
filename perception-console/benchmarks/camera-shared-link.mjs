import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { setTimeout as delay } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';
import { createInterface } from 'node:readline';
import { createServer } from 'vite';
import { createBridge } from '../server/bridge.mjs';
import { liveCameraSlots } from '../server/live-camera.mjs';
import { openCameraUdpLink } from './camera-udp-link.mjs';
import { launch, publish, readiness } from './camera-gateway-tools.mjs';
import { createAuxiliaryPolicy, telemetryAllowanceKbps, videoLinkBudget } from './camera-adaptive-policy.mjs';
import { publishInPlace } from './camera-inplace-publisher.mjs';
import { createReceiverFeedback } from './camera-receiver-feedback.mjs';
import { openTestTelemetry } from './camera-test-telemetry.mjs';
import { loadRecording, publishRecording } from './camera-recorded-input.mjs';
import { firstAdvancingBatch, matchPresentedPictures, observedSourceFrames } from './camera-recorded-link.mjs';
import { createCapacityPolicy } from './camera-capacity-policy.mjs';
import { percentile } from '../src/camera-transport-metrics.js';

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
const adaptivePreview = { ...preview, kbps: 60 };
const adaptiveProfiles = [
  { id: 'fixed-dual', encoders: [full, full], focus: 'front', adaptive: false },
  { id: 'adaptive-front', encoders: [full, adaptivePreview], focus: 'front', adaptive: true },
  { id: 'adaptive-rear', encoders: [adaptivePreview, full], focus: 'rear', adaptive: true },
];
const inPlaceProfiles = adaptiveProfiles.filter(profile => profile.adaptive).map(profile => ({
  ...profile, id: `in-place-${profile.focus}`, inPlace: true,
}));
const feedbackProfiles = inPlaceProfiles.map(profile => ({ ...profile, id: `feedback-${profile.focus}`, feedback: true }));
const previewPriorityProfiles = feedbackProfiles.flatMap(profile => ['fifo', 'priority'].map(discipline => ({
  ...profile, id: `${discipline}-${profile.focus}`, discipline,
})));
const budgetPhases = [
  { id: 'warm', totalKbps: 820, durationMs: 8000 },
  { id: 'weak', totalKbps: 540, durationMs: 6250 },
  { id: 'brief-recovery', totalKbps: 820, durationMs: 1750 },
  { id: 'weak-again', totalKbps: 540, durationMs: 2250 },
  { id: 'stable-recovery', totalKbps: 820, durationMs: 8500 },
];
const recordedPhases = [
  { id: 'warm', totalKbps: 820, durationMs: 4500 },
  { id: 'weak', totalKbps: 540, durationMs: 6500 },
  { id: 'tight', totalKbps: 420, durationMs: 6500 },
  { id: 'outage', totalKbps: 0, durationMs: 3000 },
  { id: 'recovery', totalKbps: 820, durationMs: 7500 },
];
const capacityPhases = [
  { id: 'warm', totalKbps: 540, durationMs: 8000 },
  { id: 'weak', totalKbps: 420, durationMs: 6500 },
  { id: 'brief-recovery', totalKbps: 540, durationMs: 1500 },
  { id: 'weak-again', totalKbps: 420, durationMs: 5000 },
  { id: 'stable-recovery', totalKbps: 540, durationMs: 10500 },
];
const mediaEnv = Object.fromEntries(Object.entries(process.env).filter(([name]) => !/^MTX_/i.test(name)));
const fixtures = Object.fromEntries(slots.map(id => [id, { source: 'fixture', whep: `${gatewayHost}/${id}-fixture/whep` }]));
const liveCameras = liveCameraSlots(fixtures);
const sampleMs = 8_000;

async function openConsole(sourceProgress) {
  if (sourceProgress) {
    const server = createBridge({
      cameraWhep: fixtures.front.whep, cameraSource: 'fixture', cameraSourceProgress: true,
      rearCameraWhep: fixtures.rear.whep, rearCameraSource: 'fixture', rearCameraSourceProgress: true,
    });
    await new Promise((resolve, reject) => {
      server.once('error', reject);
      server.listen(4198, '127.0.0.1', resolve);
    });
    return { close: () => new Promise(resolve => server.close(resolve)) };
  }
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

async function routeThroughLink(page, relay, recordPictures, focus) {
  await page.addInitScript(recordPictures => {
    const NativePeer = window.RTCPeerConnection;
    window.cameraBenchPeers = [];
    window.cameraBenchFingerprints = Object.create(null);
    let worker;
    window.RTCPeerConnection = class extends NativePeer {
      constructor(options) {
        super(options);
        window.cameraBenchPeers.push(this);
      }
      addTransceiver(...args) {
        const transceiver = super.addTransceiver(...args);
        if (recordPictures) {
          if (!worker) {
            worker = new Worker('/benchmarks/camera-recorded-observer.js', { type: 'module' });
            worker.onmessage = ({ data: [timestamp, hash] }) => {
              const seen = window.cameraBenchFingerprints;
              seen[timestamp] = !Object.hasOwn(seen, timestamp) || seen[timestamp] === hash ? hash : null;
            };
          }
          transceiver.receiver.transform = new RTCRtpScriptTransform(worker);
        }
        return transceiver;
      }
    };
  }, recordPictures);

  await page.route(`${gatewayHost}/*-fixture/whep`, async route => {
    const request = route.request();
    if (request.method() !== 'POST') return route.continue();
    // The browser initiates ICE through the relay. Omit direct return candidates.
    const offer = request.postData().replace(/^a=candidate:[^\r\n]+\r?\n/gm, '');
    const response = await route.fetch({ postData: offer });
    if (response.status() !== 201) return route.fulfill({ response });
    const answer = await response.text();
    const focusedPath = new URL(request.url()).pathname === `/${focus}-fixture/whep`;
    const linkPort = focusedPath && relay.focusedPort ? relay.focusedPort : relay.port;
    const proxied = answer.replace(/^(a=candidate:[^\r\n]+? 127\.0\.0\.1 )19189(?= )/gm, (_match, prefix) => `${prefix}${linkPort}`);
    assert.notEqual(proxied, answer, 'No matching gateway ICE candidate to route through the relay.');
    await route.fulfill({ response, body: proxied });
  });
}

function assertRelayed(routes, relay) {
  const expected = [relay.port, relay.focusedPort ?? relay.port].sort();
  assert.deepEqual(routes.map(route => route.port).sort(), expected, 'Both feeds must use their assigned UDP relay.');
  assert.ok(routes.every(route => route.protocol === 'udp'));
}

function observePresentation(page, recordPictures) {
  return page.evaluate(recordPictures => {
    window.cameraBenchPresentations = {};
    for (const camera of document.querySelectorAll('[data-camera]')) {
      const video = camera.querySelector('video');
      const entry = { frames: [], interruptions: [], sources: [], pictures: [] };
      window.cameraBenchPresentations[camera.dataset.camera] = entry;
      const observer = new MutationObserver(() => {
        if (camera.dataset.state === 'interrupted') entry.interruptions.push(performance.now());
      });
      observer.observe(camera, { attributes: true, attributeFilter: ['data-state'] });
      function count(now, { width, height, rtpTimestamp }) {
        entry.frames.push(now);
        if (recordPictures) entry.pictures.push([now, rtpTimestamp ?? null]);
        const stream = video.srcObject?.id;
        const previous = entry.sources.at(-1);
        if (stream && (previous?.stream !== stream || previous.width !== width || previous.height !== height)) {
          entry.sources.push({ now, width, height, stream });
        }
        video.requestVideoFrameCallback(count);
      }
      video.requestVideoFrameCallback(count);
    }
  }, recordPictures);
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

function startSender(id, { width, height, fps, kbps }) {
  return publish(id, [width, height], { fps, kbps, port: rtspPort });
}

async function measureRecorded(page, relay, profile) {
  const telemetry = await openTestTelemetry(relay, { videoProbes: true });
  const windows = [];
  try {
    for (const phase of recordedPhases) {
      const from = await page.evaluate(() => performance.now());
      const before = relay.read();
      const start = performance.now();
      relay.apply({ rateKbps: phase.totalKbps, delayMs: 65 });
      await delay(phase.durationMs);
      const { until, endStates } = await page.evaluate(() => ({ until: performance.now(),
        endStates: Object.fromEntries([...document.querySelectorAll('[data-camera]')].map(camera =>
          [camera.dataset.camera, camera.dataset.state])) }));
      const end = performance.now();
      const after = relay.read();
      assert.equal(after.errors, 0);
      const forwarded = after.forwardedBytes - before.forwardedBytes;
      assert.ok(Math.max(0, forwarded - before.pendingBytes) * 8 / (end - start) <= phase.totalKbps * 1.05);
      windows.push({ id: phase.id, totalKbps: phase.totalKbps, from, until, start, end, endStates,
        forwardedKbps: Math.round(forwarded * 8 / (end - start)),
        droppedPackets: after.droppedPackets - before.droppedPackets });
    }
    telemetry.stop();
    await delay(350);
    const { video, fingerprints } = await page.evaluate(() => ({ video: window.cameraBenchPresentations,
      fingerprints: window.cameraBenchFingerprints }));
    const outage = windows.find(window => window.id === 'outage');
    const recovery = windows.find(window => window.id === 'recovery');
    const quietTail = Object.fromEntries(slots.map(id => [id, summarizeVideo(video[id], outage.until - 1000, outage.until).presentedFrames]));
    assert.deepEqual(quietTail, { front: 0, rear: 0 }, 'Video continued during the quiet end of the outage.');
    assert.deepEqual(outage.endStates, { front: 'interrupted', rear: 'interrupted' });
    assert.deepEqual(recovery.endStates, { front: 'receiving', rear: 'receiving' });
    const firstRestoredMs = Object.fromEntries(slots.map(id => {
      const time = video[id].pictures.find(([time, stamp]) => time >= recovery.from && time < recovery.until &&
        profile.recorded[id].asset.get(fingerprints[stamp]) === false)?.[0];
      assert.ok(time !== undefined, `No attributed fresh picture after recovery on ${id}: ${JSON.stringify(observedSourceFrames(video[id].pictures, fingerprints, profile.recorded[id].asset, recovery.from, recovery.until))}`);
      return [id, Math.round(time - recovery.from)];
    }));
    const phases = windows.map(({ from, until, start, end, ...window }) => ({ ...window,
      telemetry: telemetry.summarize(start, end), videoProbe: telemetry.summarize(start, end, 'video'),
      feeds: Object.fromEntries(slots.map(id => [id, { ...summarizeVideo(video[id], from, until),
        ...observedSourceFrames(video[id].pictures, fingerprints, profile.recorded[id].asset, from, until) }])) }));
    for (const [id, feed] of Object.entries(phases[0].feeds)) {
      assert.ok(feed.matched >= 20 && feed.matched >= feed.presentedFrames * 0.8,
        `Insufficient source matches during warm-up on ${id}: ${JSON.stringify(feed)}`);
      assert.ok(video[id].sources.every(({ width, height }) => width === full.width && height === full.height),
        `Unexpected decoded raster on ${id}`);
    }
    const footage = Object.fromEntries(slots.map(id => {
      const { name, variant, actualKbps } = profile.recorded[id];
      return [id, { input: name, variant, actualKbps }];
    }));
    return { focused: profile.focus, auxiliaryVariant: profile.auxiliaryVariant, footage, quietTail, firstRestoredMs, phases };
  } finally {
    telemetry.close();
  }
}

async function measureRecordedCapacity(page, relay, profile, senders) {
  const auxiliary = slots.find(id => id !== profile.focus);
  const encoder = senders[slots.indexOf(auxiliary)];
  const choose = createCapacityPolicy();
  const telemetry = await openTestTelemetry(relay, { videoProbes: true });
  let bitrate = 60;
  let probing = false;
  let observedDrops = relay.read().droppedPackets;
  const changes = [];
  const loadChanges = [];
  const windows = [];
  try {
    for (const phase of capacityPhases) {
      const from = await page.evaluate(() => performance.now());
      const before = relay.read();
      const bytesBefore = encoder.bytes();
      const start = performance.now();
      relay.apply({ rateKbps: phase.totalKbps, delayMs: 65 });
      const roundTrips = [];
      const queueWaits = [];
      const decisions = {};
      while (performance.now() - start < phase.durationMs) {
        const samples = telemetry.acknowledgements();
        for (const { rttMs } of samples) if (Number.isFinite(rttMs)) roundTrips.push(rttMs);
        const queues = relay.read();
        const wait = percentile(queues.waits, 0.75);
        if (wait !== null) queueWaits.push(wait);
        const decision = choose(performance.now(), samples, queues.droppedPackets - observedDrops);
        observedDrops = queues.droppedPackets;
        decisions[decision.reason] = (decisions[decision.reason] ?? 0) + 1;
        if (decision.probing !== probing) {
          probing = decision.probing;
          telemetry.setPadding(probing);
          loadChanges.push({ phase: phase.id, probing, reason: decision.reason, offsetMs: Math.round(performance.now() - start) });
        }
        if (decision.kbps !== bitrate) {
          const encoderPid = await encoder.setBitrate(decision.kbps);
          changes.push({ phase: phase.id, ...decision, appliedMs: Math.round(performance.now() - start), encoderPid });
          bitrate = decision.kbps;
        }
        const left = phase.durationMs - (performance.now() - start);
        if (left > 0) await delay(Math.min(40, left));
      }
      const until = await page.evaluate(() => performance.now());
      const end = performance.now();
      const after = relay.read();
      assert.equal(after.errors, 0);
      const forwarded = after.forwardedBytes - before.forwardedBytes;
      assert.ok(Math.max(0, forwarded - before.pendingBytes) * 8 / (end - start) <= phase.totalKbps * 1.05);
      windows.push({ id: phase.id, totalKbps: phase.totalKbps, from, until, start, end,
        probeRttMs: { min: roundTrips.length ? Math.min(...roundTrips) : null, p95: percentile(roundTrips, 0.95) }, decisions,
        p95EgressWaitMs: percentile(queueWaits, 0.95),
        forwardedKbps: Math.round(forwarded * 8 / (end - start)), droppedPackets: after.droppedPackets - before.droppedPackets,
        auxEncodedKbps: Math.round((encoder.bytes() - bytesBefore) * 8 / (end - start)),
        auxTargetAtEnd: bitrate, sampledProfile: encoder.previewStats()?.mode });
    }
    telemetry.stop();
    await delay(350);
    const video = await page.evaluate(() => window.cameraBenchPresentations);
    const streamCounts = Object.fromEntries(slots.map(id => [id, new Set(video[id].sources.map(sample => sample.stream)).size]));
    assert.ok(new Set(changes.map(change => change.encoderPid)).size <= 1, 'The auxiliary encoder restarted.');
    assert.ok(loadChanges.some(change => change.probing), 'The controller did not offer a test load.');
    assert.ok(video[auxiliary].sources.length && video[auxiliary].sources.every(sample => sample.width === full.width && sample.height === full.height));
    return { focused: profile.focus, auxiliary, streamCounts, changes, loadChanges,
      phases: windows.map(({ from, until, start, end, ...window }) => ({ ...window,
        telemetry: telemetry.summarize(start, end), videoProbe: telemetry.summarize(start, end, 'video'),
        padding: telemetry.summarize(start, end, 'padding'),
        feeds: Object.fromEntries(slots.map(id => [id, summarizeVideo(video[id], from, until)])) })) };
  } finally {
    telemetry.close();
  }
}

async function measureFocusHandoff(page, relay, profile, senders) {
  const totalKbps = 420;
  const clock = () => page.evaluate(() => performance.now());
  const encoder = Object.fromEntries(slots.map((id, index) => [id, senders[index]]));
  const ports = Object.fromEntries(slots.map(id => [id, id === profile.focus ? relay.focusedPort : relay.port]));
  const telemetry = await openTestTelemetry(relay, { videoProbes: true });
  const transfers = [];
  const oldFocus = profile.focus;
  const otherFocus = slots.find(id => id !== oldFocus);
  relay.apply({ rateKbps: totalKbps, delayMs: 65 });
  try {
    await delay(4200);
    for (const [previous, focus] of [[oldFocus, otherFocus], [otherFocus, oldFocus]]) {
      const from = await clock();
      const start = performance.now();
      const button = page.getByRole('button', { name: `${focus} camera` });
      await button.click();
      assert.equal(await button.getAttribute('aria-pressed'), 'true');
      assert.equal(await page.locator(`[data-camera="${focus}"]`).getAttribute('data-focused'), 'true');
      relay.prioritize(ports[focus]);
      const priorityAt = await clock();
      const previousPid = await encoder[previous].setBitrate(60);
      const reducedAt = await clock();
      const focusedPid = await encoder[focus].setBitrate(260);
      const raisedAt = await clock();
      const revision = encoder[focus].revision();
      await delay(6000);
      const until = await clock();
      const end = performance.now();
      assertRelayed(await selectedRoutes(page), relay);
      transfers.push({ previous, focus, from, priorityAt, reducedAt, raisedAt, until, revision, previousPid, focusedPid, start, end });
    }
    telemetry.stop();
    await delay(350);
    const { video, fingerprints } = await page.evaluate(() => ({ video: window.cameraBenchPresentations,
      fingerprints: window.cameraBenchFingerprints }));
    assert.equal(relay.read().errors, 0);
    for (const id of slots) {
      assert.ok(video[id].sources.length && video[id].sources.every(({ width, height }) => width === full.width && height === full.height),
        `Unexpected raster on ${id} during the focus transfer.`);
    }
    const streamCounts = Object.fromEntries(slots.map(id => [id, new Set(video[id].sources.map(item => item.stream)).size]));
    return { initialFocus: oldFocus, totalKbps, streamCounts, transfers: transfers.map(window => {
      const { focus, previous, from, priorityAt, reducedAt, raisedAt, until, revision, previousPid, focusedPid, start, end } = window;
      const matched = matchPresentedPictures(video[focus].pictures, fingerprints, encoder[focus].pictures, from, until);
      const fiveFreshAt = firstAdvancingBatch(matched, revision);
      const feeds = Object.fromEntries(slots.map(id => {
        const stable = matchPresentedPictures(video[id].pictures, fingerprints, encoder[id].pictures, raisedAt + 1000, until);
        let lastSample = -1;
        let newSamples = 0;
        let heldSamples = 0;
        let olderSamples = 0;
        for (const { source } of stable) {
          if (!source) continue;
          if (source.sample > lastSample) newSamples++;
          else if (source.sample === lastSample) heldSamples++;
          else olderSamples++;
          lastSample = Math.max(lastSample, source.sample);
        }
        return [id, { ...summarizeVideo(video[id], from, until), newSamples, heldSamples, olderSamples,
          sampleWindowMs: Math.round(until - raisedAt - 1000), unknownSamples: stable.length - newSamples - heldSamples - olderSamples }];
      }));
      return { previous, focus, previousPid, focusedPid, priorityMs: Math.round(priorityAt - from),
        reducedMs: Math.round(reducedAt - from), raisedMs: Math.round(raisedAt - from),
        fiveFreshMs: fiveFreshAt === null ? null : Math.round(fiveFreshAt - from), feeds, telemetry: telemetry.summarize(start, end) };
    }) };
  } finally {
    telemetry.close();
  }
}

async function measureSourceProgress(page, relay, profile, senders) {
  const focus = profile.focus;
  const auxiliary = slots.find(id => id !== focus);
  const panel = id => page.locator(`[data-camera="${id}"]`);
  const waitForSource = (id, state) =>
    page.locator(`[data-camera="${id}"][data-source-state="${state}"]`).waitFor({ timeout: 7000 });
  const browserTime = () => page.evaluate(() => performance.now());
  const sender = senders[slots.indexOf(auxiliary)];
  relay.apply(constrained);
  for (const id of slots) await waitForSource(id, 'updating');
  const peersAtStart = await page.evaluate(() => window.cameraBenchPeers.length);
  await delay(1300);
  const transitions = [];
  for (const [mode, expected, label] of [
    ['hold', 'held', 'Image held'],
    ['advance', 'updating', 'Image updating'],
    ['unmarked', 'unverified', 'Source updates unverified'],
    ['advance', 'updating', 'Image updating'],
  ]) {
    const start = await browserTime();
    await sender.setSourceMode(mode);
    await waitForSource(auxiliary, expected);
    const observed = await browserTime();
    await panel(auxiliary).getByRole('status').getByText(label, { exact: true }).waitFor();
    assert.equal(await panel(auxiliary).locator('.live-camera-message').isVisible(), expected === 'held');
    assert.equal(await panel(focus).getAttribute('data-source-state'), 'updating');
    assert.equal(await panel(auxiliary).getAttribute('data-state'), 'receiving');
    await delay(1200);
    const { video, until } = await page.evaluate(() => ({ video: window.cameraBenchPresentations, until: performance.now() }));
    const feeds = Object.fromEntries(slots.map(id => [id, summarizeVideo(video[id], observed, until)]));
    assert.ok(slots.every(id => feeds[id].presentedFrames >= 5), 'Both decoders must continue presenting pictures.');
    assert.equal(await panel(auxiliary).getAttribute('data-source-state'), expected);
    transitions.push({ mode, observed: expected, delayMs: Math.round(observed - start), feeds });
  }
  const video = await page.evaluate(() => window.cameraBenchPresentations);
  const streamCounts = Object.fromEntries(slots.map(id => [id, new Set(video[id].sources.map(source => source.stream)).size]));
  assert.deepEqual(streamCounts, { front: 1, rear: 1 });
  assert.ok(slots.every(id => video[id].interruptions.length === 0));
  assert.equal(await page.evaluate(() => window.cameraBenchPeers.length), peersAtStart, 'A receiver reopened during the measurement.');
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), 'Camera panel overflowed the viewport.');
  return { focus, auxiliary, viewport: page.viewportSize(), streamCounts, transitions };
}

async function measureReceiverFeedback(page, relay, profile, senders) {
  const auxiliary = profile.focus === 'front' ? 'rear' : 'front';
  const encoder = senders[slots.indexOf(auxiliary)];
  const choose = createReceiverFeedback();
  const telemetry = await openTestTelemetry(relay, { videoProbes: Boolean(profile.discipline) });
  const changes = [];
  const windows = [];
  let bitrate = adaptivePreview.kbps;
  try {
    for (const phase of budgetPhases) {
      relay.apply({ rateKbps: phase.totalKbps, delayMs: 65 });
      const from = await page.evaluate(() => performance.now());
      const bytesBefore = encoder.bytes();
      const sampleBefore = encoder.previewStats();
      const start = performance.now();
      while (performance.now() - start < phase.durationMs) {
        // Only acknowledged packets are input to the controller. The test phase is recorded separately.
        const samples = telemetry.acknowledgements();
        const now = performance.now();
        const decision = choose(now, samples);
        if (decision.kbps !== bitrate) {
          const encoderPid = await encoder.setBitrate(decision.kbps);
          changes.push({ phase: phase.id, ...decision, encoderPid, offsetMs: Math.round(now - start),
            lastAckRttMs: samples.length ? Math.round(samples.at(-1).rttMs) : null });
          bitrate = decision.kbps;
        }
        const remaining = phase.durationMs - (performance.now() - start);
        if (remaining > 0) await delay(Math.min(100, remaining));
      }
      const until = await page.evaluate(() => performance.now());
      const end = performance.now();
      const auxEncodedKbps = Math.round((encoder.bytes() - bytesBefore) * 8 / (end - start));
      const sampleAfter = encoder.previewStats();
      const preview = sampleBefore && sampleAfter ? { mode: sampleAfter.mode, size: sampleAfter.size, cadence: sampleAfter.cadence,
        samplesPerSecond: (sampleAfter.sampled - sampleBefore.sampled) * 1000 / (sampleAfter.elapsedMs - sampleBefore.elapsedMs) } : undefined;
      windows.push({ id: phase.id, totalKbps: phase.totalKbps, from, until, start, end, auxTargetAtEnd: bitrate, auxEncodedKbps, preview });
    }
    telemetry.stop();
    await delay(350);
    const video = await page.evaluate(() => window.cameraBenchPresentations);
    assert.equal(relay.read().errors, 0);
    assert.ok(changes.some(change => change.kbps > 150), 'No full-rate probe completed.');
    assert.ok(changes.some(change => change.kbps === 60 && ['queue-delay', 'ack-timeout'].includes(change.reason)),
      'The receiver did not signal congestion under the shared load.');
    assert.equal(new Set(changes.map(change => change.encoderPid)).size, 1);
    if (profile.discipline) {
      const stableLow = windows.find(window => window.id === 'weak-again').preview;
      assert.ok(stableLow?.mode === 'preview' && stableLow.size === '320x180' && stableLow.cadence === '15/2' &&
        stableLow.samplesPerSecond >= 6.5 && stableLow.samplesPerSecond <= 8.5,
      `The low branch did not deliver the expected samples: ${JSON.stringify(stableLow)}.`);
      assert.ok(video[auxiliary].sources.every(source => source.width === full.width && source.height === full.height),
        'The encoded auxiliary raster must remain constant.');
    }
    return { focused: profile.focus, auxiliary, changes,
      streams: Object.fromEntries(slots.map(id => [id, new Set(video[id].sources.map(source => source.stream)).size])),
      phases: windows.map(({ from, until, start, end, ...window }) => ({ ...window,
        telemetry: telemetry.summarize(start, end),
        ...(profile.discipline ? { videoProbe: telemetry.summarize(start, end, 'video') } : {}),
        feeds: Object.fromEntries(slots.map(id => [id, summarizeVideo(video[id], from, until)])) })) };
  } finally {
    telemetry.close();
  }
}

async function measureChangingBudget(page, relay, profile, senders) {
  const chooseAuxiliary = createAuxiliaryPolicy();
  const auxiliary = profile.focus === 'front' ? 'rear' : 'front';
  const auxIndex = slots.indexOf(auxiliary);
  let quality = profile.adaptive ? 'preview' : 'full';
  const changes = [];
  const windows = [];
  const encoderRates = [];
  const browserTime = () => page.evaluate(() => performance.now());

  for (const phase of budgetPhases) {
    const videoKbps = videoLinkBudget(phase.totalKbps);
    const before = relay.read();
    relay.apply({ rateKbps: videoKbps, delayMs: 65 });
    const from = await browserTime();
    const startedAt = performance.now();
    while (performance.now() - startedAt < phase.durationMs) {
      const next = profile.adaptive ? chooseAuxiliary(phase.totalKbps, performance.now()) : 'full';
      if (quality !== next) {
        const at = await browserTime();
        const spec = next === 'full' ? full : adaptivePreview;
        let encoderPid;
        if (profile.inPlace) {
          encoderPid = await senders[auxIndex].setBitrate(spec.kbps);
        } else {
          await senders[auxIndex].stop();
          senders[auxIndex] = startSender(auxiliary, spec);
        }
        changes.push({ phase: phase.id, quality: next, at, phaseOffsetMs: Math.round(at - from),
          appliedAt: performance.now(), encoderPid });
        quality = next;
      }
      if (profile.inPlace) encoderRates.push({ now: performance.now(), bytes: senders[auxIndex].bytes() });
      const remaining = phase.durationMs - (performance.now() - startedAt);
      if (remaining > 0) await delay(Math.min(250, remaining));
    }
    const until = await browserTime();
    const elapsed = performance.now() - startedAt;
    const after = relay.read();
    assert.equal(after.errors, 0);
    const forwardedBytes = after.forwardedBytes - before.forwardedBytes;
    const forwardedKbps = Math.round(forwardedBytes * 8 / elapsed);
    const phaseKbps = Math.max(0, forwardedBytes - before.pendingBytes) * 8 / elapsed;
    assert.ok(phaseKbps <= videoKbps * 1.05, `${phase.id}: ${phaseKbps.toFixed(1)} kb/s exceeded ${videoKbps} kb/s.`);
    windows.push({ id: phase.id, videoKbps, forwardedKbps, carryInBytes: before.pendingBytes,
      droppedPackets: after.droppedPackets - before.droppedPackets, from, until });
  }

  const video = await page.evaluate(() => window.cameraBenchPresentations);
  if (profile.adaptive) {
    assert.deepEqual(changes.map(change => [change.phase, change.quality]), [
      ['warm', 'full'], ['weak', 'preview'], ['stable-recovery', 'full'],
    ]);
  }
  const verifiedChanges = changes.map((change, index) => {
    const size = change.quality === 'full' ? full : adaptivePreview;
    if (profile.inPlace) {
      const next = changes[index + 1]?.appliedAt ?? Infinity;
      const afterSettling = encoderRates.filter(sample => sample.now >= change.appliedAt + 1500 && sample.now < next);
      const first = afterSettling[0];
      const last = afterSettling.at(-1);
      assert.ok(first && last.now - first.now >= 1000, `Insufficient steady encoder samples after ${change.phase}.`);
      return { phase: change.phase, quality: change.quality, phaseOffsetMs: change.phaseOffsetMs,
        targetKbps: size.kbps, encoderPid: change.encoderPid,
        encodedKbps: Math.round((last.bytes - first.bytes) * 8 / (last.now - first.now)) };
    }
    const nextAt = changes[index + 1]?.at ?? Infinity;
    const presented = video[auxiliary].sources.find(sample => sample.now >= change.at && sample.now < nextAt &&
      sample.width === size.width && sample.height === size.height);
    assert.ok(presented, `No new auxiliary frame after ${change.phase}. Observed ${JSON.stringify(video[auxiliary].sources)}.`);
    return { phase: change.phase, quality: change.quality, phaseOffsetMs: change.phaseOffsetMs,
      toFirstNewFrameMs: Math.round(presented.now - change.at) };
  });

  const focusedStreams = new Set(video[profile.focus].sources.map(source => source.stream)).size;
  const auxiliaryStreams = new Set(video[auxiliary].sources.map(source => source.stream)).size;
  if (profile.inPlace) {
    assert.equal(new Set(verifiedChanges.map(change => change.encoderPid)).size, 1, 'The encoder must retain its process.');
    const [high, low, recovered] = verifiedChanges.map(change => change.encodedKbps);
    assert.ok(low < Math.min(high, recovered) * 0.65, `The encoded rate did not fall enough: ${high}, ${low}, ${recovered} kb/s.`);
    assert.equal(focusedStreams, 1, 'Focused video session reopened.');
    assert.equal(auxiliaryStreams, 1, 'Auxiliary video session reopened.');
    assert.ok(video[auxiliary].sources.every(source => source.width === full.width && source.height === full.height),
      'The in-place trial must retain its video dimensions.');
    assert.ok(slots.every(id => video[id].interruptions.length === 0), 'An in-place bitrate change interrupted video.');
  }
  return { telemetryAllowanceKbps, focused: profile.focus, auxiliary, focusedStreams, auxiliaryStreams,
    changes: verifiedChanges,
    phases: windows.map(({ from, until, ...report }) => ({ ...report,
      feeds: Object.fromEntries(slots.map(id => [id, summarizeVideo(video[id], from, until)])) })) };
}

async function measure(browser, profile) {
  const relay = await openCameraUdpLink(icePort, { discipline: profile.discipline });
  const page = await browser.newPage({ viewport: profile.viewport ?? { width: 1440, height: 900 } });
  if (profile.recorded || profile.handoff || profile.sourceProgress) page.on('pageerror', error => console.error(error.stack));
  const senders = [];
  const publishedBefore = { ...publicationCounts };
  try {
    const recordPictures = Boolean(profile.handoff || (profile.recorded && !profile.rawI420));
    await routeThroughLink(page, relay, recordPictures, profile.focus);
    for (const [index, id] of slots.entries()) {
      if (profile.sourceProgress || profile.handoff || (profile.rawI420 && id !== profile.focus)) {
        const bitrate = id === profile.focus ? 260 : 60;
        senders.push(publishInPlace(id, bitrate, rtspPort, { previewProfile: true, rawI420: profile.rawI420[index],
          tracePictures: profile.handoff, sourceProgress: profile.sourceProgress }));
      } else if (profile.recorded) senders.push(publishRecording(id, profile.recorded[id].file, rtspPort));
      else if (profile.inPlace && id !== profile.focus) {
        senders.push(publishInPlace(id, adaptivePreview.kbps, rtspPort, { previewProfile: Boolean(profile.discipline) }));
      } else senders.push(startSender(id, profile.encoders[index]));
    }
    await page.goto(`${origin}/cameras/live`);
    for (const camera of liveCameras) {
      await page.locator(`[data-camera="${camera.id}"][data-state="receiving"]`).waitFor({ timeout: 18_000 });
    }
    if (profile.focus) await page.getByRole('button', { name: `${profile.focus} camera` }).click();
    const routes = await selectedRoutes(page);
    assertRelayed(routes, relay);
    await observePresentation(page, recordPictures);
    if (profile.sourceProgress || profile.handoff || profile.recorded || Object.hasOwn(profile, 'adaptive')) {
      const result = profile.sourceProgress ? await measureSourceProgress(page, relay, profile, senders)
        : profile.handoff ? await measureFocusHandoff(page, relay, profile, senders)
        : profile.rawI420 ? await measureRecordedCapacity(page, relay, profile, senders)
        : profile.recorded ? await measureRecorded(page, relay, profile)
        : profile.feedback ? await measureReceiverFeedback(page, relay, profile, senders)
          : await measureChangingBudget(page, relay, profile, senders);
      const routesAfter = await selectedRoutes(page);
      assert.ok(routesAfter.every(route => route.protocol === 'udp' && [relay.port, relay.focusedPort].includes(route.port)));
      const publications = Object.fromEntries(slots.map(id => [id, publicationCounts[id] - publishedBefore[id]]));
      if (profile.inPlace || profile.recorded || profile.handoff || profile.sourceProgress) {
        assertRelayed(routesAfter, relay);
        assert.deepEqual(publications, { front: 1, rear: 1 }, 'The RTSP publishers must remain connected.');
      }
      return { id: profile.id, ...result, publications, routesAfter };
    }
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
const args = process.argv.slice(2);
const replay = args[0] === '--recorded-link';
const capacity = args[0] === '--recorded-capacity';
const handoff = args[0] === '--focus-handoff';
const sourceProgress = args[0] === '--source-progress';
let recordedProfiles;
if (handoff || sourceProgress) {
  assert.equal(args.length, 3, `Usage: ${args[0]} FRONT_I420 REAR_I420`);
  recordedProfiles = slots.map(focus => ({ id: `${focus}-${args[0].slice(2)}`, focus, discipline: 'focus',
    handoff, sourceProgress, rawI420: args.slice(1),
    ...(sourceProgress && focus === 'rear' ? { viewport: { width: 390, height: 844 } } : {}) }));
}
if (replay || capacity) {
  assert.equal(args.length, capacity ? 5 : 3, capacity
    ? 'Usage: --recorded-capacity FRONT_RESULTS REAR_RESULTS FRONT_I420 REAR_I420'
    : 'Usage: --recorded-link FRONT_RESULTS REAR_RESULTS');
  const recordings = args.slice(1, 3).map(loadRecording);
  const variants = capacity ? ['auto'] : ['preview-60', 'full-150'];
  recordedProfiles = slots.flatMap(focus => variants.map(auxiliaryVariant => ({
    focus, auxiliaryVariant, id: `${focus}-${auxiliaryVariant}`, discipline: capacity ? 'focus' : 'priority',
    ...(capacity ? { rawI420: args.slice(3) } : {}),
    recorded: Object.fromEntries(slots.map((id, index) => {
      const variant = id === focus ? 'full-260' : capacity ? 'preview-60' : auxiliaryVariant;
      const { name, media } = recordings[index];
      return [id, { name, variant, ...media[variant] }];
    })),
  })));
}
const gateway = launch(process.env.RBW_MEDIAMTX || 'mediamtx', [config], {
  ...mediaEnv, MTX_RTSPADDRESS: `127.0.0.1:${rtspPort}`, MTX_WEBRTCADDRESS: '127.0.0.1:19889',
  MTX_WEBRTCLOCALUDPADDRESS: `127.0.0.1:${icePort}`, MTX_WEBRTCALLOWORIGINS: origin,
});
const publicationCounts = { front: 0, rear: 0 };
createInterface({ input: gateway.stdout }).on('line', line => {
  const id = line.match(/is publishing to path '(front|rear)-fixture'/)?.[1];
  if (id) publicationCounts[id]++;
});
try {
  await readiness(gateway, /\[WebRTC\] started with listeners on 127\.0\.0\.1:19889/);
  server = await openConsole(sourceProgress);
  browser = await chromium.launch({ channel: process.env.RBW_CHROMIUM_CHANNEL || 'msedge' });
  const results = [];
  const previewPriority = process.argv.includes('--preview-priority');
  const feedback = previewPriority || process.argv.includes('--feedback');
  const inPlace = feedback || process.argv.includes('--in-place');
  const adaptive = inPlace || process.argv.includes('--adaptive');
  const requestedProfiles = recordedProfiles ?? (previewPriority ? previewPriorityProfiles : feedback ? feedbackProfiles
    : inPlace ? inPlaceProfiles : adaptive ? adaptiveProfiles : profiles);
  for (const profile of requestedProfiles) {
    console.error(`Measuring ${profile.id}`);
    results.push(await measure(browser, profile));
  }
  if (!adaptive && !recordedProfiles) assert.ok(Object.values(results[0].feeds).every(feed => feed.fps >= 12), 'Unshaped baseline did not present both streams.');
  console.log(JSON.stringify({ source: handoff || sourceProgress ? 'recorded-i420' : capacity ? 'recorded-h264-and-i420' : replay ? 'recorded-h264-replay'
    : inPlace ? 'generated-ffmpeg-and-gstreamer' : 'ffmpeg-testsrc2',
    mode: sourceProgress ? 'source-progress' : handoff ? 'focus-handoff' : capacity ? 'recorded-capacity' : replay ? 'recorded-link' : previewPriority ? 'preview-priority' : feedback ? 'receiver-feedback' : inPlace ? 'in-place-bitrate'
      : adaptive ? 'changing-budget' : 'fixed-budget',
    ...(sourceProgress ? { link: constrained } : handoff ? {} : capacity ? { capacityPhases } : replay ? { recordedPhases } : adaptive ? { budgetPhases } : { sampleMs }),
    browser: browser.version(), results }, null, 2));
} catch (error) {
  console.error(gateway.diagnostics());
  throw error;
} finally {
  await Promise.allSettled([browser?.close(), server?.close(), gateway.stop()]);
}
