import assert from 'node:assert/strict';
import test from 'node:test';
import { createHash } from 'node:crypto';
import { doorwayRecording, loadDoorwayRecording } from '../server/doorway-replay.mjs';
import { replayFrameAt } from '../src/replay-frame.js';
import { createBridge } from '../server/bridge.mjs';
import { writeFile, mkdtemp, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

function sample(stampMs, sequence, cameraOffset = 0) {
  return {
    version: 1, session: 'fixture-a', sequence, stampMs, clock: 'ROS_SIM', mode: 'SIMULATION',
    site: 'Doorway · Gazebo', source: 'ROS_SENSOR_FIXTURE', frame: 'map',
    occupancy: { width: 2, height: 2, origin: [0, 0], yaw: 0, resolution: 0.2, cells: [0, -1, 100, 0] },
    pose: { x: sequence / 5, y: 0, yaw: 0, stampMs },
    cloud: { frame: 'map', stampMs, points: [[1, 1, 0]] },
    camera: cameraOffset === null ? null : {
      frame: 'front_optical', stampMs: stampMs + cameraOffset, width: 2, height: 2, jpeg: '/9j/abcd',
      overlay: 'unavailable', segments: [],
    },
    sensors: [],
  };
}

const capture = (frames = [sample(1000, 1), sample(1220, 2, null), sample(1400, 3)]) =>
  ({ version: 1, mapRevision: 'doorway-v1', frames });

test('keeps ROS acquisition timestamps, preserves unknown space, and seeks without skipping a camera gap', () => {
  const recording = doorwayRecording(capture());
  assert.deepEqual(recording.frames.map(frame => frame.stampMs), [0, 220, 400]);
  assert.equal(recording.frames[0].camera.stampMs, 1000);
  assert.equal(recording.frames[0].occupancy.cells[1], -1);
  assert.equal(recording.frames[0].occupancy, recording.frames[1].occupancy);
  assert.equal(replayFrameAt(recording, 219).sequence, 1);
  assert.equal(replayFrameAt(recording, 220).camera, null);
  assert.equal(replayFrameAt(recording, 399).cloud.points.length, 1);
  assert.equal(replayFrameAt(recording, 400).camera.stampMs, 1400);
  assert.equal(replayFrameAt(recording, 0).camera.stampMs, 1000);
});

test('a mismatched camera pairing clears video without clearing registered geometry', () => {
  const recording = doorwayRecording(capture([sample(1000, 1), sample(1220, 2, -110)]));
  assert.equal(recording.frames[1].camera, null);
  assert.ok(recording.frames[1].pose && recording.frames[1].cloud);
});

test('retains the doorway actor reference only when the time and rig position agree', () => {
  const truth = { poses: [
    { stampMs: 1008, rig: [0.2, 0], crossing: [1.8, 2] },
    { stampMs: 1220, rig: [4, 0], crossing: [1.8, 1] },
    { stampMs: 1480, rig: [0.6, 0], crossing: [1.8, 0] },
  ] };
  const recording = doorwayRecording(capture(), truth);
  assert.deepEqual(recording.frames[0].actor, { position: [1.8, 2] });
  assert.equal(recording.frames[1].actor, null);
  assert.equal(recording.frames[2].actor, null);
  assert.equal(doorwayRecording(capture()).frames[0].actor, null);
  assert.equal(doorwayRecording(capture(), { poses: [...truth.poses].reverse() }).frames[0].actor, null);
});

test('rejects backwards timestamps, frame changes and different map cells', () => {
  assert.throws(() => doorwayRecording(capture([sample(1000, 1), sample(900, 2)])));
  assert.throws(() => doorwayRecording(capture([sample(1000, 1), { ...sample(1200, 2), frame: 'other' }])));
  const movedMap = sample(1200, 2);
  movedMap.occupancy.cells[0] = 100;
  assert.throws(() => doorwayRecording(capture([sample(1000, 1), movedMap])));
});

test('the read-only bridge discovers a valid capture and serves its timed replay', async () => {
  const dir = await mkdtemp(join(tmpdir(), 'rbw-doorway-'));
  const path = join(dir, 'replay.json');
  await writeFile(path, JSON.stringify(capture()));
  await writeFile(join(dir, 'fixture-truth.json'), JSON.stringify({ poses: [
    { stampMs: 1000, rig: [0.2, 0], crossing: [1.8, 2] },
    { stampMs: 1220, rig: [0.4, 0], crossing: [1.8, 1] },
    { stampMs: 1400, rig: [0.6, 0], crossing: [1.8, 0] },
  ] }));
  const bridge = createBridge({ doorwayFile: path });
  try {
    await new Promise(resolve => bridge.listen(0, '127.0.0.1', resolve));
    const root = `http://127.0.0.1:${bridge.address().port}/api/v1`;
    const config = await (await fetch(root + '/config')).json();
    assert.ok(config.scenarios.some(item => item.id === 'doorway-replay' && item.replayOnly));
    const response = await fetch(root + '/replay?scenario=doorway-replay');
    assert.equal(response.status, 200);
    const { frames } = await response.json();
    assert.equal(frames[1].camera, null);
    assert.deepEqual(frames[1].actor, { position: [1.8, 1] });
    assert.equal((await fetch(root + '/world?scenario=doorway-replay')).status, 400);
  } finally {
    await new Promise(resolve => bridge.close(resolve));
    await rm(dir, { recursive: true, force: true });
  }
});

test('confirmed obstruction evidence is bound to the original capture and exact camera frame', async () => {
  const dir = await mkdtemp(join(tmpdir(), 'rbw-doorway-evidence-'));
  const path = join(dir, 'replay.json');
  const source = JSON.stringify(capture([sample(1000, 1), sample(1200, 2), sample(1400, 3), sample(1600, 4, null)]));
  const packet = {
    version: 1,
    captureSha256: createHash('sha256').update(source).digest('hex'),
    frames: [
      { stampMs: 1000, state: 'tentative', streak: 1 },
      { stampMs: 1200, state: 'tentative', streak: 2 },
      { stampMs: 1400, state: 'confirmed', streak: 3,
        marker: { stampMs: 1400, frame: 'front_optical', boundsPx: [0, 0, 1, 2] } },
      { stampMs: 1600, state: 'unavailable', streak: 0 },
    ],
  };
  try {
    await writeFile(path, source);
    const writeEvidence = value => writeFile(join(dir, 'obstruction-evidence.json'), JSON.stringify(value));
    await writeEvidence(packet);
    const { frames } = await loadDoorwayRecording(path);
    assert.deepEqual(frames.map(frame => frame.obstruction?.state), ['tentative', 'tentative', 'confirmed', 'unavailable']);
    assert.deepEqual(frames[2].obstruction.marker, { stampMs: 1400, box: [0, 0, 0.5, 1] });
    assert.equal(frames[3].camera, null);
    assert.ok(frames[3].cloud);

    for (const invalidMarker of [
      { ...packet.frames[2].marker, stampMs: 1200 },
      { ...packet.frames[2].marker, frame: 'rear_optical' },
      { ...packet.frames[2].marker, boundsPx: [0, 0, 3, 2] },
    ]) {
      await writeEvidence({ ...packet, frames: [packet.frames[0], packet.frames[1],
        { ...packet.frames[2], marker: invalidMarker }, packet.frames[3]] });
      const invalid = (await loadDoorwayRecording(path)).frames[2];
      assert.equal(invalid.obstruction?.marker ?? null, null);
      assert.ok(invalid.camera);
    }

    await writeEvidence({ ...packet, captureSha256: '0'.repeat(64) });
    const mismatched = await loadDoorwayRecording(path);
    assert.ok(mismatched.frames.every(frame => !frame.obstruction));
    assert.ok(mismatched.frames[2].camera);
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
});
