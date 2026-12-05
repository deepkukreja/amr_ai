import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { amrExterior } from './amr-exterior.js';
import { scenePalette } from './scene-palette.js';
import { makeObjectMesh, stridePerson } from './surround-meshes.js';
import { rangedSceneObjects, sceneObjectKind } from './surround-objects.js';
import { actorInRoute } from './surround-replay.js';

const world = ([x, y, z]) => new THREE.Vector3(x, z, -y);
const standard = (color, roughness = 0.73, metalness = 0.14) => new THREE.MeshStandardMaterial({ color, roughness, metalness });
const boxGeometry = new THREE.BoxGeometry(1, 1, 1);
const wheelGeometry = new THREE.CylinderGeometry(1, 1, 1, 24);
const colors = { rack: '#58636e', beam: '#646e78', pallet: '#716d68', cyan: scenePalette.lidar, amber: scenePalette.hazard };
const hasMap = frame => ['GAZEBO', 'NAV2_PLAN', 'ROS_STREAM', 'GAZEBO_DOORWAY', 'GAZEBO_SLAM'].includes(frame?.provenance);
const hasRegisteredRoute = frame => ['NAV2_PLAN', 'ROS_STREAM', 'GAZEBO_DOORWAY'].includes(frame?.provenance);

function box(parent, x, y, z, width, height, depth, material) {
  const mesh = new THREE.Mesh(boxGeometry, material);
  mesh.position.set(x, y, z);
  mesh.scale.set(width, height, depth);
  parent.add(mesh);
  return mesh;
}

function batch(scene, specifications, material) {
  if (!specifications.length) return;
  const meshes = new THREE.InstancedMesh(boxGeometry, material, specifications.length);
  const matrix = new THREE.Matrix4();
  specifications.forEach(([x, y, z, width, height, depth], index) => {
    matrix.makeScale(width, height, depth).setPosition(x, y, z);
    meshes.setMatrixAt(index, matrix);
  });
  scene.add(meshes);
}

