import { readFile } from 'node:fs/promises';

const point = value => Array.isArray(value) && value.length === 3 &&
  value.every(Number.isFinite) && value[2] > 0;

function validPose(pose, index) {
  if (pose === null) return true;
  if (pose?.index !== index || !Array.isArray(pose.matrix) || pose.matrix.length !== 12 ||
    !pose.matrix.every(Number.isFinite)) return false;
  const [a, b, c, , d, e, f, , g, h, i] = pose.matrix;
  const near = (value, expected) => Math.abs(value - expected) < 1e-5;
  return near(a*a + b*b + c*c, 1) && near(d*d + e*e + f*f, 1) && near(g*g + h*h + i*i, 1) &&
    near(a*d + b*e + c*f, 0) && near(a*g + b*h + c*i, 0) && near(d*g + e*h + f*i, 0) &&
    near(a*(e*i - f*h) - b*(d*i - f*g) + c*(d*h - e*g), 1);
}

function siteContext(value, space, frameCount) {
  if (space !== 'DATASET_WORLD' || value?.method !== 'REPEATED_RGBD' ||
    !Number.isFinite(value.voxelM) || value.voxelM <= 0 || value.voxelM > 0.5 ||
    !Number.isInteger(value.sampledFrames) || value.sampledFrames < 3 || value.sampledFrames > frameCount ||
    !Array.isArray(value.points) || !value.points.length || value.points.length > 24000 ||
    !value.points.every(point => Array.isArray(point) && point.length === 6 &&
      point.slice(0, 3).every(coordinate => Number.isFinite(coordinate) && Math.abs(coordinate) <= 1000) &&
      point.slice(3).every(channel => Number.isInteger(channel) && channel >= 0 && channel <= 255))) return null;
  return { method: value.method, voxelM: value.voxelM, sampledFrames: value.sampledFrames, points: value.points };
}

export async function loadRgbdReplay(path) {
  if (!path) return null;
  const recording = JSON.parse(await readFile(path, 'utf8'));
  const { source, clock, frames, width, height, space = 'OPTICAL' } = recording;
  if (source !== 'THUDPP_CAPTURE_2' || clock !== 'FRAME_INDEX' ||
    !['OPTICAL', 'DATASET_WORLD'].includes(space) ||
    width !== 960 || height !== 540 || !Array.isArray(frames) || !frames.length) {
    throw new Error('Incompatible RGB-D replay');
  }
  let previousIndex = -1;
  let previousTime = -1;
  for (const frame of frames) {
    const { index, stampMs, image, boxes, depth, ranges } = frame;
    const validBox = ({ xyxy, score }) => Array.isArray(xyxy) && xyxy.length === 4 &&
      xyxy.every(Number.isFinite) && xyxy[0] >= 0 && xyxy[1] >= 0 && xyxy[2] <= width &&
      xyxy[3] <= height && xyxy[0] < xyxy[2] && xyxy[1] < xyxy[3] &&
      Number.isFinite(score) && score >= 0 && score <= 1;
    if (!Number.isInteger(index) || index <= previousIndex ||
      !Number.isInteger(stampMs) || stampMs <= previousTime ||
      (previousTime === -1 && stampMs !== 0) ||
      typeof image !== 'string' || !/^data:image\/jpeg;base64,[A-Za-z0-9+/]+=*$/.test(image) ||
      !Array.isArray(boxes) || !boxes.every(validBox) ||
      (depth !== null && (!Array.isArray(depth) || !depth.length || !depth.every(point))) ||
      !Array.isArray(ranges) || !ranges.every(point) || ranges.length > boxes.length ||
      (depth === null && ranges.length)) {
      throw new Error(`Invalid RGB-D frame ${index}`);
    }
    if (space === 'DATASET_WORLD' && !validPose(frame.pose, index)) {
      throw new Error(`Invalid or mismatched camera pose at RGB-D frame ${index}`);
    }
    if (frame.fault !== undefined && !(
      (frame.fault === 'DEPTH' && frame.depth === null) ||
      (frame.fault === 'POSE' && frame.pose === null)
    )) {
      throw new Error(`Inconsistent RGB-D dropout at frame ${index}`);
    }
    previousIndex = index;
    previousTime = stampMs;
  }
  return { source, clock, space, width, height, frames, durationMs: previousTime,
    siteContext: siteContext(recording.siteContext, space, frames.length) };
}
