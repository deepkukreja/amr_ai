import { createServer } from 'node:http';
import { createReadStream } from 'node:fs';
import { stat } from 'node:fs/promises';
import { randomUUID } from 'node:crypto';
import { extname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { gzipSync, gunzipSync } from 'node:zlib';
import { scenarios, createSimulation, buildRecording, intervalMs } from './simulation.mjs';
import { environments, robotProfiles } from './environments.mjs';
import { loadRouteRecording, recordedRoute } from './route-replay.mjs';
import { loadNav2Plan, nav2Plan } from './nav2-plan.mjs';
import { rosSnapshotReader, rosWorld } from './ros-stream.mjs';
import { doorwayReplay, loadDoorwayRecording } from './doorway-replay.mjs';
import { loadRgbdReplay } from './rgbd-replay.mjs';
import { crossingSlam, loadSlamRecording, movingSlam } from './slam-replay.mjs';
import { liveCameraSlots } from './live-camera.mjs';
import { loadRecognitionPack } from './camera-recognition.mjs';
import { loadBehaviorReplay } from './behavior-replay.mjs';
import { loadWarehouseBehavior } from './warehouse-behavior.mjs';
import { loadUnfamiliarReplay } from './unfamiliar-replay.mjs';
import { loadReplayAudio } from './replay-audio.mjs';

const files = fileURLToPath(new URL('../dist/', import.meta.url));
const mime = {
  '.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.css': 'text/css; charset=utf-8',
  '.webp': 'image/webp', '.png': 'image/png',
};

function json(response, status, data) {
  response.writeHead(status, { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' });
  response.end(JSON.stringify(data));
}

export function createBridge({
  rosFile = process.env.RBW_ROS_WORLD_FILE,
  doorwayFile = process.env.RBW_DOORWAY_CAPTURE,
  rgbdFile = process.env.RBW_RGBD_CAPTURE,
  slamFile = process.env.RBW_SLAM_CAPTURE,
  crossingFile = process.env.RBW_CROSSING_CAPTURE,
  guardedOutcomeFile = process.env.RBW_GUARDED_CROSSING_OUTCOME,
  warehouseNominalFile = process.env.RBW_WAREHOUSE_NOMINAL,
  warehouseFrozenFile = process.env.RBW_WAREHOUSE_FROZEN,
  warehouseBlockedFile = process.env.RBW_WAREHOUSE_BLOCKED,
  unfamiliarReplayFile = process.env.RBW_UNFAMILIAR_REPLAY,
  replayAudioDirectory = process.env.RBW_REPLAY_AUDIO_DIR,
  cameraWhep = process.env.RBW_CAMERA_WHEP,
  cameraSource = process.env.RBW_CAMERA_SOURCE,
  cameraSourceProgress = process.env.RBW_CAMERA_SOURCE_PROGRESS === '1',
  rearCameraWhep = process.env.RBW_REAR_CAMERA_WHEP,
  rearCameraSource = process.env.RBW_REAR_CAMERA_SOURCE,
  rearCameraSourceProgress = process.env.RBW_REAR_CAMERA_SOURCE_PROGRESS === '1',
  recognitionDirectory = process.env.RBW_CAMERA_RECOGNITION_DIR,
} = {}) {
  let clients = 0;
  const liveCameras = liveCameraSlots({
    front: { whep: cameraWhep, source: cameraSource, sourceProgress: cameraSourceProgress },
    rear: { whep: rearCameraWhep, source: rearCameraSource, sourceProgress: rearCameraSourceProgress },
  });
  const recognitionPack = loadRecognitionPack(recognitionDirectory).catch(error => {
    console.warn('Recorded recognition pack unavailable:', error.message);
    return null;
  });
  const capturedRoute = loadRouteRecording().catch(error => {
    if (error.code !== 'ENOENT') console.warn('Recorded route unavailable:', error.message);
    return null;
  });
  const capturedPlan = loadNav2Plan().catch(error => {
    if (error.code !== 'ENOENT') console.warn('Nav2 plan unavailable:', error.message);
    return null;
  });
  const capturedDoorway = loadDoorwayRecording(doorwayFile).catch(error => {
    if (error.code !== 'ENOENT') console.warn('Doorway capture unavailable:', error.message);
    return null;
  });
  const capturedSlam = loadSlamRecording(slamFile).catch(error => {
    if (error.code !== 'ENOENT') console.warn('Moving SLAM capture unavailable:', error.message);
    return null;
  });
  const capturedCrossing = loadSlamRecording(crossingFile, crossingSlam).catch(error => {
    if (error.code !== 'ENOENT') console.warn('Crossing target capture unavailable:', error.message);
    return null;
  });
  const warehouseRuns = Promise.all([[warehouseNominalFile, 'nominal'], [warehouseFrozenFile, 'frozen'], [warehouseBlockedFile, 'blocked']]
    .map(([path, label]) => loadWarehouseBehavior(path, label).catch(error => {
      if (error.code !== 'ENOENT') console.warn('Warehouse run unavailable:', error.message);
      return null;
    })));
  const unfamiliarReplay = loadUnfamiliarReplay(unfamiliarReplayFile).catch(error => {
    if (error.code !== 'ENOENT') console.warn('Unfamiliar-object replay unavailable:', error.message);
    return null;
  });
  const behaviorReplay = Promise.all([
    loadBehaviorReplay(capturedDoorway, capturedCrossing, guardedOutcomeFile), warehouseRuns, unfamiliarReplay,
  ]).then(async ([legacy, runs, unfamiliar]) => {
    const available = runs.filter(Boolean);
    const sessions = available.map(run => run.samples[0].provenance.session);
    const distinct = available.filter((_, index) => sessions.indexOf(sessions[index]) === sessions.lastIndexOf(sessions[index]));
    const recordings = [...legacy.recordings, ...distinct];
    if (unfamiliar) recordings.push(unfamiliar.recording);
    const audio = await loadReplayAudio(recordings, replayAudioDirectory);
    return { payload: { ...legacy, recordings: audio.recordings }, audioFiles: audio.files };
  });
  const capturedRgbd = loadRgbdReplay(rgbdFile)
    .then(recording => {
      if (!recording) return null;
      const images = new Map();
      if (recording.space === 'DATASET_WORLD') {
        for (const frame of recording.frames) {
          images.set(frame.index, Buffer.from(frame.image.split(',')[1], 'base64'));
          frame.image = `/api/v1/rgbd/frames/${frame.index}.jpg`;
        }
      }
      return { space: recording.space, metadata: gzipSync(JSON.stringify(recording)), images };
    })
    .catch(error => {
      console.warn('RGB-D recording unavailable:', error.message);
      return null;
    });
  return createServer(async (request, response) => {
    response.setHeader('X-Content-Type-Options', 'nosniff');
    if (!/^(?:localhost|127\.0\.0\.1)(?::\d+)?$/i.test(request.headers.host ?? '')) {
      return json(response, 403, { error: 'Loopback hostname required' });
    }
    if (request.method !== 'GET') return json(response, 405, { error: 'Read-only bridge' });
    const uri = new URL(request.url, 'http://127.0.0.1');
    if (uri.pathname === '/api/v1/behavior-replay') return json(response, 200, (await behaviorReplay).payload);
    const replayClip = /^\/api\/v1\/behavior-replay\/audio\/([a-f0-9]{64}\.wav)$/.exec(uri.pathname);
    if (replayClip) {
      const path = (await behaviorReplay).audioFiles.get(replayClip[1]);
      const info = path && await stat(path).catch(() => null);
      if (!info?.isFile()) return json(response, 404, { error: 'Replay audio unavailable' });
      response.writeHead(200, { 'Content-Type': 'audio/wav', 'Content-Length': info.size, 'Cache-Control': 'no-store' });
      const stream = createReadStream(path);
      stream.on('error', () => response.destroy());
      return stream.pipe(response);
    }
    const unfamiliarImage = /^\/api\/v1\/behavior-replay\/unfamiliar\/(\d+)\.jpg$/.exec(uri.pathname);
    if (unfamiliarImage) {
      const image = (await unfamiliarReplay)?.images.get(Number(unfamiliarImage[1]));
      if (!image) return json(response, 404, { error: 'Recorded image unavailable' });
      response.writeHead(200, { 'Content-Type': 'image/jpeg', 'Content-Length': image.length, 'Cache-Control': 'no-store' });
      return response.end(image);
    }
    if (uri.pathname === '/' && !uri.search && (await capturedRgbd)?.space === 'DATASET_WORLD') {
      response.writeHead(302, { Location: '/rgbd', 'Cache-Control': 'no-store' });
      return response.end();
    }
    const imageRequest = /^\/api\/v1\/rgbd\/frames\/(\d+)\.jpg$/.exec(uri.pathname);
    if (imageRequest) {
      const recording = await capturedRgbd;
      const image = recording?.images.get(Number(imageRequest[1]));
      if (!image) return json(response, 404, { error: 'RGB-D image unavailable' });
      response.writeHead(200, {
        'Content-Type': 'image/jpeg', 'Content-Length': image.length, 'Cache-Control': 'private, max-age=3600',
      });
      return response.end(image);
    }
    if (uri.pathname === '/api/v1/rgbd') {
      const recording = await capturedRgbd;
      if (!recording) return json(response, 404, { error: 'RGB-D recording unavailable' });
      if (request.headers['accept-encoding']?.includes('gzip')) {
        response.writeHead(200, { 'Content-Type': 'application/json', 'Content-Encoding': 'gzip', 'Cache-Control': 'no-store' });
        return response.end(recording.metadata);
      }
      response.writeHead(200, { 'Content-Type': 'application/json', 'Cache-Control': 'no-store' });
      return response.end(gunzipSync(recording.metadata));
    }
    if (uri.pathname === '/api/v1/camera-recognition') {
      const pack = await recognitionPack;
      return pack ? json(response, 200, pack.descriptor)
        : json(response, 404, { error: 'Recorded recognition pack unavailable' });
    }
    const recognition = /^\/api\/v1\/camera-recognition\/([a-f0-9]{64})\/([a-z][a-z0-9-]{0,31}\/[-a-z0-9]+\.mp4)$/.exec(uri.pathname);
    if (recognition) {
      const pack = await recognitionPack;
      const bytes = pack?.descriptor.id === recognition[1] ? pack.media.get(recognition[2]) : null;
      if (!bytes) return json(response, 404, { error: 'Recorded clip unavailable' });
      response.writeHead(200, { 'Content-Type': 'video/mp4', 'Content-Length': bytes.length, 'Cache-Control': 'no-store' });
      return response.end(bytes);
    }
    if (uri.pathname === '/api/v1/config') {
      const [playback, plan, doorway, rgbd, slam, crossing] = await Promise.all([
        capturedRoute, capturedPlan, capturedDoorway, capturedRgbd, capturedSlam, capturedCrossing,
      ]);
      const available = [...scenarios];
      if (playback) available.push(recordedRoute);
      if (plan) available.push({ ...nav2Plan, siteName: plan.frames[0].site });
      if (doorway) available.push({ ...doorwayReplay, siteName: doorway.frames[0].site });
      if (slam) available.push({ ...movingSlam, siteName: slam.frames[0].site });
      if (crossing) available.push({ ...crossingSlam, siteName: crossing.frames[0].site });
      if (rosFile) available.push(rosWorld);
      return json(response, 200, {
        version: 1, scenarios: available, environments, robotProfiles, intervalMs, rgbdReplay: Boolean(rgbd),
        liveCamera: liveCameras.find(camera => camera.id === 'front') ?? null, liveCameras,
      });
    }
    if (uri.pathname === '/api/v1/replay' || uri.pathname === '/api/v1/world') {
      const scenario = uri.searchParams.get('scenario') ?? scenarios[0].id;
      const replay = uri.pathname.endsWith('/replay');
      const isRecorded = replay && scenario === recordedRoute.id;
      const isPlan = replay && scenario === nav2Plan.id;
      const isDoorway = replay && scenario === doorwayReplay.id;
      const isSlam = replay && scenario === movingSlam.id;
      const isCrossing = replay && scenario === crossingSlam.id;
      const isRos = !replay && scenario === rosWorld.id && Boolean(rosFile);
      if (!isRecorded && !isPlan && !isDoorway && !isSlam && !isCrossing && !isRos && !scenarios.some(item => item.id === scenario)) return json(response, 400, { error: 'Unknown scenario' });
      if (replay) {
        const recording = isCrossing ? await capturedCrossing : isSlam ? await capturedSlam : isDoorway ? await capturedDoorway
          : isPlan ? await capturedPlan : isRecorded ? await capturedRoute : buildRecording(scenario);
        if (!recording) return json(response, 404, { error: 'Recording unavailable' });
        if (request.headers['accept-encoding']?.includes('gzip')) {
          response.writeHead(200, { 'Content-Type': 'application/json', 'Content-Encoding': 'gzip', 'Cache-Control': 'no-store' });
          return response.end(gzipSync(JSON.stringify(recording)));
        }
        return json(response, 200, recording);
      }
      if (clients >= 12) return json(response, 503, { error: 'Stream capacity reached' });
      clients++;
      const next = isRos ? rosSnapshotReader(rosFile) : createSimulation(scenario, randomUUID()).next;
      response.writeHead(200, {
        'Content-Type': 'text/event-stream', 'Cache-Control': 'no-store', 'X-Accel-Buffering': 'no',
      });
      let writable = true;
      let blockedSince = 0;
      let reading = false;
      let closed = false;
      response.on('drain', () => { writable = true; });
      if (isRos) response.flushHeaders();
      const tick = async () => {
        if (reading) return;
        reading = true;
        const snapshot = await next();
        reading = false;
        if (closed) return;
        if (writable) {
          if (!snapshot) return;
          writable = response.write(`event: world\ndata: ${JSON.stringify(snapshot)}\n\n`);
          if (!writable) blockedSince = performance.now();
        } else if (performance.now() - blockedSince > 5000) {
          response.destroy();
        }
      };
      tick();
      const timer = setInterval(tick, isRos ? 200 : intervalMs);
      response.on('close', () => { closed = true; clearInterval(timer); clients--; });
      return;
    }
    const isPage = ['/', '/survey', '/rgbd', '/cameras', '/cameras/replay', '/cameras/study', '/cameras/study/recorded', '/cameras/scene',
      '/cameras/transport', '/cameras/live', '/behavior-replay'].includes(uri.pathname);
    const asset = isPage ? 'index.html' : /^\/assets\/[\w.-]+$/.test(uri.pathname) ? uri.pathname.slice(1) : null;
    if (asset) {
      const path = join(files, asset);
      const info = await stat(path).catch(() => null);
      if (info?.isFile()) {
        response.writeHead(200, { 'Content-Type': mime[extname(path)] ?? 'application/octet-stream', 'Content-Length': info.size });
        const stream = createReadStream(path);
        stream.on('error', () => response.destroy());
        return stream.pipe(response);
      }
    }
    return json(response, 404, { error: isPage ? 'Build the console with npm run build first' : 'Not found' });
  });
}
