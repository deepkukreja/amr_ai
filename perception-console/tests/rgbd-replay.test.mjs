import assert from 'node:assert/strict';
import { mkdtemp, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { loadRgbdReplay } from '../server/rgbd-replay.mjs';
import { worldPoint, worldTrack } from '../src/rgbd-geometry.js';

const jpeg = 'data:image/jpeg;base64,/9j/2Q==';
const box = { xyxy: [1, 2, 10, 20], score: 0.8 };
const frame = { index: 8, stampMs: 0, image: jpeg, boxes: [box], depth: [[0, 0, 2]], ranges: [[0, 0, 2]] };
const replay = { source: 'THUDPP_CAPTURE_2', clock: 'FRAME_INDEX', width: 960, height: 540, frames: [frame] };

async function load(t, frames, space) {
  const directory = await mkdtemp(join(tmpdir(), 'rbw-rgbd-'));
  t.after(() => rm(directory, { recursive: true, force: true }));
  const path = join(directory, 'replay.json');
  await writeFile(path, JSON.stringify({ ...replay, space, frames }));
  return loadRgbdReplay(path);
}

test('RGB-D replay preserves boxes and clears ranges during the depth fault', async t => {
  const result = await load(t, [frame, { ...frame, index: 16, stampMs: 200, depth: null, ranges: [] }]);
  assert.deepEqual(result.frames[1].boxes, [box]);
  assert.equal(result.frames[1].depth, null);
  assert.deepEqual(result.frames[1].ranges, []);
  assert.equal(result.durationMs, 200);
});

const worldFrame = { ...frame, pose: { index: 8, matrix: [0, 0, 1, 3, 0, 1, 0, 0, -1, 0, 0, 6] } };

test('dataset-world replay pairs a rigid transform by index and preserves an absent pose', async t => {
  const missing = { ...worldFrame, index: 9, stampMs: 67, pose: null, fault: 'POSE' };
  const result = await load(t, [worldFrame, missing], 'DATASET_WORLD');
  assert.equal(result.space, 'DATASET_WORLD');
  assert.equal(result.frames[1].pose, null);
  assert.deepEqual(worldPoint([0, 0, 2], result.frames[0].pose), [5, 0, 6]);
  assert.deepEqual(worldTrack(result.frames), []);
  const stale = { ...missing, pose: worldFrame.pose, fault: undefined };
  await assert.rejects(load(t, [worldFrame, stale], 'DATASET_WORLD'), /pose/);
  const scaled = { ...worldFrame, pose: { ...worldFrame.pose, matrix: [...worldFrame.pose.matrix] } };
  scaled.pose.matrix[2] = 2;
  await assert.rejects(load(t, [scaled], 'DATASET_WORLD'), /pose/);
});

test('RGB-D replay rejects reused frame indexes and ranges without valid depth', async t => {
  await assert.rejects(load(t, [frame, { ...frame, stampMs: 200 }]), /frame/);
  await assert.rejects(load(t, [{ ...frame, depth: null }]), /frame/);
});
