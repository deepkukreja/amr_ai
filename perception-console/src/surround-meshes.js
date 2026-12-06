import * as THREE from 'three';
import { RoundedBoxGeometry } from 'three/addons/geometries/RoundedBoxGeometry.js';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';
import { scenePalette } from './scene-palette.js';

export const material = (color, roughness = 0.68) => new THREE.MeshStandardMaterial({ color, roughness });

export function mesh(parent, geometry, surface, x, y, z, shadow = true) {
  const object = new THREE.Mesh(geometry, surface);
  object.position.set(x, y, z);
  object.castShadow = shadow;
  object.receiveShadow = true;
  parent.add(object);
  return object;
}

export function block(parent, width, height, length, radius, surface, x, y, z) {
  return mesh(parent, new RoundedBoxGeometry(width, height, length, 2, radius), surface, x, y, z);
}

function link(group, from, to, radius, surface, endRadius = radius) {
  const start = new THREE.Vector3(...from), end = new THREE.Vector3(...to);
  const direction = end.clone().sub(start);
  const center = start.addScaledVector(direction, 0.5);
  const tube = mesh(group, new THREE.CylinderGeometry(endRadius, radius, direction.length(), 12), surface, ...center);
  tube.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), direction.normalize());
  return tube;
}

const rim = () => new THREE.MeshStandardMaterial({ color: '#66717b', metalness: 0.48, roughness: 0.44 });

function wheel(group, x, z, radius, width, rubber, hubs, spokes = 5) {
  const tire = mesh(group, new THREE.CylinderGeometry(radius, radius, width, 28), rubber, x, radius, z);
  tire.rotation.z = Math.PI / 2;
  const offset = x === 0 ? 0 : Math.sign(x) * width / 2;
  const disk = mesh(group, new THREE.CylinderGeometry(radius * 0.69, radius * 0.69, width + 0.012, 24),
    hubs, x, radius, z);
  disk.rotation.z = Math.PI / 2;
  if (width > 0.09) {
    const edge = x + offset + Math.sign(x || 1) * 0.009;
    for (let i = 0; i < spokes; i++) {
      const angle = i * Math.PI * 2 / spokes;
      link(group, [edge, radius, z], [edge, radius + Math.sin(angle) * radius * 0.64, z + Math.cos(angle) * radius * 0.64],
        radius * 0.035, rubber);
    }
  }
}

function wheels(group, track, axles, radius, rubber, width = radius * 0.64) {
  const hubs = rim();
  for (const z of axles) {
    for (const side of [-1, 1]) wheel(group, side * track / 2, z, radius, width, rubber, hubs);
  }
}

function sectionVertices(halfWidth, skirt, belt, crown, roofWidth, arch) {
  const rise = belt - skirt;
  const side = [
    [0, skirt],
    [halfWidth * 0.76, Math.max(arch, skirt)],
    [halfWidth * 0.94, Math.max(arch, skirt + rise * 0.17)],
    [halfWidth, skirt + rise * 0.75],
    [halfWidth * 0.975, belt],
    [halfWidth * roofWidth, crown - (crown - belt) * 0.12],
    [halfWidth * roofWidth * 0.83, crown],
    [0, crown + (crown - belt) * 0.06],
  ];
  return side.concat(side.slice(1, -1).reverse().map(([x, y]) => [-x, y]));
}

function slope(before, after) {
  return before * after > 0 ? 2 * before * after / (before + after) : 0;
}

function interpolateStation(stations, index, ratio) {
  const start = stations[index], end = stations[index + 1];
  const before = stations[index - 1], after = stations[index + 2];
  const span = end[0] - start[0], t2 = ratio * ratio, t3 = t2 * ratio;
  return start.map((value, axis) => {
    if (axis === 0) return start[0] + span * ratio;
    const rise = (end[axis] - value) / span;
    const left = before ? slope((value - before[axis]) / (start[0] - before[0]), rise) : rise;
    const right = after ? slope(rise, (after[axis] - end[axis]) / (after[0] - end[0])) : rise;
    return (2 * t3 - 3 * t2 + 1) * value + (t3 - 2 * t2 + ratio) * span * left
      + (-2 * t3 + 3 * t2) * end[axis] + (t3 - t2) * span * right;
  });
}