function makeEnvironment(scene, environment) {
  const racks = new THREE.Group();
  const walls = new THREE.Group();
  scene.add(racks, walls);
  const guideGrid = new THREE.LineSegments(new THREE.BufferGeometry(),
    new THREE.LineBasicMaterial({ color: '#718798', transparent: true, opacity: 0.25 }));
  guideGrid.visible = false;
  scene.add(guideGrid);
  if (!environment) return { racks, walls, guideGrid };
  const [minX, minY, maxX, maxY] = environment.bounds;
  const outdoor = environment.setting === 'Outdoor';
  box(scene, (minX + maxX) / 2, -0.055, -(minY + maxY) / 2, maxX - minX, 0.1, maxY - minY, standard(outdoor ? scenePalette.verge : scenePalette.asphalt));
  if (environment.structures.some(shape => shape.kind === 'rack')) {
    const width = maxY - minY;
    box(walls, (minX + maxX) / 2, 4.12, 0, maxX - minX, 0.14, width, standard('#424c56'));
    const fixture = standard('#626d75');
    const emitter = new THREE.MeshBasicMaterial({ color: '#e2ebf1', toneMapped: false });
    for (let x = minX + 3; x < maxX - 3; x += 4) {
      box(walls, x, 3.97, 0, 0.13, 0.16, width, fixture);
      box(walls, x, 3.83, 0, 0.17, 0.036, 1.61, emitter);
    }
  }
  const lines = [];
  for (let x = minX; x <= maxX; x += 0.25) lines.push(x, 0.003, -minY, x, 0.003, -maxY);
  for (let y = minY; y <= maxY; y += 0.25) lines.push(minX, 0.003, -y, maxX, 0.003, -y);
  guideGrid.geometry.setAttribute('position', new THREE.Float32BufferAttribute(lines, 3));
  const bins = { posts: [], beams: [], crates: [], gray: [], pallets: [], guards: [] };
  const fixtures = {
    container: standard('#4d7185'), barrier: standard('#697780'), bollard: standard('#ce9147'),
  };
  const seams = standard('#8197a0');
  for (const shape of environment.structures) {
    const [x, y] = shape.position;
    const [length, depth, height] = shape.size;
    const z = -y;
    if (shape.kind === 'wall') {
      box(walls, x, height / 2, z, length, height, depth, standard('#3c4550'));
      if (length < 1) {
        box(walls, x - 0.18, 1.4, 0, 0.07, 2.75, 2.65, standard('#323a43'));
        for (let h = 0.2; h < 2.75; h += 0.15) box(walls, x - 0.231, h, 0, 0.025, 0.035, 2.58, standard('#48545e'));
      }
      continue;
    }
    if (shape.kind !== 'rack') {
      box(racks, x, height / 2, z, length, height, depth, fixtures[shape.kind] ?? seams);
      if (shape.kind === 'container') {
        for (let offset = -length / 2 + 0.16; offset < length / 2; offset += 0.25) {
          box(racks, x + offset, height / 2, z + depth / 2, 0.021, height * 0.88, 0.023, seams);
        }
        box(racks, x, height + 0.008, z, length, 0.025, depth, seams);
      }
      if (shape.kind === 'bollard') box(racks, x, height * 0.78, z, length + 0.015, 0.14, depth + 0.015, seams);
      continue;
    }
    for (const end of [-1, 1]) {
      for (const side of [-1, 1]) {
        const pierX = x + end * (length / 2 - 0.055);
        const pierZ = z + side * (depth / 2 - 0.045);
        bins.posts.push([pierX, height / 2, pierZ, 0.11, height, 0.09]);
        if (side === -Math.sign(z)) bins.guards.push([pierX, 0.28, pierZ + side * 0.11, 0.15, 0.56, 0.14]);
      }
    }
    for (const level of [0.18, 1.11, 2.04, 2.96]) {
      for (const side of [-1, 1]) bins.beams.push([x, level, z + side * (depth / 2 - 0.04), length, 0.11, 0.09]);
      bins.posts.push([x, level - 0.035, z, length, 0.06, depth - 0.17]);
      if (level > 2.9) continue;
      for (let item = 0; item < 5; item++) {
        const local = (item - 2) * 0.73;
        const cargoHeight = 0.34 + 0.22 * (1 + Math.sin(x * 3.7 + y + item * 3.15 + level));
        bins.pallets.push([x + local, level + 0.09, z, 0.66, 0.085, 1.03]);
        const collection = (item + Math.round(level)) % 3 ? bins.crates : bins.gray;
        collection.push([x + local, level + 0.133 + cargoHeight / 2, z, 0.59, cargoHeight, 0.95]);
        collection.push([x + local, level + 0.14 + cargoHeight, z, 0.63, 0.04, 0.99]);
      }
    }
  }
  batch(racks, bins.posts, standard(colors.rack));
  batch(racks, bins.beams, standard(colors.beam));
  batch(racks, bins.pallets, standard(colors.pallet));
  batch(racks, bins.crates, standard('#515f6a'));
  batch(racks, bins.gray, standard('#737c84'));
  batch(racks, bins.guards, standard('#8d8172'));
  const stripe = new THREE.MeshBasicMaterial({ color: outdoor ? '#d6b96f' : '#aeb9c4', transparent: true, opacity: 0.56 });
  for (const y of outdoor ? [-3.6, 3.8] : [-2.6, 2.6]) {
    for (let x = minX + 1; x < maxX - 3; x += 1.9) box(scene, x, 0.01, -y, 0.96, 0.008, outdoor ? 0.065 : 0.031, stripe);
  }
  return { racks, walls, guideGrid };
}

