import { open } from 'node:fs/promises';
import { dirname, join } from 'node:path';
import { acceptWorld } from './ros-stream.mjs';

export const doorwayReplay = { id: 'doorway-replay', label: 'Doorway crossing', replayOnly: true, synchronized: true };
const maxCaptureBytes = 24 * 1024 * 1024;
const maxSkewMs = 100;
const referenceSkewMs = 45;

function referenceSamples(fixture) {
  const poses = fixture?.poses;
  const point = value => Array.isArray(value) && value.length === 2 && value.every(Number.isFinite);
  if (!Array.isArray(poses) || poses.length < 2 || poses.length > 5000 ||
    !poses.every((row, index) => Number.isFinite(row?.stampMs) && point(row.rig) && point(row.crossing) &&
      (!index || row.stampMs > poses[index - 1].stampMs))) return [];
  return poses;
}

export function doorwayRecording(capture, fixture) {
  const { version, mapRevision, frames: samples } = capture ?? {};
  if (version !== 1 || typeof mapRevision !== 'string' || !mapRevision.trim()
    || !Array.isArray(samples) || samples.length < 2 || samples.length > 240) {
    throw new Error('Invalid doorway capture');
  }
  const first = samples[0];
  const map = JSON.stringify(first?.occupancy);
  let previousStamp = -1;
  let previousSequence = -1;
  const references = first?.frame === 'map' ? referenceSamples(fixture) : [];
  let referenceIndex = 0;
  const frames = samples.map(sample => {
    const frame = acceptWorld(sample);
    if (!frame || frame.mode !== 'SIMULATION' || frame.clock !== 'ROS_SIM' || frame.source !== 'ROS_SENSOR_FIXTURE'
      || frame.session !== first.session || frame.frame !== first.frame || frame.site !== first.site
      || frame.stampMs <= previousStamp || frame.sequence <= previousSequence || JSON.stringify(frame.occupancy) !== map) {
      throw new Error('Doorway capture changed source, clock, map or order');
    }
    previousStamp = frame.stampMs;
    previousSequence = frame.sequence;
    const near = layer => layer && frame.stampMs - layer.stampMs <= maxSkewMs ? layer : null;
    const pose = near(frame.pose);
    const camera = near(frame.camera);
    const cloud = near(frame.cloud);
    const plan = near(frame.plan);
    while (references[referenceIndex + 1] && Math.abs(references[referenceIndex + 1].stampMs - frame.stampMs) <
      Math.abs(references[referenceIndex].stampMs - frame.stampMs)) referenceIndex++;
    const reference = references[referenceIndex];
    const actor = pose && reference && Math.abs(reference.stampMs - frame.stampMs) <= referenceSkewMs &&
      Math.hypot(pose.x - reference.rig[0], pose.y - reference.rig[1]) <= 0.06
      ? { position: reference.crossing } : null;
    const registeredCamera = camera && camera.planStampMs !== plan?.stampMs
      ? { ...camera, overlay: 'unavailable', segments: [] } : camera;
    return {
      ...frame, provenance: 'GAZEBO_DOORWAY', scenario: doorwayReplay.id,
      stampMs: frame.stampMs - first.stampMs, sourceStampMs: frame.stampMs, mapRevision, occupancy: first.occupancy,
      pose, camera: registeredCamera, cloud, plan, actor, depth: null, objects: null,
      robot: { ...frame.robot, pose, localization: { status: pose ? 'Gazebo rig pose' : 'unavailable' } },
      nav: { ...frame.nav, state: plan ? 'Scripted route' : 'Route unavailable', planned: plan?.points ?? [] },
    };
  });
  const events = [];
  for (const [index, frame] of frames.entries()) {
    if (index === 0 || Boolean(frame.camera) === Boolean(frames[index - 1].camera)) continue;
    events.push({ code: `CAMERA_${index}`, stampMs: frame.stampMs,
      label: frame.camera ? 'Camera restored' : 'Camera unavailable' });
  }
  return { version: 1, scenario: doorwayReplay.id, durationMs: frames.at(-1).stampMs,
    sourceMode: 'GAZEBO_DOORWAY', intervalMs: 200, frames, events };
}

export async function loadDoorwayRecording(path) {
  if (!path) return null;
  const [capture, fixture] = await Promise.all([
    readCapture(path, maxCaptureBytes),
    readCapture(join(dirname(path), 'fixture-truth.json'), 1024 * 1024).catch(error => {
      if (error.code !== 'ENOENT') console.warn('Doorway actor reference unavailable:', error.message);
      return null;
    }),
  ]);
  return doorwayRecording(capture, fixture);
}

async function readCapture(path, maxBytes) {
  const file = await open(path, 'r');
  try {
    const info = await file.stat();
    if (!info.isFile() || info.size > maxBytes) throw new Error('Doorway capture is too large');
    return JSON.parse(await file.readFile('utf8'));
  } finally {
    await file.close();
  }
}
