import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { mkdtemp, rmdir, unlink, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';
import { setTimeout as delay } from 'node:timers/promises';
import { createBridge } from '../server/bridge.mjs';
import { acceptWorld, sequenceGate, obstructionWatch } from '../server/ros-stream.mjs';

const snapshot = {
  version: 1, sequence: 1, session: 'fixture-1', mode: 'SIMULATION', source: 'ROS_SENSOR_FIXTURE', clock: 'ROS_SYSTEM',
  site: 'Small warehouse', frame: 'map', stampMs: 1000,
  occupancy: { origin: [0, 0], yaw: 0, resolution: 1, width: 1, height: 1, cells: [0] },
  pose: { x: 0, y: 0, yaw: 0, stampMs: 980 },
  plan: { frame: 'map', stampMs: 900, points: [[0, 0, 0], [2, 0, 0]] },
  cloud: { frame: 'map', stampMs: 970, points: [[1, 0, 0.2]] },
  camera: { frame: 'optical', stampMs: 990, width: 320, height: 180, jpeg: '/9j/2Q==',
    overlay: 'registered', planStampMs: 900, segments: [[[0.1, 0.5], [0.8, 0.6]]] },
  sensors: [{ id: 'lidar', name: 'LiDAR', status: 'fresh', ageMs: 30, stampMs: 970 }],
};

const depth = { frame: 'depth_optical', stampMs: 995, width: 2, height: 1, mm16: '6AMAAA==' };
const pairedDepth = { ...depth, stampMs: 990 };
const mapDepth = { ...snapshot.cloud, sourceFrame: pairedDepth.frame, stampMs: 990, lidarStampMs: 970 };

test('an unfamiliar obstruction shares one stable incident only while the camera and LiDAR pair is valid', () => {
  const observation = {
    eventId: 2, trackId: 7, fixtureSha256: 'b'.repeat(64),
    cameraFrame: 'optical', cameraStampMs: 970, lidarStampMs: 970,
    support: 5, bounds: [0.1, 0.2, 0.3, 0.4],
    first: { stampMs: 970, centerM: [1, 0, 0.2], rangeM: 1.4, color: 'turquoise',
      imageSha256: createHash('sha256').update(Buffer.from(snapshot.camera.jpeg, 'base64')).digest('hex') },
  };
  const paired = { ...snapshot, clock: 'ROS_SIM', camera: { ...snapshot.camera, stampMs: 970 },
    cloud: { ...snapshot.cloud, points: Array(5).fill([1, 0, 0.2]) }, obstruction: observation };
  const incident = acceptWorld(paired).obstructionIncident;
  const routeStop = { missionId: 'receiving_to_storage:fixture-1', goalId: 'a'.repeat(32),
    movingMs: 400, stoppedMs: 970, wheelMs: 970, speed: 0, turn: 0, rangeM: 1.2,
    simulation: 'kinematic', recordingSha256: 'c'.repeat(64) };
  const stopped = changes => acceptWorld({ ...paired,
    obstruction: { ...observation, observedRangeM: 1.2, routeStop: { ...routeStop, ...changes } } }).obstructionIncident;
  assert.equal(stopped({}).mission_id, routeStop.missionId);
  assert.equal(stopped({}).destination, 'Storage');
  assert.equal(stopped({}).text, 'Help needed. I cannot identify the object ahead, 1.2 meters away.');
  assert.equal(stopped({ rangeM: 2 }), null);
  for (const invalid of [{ missionId: 'other' }, { speed: 0.2 }, { wheelMs: 750 }, { stoppedMs: 980 },
    { movingMs: 970 }, { turn: -0.3 }, { recordingSha256: 'x' }, { goalId: null }]) assert.equal(stopped(invalid), null);
  assert.equal(incident.incident_id, 'fixture-1:unfamiliar-obstruction:2');
  assert.equal(incident.observation.identity, 'unknown');
  assert.equal(incident.observation.first.stampMs, 970);
  assert.match(incident.text, /turquoise object about 1\.4 meters away/);
  const next = { ...paired, stampMs: 1010, cloud: { ...paired.cloud, stampMs: 980 },
    camera: { ...paired.camera, stampMs: 980 },
    obstruction: { ...observation, cameraStampMs: 980, lidarStampMs: 980 } };
  assert.deepEqual(acceptWorld(next).obstructionIncident, incident);
  const first = { ...observation.first, cameraFrame: 'optical' };
  const switched = { ...next, camera: { ...next.camera, frame: 'left' },
    obstruction: { ...next.obstruction, cameraFrame: 'left', first } };
  assert.deepEqual(acceptWorld(switched).obstructionIncident,
    acceptWorld({ ...paired, obstruction: { ...observation, first } }).obstructionIncident);
  for (const invalid of [
    { ...paired, obstruction: { ...observation, first: { ...first, cameraFrame: 'wrong' } } },
    { ...paired, obstruction: null },
    { ...paired, camera: null },
    { ...paired, camera: { ...paired.camera, stampMs: 971 } },
    { ...paired, cloud: { ...paired.cloud, stampMs: 971 } },
    { ...paired, stampMs: 2000 },
    { ...paired, obstruction: { ...observation, first: { ...observation.first, stampMs: 971 } } },
    { ...paired, obstruction: { ...observation, first: { ...observation.first, imageSha256: 'a'.repeat(64) } } },
  ]) assert.equal(acceptWorld(invalid).obstructionIncident, null);
});

test('map depth requires matched RGB, optical depth and near-time LiDAR in the same map', () => {
  const setup = { ...snapshot, depth: pairedDepth, mapDepth };
  assert.deepEqual(acceptWorld(setup).mapDepth, mapDepth);
  for (const change of [
    { depth: null },
    { camera: { ...snapshot.camera, stampMs: 989 } },
    { cloud: { ...snapshot.cloud, stampMs: 970 + 1 } },
    { cloud: { ...snapshot.cloud, stampMs: 880 }, mapDepth: { ...mapDepth, lidarStampMs: 880 } },
    { mapDepth: { ...mapDepth, frame: 'odom' } },
  ]) {
    const result = acceptWorld({ ...setup, ...change });
    assert.equal(result.mapDepth, null);
    assert.ok(result.cloud && result.camera);
  }
});
const objects = { frame: 'map', stampMs: 985, items: [
  { classId: 'person', score: 0.95, rangeM: 2.433, position: [1.4, 0.9, 0.58] },
] };

test('ranged detections require a fresh map frame and valid evidence, without changing other layers', () => {
  assert.equal(acceptWorld(snapshot).objects, null);
  const valid = acceptWorld({ ...snapshot, objects });
  assert.deepEqual(valid.objects, objects);
  assert.deepEqual(valid.tracks, []);
  assert.deepEqual(acceptWorld({ ...snapshot, objects: { ...objects, items: [] } }).objects.items, []);
  for (const invalid of [
    { ...objects, frame: 'odom' },
    { ...objects, stampMs: 1001 },
    { ...objects, items: [{ ...objects.items[0], rangeM: -1 }] },
    { ...objects, items: [{ ...objects.items[0], score: 1.2 }] },
    { ...objects, items: [{ ...objects.items[0], position: [1, 0, Infinity] }] },
  ]) {
    const result = acceptWorld({ ...snapshot, objects: invalid,
      sensors: [{ id: 'objects', name: 'Ranged objects', status: 'fresh' }] });
    assert.equal(result.objects, null);
    assert.equal(result.sensors[0].status, 'unregistered');
    assert.deepEqual(result.camera, valid.camera);
    assert.deepEqual(result.cloud, valid.cloud);
  }
  assert.equal(acceptWorld({ ...snapshot, stampMs: 2200, objects }).objects, null);
});

test('depth is optional, keeps its own optical frame and ages independently of RGB', () => {
  assert.equal(acceptWorld(snapshot).depth, null);
  const valid = acceptWorld({ ...snapshot, depth });
  assert.deepEqual(valid.depth, depth);
  assert.ok(valid.camera);
  assert.ok(valid.cloud);
  for (const candidate of [
    { ...depth, stampMs: 1001 },
    { ...depth, frame: '' },
    { ...depth, width: 161 },
    { ...depth, height: 2 },
    { ...depth, mm16: '6AMAAA!?' },
    { ...depth, width: 3, mm16: 'AAAAAAA\n' },
  ]) {
    const invalid = acceptWorld({ ...snapshot, depth: candidate,
      sensors: [{ id: 'depth', name: 'Depth camera', status: 'fresh' }] });
    assert.equal(invalid.depth, null);
    assert.equal(invalid.sensors[0].status, 'unregistered');
    assert.deepEqual(invalid.camera, valid.camera);
    assert.deepEqual(invalid.cloud, valid.cloud);
  }
  assert.equal(acceptWorld({ ...snapshot, stampMs: 2200, depth }).depth, null);
});

test('an on-disk snapshot alone cannot establish a running source', () => {
  const seen = sequenceGate();
  assert.equal(seen(snapshot), false);
  assert.equal(seen(snapshot), false);
  assert.equal(seen({ ...snapshot, sequence: 2 }), true);
  assert.equal(seen({ ...snapshot, sequence: 1 }), false);
  assert.equal(seen({ ...snapshot, session: 'fixture-2' }), false);
  assert.equal(seen({ ...snapshot, session: 'fixture-2', sequence: 2 }), true);
});

test('the ROS world keeps registered layers and removes only the layer with bad evidence', () => {
  const valid = acceptWorld(snapshot);
  assert.deepEqual(valid.cloud.points, [[1, 0, 0.2]]);
  assert.deepEqual(valid.camera.segments, snapshot.camera.segments);
  assert.equal(valid.robot.speed, null);
  const mismatched = acceptWorld({ ...snapshot, cloud: { ...snapshot.cloud, frame: 'odom' } });
  assert.equal(mismatched.cloud, null);
  assert.equal(mismatched.sensors[0].status, 'unregistered');
  assert.ok(mismatched.camera);
  assert.equal(acceptWorld({ ...snapshot, mode: 'LIVE' }), null);
  assert.equal(acceptWorld({ ...snapshot, camera: { ...snapshot.camera, stampMs: 1001 } }).camera, null);
});

test('the HTTP stream skips an old file and delivers the next advancing snapshot', async t => {
  const directory = await mkdtemp(join(tmpdir(), 'rbw-stream-test-'));
  const file = join(directory, 'snapshot.json');
  await writeFile(file, JSON.stringify(snapshot));
  const server = createBridge({ rosFile: file });
  t.after(async () => {
    server.closeAllConnections();
    server.close();
    await unlink(file);
    await rmdir(directory);
  });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  const base = `http://127.0.0.1:${server.address().port}`;
  const response = await fetch(`${base}/api/v1/world?scenario=ros-world`, { signal: AbortSignal.timeout(4500) });
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  await delay(500);
  await writeFile(file, JSON.stringify({ ...snapshot, sequence: 2, depth, objects }));
  let raw = '';
  while (!raw.includes('\n\n')) raw += (await reader.read()).value;
  const frame = JSON.parse(raw.split('\ndata: ')[1].trim());
  await reader.cancel();
  assert.equal(frame.sequence, 2);
  assert.deepEqual(frame.cloud.points, snapshot.cloud.points);
  assert.deepEqual(frame.depth, depth);
  assert.deepEqual(frame.objects, objects);
});

test('repeated envelopes cannot refresh a frozen pair or revive it on reconnect', () => {
  let now = 0;
  const watch = obstructionWatch(() => now);
  const frame = (stampMs, sequence) => ({
    session: 's1', sequence, stampMs: 2000 + sequence,
    obstruction: { cameraStampMs: stampMs, lidarStampMs: stampMs },
    obstructionIncident: { incident_id: 'one' },
  });
  const first = frame(1000, 1);
  assert.equal(watch(first).obstructionIncident, null);
  const live = frame(1100, 2);
  assert.equal(watch(live), live);
  now = 1700;
  assert.ok(watch(frame(1100, 3)).obstructionIncident);
  now = 1801;
  const expired = watch(frame(1100, 4));
  assert.equal(expired.obstruction, null);
  assert.equal(expired.obstructionIncident, null);
  assert.equal(expired.sequence, 4);
  assert.equal(watch(frame(1090, 5)).obstructionIncident, null);
  const reconnect = obstructionWatch(() => now);
  reconnect(frame(1100, 6));
  assert.equal(reconnect(frame(1100, 7)).obstructionIncident, null);
  assert.ok(reconnect(frame(1200, 8)).obstructionIncident);
  const clear = { session: 's1', sequence: 9, obstruction: null, obstructionIncident: null };
  assert.equal(reconnect(clear), clear);
  assert.equal(reconnect(frame(1200, 10)).obstructionIncident, null);
  assert.equal(reconnect({ ...frame(1300, 11), session: 's2' }).obstructionIncident, null);
});
