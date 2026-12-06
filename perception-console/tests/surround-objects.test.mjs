import assert from 'node:assert/strict';
import test from 'node:test';
import { acceptWorld } from '../server/ros-stream.mjs';
import { sceneObjectKind, rosSurroundFrame, trafficFrameAt, trafficDurationMs, trafficSite, driveFrameAt, driveGround } from '../src/surround-objects.js';

const stampMs = 4000;
const layer = { stampMs, frame: 'map', items: [
  { classId: 'car', score: 0.8, rangeM: 4, position: [3.5, 2, 0.7] },
  { classId: 'dog', score: 0.6, rangeM: 2, position: [1.2, 1.6, 0.3] },
] };
const world = {
  version: 1, mode: 'SIMULATION', source: 'ROS_SENSOR_FIXTURE', clock: 'ROS_SIM', session: 'test', sequence: 1,
  site: 'yard', frame: 'map', stampMs, pose: { x: 0, y: 0, yaw: 0, stampMs },
  occupancy: { width: 1, height: 1, cells: [0], origin: [0, 0], yaw: 0, resolution: 0.5 },
  objects: layer,
};

test('keeps class semantics distinct and keeps ambiguous labels unknown', () => {
  assert.deepEqual(['person', 'car', 'Bus', 'truck', 'cow', 'dog', 'bicycle', 'motorbike', 'scooter', 'auto-rickshaw',
    'forklift', 'traffic cone', 'forklift/truck', '5'].map(sceneObjectKind),
  ['person', 'car', 'bus', 'truck', 'animal', 'animal', 'bicycle', 'motorcycle', 'scooter', 'three-wheeler',
    'forklift', 'cone', 'unknown', 'unknown']);
});

test('groups two-wheelers by category and retains the specific class in both sources', () => {
  const items = ['cycle', 'motorbike', 'moped', 'auto-rickshaw'].map(classId => ({ ...layer.items[0], classId }));
  const ros = rosSurroundFrame(acceptWorld({ ...world, objects: { ...layer, items } }));
  assert.deepEqual(ros.sceneObjects.map(({ kind, category }) => [kind, category]), [
    ['bicycle', 'two-wheeler'], ['motorcycle', 'two-wheeler'], ['scooter', 'two-wheeler'],
    ['three-wheeler', 'three-wheeler'],
  ]);
  assert.deepEqual(driveFrameAt(0).sceneObjects.filter(({ category }) => category === 'two-wheeler')
    .map(({ label }) => label), ['Bicycle', 'Motorcycle', 'Scooter']);
});
test('puts only fresh map-registered ranges on the ROS surround view', () => {
  const frame = rosSurroundFrame(acceptWorld(world));
  assert.deepEqual(frame.sceneObjects.map(item => [item.kind, item.label, item.position]), [
    ['car', 'Car', [3.5, 2, 0.7]], ['animal', 'Animal', [1.2, 1.6, 0.3]],
  ]);
  assert.equal(frame.objectStatus, 'available');
  for (const rejected of [{ ...layer, stampMs: 2900 }, { ...layer, frame: 'camera' }]) {
    const invalid = rosSurroundFrame(acceptWorld({ ...world, objects: rejected }));
    assert.deepEqual(invalid.sceneObjects, []);
    assert.equal(invalid.objectStatus, 'unavailable');
  }
  assert.equal(rosSurroundFrame(acceptWorld({ ...world, objects: { ...layer, items: [] } })).objectStatus, 'empty');
  assert.deepEqual(rosSurroundFrame(acceptWorld({ ...world, pose: null })).sceneObjects, []);
});

test('the traffic preview is a bounded synthetic scene with repeatable motion', () => {
  const start = trafficFrameAt(0);
  const later = trafficFrameAt(1000);
  assert.equal(start.provenance, 'TRAFFIC_FIXTURE');
  for (const kind of ['car', 'bus', 'truck', 'person', 'animal', 'bicycle', 'motorcycle', 'scooter', 'three-wheeler']) {
    assert.ok(start.sceneObjects.some(object => object.kind === kind));
  }
  assert.notDeepEqual(start.sceneObjects.find(object => object.kind === 'person').position,
    later.sceneObjects.find(object => object.kind === 'person').position);
  assert.equal(trafficFrameAt(trafficDurationMs + 100).stampMs, trafficDurationMs);
});