export function makeRobot(geometry) {
  const group = new THREE.Group();
  const { wheelbase, rearTrack, tireRadius, tireWidth } = geometry;
  const rubber = standard('#171d26', 0.94, 0);
  const rims = standard('#738797', 0.39, 0.62);
  const orange = standard('#f08035', 0.47, 0.22);
  const ivory = standard('#e0e5e4', 0.49, 0.17);
  const deck = standard('#273d50', 0.55, 0.36);
  const black = standard('#142332');
  const light = new THREE.MeshBasicMaterial({ color: '#ffd0a0' });
  const rimLight = new THREE.MeshBasicMaterial({ color: '#6fe8fa' });
  const outline = new THREE.Shape();
  outline.moveTo(-0.23, -0.34);
  outline.lineTo(0.34, -0.34);
  outline.lineTo(0.72, -0.23);
  outline.lineTo(0.91, -0.14);
  outline.lineTo(0.91, 0.14);
  outline.lineTo(0.72, 0.23);
  outline.lineTo(0.34, 0.34);
  outline.lineTo(-0.23, 0.34);
  outline.closePath();
  const body = new THREE.Mesh(new THREE.ExtrudeGeometry(outline, {
    depth: 0.17, bevelEnabled: true, bevelSize: 0.024, bevelThickness: 0.021, bevelSegments: 2, steps: 1,
  }), ivory);
  body.rotation.x = -Math.PI / 2;
  body.position.y = 0.195;
  group.add(body);
  box(group, 0.13, 0.373, 0, 0.71, 0.035, 0.60, deck);
  box(group, -0.236, 0.392, 0, 0.063, 0.125, 0.65, orange);
  box(group, -0.266, 0.247, 0, 0.026, 0.064, 0.46, black);
  box(group, 0.69, 0.48, 0, 0.29, 0.33, 0.48, ivory);
  box(group, 0.70, 0.749, 0, 0.21, 0.22, 0.36, orange);
  box(group, 0.707, 0.867, 0, 0.268, 0.033, 0.435, ivory);
  box(group, 0.812, 0.777, 0, 0.017, 0.057, 0.344, black);
  box(group, 0.895, 0.277, 0, 0.037, 0.053, 0.49, black);
  for (const side of [-1, 1]) {
    box(group, 0.112, 0.392, side * 0.324, 0.717, 0.128, 0.04, orange);
    box(group, 0.112, 0.456, side * 0.324, 0.717, 0.022, 0.043, black);
    box(group, -0.27, 0.29, side * 0.27, 0.02, 0.029, 0.074, light);
    box(group, 0.827, 0.777, side * 0.115, 0.016, 0.042, 0.075, rimLight);
  }
  const mast = new THREE.Mesh(new THREE.CylinderGeometry(0.062, 0.074, 0.096, 24), black);
  mast.position.set(0.68, 0.929, 0);
  group.add(mast);
  const ring = new THREE.Mesh(new THREE.TorusGeometry(0.063, 0.005, 6, 26), rimLight);
  ring.rotation.x = Math.PI / 2;
  ring.position.set(0.68, 0.94, 0);
  group.add(ring);
  const front = new THREE.Group();
  front.position.set(wheelbase, tireRadius, 0);
  group.add(front);
  const wheel = (parent, x, y, z, radius, width, material) => {
    const mesh = new THREE.Mesh(wheelGeometry, material);
    mesh.scale.set(radius, width, radius);
    mesh.rotation.x = Math.PI / 2;
    mesh.position.set(x, y, z);
    parent.add(mesh);
  };
  for (const side of [-1, 1]) {
    wheel(group, 0, tireRadius, side * rearTrack / 2, tireRadius, tireWidth, rubber);
    wheel(group, 0, tireRadius, side * (rearTrack + tireWidth) / 2, tireRadius * 0.64, 0.014, rims);
  }
  wheel(front, 0, 0, 0, tireRadius, tireWidth, rubber);
  wheel(front, 0, 0, 0, tireRadius * 0.66, tireWidth + 0.012, rims);
  group.userData.steering = front;
  return group;
}

const materials = {
  frame: standard('#465563'), cargo: standard('#81919d'), pallet: standard(colors.pallet),
};

function makeTrack(track) {
  const group = new THREE.Group();
  const [length, width, height] = track.size;
  const color = track.label === 'Forklift' ? colors.amber : track.label === 'Unknown' ? '#a4b3c5' : colors.cyan;
  const geometry = new THREE.EdgesGeometry(boxGeometry);
  const material = new THREE.LineBasicMaterial({ color, transparent: true, opacity: 0.82 });
  const border = new THREE.LineSegments(geometry, material);
  border.scale.set(length + 0.13, height + 0.12, width + 0.13);
  border.position.y = height / 2;
  group.add(border);
  const model = new THREE.Group();
  group.add(model);
  const kind = sceneObjectKind(track.label);
  let rig;
  if (kind === 'person' || kind === 'forklift') {
    const shape = makeObjectMesh(kind);
    rig = shape.userData.rig;
    const bounds = new THREE.Box3().setFromObject(rig?.body ?? shape).getSize(new THREE.Vector3());
    if (rig) shape.scale.setScalar(height / bounds.y);
    else shape.scale.set(width / bounds.x, height / bounds.y, length / bounds.z);
    shape.rotation.y = -Math.PI / 2;
    model.add(shape);
  } else if (kind === 'unknown') {
    box(model, 0, height / 2, 0, length, height, width, materials.frame);
  } else {
    box(model, 0, height * 0.51, 0, length * 0.95, height * 0.83, width * 0.94, materials.cargo);
    box(model, 0, height * 0.94, 0, length, 0.048, width, materials.cargo);
    for (const side of [-1, 1]) {
      box(model, 0, 0.095, width * 0.34 * side, length * 0.99, 0.13, width * 0.18, materials.pallet);
      box(model, side * length * 0.37, height * 0.53, 0, 0.06, height * 0.82, width * 0.97, materials.frame);
    }
  }
  group.userData = { label: track.label, geometry, material, border, model, rig };
  return group;
}

function route(color, dashed) {
  const material = dashed
    ? new THREE.LineDashedMaterial({ color, dashSize: 0.18, gapSize: 0.13, transparent: true, opacity: 0.86 })
    : new THREE.LineBasicMaterial({ color, transparent: true, opacity: 0.95 });
  return new THREE.Line(new THREE.BufferGeometry(), material);
}

