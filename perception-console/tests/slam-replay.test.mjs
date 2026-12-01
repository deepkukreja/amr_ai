import assert from 'node:assert/strict';
import { mkdtemp, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { once } from 'node:events';
import test from 'node:test';
import { createBridge } from '../server/bridge.mjs';
import { crossingSlam, slamRecording } from '../server/slam-replay.mjs';
import { replayFrameAt } from '../src/replay-frame.js';

const frame = 'perception_map';
function sample(stampMs, sequence, registered = true) {
  const cloud = { stampMs: stampMs - 24, frame, points: [[1, 2, 3]] };
  return {
    version: 1, mode: 'SIMULATION', source: 'ROS_MONITOR', clock: 'ROS_SIM', site: 'Test warehouse',
    session: 'test', frame, stampMs, sequence,
    occupancy: { origin: [0, 0], yaw: 0, width: 2, height: 1, resolution: 0.1, cells: [-1, sequence === 1 ? 0 : 100] },
    pose: registered ? { stampMs, x: sequence / 2, y: 0, yaw: 0 } : null,
    camera: { stampMs, frame: 'camera_optical', width: 1, height: 1, jpeg: '/9j/AA==' },
    depth: { stampMs, frame: 'depth_optical', width: 1, height: 1, mm16: '6AM=' },
    cloud: registered ? cloud : null,
    mapDepth: registered ? { frame, sourceFrame: 'depth_optical', stampMs, lidarStampMs: cloud.stampMs, points: [[1, 2, 3]] } : null,
  };
}
const capture = { version: 1, frames: [sample(1000, 1), sample(1210, 2, false), sample(1480, 3)] };

test('moving SLAM replay preserves sensor times, unknown cells and timed loss/recovery', () => {
  const recording = slamRecording(capture);
  assert.equal(recording.sourceMode, 'GAZEBO_SLAM');
  assert.equal(recording.durationMs, 480);
  assert.equal(recording.frames[0].mapDepth.lidarStampMs, 976);
  const gap = replayFrameAt(recording, 479);
  assert.equal(gap.sourceStampMs, 1210);
  assert.equal(gap.camera.stampMs, 1210);
  assert.equal(gap.mapDepth, null);
  assert.equal(gap.cloud, null);
  assert.equal(gap.robot.pose, null);
  assert.deepEqual(gap.occupancy.cells, [-1, 100]);
  assert.ok(replayFrameAt(recording, 480).mapDepth);
  assert.deepEqual(recording.events.map(event => event.stampMs), [210, 480]);
});

test('moving SLAM replay rejects mixed frames and removes misaligned observations', () => {
  const mixed = structuredClone(capture);
  mixed.frames[1].session = 'other';
  assert.throws(() => slamRecording(mixed));
  const misaligned = structuredClone(capture);
  misaligned.frames[0].mapDepth.stampMs -= 1;
  assert.equal(slamRecording(misaligned).frames[0].mapDepth, null);
  const badAnchor = structuredClone(capture);
  badAnchor.frames[0].camera.stampMs -= 1;
  assert.equal(slamRecording(badAnchor).frames[0].camera, null);
});

test('crossing evidence keeps a visible mask while stale or unregistered anchors clear', () => {
  const trial = structuredClone(capture);
  trial.crossingMask = 'GAZEBO_JACKET';
  for (const frame of trial.frames) {
    frame.crossing = { stampMs: frame.stampMs, box: [0.2, 0.25, 0.4, 0.6], anchor: {
      frame: frame.frame, stampMs: frame.stampMs, sourceFrame: frame.depth.frame, position: [2, 1, 1.2], rangeM: 2,
    } };
  }
  trial.frames[2].crossing.anchor.stampMs--;
  const [valid, noTransform, stale] = slamRecording(trial, crossingSlam).frames;
  assert.deepEqual(valid.crossing.anchor.position, [2, 1, 1.2]);
  assert.deepEqual(noTransform.crossing.box, valid.crossing.box);
  assert.equal(noTransform.crossing.anchor, null);
  assert.equal(stale.crossing.anchor, null);
  assert.equal(slamRecording(trial).frames[0].crossing, null);
});

test('bridge discovers only valid configured recordings and serves them read-only', async () => {
  const root = await mkdtemp(join(tmpdir(), 'slam-replay-'));
  const path = join(root, 'slam.json');
  await writeFile(path, JSON.stringify(capture));
  const bridge = createBridge({ slamFile: path });
  bridge.listen(0, '127.0.0.1');
  await once(bridge, 'listening');
  const url = 'http://127.0.0.1:' + bridge.address().port;
  try {
    const config = await fetch(url + '/api/v1/config').then(response => response.json());
    assert.ok(config.scenarios.some(item => item.id === 'moving-slam' && item.replayOnly && item.synchronized));
    const replay = await fetch(url + '/api/v1/replay?scenario=moving-slam').then(response => response.json());
    assert.equal(replay.frames.length, 3);
    const stream = await fetch(url + '/api/v1/world?scenario=moving-slam');
    assert.equal(stream.status, 400);
  } finally {
    bridge.closeAllConnections();
    await new Promise(resolve => bridge.close(resolve));
    await rm(root, { recursive: true });
  }
});
