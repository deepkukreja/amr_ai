import * as THREE from 'three';
import { RoundedBoxGeometry } from 'three/addons/geometries/RoundedBoxGeometry.js';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { delta } from '../server/environments.mjs';
import { makeRobot } from './scene.js';
import { block, makeObjectMesh, material, mesh } from './surround-meshes.js';
import { actorInRoute, routeHalfWidthM } from './surround-replay.js';

const sky = '#e6ecf0';
const exterior = Object.values(import.meta.glob('./local-assets/d3-exterior.glb', { eager: true, query: '?url', import: 'default' }))[0];

function makePerson(scene) {
  const person = new THREE.Group();
  scene.add(person);
  const body = new THREE.Group();
  person.add(body);
  const jacket = material('#577588');
  const trousers = material('#455767');
  const detail = material('#657987');
  const shoes = material('#354552');
  block(body, 0.32, 0.48, 0.23, 0.085, jacket, 0, 1.17, 0);
  mesh(body, new THREE.SphereGeometry(0.103, 20, 14), detail, 0, 1.585, -0.012).scale.set(0.94, 1.15, 0.97);
  mesh(body, new THREE.CylinderGeometry(0.063, 0.067, 0.12, 14), detail, 0, 1.45, 0);
  const limbs = [-1, 1].map(side => {
    const leg = new THREE.Group();
    leg.position.set(side * 0.085, 0.91, 0);
    body.add(leg);
    mesh(leg, new THREE.CapsuleGeometry(0.064, 0.26, 4, 10), trousers, 0, -0.19, 0);
    const shin = new THREE.Group();
    shin.position.y = -0.37;
    leg.add(shin);
    mesh(shin, new THREE.CapsuleGeometry(0.048, 0.26, 4, 10), trousers, 0, -0.18, 0);
    block(shin, 0.112, 0.075, 0.23, 0.028, shoes, 0, -0.45, -0.049);
    const arm = new THREE.Group();
    arm.position.set(side * 0.185, 1.33, 0);
    arm.rotation.z = side * 0.13;
    body.add(arm);
    mesh(arm, new THREE.CapsuleGeometry(0.049, 0.23, 4, 10), jacket, 0, -0.163, 0);
    mesh(arm, new THREE.CapsuleGeometry(0.039, 0.12, 4, 10), detail, 0, -0.355, -0.027);
    return { leg, shin, arm, side };
  });
  const marker = mesh(person, new THREE.RingGeometry(0.27, 0.303, 64),
    new THREE.MeshBasicMaterial({ color: '#d06e32', side: THREE.DoubleSide }), 0, 0.017, 0, false);
  marker.rotation.x = -Math.PI / 2;
  return { person, body, limbs, jacket, detail, marker };
}

function stridePerson(rig, phase) {
  rig.body.position.y = Math.abs(phase) * 0.018;
  for (const { leg, shin, arm, side } of rig.limbs) {
    leg.rotation.x = side * phase * 0.36;
    shin.rotation.x = Math.max(0, side * phase) * 0.28;
    arm.rotation.x = -side * phase * 0.46;
  }
}

function makeTrafficGround() {
  const group = new THREE.Group();
  const shoulder = material('#c7d0d4');
  const road = material('#a6b4bc', 0.93);
  const paint = material('#f5f7f6');
  mesh(group, new THREE.BoxGeometry(38, 0.045, 49), shoulder, 0, -0.046, -9, false);
  mesh(group, new THREE.BoxGeometry(9.8, 0.04, 42), road, -0.14, -0.020, -8, false);
  for (const x of [-5.03, 4.72]) {
    mesh(group, new THREE.BoxGeometry(0.09, 0.005, 41), paint, x, 0.003, -8, false);
  }
  for (let z = 8; z > -29; z -= 3.2) {
    mesh(group, new THREE.BoxGeometry(0.083, 0.005, 1.65), paint, -1.38, 0.003, z, false);
  }
  for (let x = -4.65; x < 4.6; x += 0.67) {
    mesh(group, new THREE.BoxGeometry(0.40, 0.005, 1.24), paint, x, 0.004, -10.1, false);
  }
  return group;
}

function strips(occupancy, value) {
  const { width, height, cells } = occupancy;
  const rectangles = [];
  let previous = new Map();
  for (let y = 0; y < height; y++) {
    const row = new Map();
    for (let x = 0; x < width;) {
      if (cells[y * width + x] !== value) { x++; continue; }
      const from = x++;
      while (x < width && cells[y * width + x] === value) x++;
      const key = `${from}/${x}`;
      const prior = previous.get(key);
      const rectangle = prior ?? { from, until: x, top: y, bottom: y };
      if (!prior) rectangles.push(rectangle);
      rectangle.bottom = y + 1;
      row.set(key, rectangle);
    }
    previous = row;
  }
  return rectangles;
}

function disposeMeshes(parent) {
  parent.traverse(object => object.geometry?.dispose());
  parent.clear();
}

