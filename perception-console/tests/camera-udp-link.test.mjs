import assert from 'node:assert/strict';
import test from 'node:test';
import { sharedPacketQueue } from '../benchmarks/camera-udp-link.mjs';

test('two packet sources share one rate and bounded queue', () => {
  const { reserve } = sharedPacketQueue({ rateKbps: 400, maxQueueMs: 60, delayMs: 65 });
  assert.deepEqual(reserve(1000, 972), { wireBytes: 1000, waitMs: 0, sendAt: 1085 });
  assert.deepEqual(reserve(1000, 972), { wireBytes: 1000, waitMs: 20, sendAt: 1105 });
  assert.equal(reserve(1000, 2972), null);
  assert.deepEqual(reserve(1040, 972), { wireBytes: 1000, waitMs: 0, sendAt: 1125 });
  assert.deepEqual(reserve(1200, 472), { wireBytes: 500, waitMs: 0, sendAt: 1275 });
});

test('unshaped packets have no serialization or queue delay', () => {
  const { reserve } = sharedPacketQueue({ delayMs: 65 });
  assert.deepEqual(reserve(10, 972), { wireBytes: 1000, waitMs: 0, sendAt: 75 });
  assert.deepEqual(reserve(10, 472), { wireBytes: 500, waitMs: 0, sendAt: 75 });
});

test('a configured video allowance of zero drops video datagrams', () => {
  const { reserve } = sharedPacketQueue({ rateKbps: 0 });
  assert.equal(reserve(10, 972), null);
});

test('a rate change preserves the reservation for packets already queued', () => {
  const { reserve, setShape } = sharedPacketQueue({ rateKbps: 800, delayMs: 65 });
  assert.equal(reserve(100, 972).sendAt, 175);
  assert.equal(reserve(100, 972).sendAt, 185);
  setShape({ rateKbps: 400, delayMs: 65 });
  assert.deepEqual(reserve(100, 972), { wireBytes: 1000, waitMs: 20, sendAt: 205 });
});
