import assert from 'node:assert/strict';
import test from 'node:test';
import { actorInRoute, driveDisplayRoute } from '../src/surround-replay.js';
import { replayFrameAt } from '../src/replay-frame.js';

const frame = (stampMs, y, camera) => ({
  stampMs, actor: y === null ? null : { position: [2, y] }, camera,
  pose: { x: stampMs / 200, y: 0, yaw: 0 }, nav: { planned: [[0, 0, 0], [3, 0, 0]] },
});

test('highlights an actor only near a recorded route segment', () => {
  assert.equal(actorInRoute(frame(0, 0.4, 'front')), true);
  assert.equal(actorInRoute(frame(0, 1, 'front')), false);
  assert.equal(actorInRoute(frame(0, null, 'front')), false);
  assert.equal(actorInRoute({ ...frame(0, 0, 'front'), actor: { position: [4, 0] } }), false);
});

test('starts the visible Drive ribbon ahead of the AMR without modifying its plan', () => {
  const plan = [[0, 0, 0], [0, 0, 0], [0.4, 0, 0], [1.4, 0, 0], [2, 1, 0]];
  const shown = driveDisplayRoute(plan);
  assert.ok(shown[0][0] > 0.903 && shown[0][0] < 1.05);
  assert.deepEqual(shown.slice(1), [[1.4, 0, 0], [2, 1, 0]]);
  assert.deepEqual(plan[2], [0.4, 0, 0]);
  assert.deepEqual(driveDisplayRoute(plan.slice(0, 3)), []);
});

test('uses one exact sample for pose, camera and actor when seeking between frames', () => {
  const first = frame(0, 2, 'front');
  const missingCamera = frame(200, 0, null);
  const unknownActor = frame(400, null, 'front');
  const recording = { frames: [first, missingCamera, unknownActor] };
  assert.equal(replayFrameAt(recording, 100), first);
  assert.equal(replayFrameAt(recording, 300), missingCamera);
  assert.equal(replayFrameAt(recording, 400), unknownActor);
});
