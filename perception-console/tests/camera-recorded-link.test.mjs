import assert from 'node:assert/strict';
import test from 'node:test';
import { annexBVideoSlices, observedSourceFrames } from '../benchmarks/camera-recorded-link.mjs';

test('Annex B framing extracts picture slices across mixed start codes and added headers', () => {
  const annexB = Uint8Array.of(0, 0, 0, 1, 0x67, 0xAB, 0, 0, 1, 0x65, 8, 0, 0, 3, 1, 0, 0, 0, 1, 0x41, 9, 0);
  assert.deepEqual(annexBVideoSlices(annexB).map(slice => [...slice]), [[0x65, 8, 0, 0, 3, 1], [0x41, 9]]);
  assert.deepEqual(annexBVideoSlices(Uint8Array.of(0, 0, 1, 0x68, 9)), []);
});

test('browser pictures distinguish held sources and count unknown frame matches', () => {
  const asset = new Map([['a', false], ['b', true], ['c', false]]);
  const fingerprints = { 10: 'a', 11: 'b', 12: null, 13: 'c', 14: 'unrecognized' };
  const pictures = [[10, 10], [15, 11], [20, 12], [30, 13], [35, 14], [41, 10]];
  assert.deepEqual(observedSourceFrames(pictures, fingerprints, asset, 10, 40),
    { matched: 3, freshSamples: 2, heldSamples: 1, unknown: 2 });
});
