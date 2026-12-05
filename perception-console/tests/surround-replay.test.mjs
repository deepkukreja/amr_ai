import assert from 'node:assert/strict';
import test from 'node:test';
import { actorInRoute, driveDisplayRoute, surroundFrameAt } from '../src/surround-replay.js';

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

test('interpolates display geometry on short intervals without substituting missing camera frames or actors', () => {
  const first = frame(0, 2, 'front');
  const missingCamera = frame(200, 0, null);
  const unknownActor = frame(400, null, 'front');
  const recording = { frames: [first, missingCamera, unknownActor] };
  const inBetween = surroundFrameAt(recording, 100);
  assert.deepEqual(inBetween.actor.position, [2, 1]);
  assert.equal(inBetween.pose.x, 0.5);
  assert.equal(inBetween.camera, 'front');
  assert.equal(surroundFrameAt(recording, 300).camera, null);
  assert.deepEqual(surroundFrameAt(recording, 300).actor.position, [2, 0]);
  assert.equal(surroundFrameAt(recording, 400).actor, null);
  assert.equal(surroundFrameAt({ frames: [first, frame(700, 0, null)] }, 350).pose.x, 0);
});
