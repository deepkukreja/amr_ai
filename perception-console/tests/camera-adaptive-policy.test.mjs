import assert from 'node:assert/strict';
import test from 'node:test';
import { createAuxiliaryPolicy, videoLinkBudget } from '../benchmarks/camera-adaptive-policy.mjs';

test('the video budget leaves a 120 kb/s allowance before selecting encoder quality', () => {
  assert.equal(videoLinkBudget(540), 420);
  assert.equal(videoLinkBudget(80), 0);
  for (const invalid of [undefined, NaN, Infinity, -1, '820']) assert.equal(videoLinkBudget(invalid), 0);
});

test('the auxiliary feed drops promptly and restores only after sustained headroom', () => {
  const select = createAuxiliaryPolicy();
  for (let time = 0; time < 3000; time += 250) assert.equal(select(820, time), 'preview');
  assert.equal(select(820, 3000), 'full');
  assert.equal(select(740, 3250), 'full');
  assert.equal(select(540, 3500), 'preview');
  for (let time = 3750; time <= 5250; time += 250) assert.equal(select(820, time), 'preview');
  assert.equal(select(740, 5500), 'preview');
  for (let time = 5750; time < 8750; time += 250) assert.equal(select(820, time), 'preview');
  assert.equal(select(820, 8750), 'full');
  assert.equal(select(undefined, 9000), 'preview');
});

test('a gap in budget samples is not counted as stable recovery', () => {
  const select = createAuxiliaryPolicy();
  assert.equal(select(820, 0), 'preview');
  assert.equal(select(820, 4000), 'preview');
  for (let time = 4250; time < 7000; time += 250) assert.equal(select(820, time), 'preview');
  assert.equal(select(820, 7000), 'full');
  assert.equal(select(820, 8000), 'preview');
});
