import { replayFrameIndex } from './replay-frame.js';

export const routeHalfWidthM = 0.62;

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

export function surroundFrameAt(recording, cursor) {
  const index = replayFrameIndex(recording, cursor);
  const frame = recording.frames[index];
  const next = recording.frames[index + 1];
  const gap = next && next.stampMs - frame.stampMs;
  if (!next || gap <= 0 || gap > 300 || cursor < frame.stampMs) return frame;
  const fraction = (cursor - frame.stampMs) / gap;
  const mix = (from, to) => from + (to - from) * fraction;
  const pose = frame.pose && next.pose ? {
    ...frame.pose, x: mix(frame.pose.x, next.pose.x), y: mix(frame.pose.y, next.pose.y),
    yaw: frame.pose.yaw + Math.atan2(Math.sin(next.pose.yaw - frame.pose.yaw), Math.cos(next.pose.yaw - frame.pose.yaw)) * fraction,
  } : frame.pose;
  const actor = frame.actor && next.actor ? {
    position: frame.actor.position.map((value, axis) => mix(value, next.actor.position[axis])),
    moving: Math.hypot(...frame.actor.position.map((value, axis) => next.actor.position[axis] - value)) > 0.025,
  } : frame.actor;
  return { ...frame, pose, actor };
}