function setPoints(object, points) {
  const old = object.geometry;
  object.geometry = new THREE.BufferGeometry().setFromPoints(points);
  old.dispose();
}

function updateRoute(object, coordinates, elevation) {
  setPoints(object, coordinates.map(point => world([point[0], point[1], elevation])));
  if (object.isLine) object.computeLineDistances();
  object.visible = coordinates.length > 1;
}

function updateRibbon(object, points) {
  const vertices = [];
  const indices = [];
  points.forEach(([x, y], index) => {
    const a = points[Math.max(0, index - 1)];
    const b = points[Math.min(index + 1, points.length - 1)];
    const dx = b[0] - a[0];
    const dy = b[1] - a[1];
    const length = Math.hypot(dx, dy) || 1;
    const halfWidth = (index === 0 ? 0.12 : 0.28) / length;
    vertices.push(x - dy * halfWidth, 0.048, -y - dx * halfWidth,
      x + dy * halfWidth, 0.048, -y + dx * halfWidth);
    if (index) {
      const i = index * 2;
      indices.push(i - 2, i - 1, i, i - 1, i + 1, i);
    }
  });
  object.geometry.dispose();
  object.geometry = new THREE.BufferGeometry();
  object.geometry.setAttribute('position', new THREE.Float32BufferAttribute(vertices, 3));
  object.geometry.setIndex(indices);
  object.visible = points.length > 1;
}

function dotTexture() {
  const canvas = document.createElement('canvas');
  canvas.width = canvas.height = 32;
  const context = canvas.getContext('2d');
  context.fillStyle = '#fff';
  context.beginPath();
  context.arc(16, 16, 11, 0, Math.PI * 2);
  context.fill();
  return new THREE.CanvasTexture(canvas);
}

