import assert from 'node:assert/strict';
import test from 'node:test';
import { createSourceProgress, sourceSample } from '../src/camera-source-progress.js';

// A v1 marker for source sample 1, with H.264 emulation-prevention bytes.
const marker = Buffer.from('00000001060518c62aa989f2bd4fe7ba106b2e36f24d81000003000003000003000180', 'hex');
const picture = Buffer.from('000001651234', 'hex');

test('accepts the announced source sequence only from a complete prefix marker', () => {
  assert.equal(sourceSample(Buffer.concat([marker, picture])), 1);
  assert.equal(sourceSample(picture), null);
  assert.equal(sourceSample(Buffer.concat([picture, marker])), null);
  assert.equal(sourceSample(Buffer.concat([marker.subarray(0, -2), picture])), null);
  const other = Buffer.from(marker);
  other[8] ^= 1;
  assert.equal(sourceSample(Buffer.concat([other, picture])), null);
  assert.equal(sourceSample(Buffer.concat([marker, marker, picture])), null);
});

test('progress matches presentation rather than packets and can detect a held image', () => {
  const source = createSourceProgress();
  source.record(5, 17, 0);
  assert.equal(source.state(0), 'unverified');
  source.present(5, 0);
  assert.equal(source.state(0), 'unverified');
  source.present(6, 100);
  source.record(6, 19, 102); // Worker can report after the compositor callback.
  assert.equal(source.state(100), 'updating');
  source.record(7, 19, 920);
  source.present(7, 940);
  assert.equal(source.state(940), 'held');
  source.record(8, 20, 980);
  source.present(8, 1000);
  assert.equal(source.state(1000), 'updating');
});

test('missing markers and older captures cannot keep a verified status alive', () => {
  const source = createSourceProgress();
  source.record(1, 90, 0);
  source.present(1, 0);
  source.record(2, 91, 100);
  source.present(2, 100);
  source.present(3, 300);
  source.record(3, 90, 300);
  source.present(4, 500);
  source.record(5, 92, 501);
  assert.equal(source.state(901), 'unverified');
  source.present(5, 950);
  assert.equal(source.state(950), 'updating');
});

test('an old unmatched RTP marker cannot label a later presentation after timestamp reuse', () => {
  const source = createSourceProgress();
  source.record(1, 100, 0);
  source.present(1, 40);
  source.record(2, 101, 50);
  source.present(2, 1_000);
  assert.equal(source.state(1_000), 'unverified');
});
