import assert from 'node:assert/strict';
import test from 'node:test';
import * as THREE from 'three';
import { makeObjectMesh } from '../src/surround-meshes.js';
import { scenePalette } from '../src/scene-palette.js';

test('an unclassified position report uses a marker instead of an estimated obstacle volume', () => {
  const marker = makeObjectMesh('unknown');
  assert.equal(marker.children.length, 1);
  const [point] = marker.children;
  assert.equal(point.geometry.type, 'SphereGeometry');
  assert.equal(point.castShadow, false);
  assert.ok(point.material.color.equals(new THREE.Color(scenePalette.range)));
});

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

test('two-wheelers and the auto-rickshaw honor the same body-paint finish as cars', () => {
  const color = '#84939e';
  const carPaint = makeObjectMesh('car', color).getObjectByName('Body shell').material[0];
  for (const kind of ['bicycle', 'scooter', 'motorcycle', 'three-wheeler']) {
    const model = makeObjectMesh(kind, color);
    const paints = kind === 'bicycle' ? model.children.map(child => child.material)
      : model.getObjectByName('Body shell').material;
    const paint = paints.find(surface => surface.color.getHexString() === '84939e');
    assert.ok(paint, kind + ' is missing the requested paint');
    assert.equal(paint.roughness, carPaint.roughness, kind);
    assert.equal(paint.metalness, carPaint.metalness, kind);
  }
});

test('the shared two-wheeler model has a raised chassis and two grounded wheels', () => {
  const model = makeObjectMesh('two-wheeler');
  assert.ok(model.getObjectByName('Body shell')?.isMesh);
  const tires = model.children.filter(({ geometry }) =>
    geometry.type === 'CylinderGeometry' && geometry.parameters.radiusTop > 0.2);
  assert.equal(tires.length, 2);
  const bounds = new THREE.Box3().setFromObject(model);
  assert.ok(Math.abs(bounds.min.y) < 0.02);
  assert.ok(bounds.max.y > 0.8);
});

test('the common animal model is a grounded quadruped with a raised body', () => {
  const model = makeObjectMesh('animal-model');
  const body = model.getObjectByName('Animal body');
  assert.ok(body?.isMesh && body.geometry.index.count > 600);
  assert.ok(body.material.color.equals(new THREE.Color(scenePalette.person)));
  const feet = model.children.filter(child => child.name === 'Animal foot');
  assert.equal(feet.length, 4);
  const detailColor = new THREE.Color(scenePalette.modelDetail);
  assert.ok(feet.every(foot => foot.material.color.equals(detailColor)));
  assert.equal(new Set(feet.map(foot => foot.position.x < 0)).size, 2);
  assert.equal(new Set(feet.map(foot => foot.position.z < 0)).size, 2);
  const bounds = new THREE.Box3().setFromObject(model);
  assert.ok(Math.abs(bounds.min.y) < 0.012);
  assert.ok(bounds.max.y > 0.55);
  assert.ok(bounds.max.z - bounds.min.z > bounds.max.y);
});