export function createSurroundScene(canvas) {
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: false });
  renderer.setClearColor(sky);
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFShadowMap;
  renderer.setPixelRatio(Math.min(1.65, window.devicePixelRatio || 1));
  const scene = new THREE.Scene();
  scene.fog = new THREE.Fog(sky, 7, 18);
  scene.add(new THREE.HemisphereLight('#fffdfb', '#8593a7', 2.0));
  const key = new THREE.DirectionalLight('#fff4e7', 2.25);
  key.position.set(-5, 11, 7);
  key.castShadow = true;
  key.shadow.mapSize.set(1024, 1024);
  Object.assign(key.shadow.camera, { left: -10, right: 10, top: 10, bottom: -10, near: 0.5, far: 35 });
  key.shadow.normalBias = 0.026;
  scene.add(key);
  const camera = new THREE.PerspectiveCamera(42, 1, 0.08, 48);
  const map = new THREE.Group();
  scene.add(map);
  const floor = material('#cdd7dd', 0.91);
  const obstacles = material('#a2b2ba', 0.76);
  const robot = new THREE.Group();
  const profile = makeRobot(delta);
  profile.rotation.y = Math.PI / 2;
  robot.add(profile);
  const genericPose = mesh(robot, new THREE.ConeGeometry(0.30, 0.52, 3), material('#29627e'), 0, 0.26, 0);
  genericPose.rotation.x = -Math.PI / 2;
  scene.add(robot);
  const trafficGround = makeTrafficGround();
  scene.add(trafficGround);
  const avatar = makePerson(scene);
  const objectPool = new Map();
  const routeGeometry = new THREE.BufferGeometry();
  const route = new THREE.Mesh(routeGeometry,
    new THREE.MeshBasicMaterial({ side: THREE.DoubleSide, transparent: true, vertexColors: true, depthWrite: false }));
  scene.add(route);
  const routeColor = new THREE.Color('#227ec4');
  const returns = new THREE.Points(new THREE.BufferGeometry(),
    new THREE.PointsMaterial({ color: '#325a70', size: 0.043, transparent: true, opacity: 0.72 }));
  scene.add(returns);
  let mapRevision, lastRoute, lastCloud, lastFrame, lastReturns, model;
  let disposed = false;
  let viewWidth, viewHeight;

  function release(root) {
    const geometries = new Set(), materials = new Set([floor, obstacles]);
    root.traverse(object => {
      if (object.geometry) geometries.add(object.geometry);
      if (object.material) materials.add(object.material);
    });
    for (const geometry of geometries) geometry.dispose();
    for (const surface of materials) surface.dispose();
  }

  if (exterior) new GLTFLoader().load(exterior, asset => {
    if (disposed) {
      release(asset.scene);
      return;
    }
    model = asset.scene;
    model.rotation.y = Math.PI / 2;
    model.traverse(object => {
      if (object.isMesh) object.castShadow = object.receiveShadow = true;
    });
    robot.add(model);
    if (lastFrame) render(lastFrame, lastReturns);
  }, undefined, () => { /* The repo's D3 profile remains available. */ });

  function updateMap(frame) {
    const revision = frame.occupancy ? frame.mapRevision ?? frame.occupancy : null;
    if (revision === mapRevision) return;
    mapRevision = revision;
    disposeMeshes(map);
    if (!frame.occupancy) return;
    const { origin, resolution, yaw = 0 } = frame.occupancy;
    map.position.set(-origin[1], 0, -origin[0]);
    map.rotation.y = yaw;
    for (const [value, height, surface] of [[0, 0.024, floor], [100, 0.46, obstacles]]) {
      for (const { from, until, top, bottom } of strips(frame.occupancy, value)) {
        const length = (until - from) * resolution;
        const width = (bottom - top) * resolution;
        const shape = value === 0 ? new THREE.BoxGeometry(width, height, length)
          : new RoundedBoxGeometry(width, height, length, 2, Math.min(0.037, width / 5, length / 5));
        mesh(map, shape, surface, -(top + bottom) * resolution / 2, value ? height / 2 : -height / 2,
          -(from + until) * resolution / 2, Boolean(value));
      }
    }
  }

  function updateRoute(planned) {
    if (planned === lastRoute) return;
    lastRoute = planned;
    const positions = [], colors = [];
    const points = planned.filter(([x, y], index) => !index ||
      Math.hypot(x - planned[index - 1][0], y - planned[index - 1][1]) >= 0.001);
    const normals = points.slice(1).map(([x, y], index) => {
      const dx = x - points[index][0], dy = y - points[index][1], length = Math.hypot(dx, dy);
      return [-dy / length, dx / length];
    });
    const tint = index => {
      const ratio = index / (points.length - 1);
      return [routeColor.r, routeColor.g, routeColor.b, Math.min(0.76, 0.20 + ratio * 5, (1 - ratio) * 3)];
    };
    const corners = normals.length ? points.map(([x, y], index) => {
      const [px, py] = normals[index - 1] ?? normals[0];
      const [nx, ny] = normals[index] ?? normals.at(-1);
      const scale = routeHalfWidthM / Math.max(0.5, 1 + px * nx + py * ny);
      const a = (px + nx) * scale, b = (py + ny) * scale;
      return [[-y - b, 0.016, -x - a], [-y + b, 0.016, -x + a]];
    }) : [];
    corners.slice(1).forEach(([q, r], index) => {
      const [p, s] = corners[index];
      positions.push(...p, ...q, ...r, ...p, ...r, ...s);
      const front = tint(index + 1), back = tint(index);
      colors.push(...back, ...front, ...front, ...back, ...front, ...back);
    });
    route.geometry.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
    route.geometry.setAttribute('color', new THREE.Float32BufferAttribute(colors, 4));
    route.geometry.computeBoundingSphere();
  }

  function updateScene(frame, showReturns) {
    updateMap(frame);
    const pose = frame.pose;
    const actor = frame.actor;
    const fixture = frame.provenance === 'TRAFFIC_FIXTURE';
    const design = fixture || frame.provenance === 'GAZEBO_DOORWAY' || frame.robot?.modelId === 'd3-prototype';
    trafficGround.visible = fixture;
    genericPose.visible = !design;
    profile.visible = design && !model;
    if (model) model.visible = design;
    canvas.dataset.robot = !pose ? 'unavailable' : model?.visible ? 'd3-exterior' : profile.visible ? 'd3-profile' : 'pose-marker';
    robot.visible = Boolean(pose);
    const used = new Map();
    for (const group of objectPool.values()) for (const entry of group) entry.visible = false;
    for (const object of pose ? frame.sceneObjects ?? [] : []) {
      const { kind, position, yaw, moving } = object;
      if (!objectPool.has(kind)) objectPool.set(kind, []);
      const pool = objectPool.get(kind);
      const index = used.get(kind) ?? 0;
      let entry = pool[index];
      if (!entry) {
        entry = makeObjectMesh(kind, makePerson);
        pool.push(entry);
        scene.add(entry);
      }
      used.set(kind, index + 1);
      entry.visible = true;
      entry.position.set(-position[1], 0, -position[0]);
      entry.rotation.y = yaw ?? 0;
      if (entry.userData.rig) stridePerson(entry.userData.rig, moving ? Math.sin(frame.stampMs / 155) : 0);
    }
    canvas.dataset.objectCount = String([...used.values()].reduce((sum, count) => sum + count, 0));
    const path = frame.nav?.planned ?? [];
    updateRoute(path);
    route.visible = Boolean(pose && path.length > 1);
    returns.visible = Boolean(showReturns && frame.cloud);
    if (returns.visible && lastCloud !== frame.cloud) {
      lastCloud = frame.cloud;
      returns.geometry.setAttribute('position',
        new THREE.Float32BufferAttribute(frame.cloud.points.flatMap(([x, y, z]) => [-y, z, -x]), 3));
      returns.geometry.computeBoundingSphere();
    }
    avatar.person.visible = Boolean(pose && actor);
    if (avatar.person.visible) {
      const [x, y] = actor.position;
      const crossing = actorInRoute(frame);
      avatar.person.position.set(-y, 0, -x);
      avatar.person.rotation.y = -Math.PI / 2;
      avatar.marker.visible = crossing;
      avatar.jacket.color.set(crossing ? '#b87550' : '#577588');
      avatar.detail.color.set(crossing ? '#a27155' : '#657987');
      stridePerson(avatar, actor.moving ? Math.sin(y * 7.8) : 0);
    }
    if (!pose) return;
    const dx = -Math.sin(pose.yaw), dz = -Math.cos(pose.yaw);
    const x = -pose.y, z = -pose.x;
    robot.position.set(x, 0, z);
    robot.rotation.y = pose.yaw;
    const narrow = viewWidth / viewHeight < 1.05;
    const behind = fixture ? 5.8 : 3.85, offset = narrow ? 0.30 : 0.53;
    const height = fixture ? (narrow ? 6.8 : 5.45) : (narrow ? 3.6 : 3.25);
    const target = fixture ? 5 : 1.65;
    camera.position.set(x - behind * dx - offset * dz, height, z - behind * dz + offset * dx);
    camera.lookAt(x + dx * target, 0.12, z + dz * target);
    scene.fog.near = fixture ? 16 : 7;
    scene.fog.far = fixture ? 34 : 18;
  }

  function render(frame, showReturns) {
      lastFrame = frame;
      lastReturns = showReturns;
      const width = canvas.clientWidth, height = canvas.clientHeight;
      if (!width || !height) return;
      if (width !== viewWidth || height !== viewHeight) {
        viewWidth = width;
        viewHeight = height;
        renderer.setSize(width, height, false);
        camera.aspect = width / height;
        camera.fov = camera.aspect < 1.05 ? 49 : 39;
        camera.updateProjectionMatrix();
      }
      updateScene(frame, showReturns);
      renderer.render(scene, camera);
  }

  return {
    render,
    dispose() {
      disposed = true;
      release(scene);
      key.shadow.dispose();
      renderer.dispose();
    },
  };
}