export function createScene(host, labels, environment, profiles) {
  const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: 'high-performance' });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 1.6));
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 0.97;
  renderer.domElement.setAttribute('aria-label', 'Interactive 3D environment');
  host.append(renderer.domElement);
  const scene = new THREE.Scene();
  const background = scenePalette.background;
  scene.background = new THREE.Color(background);
  const fog = new THREE.Fog(background, 17, 42);
  scene.fog = fog;
  scene.add(new THREE.HemisphereLight('#fafafa', '#929292', 1.75));
  const key = new THREE.DirectionalLight('#fcfcfc', 1.74);
  key.position.set(-3, 10, 5);
  scene.add(key);
  const backdrop = new THREE.Group();
  scene.add(backdrop);
  const { racks, walls, guideGrid } = makeEnvironment(backdrop, environment);
  const chassis = new Map();
  const poseMarker = new THREE.Group();
  const headingShape = new THREE.Shape();
  headingShape.moveTo(0.36, 0);
  headingShape.lineTo(-0.26, 0.24);
  headingShape.lineTo(-0.12, 0);
  headingShape.lineTo(-0.26, -0.24);
  headingShape.closePath();
  const marker = new THREE.Mesh(new THREE.ShapeGeometry(headingShape),
    new THREE.MeshBasicMaterial({ color: '#f5f8fb', toneMapped: false }));
  marker.rotation.x = -Math.PI / 2;
  poseMarker.add(marker);
  scene.add(poseMarker);
  poseMarker.visible = false;
  for (const [id, profile] of Object.entries(profiles)) {
    if (profile.kind !== 'delta-steer') continue;
    const robot = makeRobot(profile.geometry);
    const { tireWidth, wheelbase, rearTrack } = profile.geometry;
    const halfWidth = (rearTrack + tireWidth) / 2 + 0.035;
    const nose = wheelbase + 0.22;
    const footprint = new THREE.LineLoop(new THREE.BufferGeometry().setFromPoints(
      [[-0.29, -halfWidth], [nose, -halfWidth], [nose, halfWidth], [-0.29, halfWidth]]
        .map(([x, z]) => new THREE.Vector3(x, 0.017, z))),
    new THREE.LineBasicMaterial({ color: '#65dfea', transparent: true, opacity: 0.55 }));
    robot.add(footprint);
    robot.visible = false;
    chassis.set(id, robot);
    scene.add(robot);
  }
  let exterior;
  let disposed = false;
  const amr = chassis.get('d3-prototype');
  if (amrExterior && amr) {
    const fallback = amr.children.filter(child => !child.isLineLoop);
    new GLTFLoader().load(amrExterior, ({ scene: asset }) => {
      if (disposed) {
        disposeMeshes(asset);
        return;
      }
      const bin = asset.getObjectByName('AMR100_CargoBin');
      if (bin) bin.visible = false;
      for (const part of fallback) part.visible = false;
      exterior = asset;
      amr.add(exterior);
      if (amr.visible) host.dataset.robotModel = 'amr-100';
    }, undefined, () => {});
  }

  const dot = dotTexture();
  const planned = new THREE.Points(new THREE.BufferGeometry(), new THREE.PointsMaterial({
    color: '#49dfff', map: dot, alphaTest: 0.4, size: 0.17,
  }));
  const routeRibbon = new THREE.Mesh(new THREE.BufferGeometry(), new THREE.MeshBasicMaterial({
    color: scenePalette.route, side: THREE.DoubleSide, transparent: true, opacity: 0.67, depthWrite: false, toneMapped: false,
  }));
  routeRibbon.visible = false;
  routeRibbon.renderOrder = 2;
  const planCenter = route('#d0fcff', false);
  planCenter.renderOrder = 3;
  const local = route('#6ce8fd', false);
  const history = route('#5aa5bd', false);
  const prediction = route('#e7f0fa', true);
  const heading = route('#e7f0fa', false);
  const cloud = new THREE.Points(new THREE.BufferGeometry(), new THREE.PointsMaterial({
    color: scenePalette.lidar, map: dot, alphaTest: 0.4, size: 0.065, transparent: true, opacity: 0.65, toneMapped: false,
  }));
  const mapDepth = new THREE.Points(new THREE.BufferGeometry(), new THREE.PointsMaterial({
    color: '#ffc287', map: dot, alphaTest: 0.4, size: 3.5, sizeAttenuation: false,
    transparent: true, opacity: 0.82, toneMapped: false,
  }));
  const ranged = new THREE.Points(new THREE.BufferGeometry(), new THREE.PointsMaterial({
    color: scenePalette.range, map: dot, alphaTest: 0.4, size: 11, sizeAttenuation: false, fog: false,
  }));
  const grid = new THREE.InstancedMesh(boxGeometry, new THREE.MeshBasicMaterial({ vertexColors: false, transparent: true, opacity: 0.86 }), 4096);
  grid.frustumCulled = false;
  grid.count = 0;
  scene.add(planned, routeRibbon, planCenter, local, history, prediction, heading, cloud, mapDepth, ranged, grid);
  const camera = new THREE.PerspectiveCamera(53, 1, 0.055, 100);
  const controls = new OrbitControls(camera, renderer.domElement);
  controls.enableDamping = true;
  controls.dampingFactor = 0.12;
  controls.maxDistance = 47;
  controls.minDistance = 2.0;
  controls.maxPolarAngle = Math.PI * 0.495;
  let mode = 'follow';
  let frame;
  let selected = '';
  let currentSession;
  let lastPose;
  let renderedOccupancy;
  const tracks = new Map();
  let reference;
  const rangedModels = new THREE.Group();
  const rangedPool = { person: [], forklift: [] };
  scene.add(rangedModels);
  const occupancyColors = { '-1': new THREE.Color('#202d45'), 0: new THREE.Color('#286b78'), 100: new THREE.Color('#c47842') };
  const planMapColors = { '-1': new THREE.Color('#151d26'), 0: new THREE.Color(scenePalette.free), 100: new THREE.Color(scenePalette.occupied) };
  const matrix = new THREE.Matrix4();

  function reset() {
    const center = lastPose ?? new THREE.Vector3(-3.8, 0, 0);
    if (mode === 'occupancy' || mode === 'bird') {
      const map = frame?.occupancy;
      const recorded = hasMap(frame);
      const bounds = environment?.bounds ?? [-10, -10, 10, 10];
      const yaw = map?.yaw ?? 0;
      const halfWidth = (map?.width ?? 0) * (map?.resolution ?? 0) / 2;
      const halfHeight = (map?.height ?? 0) * (map?.resolution ?? 0) / 2;
      const x = recorded ? map.origin[0] + halfWidth * Math.cos(yaw) - halfHeight * Math.sin(yaw) : (bounds[0] + bounds[2]) / 2;
      const z = recorded ? -map.origin[1] - halfWidth * Math.sin(yaw) - halfHeight * Math.cos(yaw) : -(bounds[1] + bounds[3]) / 2;
      controls.target.set(x, 0, z);
      let overhead = recorded ? Math.max(9, 1.45 * Math.max(halfWidth, halfHeight) * 2) : 25;
      if (mode === 'occupancy' && frame?.provenance === 'GAZEBO_DOORWAY') {
        const c = Math.abs(Math.cos(yaw)), s = Math.abs(Math.sin(yaw));
        const vertical = s * halfWidth + c * halfHeight;
        const horizontal = c * halfWidth + s * halfHeight;
        overhead = 1.28 * Math.max(vertical, horizontal / camera.aspect) / Math.tan(THREE.MathUtils.degToRad(camera.fov / 2));
      }
      camera.position.set(x + (mode === 'occupancy' ? 0 : -10.2), overhead, z + (mode === 'occupancy' ? 0.02 : 11.8));
    } else if (mode === 'cloud' || mode === 'debug') {
      controls.target.copy(center).add(new THREE.Vector3(4.2, 0.42, -0.1));
      camera.position.copy(center).add(new THREE.Vector3(-6.4, 7.0, 5.4));
    } else if (['GAZEBO_DOORWAY', 'GAZEBO_SLAM'].includes(frame?.provenance)) {
      controls.target.copy(center).add(new THREE.Vector3(2.0, 0.3, 0));
      camera.position.copy(center).add(new THREE.Vector3(-3.85, 5.5, 2.5));
    } else if (hasRegisteredRoute(frame) && frame.nav.planned.length) {
      const last = world(frame.nav.planned.at(-1));
      const bearing = last.clone().sub(center).setY(0).normalize();
      const side = new THREE.Vector3(-bearing.z, 0, bearing.x);
      controls.target.copy(center).lerp(last, 0.36).setY(0.18);
      camera.position.copy(center).addScaledVector(bearing, -3.0).addScaledVector(side, 1.85).setY(3.6);
    } else {
      controls.target.copy(center).add(new THREE.Vector3(2.5, 0.14, 0));
      camera.position.copy(center).add(new THREE.Vector3(-4.7, 3.8, 0.25));
    }
    controls.update();
  }

  function updateOccupancy(occupancy) {
    if (renderedOccupancy === occupancy) return;
    renderedOccupancy = occupancy;
    const { cells, width, resolution, origin, yaw = 0 } = occupancy;
    const cosine = Math.cos(yaw);
    const sine = Math.sin(yaw);
    const recorded = hasRegisteredRoute(frame) || frame?.provenance === 'GAZEBO_SLAM';
    const cellWidth = resolution * (recorded ? 1 : 0.97);
    const scale = new THREE.Vector3(cellWidth, 0.008, cellWidth);
    const palette = recorded ? planMapColors : occupancyColors;
    grid.count = Math.min(cells.length, 4096);
    for (let i = 0; i < grid.count; i++) {
      const x = (i % width + 0.5) * resolution;
      const y = (Math.floor(i / width) + 0.5) * resolution;
      matrix.makeRotationY(yaw).scale(scale).setPosition(origin[0] + x * cosine - y * sine, 0.021, -origin[1] - x * sine - y * cosine);
      grid.setMatrixAt(i, matrix);
      grid.setColorAt(i, palette[cells[i]]);
    }
    grid.instanceMatrix.needsUpdate = true;
    if (grid.instanceColor) grid.instanceColor.needsUpdate = true;
  }

  function updateMode() {
    const recorded = hasMap(frame);
    scene.fog = mode === 'occupancy' && frame?.provenance === 'GAZEBO_DOORWAY' ? null : fog;
    const followSimulation = !recorded && mode === 'follow';
    backdrop.visible = !recorded;
    racks.visible = mode !== 'occupancy' && mode !== 'cloud' && mode !== 'semantic';
    walls.visible = mode === 'follow';
    guideGrid.visible = mode === 'bird' || mode === 'debug';
    grid.visible = mode === 'occupancy' || recorded;
    cloud.visible = Boolean(frame?.cloud) && !followSimulation && ['follow', 'cloud', 'debug'].includes(mode);
    const plannedPath = frame?.nav.planned.length > 1;
    routeRibbon.visible = plannedPath && (followSimulation || hasRegisteredRoute(frame));
    planned.visible = plannedPath && !routeRibbon.visible;
    local.visible = !followSimulation && frame?.nav.local.length > 1;
    history.visible = !followSimulation && frame?.nav.history.length > 1;
    prediction.visible = !followSimulation && frame?.nav.prediction.length > 1;
    heading.visible = !followSimulation && !recorded && Boolean(frame?.robot.pose);
    mapDepth.visible = Boolean(frame?.mapDepth) && ['follow', 'cloud', 'debug'].includes(mode);
    ranged.visible = Boolean(frame?.crossing?.anchor || (frame?.objects?.items.length && mode !== 'cloud'));
    const showModels = mode === 'follow' || mode === 'bird';
    rangedModels.visible = showModels;
    if (reference) {
      const mapReference = mode === 'occupancy' && frame?.provenance === 'GAZEBO_DOORWAY';
      const inRoute = actorInRoute(frame);
      reference.visible = Boolean((mapReference || showModels) && frame?.robot.pose && frame.actor);
      reference.userData.rig.body.visible = showModels;
      reference.userData.rig.marker.visible = mapReference || inRoute;
      reference.userData.rig.marker.material.color.set(inRoute ? scenePalette.hazard : scenePalette.person);
    }
    for (const { mesh } of tracks.values()) {
      mesh.visible = mode !== 'cloud';
      mesh.userData.model.visible = !['occupancy', 'debug', 'semantic'].includes(mode);
      mesh.userData.border.visible = !followSimulation;
    }
    if (grid.visible && frame) updateOccupancy(frame.occupancy);
  }

  function removeTrack(id) {
    const { mesh, tag } = tracks.get(id);
    scene.remove(mesh);
    mesh.userData.geometry.dispose();
    mesh.userData.material.dispose();
    mesh.traverse(child => {
      if (child.geometry && child.geometry !== boxGeometry && child !== mesh.userData.border) child.geometry.dispose();
      if (child.isMesh && !Object.values(materials).includes(child.material)) child.material.dispose();
    });
    tag.remove();
    tracks.delete(id);
  }

  function update(snapshot) {
    frame = snapshot;
    const { pose, steering } = frame.robot;
    const recorded = hasMap(frame);
    const registeredRoute = hasRegisteredRoute(frame);
    const position = pose && world([pose.x, pose.y, 0]);
    if (currentSession !== frame.session || (position && !lastPose)) {
      currentSession = frame.session;
      for (const id of tracks.keys()) removeTrack(id);
      lastPose = position;
      reset();
    } else if (position && lastPose && (mode === 'follow' || mode === 'semantic')) {
      const delta = position.clone().sub(lastPose);
      controls.target.add(delta);
      camera.position.add(delta);
    }
    const robot = chassis.get(frame.robot.modelId);
    for (const model of chassis.values()) model.visible = Boolean(position) && model === robot;
    poseMarker.visible = Boolean(position) && !robot;
    host.dataset.robotModel = position ? (robot ? (robot === amr && exterior ? 'amr-100' : 'profile') : 'pose-marker') : 'unavailable';
    if (position) {
      lastPose = position;
      poseMarker.position.copy(position).setY(0.12);
      poseMarker.rotation.y = pose.yaw;
      if (robot) {
        robot.position.copy(position);
        robot.rotation.y = pose.yaw;
        robot.userData.steering.rotation.y = steering ?? 0;
      }
    }
    updateRoute(planned, registeredRoute ? [] : frame.nav.planned, 0.042);
    updateRibbon(routeRibbon, frame.nav.planned);
    if (registeredRoute) {
      updateRoute(planCenter, frame.nav.planned, 0.059);
    } else {
      planCenter.visible = false;
    }
    updateRoute(local, frame.nav.local, 0.025);
    updateRoute(history, frame.nav.history, 0.028);
    updateRoute(prediction, frame.nav.prediction, 0.061);
    updateRoute(heading, pose && !recorded ? [
      [pose.x, pose.y, 0], [pose.x + Math.cos(pose.yaw) * 0.98, pose.y + Math.sin(pose.yaw) * 0.98, 0],
    ] : [], 0.045);
    const replay = ['GAZEBO_DOORWAY', 'GAZEBO_SLAM'].includes(frame.provenance);
    cloud.material.size = replay ? 0.095 : 0.065;
    cloud.material.opacity = replay ? 0.91 : 0.65;
    setPoints(cloud, (frame.cloud?.points ?? []).map(world));
    setPoints(mapDepth, (frame.mapDepth?.points ?? []).map(world));
    const actor = frame.provenance === 'GAZEBO_DOORWAY' && pose && frame.actor;
    if (actor) {
      if (!reference) {
        reference = makeObjectMesh('person');
        scene.add(reference);
      }
      reference.position.copy(world([...actor.position, 0]));
      reference.rotation.y = -Math.PI;
    }
    const objects = frame.provenance === 'ROS_STREAM' ? rangedSceneObjects(frame) ?? [] : [];
    for (const kind of Object.keys(rangedPool)) {
      const pool = rangedPool[kind];
      const matches = objects.filter(object => object.kind === kind);
      for (const shape of pool) shape.visible = false;
      matches.forEach(({ position: [x, y] }, index) => {
        if (!pool[index]) {
          pool[index] = makeObjectMesh(kind);
          pool[index].rotation.y = -Math.PI / 2;
          rangedModels.add(pool[index]);
        }
        pool[index].visible = true;
        pool[index].position.copy(world([x, y, 0]));
      });
    }
    const target = frame.crossing?.anchor;
    ranged.material.size = target ? 16 : 11;
    setPoints(ranged, target ? [world(target.position)]
      : objects.map(({ position: [x, y] }) => world([x, y, 0.08])));
    const seen = new Set();
    for (const track of frame.tracks) {
      seen.add(track.id);
      if (tracks.has(track.id) && tracks.get(track.id).mesh.userData.label !== track.label) removeTrack(track.id);
      if (!tracks.has(track.id)) {
        const mesh = makeTrack(track);
        const tag = document.createElement('span');
        tag.className = 'scene-label';
        labels.append(tag);
        scene.add(mesh);
        tracks.set(track.id, { mesh, tag });
      }
      const item = tracks.get(track.id);
      item.mesh.position.copy(world(track.position));
      const [vx, vy] = track.velocity;
      const moving = Math.hypot(vx, vy) > 0.12;
      if (moving && item.mesh.userData.rig) item.mesh.rotation.y = Math.atan2(vy, vx);
      if (item.mesh.userData.rig) stridePerson(item.mesh.userData.rig, moving && track.status === 'observed'
        ? Math.sin(frame.stampMs / 155) : 0);
      item.mesh.userData.material.opacity = track.status === 'observed' ? 0.82 : 0.29;
      item.track = track;
      item.tag.dataset.kind = track.label.toLowerCase();
      item.tag.dataset.status = track.status;
    }
    for (const id of tracks.keys()) if (!seen.has(id)) removeTrack(id);
    updateMode();
    host.dataset.personModels = String(
      [...tracks.values()].filter(({ mesh }) => mesh.visible && mesh.userData.model.visible && mesh.userData.rig).length
      + Number(Boolean(reference?.visible && reference.userData.rig.body.visible))
      + (rangedModels.visible ? rangedPool.person.filter(model => model.visible).length : 0)
    );
    host.dataset.forkliftModels = String(
      [...tracks.values()].filter(({ mesh }) => mesh.visible && mesh.userData.model.visible && mesh.userData.label === 'Forklift').length
      + (rangedModels.visible ? rangedPool.forklift.filter(model => model.visible).length : 0)
    );
  }

  function resize() {
    const width = host.clientWidth;
    const height = host.clientHeight;
    if (!width || !height) return;
    renderer.setSize(width, height, false);
    const changed = camera.aspect !== width / height;
    camera.aspect = width / height;
    camera.updateProjectionMatrix();
    if (changed && mode === 'occupancy' && frame?.provenance === 'GAZEBO_DOORWAY') reset();
  }
  const observer = new ResizeObserver(resize);
  observer.observe(host);
  reset();
  resize();
  let lastRender = 0;
  let animation;
  function render(timestamp) {
    animation = requestAnimationFrame(render);
    if (timestamp - lastRender < 28) return;
    lastRender = timestamp;
    controls.update();
    renderer.render(scene, camera);
    for (const [id, { tag, mesh, track }] of tracks) {
      const position = mesh.position.clone();
      position.y += track.size[2] + 0.22;
      position.project(camera);
      tag.hidden = !mesh.visible || position.z > 1 || position.z < -1 || Math.abs(position.x) > 0.93 || Math.abs(position.y) > 0.91
        || (position.y < -0.70 && id !== selected) || (mode === 'follow' && track.label === 'Unknown' && id !== selected);
      const label = mode === 'follow' && id !== selected ? track.label : `${track.label} · ${id}`;
      if (tag.textContent !== label) tag.textContent = label;
      tag.style.left = `${(position.x + 1) * 50}%`;
      tag.style.top = `${(1 - position.y) * 50}%`;
      tag.dataset.selected = String(id === selected);
    }
  }
  animation = requestAnimationFrame(render);

  return {
    update,
    setMode(next) { if (next !== mode) { mode = next; updateMode(); reset(); } },
    select(id) { selected = id; },
    reset,
    zoom(scale) {
      const direction = camera.position.clone().sub(controls.target);
      direction.setLength(THREE.MathUtils.clamp(direction.length() * scale, controls.minDistance, controls.maxDistance));
      camera.position.copy(controls.target).add(direction);
      controls.update();
    },
    dispose() {
      disposed = true;
      cancelAnimationFrame(animation);
      observer.disconnect();
      controls.dispose();
      for (const id of tracks.keys()) removeTrack(id);
      disposeMeshes(scene);
      dot.dispose();
      renderer.dispose();
      renderer.domElement.remove();
    },
  };
}

function disposeMeshes(root) {
  const geometries = new Set(), surfaces = new Set();
  root.traverse(object => {
    if (object.geometry && object.geometry !== boxGeometry && object.geometry !== wheelGeometry) geometries.add(object.geometry);
    for (const surface of [].concat(object.material ?? [])) {
      if (!Object.values(materials).includes(surface)) surfaces.add(surface);
    }
    if (object.isInstancedMesh) object.dispose();
  });
  for (const geometry of geometries) geometry.dispose();
  for (const surface of surfaces) surface.dispose();
}
