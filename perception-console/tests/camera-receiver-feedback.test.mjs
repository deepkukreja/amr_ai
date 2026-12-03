import assert from 'node:assert/strict';
import test from 'node:test';
import { createReceiverFeedback } from '../benchmarks/camera-receiver-feedback.mjs';

test('feedback increases quality gradually and backs off when receiver round trips grow', () => {
  const choose = createReceiverFeedback();
  const sample = (at, rttMs = 150) => choose(at, [{ at, rttMs }]);
  for (let at = 0; at < 3000; at += 100) assert.equal(sample(at).kbps, 60);
  assert.equal(sample(3000).kbps, 150);
  for (let at = 3100; at < 4500; at += 100) assert.equal(sample(at).kbps, 150);
  assert.equal(sample(4500).kbps, 260);
  assert.equal(sample(4600, 230).kbps, 260);
  assert.equal(sample(4700, 235).kbps, 260);
  assert.deepEqual(sample(4800, 240), { kbps: 60, reason: 'queue-delay' });
  for (let at = 4900; at < 16800; at += 100) assert.equal(sample(at).kbps, 60);
  assert.equal(sample(16800).kbps, 150);
});

test('missing or repeated acknowledgements cannot maintain an increased setting', () => {
  const choose = createReceiverFeedback();
  for (let at = 0; at <= 3000; at += 100) choose(at, [{ at, rttMs: 150 }]);
  assert.deepEqual(choose(3500, [{ at: 3000, rttMs: 150 }]), { kbps: 60, reason: 'ack-timeout' });
});
