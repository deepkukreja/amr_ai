import assert from 'node:assert/strict';
import test from 'node:test';
import * as THREE from 'three';
import { makeObjectMesh } from '../src/surround-meshes.js';

test('traffic vehicles have closed, grounded silhouettes with model-specific proportions', () => {
  for (const [kind, length] of [['car', 3.7], ['bus', 5.5], ['truck', 4.9], ['scooter', 1.6], ['motorcycle', 1.75],
    ['three-wheeler', 2.25]]) {
    const model = makeObjectMesh(kind);
    const shell = model.getObjectByName('Body shell');
    assert.ok(shell?.isMesh, kind);
    assert.ok(shell.geometry.index.count >= 500, kind);
    const geometry = shell.geometry;
    const edges = new Map();
    const index = geometry.index.array;
    for (let i = 0; i < index.length; i += 3) {
      for (const [a, b] of [[index[i], index[i + 1]], [index[i + 1], index[i + 2]], [index[i + 2], index[i]]]) {
        const key = a < b ? a + '/' + b : b + '/' + a;
        edges.set(key, (edges.get(key) ?? 0) + 1);
      }
    }
    assert.ok([...edges.values()].every(count => count === 2), kind + ' shell has exposed edges');
    assert.ok(geometry.getAttribute('normal').array.every(Number.isFinite), kind);
    const bounds = new THREE.Box3().setFromObject(model);
    assert.ok(Math.abs(bounds.min.y) < 0.04, kind);
    assert.ok(Math.abs(bounds.max.z - bounds.min.z - length) < 0.43, kind);
  }
});
