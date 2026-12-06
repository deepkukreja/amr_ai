import { createHash } from 'node:crypto';
import { open } from 'node:fs/promises';
import { dirname, join } from 'node:path';
import { acceptWorld } from './ros-stream.mjs';

export const doorwayReplay = { id: 'doorway-replay', label: 'Doorway crossing', replayOnly: true, synchronized: true };
const maxCaptureBytes = 24 * 1024 * 1024;
const maxSkewMs = 100;
const referenceSkewMs = 45;
const unconfirmedStates = new Set(['ambiguous', 'insufficient_support', 'not_observed', 'unavailable']);

function referenceSamples(fixture) {
  const poses = fixture?.poses;
  const point = value => Array.isArray(value) && value.length === 2 && value.every(Number.isFinite);
  if (!Array.isArray(poses) || poses.length < 2 || poses.length > 5000 ||
    !poses.every((row, index) => Number.isFinite(row?.stampMs) && point(row.rig) && point(row.crossing) &&
      (!index || row.stampMs > poses[index - 1].stampMs))) return [];
  return poses;
}

function frameObstruction(row, stampMs, camera, cloud) {
  if (!row || row.stampMs !== stampMs) return null;
  const { state, streak, marker } = row;
  if (unconfirmedStates.has(state) && streak === 0) return { state, streak };
  if (camera?.stampMs !== stampMs || cloud?.stampMs !== stampMs) return null;
  if (state === 'tentative' && (streak === 1 || streak === 2)) return { state, streak };
  if (state !== 'confirmed' || !Number.isInteger(streak) || streak < 3 || streak > 240
    || marker?.stampMs !== camera.stampMs || marker.frame !== camera.frame
    || !Array.isArray(marker.boundsPx) || marker.boundsPx.length !== 4 || !marker.boundsPx.every(Number.isFinite)) return null;
  const [left, top, right, bottom] = marker.boundsPx;
  const { width, height } = camera;
  if (left < 0 || top < 0 || right <= left || bottom <= top || right > width || bottom > height) return null;
  return { state, streak, marker: { stampMs, box: [left / width, top / height, right / width, bottom / height] } };
}

export function doorwayRecording(capture, fixture, evidenceFrames) {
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
  const frames = samples.map((sample, index) => {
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
      obstruction: frameObstruction(evidenceFrames?.[index], frame.stampMs, registeredCamera, cloud),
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
  const [bytes, fixture, evidence] = await Promise.all([
    readCapture(path, maxCaptureBytes),
    readOptional(join(dirname(path), 'fixture-truth.json'), 1024 * 1024, 'actor reference'),
    readOptional(join(dirname(path), 'obstruction-evidence.json'), 128 * 1024, 'obstruction evidence'),
  ]);
  const capture = JSON.parse(bytes);
  const captureSha256 = createHash('sha256').update(bytes).digest('hex');
  const evidenceFrames = evidence?.version === 1 && Array.isArray(evidence.frames)
    && evidence.frames.length === capture?.frames?.length
    && evidence.captureSha256 === captureSha256 ? evidence.frames : null;
  return { ...doorwayRecording(capture, fixture, evidenceFrames), captureSha256 };
}

async function readOptional(path, maxBytes, label) {
  try {
    return JSON.parse(await readCapture(path, maxBytes));
  } catch (error) {
    if (error.code !== 'ENOENT') console.warn(`Doorway ${label} unavailable:`, error.message);
    return null;
  }
}

async function readCapture(path, maxBytes) {
  const file = await open(path, 'r');
  try {
    const info = await file.stat();
    if (!info.isFile() || info.size > maxBytes) throw new Error('Doorway capture is too large');
    return await file.readFile();
  } finally {
    await file.close();
  }
}
