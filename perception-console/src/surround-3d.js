import * as THREE from 'three';
import { RoundedBoxGeometry } from 'three/addons/geometries/RoundedBoxGeometry.js';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';
import { block, makeObjectMesh, material, mesh } from './surround-meshes.js';
import { actorInRoute, driveDisplayRoute, routeHalfWidthM } from './surround-replay.js';
import { driveGround, drivePalette, driveRouteHalfWidthM, trafficSite } from './surround-objects.js';

const sky = '#ededed';
const driveVehiclePaint = {
  car: '#8e9ba7',
  bus: '#8c9aa7',
  truck: '#9aa1ab',
  'three-wheeler': '#8d9ea8',
};
const exterior = Object.values(import.meta.glob('./local-assets/amr-100-homepage.glb', { eager: true, query: '?url', import: 'default' }))[0];

function makePerson(scene) {
  const person = new THREE.Group();
  scene.add(person);
  const body = new THREE.Group();
  person.add(body);
  const jacket = material('#797979');
  const trousers = material('#4e4e4e');
  const detail = material('#949494');
  const shoes = material('#3e3e3e');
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
    mesh(shin, new THREE.CapsuleGeometry(0.053, 0.29, 5, 12), trousers, 0, -0.18, 0);
    block(shin, 0.112, 0.075, 0.23, 0.028, shoes, 0, -0.45, -0.049);
    const arm = new THREE.Group();
    arm.position.set(side * 0.155, 1.37, 0);
    arm.rotation.z = side * 0.18;
    body.add(arm);
    mesh(arm, new THREE.CapsuleGeometry(0.049, 0.23, 4, 10), jacket, 0, -0.163, 0);
    mesh(arm, new THREE.CapsuleGeometry(0.039, 0.12, 4, 10), detail, 0, -0.355, -0.027);
    return { leg, shin, arm, side };
  });
  const marker = mesh(person, new THREE.RingGeometry(0.27, 0.303, 64),
    new THREE.MeshBasicMaterial({ color: '#a75b23', side: THREE.DoubleSide }), 0, 0.017, 0, false);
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
  const verge = material('#d5d5d5', 0.95);
  const asphalt = material('#a4a4a4', 0.96);
  const service = material('#bababa', 0.96);
  const walk = material('#cecece', 0.92);
  const curb = material('#adadad', 0.88);
  const paint = new THREE.MeshBasicMaterial({ color: '#f3f3f3' });
  const pavement = ([fromX, toX], [fromY, toY], top, height, surface) =>
    mesh(group, new THREE.BoxGeometry(toY - fromY, height, toX - fromX), surface,
      -(fromY + toY) / 2, top - height / 2, -(fromX + toX) / 2, false);
  const { crossingX, crossingHalfWidth, road, serviceLane, walkway, junction } = trafficSite;
  const approach = [-10, junction[0]];
  const crossing = [crossingX - crossingHalfWidth, crossingX + crossingHalfWidth];
  pavement([-15, 37], [-17, 17], -0.03, 0.07, verge);
  pavement(approach, road, 0, 0.028, asphalt);
  pavement(approach, serviceLane, 0, 0.028, service);
  pavement(approach, walkway, 0, 0.028, walk);
  pavement(junction, [-13, 14], 0, 0.028, asphalt);

  for (const length of [[approach[0], crossing[0] - 0.09], [crossing[1] + 0.09, junction[0]]]) {
    const edge = walkway[1];
    pavement(length, [edge - 0.08, edge], 0.07, 0.094, curb);
    pavement(length, [road[1] - 0.05, road[1]], 0.004, 0.005, paint);
    for (let ahead = length[0] + 0.2; ahead + 1.22 < length[1]; ahead += 2.5) {
      pavement([ahead, ahead + 1.22], [3.31, 3.36], 0.005, 0.004, paint);
    }
  }
  for (let side = -3.62; side < 0.30; side += 0.42) {
    pavement(crossing, [side, side + 0.24], 0.021, 0.004, paint);
  }
  pavement(crossing, [0.38, 0.92], 0.014, 0.016, curb);
  pavement([crossing[0] - 0.42, crossing[0] - 0.32], serviceLane, 0.005, 0.004, paint);
  pavement([12.97, 13.13], [road[0] + 0.15, road[1] - 0.15], 0.005, 0.004, paint);
  return group;
}

