const classes = {
  person: ['person', 'pedestrian', 'rider'],
  car: ['car', 'van', 'suv'],
  bus: ['bus', 'minibus'],
  truck: ['truck', 'lorry', 'delivery truck', 'semi truck'],
  animal: ['animal', 'dog', 'cat', 'cow', 'cattle', 'horse', 'sheep', 'goat', 'bird', 'deer'],
  bicycle: ['bicycle', 'cycle', 'pedal bike'],
  motorcycle: ['motorcycle', 'motorbike', 'motor bike'],
  scooter: ['scooter', 'motor scooter', 'moped'],
  'three-wheeler': ['three wheeler', 'auto rickshaw', 'autorickshaw', 'rickshaw', 'tuk tuk'],
  forklift: ['forklift'],
  cone: ['cone', 'traffic cone'],
  barrier: ['barrier', 'bollard'],
  pallet: ['pallet', 'cart', 'pallet jack', 'box'],
};
const kinds = new Map(Object.entries(classes).flatMap(([kind, names]) => names.map(name => [name, kind])));
const normalize = label => label.trim().toLowerCase().replace(/[_-]+/g, ' ').replace(/\s+/g, ' ');

export function sceneObjectKind(classId) {
  return kinds.get(normalize(classId)) ?? 'unknown';
}

function sceneObject(item) {
  const kind = sceneObjectKind(item.classId);
  if (kind === 'unknown') return { ...item, kind, label: 'Unclassified object' };
  const name = normalize(item.classId);
  const displayName = name[0].toUpperCase() + name.slice(1);
  if (kind === 'animal') return { ...item, kind, label: 'Animal', species: name === 'animal' ? undefined : displayName };
  return { ...item, kind, label: displayName };
}

export function rosSurroundFrame(world) {
  const layer = world.objects;
  const { origin, resolution, yaw, width, height, cells } = world.occupancy;
  const valid = world.pose && layer?.frame === world.frame && layer.stampMs <= world.stampMs
    && world.stampMs - layer.stampMs <= 1000;
  const sceneObjects = valid ? layer.items.map(({ classId, position, rangeM, score }) =>
    sceneObject({ classId, position, rangeM, score })) : [];
  return {
    ...world, sceneObjects,
    mapRevision: JSON.stringify([world.session, world.frame, origin, resolution, yaw, width, height, cells]),
    objectStatus: !valid ? 'unavailable' : sceneObjects.length ? 'available' : 'empty',
  };
}

export const trafficDurationMs = 12000;
const trafficPlan = [[-0.18, 0, 0], [1, 0, 0], [2, 0, 0], [3, -0.13, 0], [4, -0.45, 0],
  [5.8, -0.68, 0], [7, -0.72, 0], [8.3, -0.72, 0], [9.5, -0.72, 0]];
const fixtureObjects = [
  { id: 'car', classId: 'car', x: 5.0, y: 2.18, yaw: 0 },
  { id: 'truck', classId: 'truck', x: 9.7, y: 3.55, yaw: 0 },
  { id: 'bus', classId: 'bus', x: 14.9, y: -2.55, yaw: Math.PI / 2 },
  { id: 'person', classId: 'person', x: 4.5, y: -1.90, yaw: Math.PI / 2, velocityY: 0.43 },
  { id: 'dog', classId: 'dog', x: 2.5, y: -1.85, yaw: 0.22, velocityX: 0.10, footprintM: [0.42, 0.94] },
  { id: 'cat', classId: 'cat', x: 3.8, y: -2.60, yaw: 0.45, velocityX: 0.07, footprintM: [0.22, 0.52] },
  { id: 'cow', classId: 'cow', x: 6.25, y: -3.42, yaw: 0.17, footprintM: [0.77, 2.10] },
  { id: 'bike', classId: 'bicycle', x: 7.6, y: -2.80, yaw: -0.62 },
  { id: 'motorcycle', classId: 'motorcycle', x: 8.3, y: 1.56, yaw: 0.33 },
  { id: 'scooter', classId: 'scooter', x: 2.10, y: 2.75, yaw: 0.46 },
  { id: 'rickshaw', classId: 'auto rickshaw', x: 10.0, y: -3.38, yaw: 0.32 },
  { id: 'cone', classId: 'traffic cone', x: 6.4, y: 0.55, yaw: 0 },
  { id: 'cone-2', classId: 'traffic cone', x: 7.8, y: 0.58, yaw: 0 },
];

export function trafficFrameAt(cursor) {
  const stampMs = Math.max(0, Math.min(trafficDurationMs, cursor));
  const t = stampMs / 1000;
  const pose = { x: Math.min(2.5, t * 0.30), y: 0, yaw: 0 };
  const sceneObjects = fixtureObjects.map(({ x, y, velocityX = 0, velocityY = 0, ...object }) =>
    sceneObject({ ...object, position: [x + velocityX * t, y + velocityY * Math.min(t, 8), 0],
      moving: Boolean(velocityX || velocityY) }));
  return {
    stampMs, provenance: 'TRAFFIC_FIXTURE', robot: { modelId: 'd3-prototype' }, pose,
    nav: { planned: [[pose.x, pose.y, 0], ...trafficPlan.filter(point => point[0] > pose.x)] },
    sceneObjects,
  };
}
