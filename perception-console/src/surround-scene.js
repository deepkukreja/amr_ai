import { actorInRoute, driveDisplayRoute, routeHalfWidthM } from './surround-replay.js';
import { driveGround, drivePalette, driveRouteHalfWidthM, trafficSite } from './surround-objects.js';

function polygon(context, points, fill, outline) {
  context.beginPath();
  context.moveTo(...points[0]);
  for (const point of points.slice(1)) context.lineTo(...point);
  context.closePath();
  if (fill) { context.fillStyle = fill; context.fill(); }
  if (outline) { context.strokeStyle = outline; context.lineWidth = 1.5; context.stroke(); }
}

function line(context, points, color, width) {
  context.beginPath();
  context.moveTo(...points[0]);
  for (const point of points.slice(1)) context.lineTo(...point);
  context.strokeStyle = color;
  context.lineWidth = width;
  context.stroke();
}

function disk(context, x, y, rx, ry, color, outline) {
  context.beginPath();
  context.ellipse(x, y, rx, ry, 0, 0, Math.PI * 2);
  context.fillStyle = color;
  context.fill();
  if (outline) { context.strokeStyle = outline; context.lineWidth = 1.5; context.stroke(); }
}

function paintMap(context, occupancy, project) {
  if (!occupancy) return;
  const { width, resolution, origin, yaw = 0, cells } = occupancy;
  const cos = Math.cos(yaw), sin = Math.sin(yaw);
  const point = (column, row) => project(
    origin[0] + resolution * (column * cos - row * sin),
    origin[1] + resolution * (column * sin + row * cos),
  );
  for (const [occupancyValue, color] of [[0, drivePalette.free], [100, drivePalette.occupied]]) {
    context.beginPath();
    cells.forEach((value, index) => {
      if (value !== occupancyValue) return;
      const x = index % width, y = Math.floor(index / width);
      context.moveTo(...point(x, y));
      context.lineTo(...point(x + 1, y));
      context.lineTo(...point(x + 1, y + 1));
      context.lineTo(...point(x, y + 1));
      context.closePath();
    });
    context.fillStyle = color;
    context.fill();
  }
}

function paintCampus(context, project) {
  const { road, serviceLane, walkway, crossingX, crossingHalfWidth, junction } = trafficSite;
  const band = (from, to, [left, right], color) => polygon(context, [
    project(from, left), project(to, left), project(to, right), project(from, right),
  ], color);
  band(-10, junction[0], road, drivePalette.asphalt);
  band(-10, junction[0], serviceLane, drivePalette.free);
  band(-10, junction[0], walkway, drivePalette.verge);
  band(...junction, [-13, 14], drivePalette.asphalt);
  for (let side = -3.62; side < 0.30; side += 0.42) {
    band(crossingX - crossingHalfWidth, crossingX + crossingHalfWidth, [side, side + 0.24], drivePalette.crossing);
  }
}

function paintRobot(context, point, scale, drive) {
  disk(context, ...point(0, 0), scale * 0.31, scale * 0.21, '#162934');
  polygon(context, [point(0.34, 0, 0.08), point(-0.18, 0.22, 0.08), point(-0.18, -0.22, 0.08)],
    drive ? '#c77138' : '#8fc4e1', drive ? '#fafafa' : '#daebf5');
}

function paintActor(context, actor, project, scale, crossing, drive = false) {
  const [x, y] = actor.position;
  const at = (side, height) => project(x, y + side, height);
  const gait = actor.moving ? Math.sin(y * 7.8) * 0.14 : 0;
  const outline = drive ? (crossing ? '#985021' : '#3e535f') : crossing ? '#f8bd77' : '#bfdae8';
  const torso = drivePalette.person;
  const [groundX, groundY] = at(0, 0);
  disk(context, groundX, groundY, scale * 0.37, scale * 0.20, '#17232cc0', outline);
  context.lineCap = 'round';
  context.lineJoin = 'round';
  const limb = Math.max(2, scale * 0.12);
  line(context, [at(-0.085, 0.75), at(-0.13 + gait / 2, 0.39), at(-0.185 + gait, 0.08)], '#809ba9', limb);
  line(context, [at(0.085, 0.75), at(0.14 - gait / 2, 0.39), at(0.195 - gait, 0.08)], '#9cb1bc', limb);
  line(context, [at(-0.14, 1.19), at(-0.23, 0.96), at(-0.23, 0.80)], torso, limb * 0.74);
  line(context, [at(0.14, 1.19), at(0.23, 0.93), at(0.225, 0.79)], torso, limb * 0.74);
  line(context, [at(0, 0.79), at(0, 1.18)], torso, limb * 2.4);
  disk(context, ...at(0, 1.46), scale * 0.098, scale * 0.104, outline);
}