function makeDrivingGround() {
  const group = new THREE.Group();
  const surfaces = new Map();
  const elevations = { background: -0.035, verge: -0.02, asphalt: -0.01, crossing: 0.005 };
  for (const { ahead: [start, end], side: [left, right], surface } of driveGround) {
    if (!surfaces.has(surface)) {
      surfaces.set(surface, new THREE.MeshBasicMaterial({ color: drivePalette[surface], toneMapped: false }));
    }
    const elevation = elevations[surface] ?? 0.002;
    const mark = mesh(group, new THREE.PlaneGeometry(right - left, end - start), surfaces.get(surface),
      -(left + right) / 2, elevation, -(start + end) / 2, false);
    mark.rotation.x = -Math.PI / 2;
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

function contactTexture() {
  const size = 64;
  const pixels = new Uint8Array(size * size * 4);
  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      const distance = Math.hypot((x + 0.5) / size - 0.5, (y + 0.5) / size - 0.5) * 2;
      const index = (y * size + x) * 4;
      pixels.set([255, 255, 255, Math.round(255 * Math.max(0, 1 - distance ** 3) ** 2)], index);
    }
  }
  const texture = new THREE.DataTexture(pixels, size, size);
  texture.magFilter = texture.minFilter = THREE.LinearFilter;
  texture.needsUpdate = true;
  return texture;
}

function addContact(group, surface, width, length, offset = 0) {
  const shadow = mesh(group, new THREE.PlaneGeometry(width, length), surface, 0, 0.009, offset, false);
  shadow.rotation.x = -Math.PI / 2;
}

