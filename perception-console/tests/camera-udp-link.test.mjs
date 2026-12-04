import assert from 'node:assert/strict';
import test from 'node:test';
import { sharedPacketQueue, waitingTraffic } from '../benchmarks/camera-udp-link.mjs';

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

test('priority places new telemetry before waiting video and preserves FIFO within a class', () => {
  const queue = waitingTraffic('priority');
  const video = { at: 10, traffic: 'video' };
  const first = { at: 20, traffic: 'telemetry' };
  const second = { at: 30, traffic: 'telemetry' };
  for (const packet of [video, first, second]) assert.equal(queue.push(packet), true);
  assert.equal(queue.pop(40), first);
  assert.equal(queue.pop(40), second);
  assert.equal(queue.pop(40), video);
});

test('the comparative FIFO queue keeps arrival order across traffic classes', () => {
  const queue = waitingTraffic('fifo');
  const video = { at: 10, traffic: 'video' };
  const telemetry = { at: 20, traffic: 'telemetry' };
  queue.push(video);
  queue.push(telemetry);
  assert.equal(queue.pop(40), video);
  assert.equal(queue.pop(40), telemetry);
});

test('waiting video cannot use the slots reserved for telemetry', () => {
  const queue = waitingTraffic('priority');
  const video = { at: 10, traffic: 'video' };
  const telemetry = { at: 20, traffic: 'telemetry' };
  for (let i = 0; i < 112; i++) assert.equal(queue.push(video), true);
  assert.equal(queue.push(video), false);
  for (let i = 0; i < 16; i++) assert.equal(queue.push(telemetry), true);
  assert.equal(queue.push(telemetry), false);
  assert.equal(queue.pop(40), telemetry);
});

test('a packet arriving after the service boundary cannot displace video already eligible', () => {
  const queue = waitingTraffic('priority');
  const video = { at: 100, traffic: 'video' };
  const telemetry = { at: 151, traffic: 'telemetry' };
  queue.push(video);
  queue.push(telemetry);
  assert.equal(queue.pop(150), video);
  assert.equal(queue.pop(175), telemetry);
});

test('the focused queue serves telemetry before focused video and focused video before auxiliary traffic', () => {
  const queue = waitingTraffic('focus');
  const auxiliary = { at: 10, traffic: 'video' };
  const focused = { at: 12, traffic: 'focused' };
  const telemetry = { at: 14, traffic: 'telemetry' };
  for (const packet of [auxiliary, focused, telemetry]) queue.push(packet);
  assert.equal(queue.pop(20), telemetry);
  assert.equal(queue.pop(20), focused);
  assert.equal(queue.pop(20), auxiliary);
});

test('a focus transfer reprioritizes waiting packets in place and keeps per-camera order', () => {
  const queue = waitingTraffic('focus');
  queue.setFocusedFlow('front');
  const front = { at: 10, traffic: 'video', flow: 'front' };
  const rear = { at: 12, traffic: 'video', flow: 'rear' };
  const probe = { at: 11, traffic: 'video' };
  for (const packet of [front, probe, rear]) assert.equal(queue.push(packet), true);
  queue.setFocusedFlow('rear');
  const newRear = { at: 15, traffic: 'video', flow: 'rear' };
  const state = { at: 16, traffic: 'telemetry' };
  for (const packet of [newRear, state]) assert.equal(queue.push(packet), true);
  assert.deepEqual([0, 1, 2, 3, 4].map(() => queue.pop(20)), [state, rear, newRear, front, probe]);
});

test('a focus change keeps the aggregate waiting limit while the old focused backlog drains', () => {
  const queue = waitingTraffic('focus');
  queue.setFocusedFlow('front');
  for (const [flow, count] of [['front', 80], ['rear', 32]]) {
    for (let at = 0; at < count; at++) assert.equal(queue.push({ at, flow, traffic: 'video' }), true);
  }
  for (let at = 0; at < 16; at++) assert.equal(queue.push({ at, traffic: 'telemetry' }), true);
  queue.setFocusedFlow('rear');
  const newRear = { at: 90, flow: 'rear', traffic: 'video' };
  assert.equal(queue.push(newRear), false);
  assert.equal(queue.pop(90).traffic, 'telemetry');
  assert.equal(queue.push(newRear), true);
});
