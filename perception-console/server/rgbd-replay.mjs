import { readFile } from 'node:fs/promises';

const point = value => Array.isArray(value) && value.length === 3 &&
  value.every(Number.isFinite) && value[2] > 0;

export async function loadRgbdReplay(path) {
  if (!path) return null;
  const recording = JSON.parse(await readFile(path, 'utf8'));
  const { source, clock, frames, width, height } = recording;
  if (source !== 'THUDPP_CAPTURE_2' || clock !== 'FRAME_INDEX' ||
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
    previousIndex = index;
    previousTime = stampMs;
  }
  return { source, clock, width, height, frames, durationMs: previousTime };
}
