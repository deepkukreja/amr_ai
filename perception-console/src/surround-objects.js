import { actorInRoute } from './surround-replay.js';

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
const twoWheelerKinds = new Set(['bicycle', 'motorcycle', 'scooter']);
const normalize = label => label.trim().toLowerCase().replace(/[_-]+/g, ' ').replace(/\s+/g, ' ');

export function sceneObjectKind(classId) {
  return kinds.get(normalize(classId)) ?? 'unknown';
}

function sceneObject(item) {
  const kind = sceneObjectKind(item.classId);
  const category = twoWheelerKinds.has(kind) ? 'two-wheeler' : kind;
  const classified = { ...item, kind, category };
  if (kind === 'unknown') return { ...classified, label: 'Unclassified object' };
  const name = normalize(item.classId);
  const displayName = name[0].toUpperCase() + name.slice(1);
  if (kind === 'animal') return { ...classified, label: 'Animal', species: name === 'animal' ? undefined : displayName };
  return { ...classified, label: displayName };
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
export const trafficSite = Object.freeze({
  crossingX: 7.9,
  crossingHalfWidth: 0.68,
  road: [0.72, 5.85],
  serviceLane: [-1.18, 0.72],
  walkway: [-4.45, -1.18],
  junction: [14.3, 19.6],
});

export const drivePalette = {
  background: '#272e38',
  verge: '#404954',
  asphalt: '#323b46',
  edge: '#747e8a',
  lane: '#99a5b2',
  crossing: '#b6c0c9',
  route: '#429cff',
};
export const driveRouteHalfWidthM = 0.29;

const driveRoadWidth = [-5.3, 6.2];
const driveRoadLength = [-40, 33];
export const driveGround = [
  { ahead: [-45, 52], side: [-35, 35], surface: 'background' },
  { ahead: driveRoadLength, side: [-6.5, 7.4], surface: 'verge' },
  { ahead: driveRoadLength, side: driveRoadWidth, surface: 'asphalt' },
  { ahead: trafficSite.junction, side: [-18, driveRoadWidth[0]], surface: 'asphalt' },
  { ahead: driveRoadLength, side: [6.16, 6.22], surface: 'edge' },
  ...[[driveRoadLength[0], trafficSite.junction[0]], [trafficSite.junction[1], driveRoadLength[1]]]
    .map(ahead => ({ ahead, side: [-5.33, -5.27], surface: 'edge' })),
  ...trafficSite.serviceLane.map(side =>
    ({ ahead: driveRoadLength, side: [side - 0.022, side + 0.022], surface: 'edge' })),
  ...Array.from({ length: 20 }, (_, index) => {
    const start = -20 + index * 2.5;
    return { ahead: [start, start + 1.14], side: [3.28, 3.34], surface: 'lane' };
  }),
  ...Array.from({ length: 10 }, (_, index) => {
    const side = -3.2 + index * 0.37;
    const { crossingX, crossingHalfWidth } = trafficSite;
    return { ahead: [crossingX - crossingHalfWidth, crossingX + crossingHalfWidth],
      side: [side, side + 0.16], surface: 'crossing' };
  }),
];

const trafficPlan = [[0, 0, 0], [1, 0, 0], [2, -0.05, 0], [3, -0.16, 0], [4, -0.29, 0],
  [5.8, -0.44, 0], [7, -0.45, 0], [8.3, -0.45, 0], [11.8, -0.39, 0]];
const fixtureObjects = [
  { id: 'car', classId: 'car', x: 5.5, y: 2.05, yaw: 0, velocityX: 0.18 },
  { id: 'truck', classId: 'truck', x: 11.3, y: 4.44, yaw: 0 },
  { id: 'bus', classId: 'bus', x: 16.7, y: -2.55, yaw: Math.PI / 2, velocityY: 0.29 },
  { id: 'person', classId: 'person', x: trafficSite.crossingX, y: -2.36, yaw: Math.PI / 2, velocityY: 0.43, travelSeconds: 6.65 },
  { id: 'dog', classId: 'dog', x: 2.85, y: -2.03, yaw: 0.12, velocityX: 0.10, footprintM: [0.42, 0.94] },
  { id: 'cat', classId: 'cat', x: 5.1, y: -3.08, yaw: 0.47, velocityX: 0.07, footprintM: [0.22, 0.52] },
  { id: 'cow', classId: 'cow', x: 10.3, y: -3.70, yaw: 0.22, footprintM: [0.77, 2.10] },
  { id: 'bike', classId: 'bicycle', x: 9.9, y: -2.13, yaw: -0.42 },
  { id: 'motorcycle', classId: 'motorcycle', x: 7.3, y: 4.14, yaw: 0.15 },
  { id: 'scooter', classId: 'scooter', x: 2.4, y: 3.01, yaw: 0.38 },
  { id: 'rickshaw', classId: 'auto rickshaw', x: 11.5, y: 2.03, yaw: 0, velocityX: 0.07 },
  { id: 'cone', classId: 'traffic cone', x: 5.55, y: 0.64, yaw: 0 },
  { id: 'cone-2', classId: 'traffic cone', x: 6.58, y: 0.64, yaw: 0 },
];

const drivePlacement = {
  car: { x: 7.9 },
  truck: { x: 14.4, y: 4.05 },
  bus: { y: -3.95, yaw: 0, velocityX: 0.26, velocityY: 0 },
  cow: { x: 11.3, y: -2.45 },
  bike: { x: 9, y: -4.02, yaw: -0.60 },
  motorcycle: { x: 7.8, y: 4.02, yaw: 0.46 },
  scooter: { x: 3.45, y: 2.48, yaw: 0.44 },
  rickshaw: { x: 13, y: 1.85, yaw: 0.12 },
};

function trafficRouteYAt(x) {
  const next = trafficPlan.findIndex(([ahead]) => ahead > x);
  if (next === 0) return trafficPlan[0][1];
  if (next < 0) return trafficPlan.at(-1)[1];
  const [beforeX, beforeY] = trafficPlan[next - 1];
  const [afterX, afterY] = trafficPlan[next];
  return beforeY + (afterY - beforeY) * (x - beforeX) / (afterX - beforeX);
}

export function trafficFrameAt(cursor, presentation) {
  const stampMs = Math.max(0, Math.min(trafficDurationMs, cursor));
  const t = stampMs / 1000;
  const x = Math.min(2.5, t * 0.30);
  const y = trafficRouteYAt(x);
  const headingSpan = 0.30;
  const yaw = Math.atan2(trafficRouteYAt(x + headingSpan) - trafficRouteYAt(x - headingSpan), headingSpan * 2);
  const pose = { x, y, yaw };
  const objects = presentation === 'drive'
    ? fixtureObjects.map(object => ({ ...object, ...drivePlacement[object.id] }))
    : fixtureObjects;
  const sceneObjects = objects.map(({ x, y, velocityX = 0, velocityY = 0, travelSeconds = Infinity, ...object }) => {
    const elapsed = Math.min(t, travelSeconds);
    return sceneObject({
      ...object, position: [x + velocityX * elapsed, y + velocityY * elapsed, 0],
      moving: t < travelSeconds && Boolean(velocityX || velocityY),
    });
  });
  const nav = { planned: [[pose.x, pose.y, 0], ...trafficPlan.filter(point => point[0] > pose.x)] };
  const pedestrianCrossing = actorInRoute({ nav, actor: sceneObjects.find(object => object.id === 'person') });
  return {
    stampMs, provenance: 'TRAFFIC_FIXTURE', robot: { modelId: 'd3-prototype' }, pose,
    nav, sceneObjects, pedestrianCrossing, presentation,
  };
}

export function driveFrameAt(cursor) {
  return trafficFrameAt(cursor, 'drive');
}