test('the campus pedestrian uses the marked crossing and overlaps the route only during the crossing', () => {
  const approach = trafficFrameAt(0);
  const crossing = trafficFrameAt(5200);
  const clear = trafficFrameAt(11000);
  assert.equal(crossing.sceneObjects.find(object => object.kind === 'person').position[0], trafficSite.crossingX);
  assert.deepEqual([approach, crossing, clear].map(frame => frame.pedestrianCrossing), [false, true, false]);
  assert.ok(crossing.nav.planned.every(([, y]) => y >= trafficSite.serviceLane[0] && y <= trafficSite.serviceLane[1]));
});

test('the default drive replay includes every campus object and keeps the same route crossing', () => {
  const drive = driveFrameAt(5200);
  const campus = trafficFrameAt(5200);
  assert.equal(drive.presentation, 'drive');
  assert.deepEqual(drive.sceneObjects.map(({ id, kind, species }) => [id, kind, species]),
    campus.sceneObjects.map(({ id, kind, species }) => [id, kind, species]));
  assert.equal(campus.sceneObjects.length, 11);
  assert.ok(campus.sceneObjects.every(({ kind }) => kind !== 'cone'));
  assert.deepEqual(drive.nav, campus.nav);
  assert.equal(drive.pedestrianCrossing, true);
});

test('Drive road and crossing markings align with the scripted path and pedestrian', () => {
  const frame = driveFrameAt(5200);
  const within = ([x, y], { ahead: [start, end], side: [left, right] }) =>
    x >= start && x <= end && y >= left && y <= right;
  const pavement = driveGround.filter(band => band.surface === 'asphalt');
  assert.ok(frame.nav.planned.every(point => pavement.some(band => within(point, band))));
  assert.ok(frame.sceneObjects.every(({ position }) => pavement.some(band => within(position, band))));
  const crossing = driveGround.filter(band => band.surface === 'crossing');
  const [x, y] = frame.sceneObjects.find(object => object.id === 'person').position;
  assert.ok(crossing.length > 4);
  assert.ok(crossing.every(({ ahead: [start, end] }) => start < x && x < end));
  assert.ok(crossing[0].side[0] < y && y < crossing.at(-1).side[1]);
});

test('the scripted AMR follows the route through its bend', () => {
  const { pose, nav } = driveFrameAt(11000);
  assert.equal(pose.x, 2.5);
  assert.ok(Math.abs(pose.y + 0.105) < 0.001);
  assert.ok(Math.abs(pose.yaw - Math.atan(-0.11)) < 0.001);
  assert.deepEqual(nav.planned[0], [pose.x, pose.y, 0]);
});

test('uses a shared label and retains species and size only from their sources', () => {
  const animals = trafficFrameAt(0).sceneObjects.filter(object => object.kind === 'animal');
  assert.deepEqual(animals.map(({ label, species }) => [label, species]),
    [['Animal', 'Dog'], ['Animal', 'Cat'], ['Animal', 'Cow']]);
  const widths = Object.fromEntries(animals.map(({ species, footprintM }) => [species, footprintM[0]]));
  assert.ok(widths.Cat < widths.Dog && widths.Dog < widths.Cow);

  const items = [
    { ...layer.items[1], footprintM: [0.5, 0.9] },
    { ...layer.items[1], classId: 'animal' },
    { ...layer.items[1], classId: 'street vendor cart' },
    { ...layer.items[0], classId: 'construction materials' },
  ];
  const frame = rosSurroundFrame(acceptWorld({ ...world, objects: { ...layer, items } }));
  assert.deepEqual(frame.sceneObjects.map(({ label, species, footprintM }) => [label, species, footprintM]),
    [['Animal', 'Dog', undefined], ['Animal', undefined, undefined], ['Unclassified object', undefined, undefined],
      ['Unclassified object', undefined, undefined]]);
  assert.deepEqual(frame.sceneObjects.slice(2).map(({ position }) => position), [layer.items[1].position, layer.items[0].position]);
  assert.equal(frame.sceneObjects[0].score, 0.6);
});