function paintRoute(context, route, project, scale) {
  context.beginPath();
  route.slice(1).forEach(([x, y], index) => {
    const [startX, startY] = route[index];
    const dx = x - startX, dy = y - startY;
    const length = Math.hypot(dx, dy);
    if (length < 0.001) return;
    const offsetX = -dy * routeHalfWidthM / length, offsetY = dx * routeHalfWidthM / length;
    context.moveTo(...project(startX + offsetX, startY + offsetY));
    context.lineTo(...project(x + offsetX, y + offsetY));
    context.lineTo(...project(x - offsetX, y - offsetY));
    context.lineTo(...project(startX - offsetX, startY - offsetY));
    context.closePath();
  });
  context.fillStyle = `${drivePalette.route}37`;
  context.fill();
  context.lineCap = 'round';
  context.lineJoin = 'round';
  line(context, route.map(([x, y]) => project(x, y)), drivePalette.route, Math.max(1.5, scale * 0.036));
}

export function paintSurround(canvas, frame, showReturns) {
  const width = canvas.clientWidth, height = canvas.clientHeight;
  const pixelRatio = Math.min(2, window.devicePixelRatio || 1);
  if (!width || !height) return;
  if (canvas.width !== Math.round(width * pixelRatio) || canvas.height !== Math.round(height * pixelRatio)) {
    canvas.width = Math.round(width * pixelRatio);
    canvas.height = Math.round(height * pixelRatio);
  }
  const context = canvas.getContext('2d');
  context.setTransform(pixelRatio, 0, 0, pixelRatio, 0, 0);
  const fixture = frame.provenance === 'TRAFFIC_FIXTURE';
  const drive = fixture && frame.presentation === 'drive';
  context.fillStyle = drivePalette.background;
  context.fillRect(0, 0, width, height);
  const pose = frame?.pose;
  if (!pose) return;
  const scale = drive ? Math.min(width / 11, height / 9.3) : Math.min(width / 10, height / 6.9);
  const cosine = Math.cos(pose.yaw), sine = Math.sin(pose.yaw);
  const screen = (ahead, side, z = 0) => [width * 0.5 + side * scale, height * 0.73 - (ahead * 0.62 + z * 0.88) * scale];
  const project = (x, y, z = 0) => {
    const dx = x - pose.x, dy = y - pose.y;
    return screen(dx * cosine + dy * sine, dx * sine - dy * cosine, z);
  };
  canvas.dataset.environment = drive ? 'drive' : fixture ? 'campus' : frame.occupancy ? 'map' : 'unavailable';
  if (drive) {
    for (const { ahead: [start, end], side: [left, right], surface } of driveGround) {
      polygon(context, [project(start, left), project(end, left), project(end, right), project(start, right)],
        drivePalette[surface]);
    }
  } else if (fixture) paintCampus(context, project);
  else paintMap(context, frame.occupancy, project);

  const path = frame.nav?.planned ?? [];
  const route = drive ? driveDisplayRoute(path) : path;
  if (route.length > 1) {
    if (drive) line(context, route.map(([x, y]) => project(x, y)), drivePalette.route, scale * driveRouteHalfWidthM * 2);
    else paintRoute(context, route, project, scale);
  }
  if (showReturns && frame.cloud) {
    const size = Math.max(1.15, scale / 44);
    context.fillStyle = '#a0dce0a0';
    for (const point of frame.cloud.points) {
      const [x, y] = project(...point);
      context.fillRect(x, y, size, size);
    }
  }
  if (frame.actor) paintActor(context, frame.actor, project, scale, actorInRoute(frame));
  for (const { kind, category, label, position, yaw = 0, footprintM, moving } of frame.sceneObjects ?? []) {
    if (fixture && kind === 'person') {
      paintActor(context, { position, moving }, project, scale, frame.pedestrianCrossing, drive);
      continue;
    }
    if (kind === 'animal' && footprintM) {
      const [width, length] = footprintM;
      const outline = Array.from({ length: 28 }, (_, index) => {
        const angle = index * Math.PI / 14;
        const along = Math.cos(angle) * length / 2, sideways = Math.sin(angle) * width / 2;
        return project(position[0] + along * Math.cos(yaw) - sideways * Math.sin(yaw),
          position[1] + along * Math.sin(yaw) + sideways * Math.cos(yaw));
      });
      polygon(context, outline, null, drivePalette.person);
    }
    const [x, y] = project(position[0], position[1], kind === 'unknown' ? position[2] : 0);
    const obstacle = ['person', 'cone'].includes(kind);
    const twoWheeler = category === 'two-wheeler';
    const color = kind === 'unknown' ? drivePalette.range
      : kind === 'animal' ? drivePalette.person : twoWheeler ? '#96c4da' : obstacle ? '#f5b37a' : '#bfdae8';
    disk(context, x, y, 5, 5, color);
    context.font = '12px sans-serif';
    context.textAlign = 'center';
    context.fillStyle = '#f5f7f7';
    context.fillText(twoWheeler ? 'Two-wheeler' : label, x, y - 9);
  }
  paintRobot(context, screen, scale, drive);
}
