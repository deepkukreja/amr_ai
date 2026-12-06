import { createHash } from 'node:crypto';
import { open } from 'node:fs/promises';
import { acceptWorld } from './ros-stream.mjs';

export const movingSlam = { id: 'moving-slam', label: 'Moving SLAM replay', replayOnly: true, synchronized: true };
export const crossingSlam = { ...movingSlam, id: 'crossing-slam', label: 'Crossing target replay', crossing: true };
const maxBytes = 32 * 1024 * 1024;
const maxFrames = 180;
const maxSkewMs = 100;

function acceptCrossing(value, camera, depth, pose, frame) {
  if (!camera || value?.stampMs !== camera.stampMs || !Array.isArray(value.box) || value.box.length !== 4
    || !value.box.every(coordinate => Number.isFinite(coordinate) && coordinate >= 0 && coordinate <= 1)
    || value.box[0] >= value.box[2] || value.box[1] >= value.box[3]) return null;
  const anchor = value.anchor;
  const registered = pose && depth && anchor?.stampMs === camera.stampMs && anchor.frame === frame
    && anchor.sourceFrame === depth.frame && Number.isFinite(anchor.rangeM) && anchor.rangeM > 0 && anchor.rangeM <= 30
    && Array.isArray(anchor.position) && anchor.position.length === 3 && anchor.position.every(Number.isFinite);
  return { box: value.box, stampMs: value.stampMs, anchor: registered ? anchor : null };
}

export function slamRecording(capture, source = movingSlam) {
  const samples = capture?.frames;
  if (capture?.version !== 1 || !Array.isArray(samples) || samples.length < 2 || samples.length > maxFrames) {
    throw new Error('Invalid moving SLAM capture');
  }
  if (source.crossing && capture.crossingMask !== 'GAZEBO_JACKET') throw new Error('Invalid crossing mask provenance');
  let previous;
  let mapRevision = 0;
  let map = '';
  const first = samples[0];
  const frames = [];
  const events = [];
  for (const sample of samples) {
    const frame = acceptWorld(sample);
    if (!frame || frame.source !== 'ROS_MONITOR' || frame.mode !== 'SIMULATION' || frame.clock !== 'ROS_SIM'
      || frame.frame !== first.frame || frame.site !== first.site || frame.session !== first.session
      || (previous && (frame.stampMs <= previous.stampMs || frame.sequence <= previous.sequence))) {
      throw new Error('Moving SLAM capture changed source, clock, frame or order');
    }
    const grid = JSON.stringify(frame.occupancy);
    if (grid !== map) {
      mapRevision += 1;
      map = grid;
    }
    const exact = layer => layer?.stampMs === frame.stampMs ? layer : null;
    const stampMs = frame.stampMs - first.stampMs;
    const pose = exact(frame.pose);
    const camera = exact(frame.camera);
    const depth = exact(frame.depth);
    const cloud = frame.cloud?.points.length && frame.stampMs - frame.cloud.stampMs <= maxSkewMs ? frame.cloud : null;
    const mapDepth = exact(frame.mapDepth) && camera && depth && cloud ? frame.mapDepth : null;
    const crossing = source.crossing ? acceptCrossing(frame.crossing, camera, depth, pose, frame.frame) : null;
    if (frames.length && Boolean(mapDepth) !== Boolean(frames.at(-1).mapDepth)) {
      events.push({ code: `MAP_DEPTH_${frame.sequence}`, stampMs,
        label: mapDepth ? 'Depth alignment restored' : 'Depth alignment unavailable' });
    }
    if (source.crossing && frames.length && Boolean(crossing?.anchor) !== Boolean(frames.at(-1).crossing?.anchor)) {
      events.push({ code: `CROSSING_${frame.sequence}`, stampMs,
        label: crossing?.anchor ? 'Crossing anchor available' : 'Crossing anchor unavailable' });
    }
    frames.push({ ...frame, provenance: 'GAZEBO_SLAM', scenario: source.id,
      sourceStampMs: frame.stampMs, stampMs, mapRevision, pose, camera, depth, cloud, mapDepth, crossing,
      robot: { ...frame.robot, pose, localization: { status: pose ? 'Recorded SLAM transform' : 'unavailable' } },
    });
    previous = frame;
  }
  return { version: 1, scenario: source.id, sourceMode: 'GAZEBO_SLAM',
    durationMs: frames.at(-1).stampMs, frames, events };
}

export async function loadSlamRecording(path, source) {
  if (!path) return null;
  const file = await open(path, 'r');
  try {
    const info = await file.stat();
    if (!info.isFile() || info.size > maxBytes) throw new Error('Moving SLAM capture is too large');
    const bytes = await file.readFile();
    return {
      ...slamRecording(JSON.parse(bytes), source),
      captureSha256: createHash('sha256').update(bytes).digest('hex'),
    };
  } finally {
    await file.close();
  }
}