export function createSurroundScene(canvas) {
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: false });
  renderer.setClearColor(sky);
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 0.97;
  renderer.setPixelRatio(Math.min(1.65, window.devicePixelRatio || 1));
  const scene = new THREE.Scene();
  scene.fog = new THREE.Fog(sky, 7, 18);
  const studio = new RoomEnvironment();
  const pmrem = new THREE.PMREMGenerator(renderer);
  const reflections = pmrem.fromScene(studio, 0.06, 0.1, 100, { size: 128 });
  studio.dispose();
  pmrem.dispose();
  scene.environment = reflections.texture;
  scene.environmentIntensity = 0.48;
  scene.add(new THREE.HemisphereLight('#fafafa', '#929292', 1.75));
  const key = new THREE.DirectionalLight('#fcfcfc', 1.74);
  key.position.set(-6, 12, 4);
  scene.add(key);
  const camera = new THREE.PerspectiveCamera(42, 1, 0.08, 48);
  const map = new THREE.Group();
  scene.add(map);
  const floor = material('#d2d2d2', 0.91);
  const obstacles = material('#ababab', 0.76);
  const robot = new THREE.Group();
  const contact = contactTexture();
  const shadow = new THREE.MeshBasicMaterial({
    color: '#253846', map: contact, transparent: true, opacity: 0.29, depthWrite: false, polygonOffset: true,
    polygonOffsetFactor: -1,
  });
  addContact(robot, shadow, 1.25, 1.57, -0.29);
  const genericPose = mesh(robot, new THREE.ConeGeometry(0.30, 0.52, 3), material('#29627e'), 0, 0.26, 0);
  genericPose.rotation.x = -Math.PI / 2;
  scene.add(robot);
  const trafficGround = makeTrafficGround();
  const drivingGround = makeDrivingGround();
  scene.add(trafficGround, drivingGround);
  const avatar = makePerson(scene);
  addContact(avatar.person, shadow, 0.68, 0.64);
  const objectPool = new Map();
  const routeGeometry = new THREE.BufferGeometry();
  const route = new THREE.Mesh(routeGeometry,
    new THREE.MeshBasicMaterial({ side: THREE.DoubleSide, transparent: true, vertexColors: true, depthWrite: false }));
  scene.add(route);
  const routeColor = new THREE.Color('#225c86');
  const driveRouteColor = new THREE.Color(drivePalette.route);
  const returns = new THREE.Points(new THREE.BufferGeometry(),
    new THREE.PointsMaterial({ color: '#325a70', size: 0.043, transparent: true, opacity: 0.72 }));
  scene.add(returns);
  let mapRevision, lastRoute, lastRouteWidth, lastCloud, lastFrame, lastReturns, model, cargoBin;
  let requestedExterior = false;
  let disposed = false;
  let viewWidth, viewHeight;

  function release(root) {
    const geometries = new Set(), materials = new Set([floor, obstacles]);
    root.traverse(object => {
      if (object.geometry) geometries.add(object.geometry);
      if (Array.isArray(object.material)) object.material.forEach(surface => materials.add(surface));
      else if (object.material) materials.add(object.material);
    });
    for (const geometry of geometries) geometry.dispose();
    for (const surface of materials) surface.dispose();
  }

  function loadExterior() {
    if (!exterior || requestedExterior) return;
    requestedExterior = true;
    new GLTFLoader().load(exterior, asset => {
      if (disposed) {
        release(asset.scene);
        return;
      }
      model = asset.scene;
      model.rotation.y = Math.PI / 2;
      cargoBin = model.getObjectByName('AMR100_CargoBin');
      robot.add(model);
      if (lastFrame) render(lastFrame, lastReturns);
    }, undefined, () => { /* Keep the position marker if the exterior asset fails. */ });
  }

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

  function updateRoute(planned, drive) {
    const halfWidth = drive ? driveRouteHalfWidthM : routeHalfWidthM;
    if (planned === lastRoute && halfWidth === lastRouteWidth) return;
    lastRoute = planned;
    lastRouteWidth = halfWidth;
    const positions = [], colors = [];
    const shown = drive ? driveDisplayRoute(planned) : planned;
    const points = shown.filter(([x, y], index) => !index ||
      Math.hypot(x - shown[index - 1][0], y - shown[index - 1][1]) >= 0.001);
    const normals = points.slice(1).map(([x, y], index) => {
      const dx = x - points[index][0], dy = y - points[index][1], length = Math.hypot(dx, dy);
      return [-dy / length, dx / length];
    });
    const tint = index => {
      const ratio = index / (points.length - 1);
      const { r, g, b } = drive ? driveRouteColor : routeColor;
      const alpha = drive ? Math.min(0.88, (1 - ratio) * 4) : Math.min(0.49, 0.21 + ratio * 4, (1 - ratio) * 2.75);
      return [r, g, b, alpha];
    };
    const corners = normals.length ? points.map(([x, y], index) => {
      const [px, py] = normals[index - 1] ?? normals[0];
      const [nx, ny] = normals[index] ?? normals.at(-1);
      const taper = drive ? Math.min(1, 0.12 + (points.length - 1 - index) * 0.37) : 1;
      const scale = halfWidth * taper / Math.max(0.5, 1 + px * nx + py * ny);
      const a = (px + nx) * scale, b = (py + ny) * scale;
      return [[-y - b, 0.016, -x - a], [-y + b, 0.016, -x + a]];
    }) : [];
    const feather = [0, 0.035, 0.50, 0.965, 1];
    const intensity = [0, 0.88, 1, 0.88, 0];
    const across = ([left, right], mix) => left.map((value, axis) => THREE.MathUtils.lerp(value, right[axis], mix));
    const shade = ([red, green, blue, alpha], mix) => [red, green, blue, alpha * mix];
    corners.slice(1).forEach((next, index) => {
      const previous = corners[index];
      const front = tint(index + 1), back = tint(index);
      for (let band = 0; band < feather.length - 1; band++) {
        const p = across(previous, feather[band]), s = across(previous, feather[band + 1]);
        const q = across(next, feather[band]), r = across(next, feather[band + 1]);
        const pColor = shade(back, intensity[band]), sColor = shade(back, intensity[band + 1]);
        const qColor = shade(front, intensity[band]), rColor = shade(front, intensity[band + 1]);
        positions.push(...p, ...q, ...r, ...p, ...r, ...s);
        colors.push(...pColor, ...qColor, ...rColor, ...pColor, ...rColor, ...sColor);
      }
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
    const drive = fixture && frame.presentation === 'drive';
    const design = fixture || frame.provenance === 'GAZEBO_DOORWAY' ||
      ['d3-prototype', 'amr-100'].includes(frame.robot?.modelId);
    if (design && pose) loadExterior();
    trafficGround.visible = fixture && !drive;
    drivingGround.visible = drive;
    canvas.dataset.environment = drive ? 'drive' : fixture ? 'campus' : frame.occupancy ? 'map' : 'unavailable';
    if (model) model.visible = design;
    if (cargoBin) cargoBin.visible = fixture;
    genericPose.visible = !(model?.visible);
    canvas.dataset.robot = !pose ? 'unavailable' : model?.visible ? 'amr-100-exterior' : 'pose-marker';
    canvas.dataset.cargo = cargoBin?.visible && pose ? 'illustrated-bin' : 'unavailable';
    robot.visible = Boolean(pose);
    const used = new Map();
    for (const group of objectPool.values()) for (const entry of group) entry.visible = false;
    for (const object of pose ? frame.sceneObjects ?? [] : []) {
      const { category, position, yaw, moving } = object;
      const modelAnimal = fixture && object.kind === 'animal' && Boolean(object.footprintM);
      const kind = modelAnimal ? 'animal-model' : category === 'two-wheeler' ? category : object.kind;
      if (!objectPool.has(kind)) objectPool.set(kind, []);
      const pool = objectPool.get(kind);
      const index = used.get(kind) ?? 0;
      let entry = pool[index];
      if (!entry) {
        const sharedAnimal = (kind === 'animal' || kind === 'animal-model') && pool.length;
        entry = sharedAnimal ? pool[0].clone()
          : makeObjectMesh(kind, makePerson, drive ? driveVehiclePaint[kind] : undefined);
        if (kind !== 'animal' && !sharedAnimal) {
          const bounds = new THREE.Box3().setFromObject(entry);
          const dimensions = bounds.getSize(new THREE.Vector3());
          addContact(entry, shadow, dimensions.x + 0.38, dimensions.z + 0.58, (bounds.min.z + bounds.max.z) / 2);
        }
        pool.push(entry);
        scene.add(entry);
      }
      used.set(kind, index + 1);
      entry.visible = true;
      entry.position.set(-position[1], 0, -position[0]);
      entry.rotation.y = yaw ?? 0;
      if (modelAnimal) {
        const [width, length] = object.footprintM;
        const [modelWidth, modelLength] = entry.userData.footprintM;
        entry.scale.set(width / modelWidth, length / modelLength, length / modelLength);
      } else if (kind === 'animal') {
        const footprint = entry.getObjectByName('Animal footprint');
        const marker = entry.getObjectByName('Animal position');
        footprint.visible = Boolean(object.footprintM);
        marker.position.y = footprint.visible && !drive ? 0.36 : 0.03;
        if (footprint.visible) footprint.scale.set(...object.footprintM, 1);
      }
      if (entry.userData.rig) {
        const rig = entry.userData.rig;
        rig.marker.visible = fixture && frame.pedestrianCrossing;
        rig.jacket.color.set(rig.marker.visible ? '#b3622a' : '#697f86');
        stridePerson(rig, moving ? Math.sin(frame.stampMs / 155) : 0);
      }
    }
    canvas.dataset.objectCount = String([...used.values()].reduce((sum, count) => sum + count, 0));
    canvas.dataset.twoWheelerModels = String(used.get('two-wheeler') ?? 0);
    canvas.dataset.animalModels = String(used.get('animal-model') ?? 0);
    const path = frame.nav?.planned ?? [];
    updateRoute(path, drive);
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
      avatar.jacket.color.set(crossing ? '#454545' : '#797979');
      stridePerson(avatar, actor.moving ? Math.sin(y * 7.8) : 0);
    }
    if (!pose) return;
    const dx = -Math.sin(pose.yaw), dz = -Math.cos(pose.yaw);
    const x = -pose.y, z = -pose.x;
    robot.position.set(x, 0, z);
    robot.rotation.y = pose.yaw;
    const narrow = viewWidth / viewHeight < 1.05;
    const behind = drive ? (narrow ? 7.0 : 8.1) : fixture ? 5.5 : 3.85;
    const offset = drive ? 0 : fixture ? (narrow ? 0.54 : 1.08) : (narrow ? 0.34 : 0.72);
    const height = drive ? (narrow ? 7.9 : 7.75) : fixture ? (narrow ? 6.8 : 5.0) : (narrow ? 3.6 : 3.25);
    const target = drive ? (narrow ? 4.6 : 6.5) : fixture ? 4.95 : 1.65;
    camera.position.set(x - behind * dx - offset * dz, height, z - behind * dz + offset * dx);
    camera.lookAt(x + dx * target, 0.12, z + dz * target);
    const backdrop = drive ? drivePalette.background : sky;
    renderer.setClearColor(backdrop);
    scene.fog.color.set(backdrop);
    scene.fog.near = drive ? 17 : fixture ? 11 : 7;
    scene.fog.far = drive ? 36 : fixture ? 30 : 18;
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
      camera.fov = camera.aspect < 0.72 ? 53 : camera.aspect < 1.05 ? 49 : 39;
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
      contact.dispose();
      reflections.dispose();
      renderer.dispose();
    },
  };
}
