export const routeHalfWidthM = 0.62;

export function driveDisplayRoute(points) {
  // The AMR 100 exterior extends 0.903 m forward from the replay pose.
  let remaining = 0.98;
  for (let index = 1; index < points.length; index++) {
    const from = points[index - 1], to = points[index];
    const length = Math.hypot(to[0] - from[0], to[1] - from[1]);
    if (length > remaining) {
      const start = from.map((value, axis) => value + (to[axis] - value) * remaining / length);
      return [start, ...points.slice(index)];
    }
    remaining -= length;
  }
  return [];
}

export function actorInRoute(frame) {
  const actor = frame?.actor?.position;
  const route = frame?.nav?.planned ?? [];
  if (!actor) return false;
  return route.slice(1).some(([x, y], index) => {
    const [startX, startY] = route[index];
    const dx = x - startX, dy = y - startY;
    const distanceSquared = dx * dx + dy * dy;
    if (distanceSquared <= 1e-8) return false;
    const fraction = Math.max(0, Math.min(1, ((actor[0] - startX) * dx + (actor[1] - startY) * dy) / distanceSquared));
    return Math.hypot(actor[0] - startX - fraction * dx, actor[1] - startY - fraction * dy) <= routeHalfWidthM;
  });
}