// Stations are [z, half-width, sill, beltline, roof, relative roof width] in metres.
function shell(group, stations, materials, panel = () => 0, axles = [], radius = 0) {
  const positions = [];
  const indices = materials.map(() => []);
  const length = 14;
  const rings = [];
  for (let i = 0; i < stations.length - 1; i++) {
    const start = stations[i], end = stations[i + 1];
    const steps = Math.ceil((end[0] - start[0]) / 0.075);
    for (let step = 0; step < steps; step++) {
      rings.push(interpolateStation(stations, i, step / steps));
    }
  }
  rings.push(stations.at(-1));
  for (const [z, width, skirt, belt, crown, roofWidth] of rings) {
    const opening = radius + 0.045;
    const arch = axles.reduce((height, axle) => {
      const distance = Math.abs(z - axle);
      if (distance >= opening) return height;
      return Math.max(height, Math.min(skirt + (belt - skirt) * 0.69, radius + Math.sqrt(opening ** 2 - distance ** 2)));
    }, skirt);
    for (const [x, y] of sectionVertices(width, skirt, belt, crown, roofWidth, arch)) positions.push(x, y, z);
  }
  for (let ring = 0; ring < rings.length - 1; ring++) {
    const z = (rings[ring][0] + rings[ring + 1][0]) / 2;
    for (let band = 0; band < length; band++) {
      const a = ring * length + band;
      const b = ring * length + (band + 1) % length;
      indices[panel(z, band)].push(a, b, b + length, a, b + length, a + length);
    }
  }
  for (const end of [0, rings.length - 1]) {
    const [z, , skirt, , crown] = rings[end];
    const center = positions.length / 3;
    positions.push(0, (skirt + crown) / 2, z);
    for (let band = 0; band < length; band++) {
      const a = end * length + band, b = end * length + (band + 1) % length;
      indices[0].push(center, end === 0 ? b : a, end === 0 ? a : b);
    }
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  geometry.setIndex(indices.flat());
  let offset = 0;
  indices.forEach((faces, index) => {
    if (faces.length) geometry.addGroup(offset, faces.length, index);
    offset += faces.length;
  });
  geometry.computeVertexNormals();
  const body = mesh(group, geometry, materials, 0, 0, 0);
  body.name = 'Body shell';
  return body;
}

const sideWindow = band => band === 4 || band === 9;
const upperCabin = band => band >= 4 && band <= 9;

function car(group, paint, glass, rubber) {
  const axles = [-1.18, 1.10];
  shell(group, [
    [-1.91, 0.60, 0.34, 0.61, 0.67, 0.90], [-1.79, 0.84, 0.27, 0.72, 0.77, 0.90],
    [-1.43, 0.91, 0.26, 0.77, 0.82, 0.88], [-1.04, 0.91, 0.24, 0.81, 0.87, 0.83],
    [-0.81, 0.90, 0.23, 0.83, 0.98, 0.78], [-0.48, 0.89, 0.23, 0.82, 1.25, 0.78],
    [-0.24, 0.89, 0.23, 0.82, 1.35, 0.79], [0.31, 0.90, 0.23, 0.84, 1.35, 0.79],
    [0.55, 0.91, 0.23, 0.86, 1.31, 0.77], [0.96, 0.92, 0.24, 0.84, 1.12, 0.80],
    [1.29, 0.91, 0.25, 0.81, 0.87, 0.85], [1.66, 0.86, 0.29, 0.77, 0.81, 0.90],
    [1.83, 0.72, 0.33, 0.73, 0.76, 0.92],
  ], [paint, glass, rubber], (z, band) => {
    if (band <= 1 || band >= 12) return 2;
    if (!upperCabin(band)) return 0;
    if (z > -0.83 && z < -0.35 || z > 0.59 && z < 1.17) return 1;
    return sideWindow(band) && z >= -0.35 && z <= 0.59 && Math.abs(z - 0.22) > 0.045 ? 1 : 0;
  }, axles, 0.31);
  wheels(group, 1.62, axles, 0.31, rubber);
  const tail = new THREE.MeshStandardMaterial({ color: '#a55b5e', emissive: '#5e2028', emissiveIntensity: 0.28, roughness: 0.4 });
  const lamp = material('#eff2f0', 0.27);
  for (const side of [-1, 1]) {
    const light = block(group, 0.37, 0.045, 0.082, 0.022, tail, side * 0.54, 0.685, 1.802);
    light.rotation.y = -side * 0.26;
    block(group, 0.34, 0.043, 0.09, 0.02, lamp, side * 0.53, 0.660, -1.825).rotation.y = side * 0.27;
    link(group, [side * 0.73, 0.895, -0.46], [side * 0.85, 0.916, -0.46], 0.021, rubber);
    mesh(group, new THREE.SphereGeometry(1, 14, 10), paint, side * 0.86, 0.933, -0.46).scale.set(0.088, 0.042, 0.077);
  }
  block(group, 0.91, 0.083, 0.068, 0.035, rubber, 0, 0.407, 1.796);
}

function bus(group, paint, glass, rubber) {
  const axles = [-1.77, 1.62];
  const stations = [
    [-2.75, 0.94, 0.45, 1.33, 2.19, 0.87], [-2.64, 1.085, 0.36, 1.43, 2.51, 0.93],
    [-2.40, 1.10, 0.34, 1.46, 2.65, 0.94], [-1.93, 1.105, 0.34, 1.46, 2.69, 0.95],
    [1.80, 1.105, 0.34, 1.46, 2.69, 0.95], [2.46, 1.08, 0.37, 1.45, 2.61, 0.94],
    [2.65, 1.00, 0.41, 1.43, 2.46, 0.91], [2.74, 0.85, 0.46, 1.40, 2.26, 0.87],
  ];
  const pillars = [-2.14, -1.11, -0.05, 1.03, 1.92];
  shell(group, stations, [paint, glass, rubber], (z, band) => {
    if (band <= 1 || band >= 12) return 2;
    if (z < -2.46 && upperCabin(band)) return 1;
    return sideWindow(band) && z > -2.58 && z < 2.57 && pillars.every(post => Math.abs(z - post) > 0.061) ? 1 : 0;
  }, axles, 0.43);
  wheels(group, 1.93, axles, 0.43, rubber);
  for (const side of [-1, 1]) {
    block(group, 0.074, 0.40, 0.085, 0.027, material('#a45f64'), side * 0.87, 0.92, 2.694);
    block(group, 0.31, 0.097, 0.060, 0.026, material('#e3e9ec'), side * 0.68, 0.791, -2.732);
  }
}

function truck(group, paint, glass, rubber) {
  shell(group, [
    [-2.52, 0.71, 0.41, 0.91, 1.76, 0.79], [-2.40, 0.97, 0.34, 1.00, 2.04, 0.90],
    [-2.12, 1.02, 0.32, 1.04, 2.21, 0.89], [-1.60, 1.03, 0.34, 1.10, 2.25, 0.92],
    [-1.10, 1.00, 0.41, 1.12, 2.18, 0.93], [-0.87, 0.89, 0.50, 1.12, 2.01, 0.91],
  ], [paint, glass, rubber], (z, band) => {
    if (band <= 1 || band >= 12) return 2;
    if (z < -2.25 && upperCabin(band)) return 1;
    return sideWindow(band) && z > -2.25 && z < -1.23 ? 1 : 0;
  }, [-1.86], 0.38);
  const cargo = new THREE.MeshStandardMaterial({ color: '#b9c1c6', roughness: 0.51, metalness: 0.19 });
  block(group, 2.01, 1.80, 3.26, 0.07, cargo, 0, 1.76, 0.73);
  block(group, 1.87, 0.30, 3.58, 0.055, rubber, 0, 0.65, 0.58);
  const detail = material('#858f99', 0.61);
  const door = material('#aeb9c0', 0.53);
  for (const side of [-1, 1]) {
    block(group, 0.88, 1.54, 0.023, 0.009, door, side * 0.46, 1.77, 2.365);
    block(group, 0.021, 1.42, 0.021, 0.009, detail, side * 0.075, 1.77, 2.378);
    block(group, 0.27, 0.072, 0.054, 0.027, material('#9e555a'), side * 0.72, 0.60, 2.393);
  }
  wheels(group, 1.75, [-1.86, 0.88, 1.66], 0.38, rubber);
}

function bicycle(group, paint, rubber) {
  const spokes = rim();
  const axes = [-0.50, 0.55];
  const bars = [
    [[0, 0.275, axes[0]], [0, 0.80, -0.37]],
    [[0, 0.80, -0.37], [0, 0.68, 0.28]],
    [[0, 0.80, -0.37], [0, 0.39, 0.14]],
    [[0, 0.39, 0.14], [0, 0.68, 0.28]],
    [[0, 0.68, 0.28], [0, 0.275, axes[1]]],
    [[0, 0.39, 0.14], [0, 0.275, axes[1]]],
  ];
  for (const axle of axes) {
    const wheel = mesh(group, new THREE.TorusGeometry(0.253, 0.022, 8, 28), rubber, 0, 0.275, axle);
    wheel.rotation.y = Math.PI / 2;
    for (let i = 0; i < 8; i++) {
      const angle = i * Math.PI / 4;
      link(group, [0, 0.275, axle], [0, 0.275 + Math.cos(angle) * 0.25, axle + Math.sin(angle) * 0.25], 0.004, spokes);
    }
  }
  for (const [from, to] of bars) link(group, from, to, 0.02, paint);
  link(group, [0, 0.80, -0.37], [0, 0.91, -0.33], 0.021, paint);
  link(group, [-0.20, 0.91, -0.33], [0.20, 0.91, -0.33], 0.018, rubber);
  block(group, 0.13, 0.06, 0.20, 0.028, rubber, 0, 0.73, 0.27);
}

function poweredBike(group, kind, paint, rubber) {
  const scooter = kind === 'scooter';
  const radius = scooter ? 0.225 : 0.273;
  const axes = [-0.55, 0.56];
  const hubs = rim();
  for (const z of axes) wheel(group, 0, z, radius, scooter ? 0.109 : 0.13, rubber, hubs, 3);
  const stations = scooter ? [
    [-0.67, 0.11, 0.41, 0.61, 0.91, 0.66], [-0.49, 0.21, 0.27, 0.59, 0.91, 0.66],
    [-0.32, 0.21, 0.23, 0.42, 0.66, 0.67], [-0.14, 0.18, 0.23, 0.30, 0.32, 0.92],
    [0.10, 0.18, 0.23, 0.31, 0.36, 0.91], [0.29, 0.24, 0.26, 0.49, 0.66, 0.89],
    [0.57, 0.23, 0.33, 0.55, 0.67, 0.82], [0.79, 0.11, 0.42, 0.53, 0.58, 0.76],
  ] : [
    [-0.61, 0.105, 0.54, 0.70, 0.84, 0.76], [-0.39, 0.17, 0.34, 0.69, 0.89, 0.79],
    [-0.16, 0.22, 0.29, 0.67, 0.91, 0.76], [0.09, 0.20, 0.27, 0.63, 0.83, 0.74],
    [0.33, 0.17, 0.41, 0.58, 0.74, 0.86], [0.59, 0.14, 0.50, 0.62, 0.78, 0.83],
    [0.76, 0.08, 0.56, 0.62, 0.70, 0.80],
  ];
  shell(group, stations, [paint, rubber], (z, band) => {
    const top = band >= 5 && band <= 8;
    const seat = z > (scooter ? 0.25 : 0.16) && z < 0.64;
    const floorboard = scooter && z > -0.22 && z < 0.17;
    return top && (seat || floorboard) ? 1 : 0;
  });
  const bar = scooter ? 0.97 : 1.03;
  for (const side of [-1, 1]) {
    link(group, [side * 0.082, radius, -0.55], [side * 0.085, bar - 0.12, -0.40], 0.024, hubs);
    link(group, [side * 0.235, bar, -0.36], [0, bar - 0.04, -0.43], 0.025, rubber);
  }
  mesh(group, new THREE.SphereGeometry(1, 16, 10), material('#e5ecec', 0.33), 0, bar - 0.12, -0.611)
    .scale.set(scooter ? 0.13 : 0.092, 0.048, 0.045);
  block(group, scooter ? 0.18 : 0.13, 0.036, 0.05, 0.016,
    material('#a95558', 0.38), 0, scooter ? 0.535 : 0.625, scooter ? 0.778 : 0.748);
}

function rickshaw(group, paint, glass, rubber, canopy) {
  shell(group, [
    [-1.10, 0.21, 0.32, 0.64, 0.76, 0.72], [-0.93, 0.34, 0.28, 0.66, 1.05, 0.75],
    [-0.60, 0.44, 0.28, 0.70, 1.44, 0.86], [-0.36, 0.52, 0.28, 0.70, 1.60, 0.91],
    [0.16, 0.59, 0.28, 0.68, 1.65, 0.92], [0.66, 0.60, 0.28, 0.73, 1.60, 0.91],
    [0.90, 0.55, 0.31, 0.73, 1.48, 0.88], [1.05, 0.43, 0.35, 0.72, 1.19, 0.86],
  ], [paint, glass, canopy, rubber], (z, band) => {
    if (band <= 1 || band >= 12) return 3;
    if (z < -0.37 && upperCabin(band) || sideWindow(band) && z > -0.29 && z < 0.69) return 1;
    return upperCabin(band) ? 2 : 0;
  }, [0.57], 0.25);
  wheels(group, 0.99, [0.57], 0.25, rubber);
  wheel(group, 0, -0.82, 0.23, 0.118, rubber, rim(), 3);
  block(group, 0.57, 0.31, 0.045, 0.04, rubber, 0, 0.956, 1.050);
  block(group, 0.49, 0.234, 0.034, 0.033, glass, 0, 0.956, 1.073);
  block(group, 0.81, 0.070, 0.077, 0.023, rubber, 0, 0.421, 1.036);
  block(group, 0.17, 0.10, 0.082, 0.04, material('#e2e6db', 0.28), 0, 0.64, -1.08);
  for (const side of [-1, 1]) {
    block(group, 0.10, 0.07, 0.065, 0.025, material('#a65c5c'), side * 0.37, 0.58, 1.029);
  }
}

function animalBody() {
  // Head, neck and torso share one surface. Each section is [z, height, half-width, half-height].
  const sections = [
    [-0.49, 0.487, 0.038, 0.027], [-0.465, 0.491, 0.057, 0.041],
    [-0.407, 0.522, 0.079, 0.063], [-0.345, 0.535, 0.086, 0.079],
    [-0.278, 0.476, 0.086, 0.095], [-0.218, 0.424, 0.139, 0.139],
    [-0.123, 0.418, 0.191, 0.145], [0.067, 0.424, 0.193, 0.127],
    [0.218, 0.429, 0.176, 0.127], [0.317, 0.43, 0.124, 0.093],
    [0.361, 0.432, 0.062, 0.050], [0.377, 0.441, 0.023, 0.021],
  ];
  const rings = sections.slice(0, -1).flatMap(([z], index) => {
    const steps = Math.ceil((sections[index + 1][0] - z) / 0.033);
    return Array.from({ length: steps }, (_, step) => interpolateStation(sections, index, step / steps));
  });
  rings.push(sections.at(-1));
  const positions = [], indices = [], sides = 24;
  for (const [z, y, halfWidth, halfHeight] of rings) {
    for (let side = 0; side < sides; side++) {
      const angle = side * Math.PI * 2 / sides;
      positions.push(Math.cos(angle) * halfWidth, y + Math.sin(angle) * halfHeight, z);
    }
  }
  for (let ring = 0; ring < rings.length - 1; ring++) {
    for (let side = 0; side < sides; side++) {
      const a = ring * sides + side, b = ring * sides + (side + 1) % sides;
      indices.push(a, b, b + sides, a, b + sides, a + sides);
    }
  }
  for (const ring of [0, rings.length - 1]) {
    const [z, y] = rings[ring];
    const center = positions.length / 3;
    positions.push(0, y, z);
    for (let side = 0; side < sides; side++) {
      const a = ring * sides + side, b = ring * sides + (side + 1) % sides;
      indices.push(center, ring === 0 ? b : a, ring === 0 ? a : b);
    }
  }
  const shape = new THREE.BufferGeometry();
  shape.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  shape.setIndex(indices);
  shape.computeVertexNormals();
  return shape;
}

function taperedTube(points, startRadius, endRadius) {
  const curve = new THREE.CatmullRomCurve3(points.map(point => new THREE.Vector3(...point)));
  const lengthSteps = 12, sideSteps = 10;
  const shape = new THREE.TubeGeometry(curve, lengthSteps, startRadius, sideSteps);
  const positions = shape.getAttribute('position');
  const point = new THREE.Vector3();
  for (let step = 0; step <= lengthSteps; step++) {
    const amount = step / lengthSteps;
    const center = curve.getPointAt(amount);
    const radius = THREE.MathUtils.lerp(startRadius, endRadius, amount);
    for (let side = 0; side <= sideSteps; side++) {
      const index = step * (sideSteps + 1) + side;
      point.fromBufferAttribute(positions, index).sub(center).multiplyScalar(radius / startRadius).add(center);
      positions.setXYZ(index, point.x, point.y, point.z);
    }
  }
  shape.computeVertexNormals();
  return shape;
}

function animalModel(group) {
  const coat = material(scenePalette.person, 0.82);
  const details = material(scenePalette.modelDetail, 0.85);
  const round = new THREE.SphereGeometry(1, 20, 12);
  mesh(group, animalBody(), coat, 0, 0, 0).name = 'Animal body';
  for (const side of [-1, 1]) {
    const ear = mesh(group, round, coat, side * 0.062, 0.595, -0.332);
    ear.scale.set(0.027, 0.056, 0.031);
    ear.rotation.z = -side * 0.39;
    mesh(group, round, details, side * 0.071, 0.549, -0.4).scale.set(0.010, 0.012, 0.010);
    for (const [z, bend] of [[-0.185, 0.024], [0.238, 0.063]]) {
      const x = side * 0.132;
      mesh(group, taperedTube([[x, 0.39, z], [x, 0.235, z + bend],
        [x, 0.113, z + bend * 0.58], [x, 0.041, z - 0.018]], 0.072, 0.025), coat, 0, 0, 0);
      const foot = mesh(group, round, details, x, 0.027, z - 0.022);
      foot.name = 'Animal foot';
      foot.scale.set(0.034, 0.027, 0.052);
    }
  }
  mesh(group, round, details, 0, 0.491, -0.486).scale.set(0.041, 0.024, 0.020);
  mesh(group, taperedTube([[0, 0.441, 0.338], [0.018, 0.454, 0.422],
    [0.035, 0.416, 0.494], [0.042, 0.346, 0.548]], 0.038, 0.011), coat, 0, 0, 0);
  const size = new THREE.Box3().setFromObject(group).getSize(new THREE.Vector3());
  group.userData.footprintM = [size.x, size.z];
}

function animalMarker(group) {
  const outline = new THREE.MeshBasicMaterial({ color: scenePalette.person, transparent: true, opacity: 0.70, depthWrite: false });
  const footprint = mesh(group, new THREE.RingGeometry(0.473, 0.5, 48), outline, 0, 0.024, 0, false);
  footprint.name = 'Animal footprint';
  footprint.rotation.x = -Math.PI / 2;
  footprint.visible = false;

  const marker = new THREE.Group();
  marker.name = 'Animal position';
  group.add(marker);
  mesh(marker, new THREE.CylinderGeometry(0.27, 0.30, 0.058, 32), material(scenePalette.modelDetail, 0.61), 0, 0.065, 0, false);
  const face = mesh(marker, new THREE.CircleGeometry(0.245, 32),
    new THREE.MeshBasicMaterial({ color: scenePalette.crossing }), 0, 0.096, 0, false);
  face.rotation.x = -Math.PI / 2;

  const pads = [
    [0, 0.052, 0.091, 0.071],
    [-0.103, -0.046, 0.031, 0.046], [-0.036, -0.096, 0.034, 0.047],
    [0.036, -0.096, 0.034, 0.047], [0.103, -0.046, 0.031, 0.046],
  ].map(([x, z, width, length]) => new THREE.CircleGeometry(1, 18)
    .scale(width, length, 1).rotateX(-Math.PI / 2).translate(x, 0, z));
  const glyph = mergeGeometries(pads);
  pads.forEach(pad => pad.dispose());
  mesh(marker, glyph, new THREE.MeshBasicMaterial({ color: scenePalette.modelDetail }), 0, 0.098, 0, false);
}

const defaultVehiclePaint = {
  bus: '#aabcc7',
  bicycle: '#547888',
  scooter: '#83a6a6',
  motorcycle: '#4c647a',
  'two-wheeler': '#899aa7',
  'three-wheeler': '#638577',
};

function makePerson(scene) {
  const person = new THREE.Group();
  scene.add(person);
  const body = new THREE.Group();
  person.add(body);
  const jacket = material(scenePalette.person);
  const trousers = material(scenePalette.modelDetail);
  const detail = material('#a5adb2');
  const shoes = material('#333c44');
  mesh(body, new THREE.SphereGeometry(1, 24, 14), jacket, 0, 1.20, 0).scale.set(0.18, 0.277, 0.125);
  mesh(body, new THREE.SphereGeometry(1, 20, 12), trousers, 0, 0.94, 0).scale.set(0.146, 0.111, 0.108);
  mesh(body, new THREE.SphereGeometry(0.103, 20, 14), detail, 0, 1.585, -0.012).scale.set(0.94, 1.15, 0.97);
  mesh(body, new THREE.CylinderGeometry(0.063, 0.067, 0.12, 14), detail, 0, 1.45, 0);
  const limbs = [-1, 1].map(side => {
    const leg = new THREE.Group();
    leg.position.set(side * 0.085, 0.91, 0);
    body.add(leg);
    mesh(leg, new THREE.CapsuleGeometry(0.065, 0.31, 5, 12), trousers, 0, -0.17, 0);
    const shin = new THREE.Group();
    shin.position.y = -0.37;
    leg.add(shin);
    mesh(shin, new THREE.CapsuleGeometry(0.053, 0.39, 5, 12), trousers, 0, -0.219, 0);
    block(shin, 0.112, 0.075, 0.23, 0.028, shoes, 0, -0.50, -0.049);
    const arm = new THREE.Group();
    arm.position.set(side * 0.155, 1.37, 0);
    arm.rotation.z = side * 0.18;
    body.add(arm);
    mesh(arm, new THREE.CapsuleGeometry(0.049, 0.23, 4, 10), jacket, 0, -0.163, 0);
    mesh(arm, new THREE.CapsuleGeometry(0.039, 0.12, 4, 10), detail, 0, -0.355, -0.027);
    return { leg, shin, arm, side };
  });
  const marker = mesh(person, new THREE.RingGeometry(0.27, 0.303, 64),
    new THREE.MeshBasicMaterial({ color: scenePalette.hazard, side: THREE.DoubleSide, toneMapped: false }), 0, 0.045, 0, false);
  marker.rotation.x = -Math.PI / 2;
  return { person, body, limbs, marker };
}

export function stridePerson(rig, phase) {
  rig.body.position.y = Math.abs(phase) * 0.018;
  for (const { leg, shin, arm, side } of rig.limbs) {
    leg.rotation.x = side * phase * 0.36;
    shin.rotation.x = Math.max(0, side * phase) * 0.28;
    arm.rotation.x = -side * phase * 0.46;
  }
}

export function makeObjectMesh(kind, vehiclePaint) {
  const group = new THREE.Group();
  if (kind === 'unknown') {
    mesh(group, new THREE.SphereGeometry(0.10, 16, 10),
      new THREE.MeshBasicMaterial({ color: scenePalette.range, toneMapped: false }), 0, 0, 0, false);
    return group;
  }
  if (kind === 'animal-model') {
    animalModel(group);
    return group;
  }
  if (kind === 'person') {
    const rig = makePerson(group);
    rig.marker.visible = false;
    group.userData.rig = rig;
    return group;
  }
  const paint = new THREE.MeshStandardMaterial({
    color: vehiclePaint ?? defaultVehiclePaint[kind] ?? '#c7d0d7', roughness: 0.38, metalness: 0.22,
  });
  const glass = new THREE.MeshStandardMaterial({ color: '#283b47', roughness: 0.26, metalness: 0.33 });
  const rubber = material('#35414a', 0.83);
  if (kind === 'car') car(group, paint, glass, rubber);
  else if (kind === 'bus') bus(group, paint, glass, rubber);
  else if (kind === 'truck') truck(group, paint, glass, rubber);
  else if (kind === 'animal') animalMarker(group);
  else if (kind === 'bicycle') bicycle(group, paint, rubber);
  else if (kind === 'scooter' || kind === 'motorcycle' || kind === 'two-wheeler') poweredBike(group, kind, paint, rubber);
  else if (kind === 'three-wheeler') {
    const canopy = material(vehiclePaint ? '#5c6670' : '#c4aa68', 0.76);
    rickshaw(group, paint, glass, rubber, canopy);
  }
  else if (kind === 'cone') {
    block(group, 0.38, 0.048, 0.38, 0.017, rubber, 0, 0.024, 0);
    const orange = material('#b8754a', 0.65);
    mesh(group, new THREE.CylinderGeometry(0.035, 0.146, 0.43, 20), orange, 0, 0.239, 0);
    mesh(group, new THREE.CylinderGeometry(0.081, 0.111, 0.095, 20), paint, 0, 0.219, 0);
  } else if (kind === 'forklift') {
    const lift = material('#a59688', 0.58);
    block(group, 0.83, 0.42, 1.31, 0.08, lift, 0, 0.36, 0.12);
    block(group, 0.82, 0.35, 0.47, 0.08, lift, 0, 0.62, 0.52);
    block(group, 0.38, 0.11, 0.35, 0.05, rubber, 0, 0.82, 0.22);
    block(group, 0.84, 0.08, 0.73, 0.025, rubber, 0, 1.65, 0.08).name = 'Overhead guard';
    const mast = new THREE.Group();
    mast.name = 'Lift mast';
    group.add(mast);
    for (const side of [-1, 1]) {
      for (const z of [-0.25, 0.41]) {
        block(group, 0.06, 1.07, 0.07, 0.018, rubber, side * 0.37, 1.09, z);
      }
      block(mast, 0.09, 1.53, 0.11, 0.02, rubber, side * 0.28, 0.86, -0.58);
      block(mast, 0.125, 0.056, 0.69, 0.018, rubber, side * 0.26, 0.085, -0.91)
        .name = side < 0 ? 'Left fork' : 'Right fork';
    }
    block(mast, 0.69, 0.22, 0.08, 0.022, rubber, 0, 0.44, -0.66);
    wheels(group, 0.76, [-0.41, 0.50], 0.21, rubber);
  } else {
    const width = kind === 'barrier' ? 1.5 : 0.59;
    block(group, width, 0.55, 0.59, 0.055, material('#8e9da8'), 0, 0.275, 0);
  }
  return group;
}
