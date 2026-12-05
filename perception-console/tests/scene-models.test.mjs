import assert from 'node:assert/strict';
import test from 'node:test';
import { Box3, Vector3 } from 'three';
import { makeObjectMesh, stridePerson } from '../src/surround-meshes.js';

test('the shared person can stand or walk and keeps the warning ring optional', () => {
  const person = makeObjectMesh('person');
  const { rig } = person.userData;
  assert.equal(rig.marker.visible, false);
  const bounds = new Box3().setFromObject(rig.body);
  assert.ok(bounds.min.y >= -0.01);
  assert.ok(bounds.min.y <= 0.02);
  assert.ok(bounds.max.y > 1.68 && bounds.max.y < 1.76);
  for (const { shin } of rig.limbs) {
    shin.updateWorldMatrix(true, true);
    const [trouserLeg, shoe] = shin.children.map(mesh => new Box3().setFromObject(mesh));
    assert.ok(trouserLeg.intersectsBox(shoe), 'the trouser leg reaches the shoe');
  }
  stridePerson(rig, 0.8);
  assert.ok(rig.limbs[0].leg.rotation.x < 0);
  assert.ok(rig.limbs[1].leg.rotation.x > 0);
  stridePerson(rig, 0);
  assert.equal(Math.abs(rig.limbs[0].leg.rotation.x), 0);
  assert.equal(rig.body.position.y, 0);
});

test('forklift is a ground-level vehicle with distinct mast and fork tines', () => {
  const forklift = makeObjectMesh('forklift');
  const size = new Box3().setFromObject(forklift).getSize(new Vector3());
  assert.ok(size.x < 1.1 && size.y > 1.5 && size.z > 1.5);
  for (const name of ['Overhead guard', 'Lift mast', 'Left fork', 'Right fork']) {
    assert.ok(forklift.getObjectByName(name), name);
  }
});
