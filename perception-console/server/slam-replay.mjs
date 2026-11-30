import { open } from 'node:fs/promises';
import { acceptWorld } from './ros-stream.mjs';

export const movingSlam = { id: 'moving-slam', label: 'Moving SLAM replay', replayOnly: true, synchronized: true };
const maxBytes = 32 * 1024 * 1024;
const maxFrames = 180;
const maxSkewMs = 100;

export function slamRecording(capture) {
  const samples = capture?.frames;
  if (capture?.version !== 1 || !Array.isArray(samples) || samples.length < 2 || samples.length > maxFrames) {
    throw new Error('Invalid moving SLAM capture');
  }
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
    if (frames.length && Boolean(mapDepth) !== Boolean(frames.at(-1).mapDepth)) {
      events.push({ code: `MAP_DEPTH_${frame.sequence}`, stampMs,
        label: mapDepth ? 'Depth alignment restored' : 'Depth alignment unavailable' });
    }
    frames.push({ ...frame, provenance: 'GAZEBO_SLAM', scenario: movingSlam.id,
      sourceStampMs: frame.stampMs, stampMs, mapRevision, pose, camera, depth, cloud, mapDepth,
      robot: { ...frame.robot, pose, localization: { status: pose ? 'Recorded SLAM transform' : 'unavailable' } },
    });
    previous = frame;
  }
  return { version: 1, scenario: movingSlam.id, sourceMode: 'GAZEBO_SLAM',
    durationMs: frames.at(-1).stampMs, frames, events };
}

export async function loadSlamRecording(path) {
  if (!path) return null;
  const file = await open(path, 'r');
  try {
    const info = await file.stat();
    if (!info.isFile() || info.size > maxBytes) throw new Error('Moving SLAM capture is too large');
    return slamRecording(JSON.parse(await file.readFile('utf8')));
  } finally {
    await file.close();
  }
}
