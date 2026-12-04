import * as THREE from 'three';
import { RoundedBoxGeometry } from 'three/addons/geometries/RoundedBoxGeometry.js';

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

function wheels(group, width, stations, radius, rubber) {
  for (const z of stations) {
    for (const side of [-1, 1]) {
      const wheel = mesh(group, new THREE.CylinderGeometry(radius, radius, radius * 0.78, 16), rubber,
        side * width / 2, radius, z);
      wheel.rotation.z = Math.PI / 2;
    }
  }
}

function vehicle(group, kind, paint, glass, rubber) {
  if (kind === 'car') {
    block(group, 1.72, 0.58, 3.65, 0.19, paint, 0, 0.58, 0);
    block(group, 1.34, 0.55, 1.91, 0.25, glass, 0, 1.0, 0.09);
    block(group, 1.22, 0.12, 1.26, 0.06, paint, 0, 1.285, 0.12);
    const tail = material('#c77465');
    for (const side of [-1, 1]) block(group, 0.35, 0.095, 0.07, 0.026, tail, side * 0.55, 0.66, 1.812);
    wheels(group, 1.51, [-1.10, 1.10], 0.30, rubber);
  } else if (kind === 'bus') {
    block(group, 2.15, 2.47, 5.4, 0.24, paint, 0, 1.54, 0);
    block(group, 2.16, 0.77, 5.19, 0.15, glass, 0, 2.05, 0);
    for (const z of [-1.74, -0.68, 0.40, 1.48]) {
      for (const side of [-1, 1]) block(group, 0.034, 0.77, 0.077, 0.015, paint, side * 1.08, 2.05, z);
    }
    wheels(group, 1.81, [-1.66, 1.68], 0.43, rubber);
  } else {
    block(group, 1.89, 0.37, 4.83, 0.095, rubber, 0, 0.64, 0);
    block(group, 1.98, 1.66, 1.42, 0.14, paint, 0, 1.33, -1.66);
    block(group, 1.91, 0.64, 1.31, 0.13, glass, 0, 1.72, -1.77);
    block(group, 2.03, 1.96, 3.22, 0.075, paint, 0, 1.84, 0.70);
    block(group, 1.70, 1.60, 0.05, 0.022, material('#8297a1'), 0, 1.82, 2.30);
    block(group, 0.035, 1.60, 0.035, 0.009, paint, 0, 1.82, 2.333);
    wheels(group, 1.77, [-1.65, 0.93, 1.59], 0.37, rubber);
  }
}

function smallVehicle(group, kind, glass, rubber) {
  const rickshaw = kind === 'three-wheeler';
  const bicycle = kind === 'bicycle';
  const scooter = kind === 'scooter';
  const color = material(rickshaw ? '#5a8066' : scooter ? '#8fb8ba' : '#607e96', 0.45);
  const wheelRadius = bicycle ? 0.27 : scooter ? 0.23 : 0.29;
  const stations = rickshaw ? [-0.82] : [-0.55, 0.55];
  for (const z of stations) {
    const thickness = bicycle ? 0.034 : 0.069;
    const wheel = mesh(group, new THREE.TorusGeometry(wheelRadius, thickness, 8, 24), rubber, 0,
      wheelRadius + thickness, z);
    wheel.rotation.y = Math.PI / 2;
  }
  if (rickshaw) {
    block(group, 1.17, 0.68, 1.88, 0.16, color, 0, 0.56, 0.04);
    block(group, 1.04, 0.50, 1.16, 0.09, glass, 0, 1.03, 0.24);
    block(group, 1.18, 0.26, 1.38, 0.13, material('#b69a60'), 0, 1.40, 0.14);
    block(group, 0.58, 0.41, 0.15, 0.067, glass, 0, 0.89, -0.63);
    wheels(group, 0.95, [0.63], 0.29, rubber);
    return;
  }
  if (bicycle) {
    const diagonal = block(group, 0.045, 0.72, 0.05, 0.02, color, 0, 0.53, 0.06);
    diagonal.rotation.x = 0.8;
    block(group, 0.041, 0.045, 0.67, 0.017, color, 0, 0.61, 0.00);
  } else if (scooter) {
    block(group, 0.30, 0.09, 0.75, 0.033, color, 0, 0.32, 0.02);
    block(group, 0.41, 0.33, 0.69, 0.14, color, 0, 0.48, 0.36);
    const shield = block(group, 0.37, 0.47, 0.16, 0.066, color, 0, 0.56, -0.36);
    shield.rotation.x = 0.24;
  } else {
    block(group, 0.25, 0.30, 0.45, 0.065, rubber, 0, 0.46, 0.05);
    block(group, 0.36, 0.24, 0.50, 0.11, color, 0, 0.73, -0.13);
  }
  const fork = block(group, 0.051, 0.62, 0.055, 0.021, color, 0, 0.62, -0.47);
  fork.rotation.x = 0.23;
  block(group, bicycle ? 0.36 : 0.49, 0.065, 0.06, 0.023, glass, 0, 0.91, -0.41);
  block(group, bicycle ? 0.12 : 0.27, 0.077, bicycle ? 0.24 : 0.48, 0.03, rubber, 0, 0.74, 0.27);
}

