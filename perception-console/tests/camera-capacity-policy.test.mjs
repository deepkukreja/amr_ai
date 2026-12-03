import assert from 'node:assert/strict';
import test from 'node:test';
import { createCapacityPolicy } from '../benchmarks/camera-capacity-policy.mjs';

function drive(choose, from, until, { padding = true, rttMs = 142 } = {}) {
  let last;
  for (let at = from; at <= until; at += 50) {
    last = choose(at, [{ at, rttMs }, ...(last?.probing && padding ? [{ at, padding: true }] : [])]);
  }
  return last;
}

test('the controller raises auxiliary quality after the receiver acknowledges a paced test load', () => {
  const choose = createCapacityPolicy();
  assert.equal(drive(choose, 0, 2000).kbps, 60);
  const changed = drive(choose, 2050, 4700);
  assert.equal(changed.kbps, 150);
  assert.equal(changed.probing, false);
});

test('queue drops lower quality and hold it through a short recovery', () => {
  const choose = createCapacityPolicy();
  assert.equal(drive(choose, 0, 4500).kbps, 150);
  assert.equal(choose(4550, [{ at: 4550, rttMs: 200 }], 2).kbps, 150);
  assert.deepEqual(choose(4600, [{ at: 4600, rttMs: 205 }], 2), { kbps: 60, reason: 'queue-drops', probing: false });
  assert.equal(drive(choose, 4650, 6150).probing, false);
});

test('isolated round trip spikes do not substitute for queue loss', () => {
  const choose = createCapacityPolicy();
  assert.equal(drive(choose, 0, 4500).kbps, 150);
  assert.equal(choose(4550, [{ at: 4550, rttMs: 280 }]).kbps, 150);
});

test('missing or duplicated acknowledgements trigger fallback', () => {
  const choose = createCapacityPolicy();
  assert.equal(drive(choose, 0, 4500).kbps, 150);
  assert.deepEqual(choose(4900, [{ at: 4500, rttMs: 142 }]), { kbps: 60, reason: 'ack-timeout', probing: false });
});

test('quiet probe feedback without delivery of the offered load cannot promote', () => {
  const choose = createCapacityPolicy();
  const decision = drive(choose, 0, 4800, { padding: false });
  assert.equal(decision.kbps, 60);
  assert.equal(decision.probing, false);
});

test('isolated drops age out, while sustained loss stops an admission test', () => {
  const choose = createCapacityPolicy();
  assert.equal(drive(choose, 0, 1500).probing, true);
  assert.equal(choose(1550, [{ at: 1550, rttMs: 145 }], 3).probing, true);
  drive(choose, 1600, 1850);
  assert.equal(choose(1900, [{ at: 1900, rttMs: 145 }], 3).probing, true);
  assert.deepEqual(choose(1950, [{ at: 1950, rttMs: 145 }], 1),
    { kbps: 60, reason: 'queue-drops', probing: false });
});