export function makeObjectMesh(kind, personFactory) {
  const group = new THREE.Group();
  if (kind === 'person') {
    const rig = personFactory(group);
    rig.marker.visible = false;
    group.userData.rig = rig;
    return group;
  }
  const paint = material(kind === 'bus' ? '#b7c9d3' : '#d7e1e5', 0.43);
  const glass = material('#405663', 0.42);
  const rubber = material('#334049', 0.92);
  const amber = material('#b97847');
  if (['car', 'bus', 'truck'].includes(kind)) {
    vehicle(group, kind, paint, glass, rubber);
  } else if (kind === 'animal') {
    block(group, 0.29, 0.33, 0.60, 0.13, amber, 0, 0.43, 0);
    block(group, 0.21, 0.28, 0.30, 0.083, amber, 0, 0.55, -0.30);
    block(group, 0.17, 0.13, 0.22, 0.054, amber, 0, 0.51, -0.46);
    for (const side of [-1, 1]) {
      mesh(group, new THREE.ConeGeometry(0.052, 0.13, 12), amber, side * 0.070, 0.696, -0.292);
      for (const z of [-0.19, 0.19]) {
        block(group, 0.069, 0.27, 0.077, 0.03, amber, side * 0.116, 0.146, z);
      }
    }
    const tail = mesh(group, new THREE.CapsuleGeometry(0.038, 0.19, 4, 8), amber, 0, 0.53, 0.34);
    tail.rotation.x = 0.65;
  } else if (['bicycle', 'motorcycle', 'scooter', 'three-wheeler'].includes(kind)) {
    smallVehicle(group, kind, glass, rubber);
  } else if (kind === 'cone') {
    const orange = material('#cf7739');
    block(group, 0.4, 0.055, 0.40, 0.021, rubber, 0, 0.028, 0);
    mesh(group, new THREE.CylinderGeometry(0.039, 0.147, 0.44, 18), orange, 0, 0.235, 0);
    mesh(group, new THREE.CylinderGeometry(0.087, 0.111, 0.099, 18), paint, 0, 0.216, 0);
  } else if (kind === 'forklift') {
    block(group, 0.91, 0.78, 1.42, 0.11, amber, 0, 0.54, 0.12);
    for (const side of [-1, 1]) {
      block(group, 0.09, 1.53, 0.10, 0.02, rubber, side * 0.33, 0.86, -0.61);
      block(group, 0.13, 0.06, 0.70, 0.018, rubber, side * 0.33, 0.15, -0.91);
    }
    wheels(group, 0.76, [-0.41, 0.50], 0.21, rubber);
  } else {
    const width = kind === 'barrier' ? 1.5 : 0.59;
    block(group, width, 0.55, 0.59, 0.055, material('#8e9da8'), 0, 0.275, 0);
  }
  return group;
}
