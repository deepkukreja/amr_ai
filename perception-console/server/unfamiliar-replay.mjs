import { createHash } from 'node:crypto';
import { open } from 'node:fs/promises';
import { isDeepStrictEqual } from 'node:util';
import { acceptWorld } from './ros-stream.mjs';

const id = 'unfamiliar-object';
const maxBytes = 32 * 1024 * 1024;
const maxFrames = 2400;

function sensorObservation(layer, raw, now, maxAge) {
  if (layer) return { state: 'observed', stampMs: layer.stampMs, evidence: 'recorded' };
  const stale = Number.isSafeInteger(raw?.stampMs) && raw.stampMs >= 0 && now - raw.stampMs > maxAge;
  return { state: 'unknown', stampMs: null, evidence: stale ? 'stale' : raw ? 'unavailable' : 'missing' };
}

export async function loadUnfamiliarReplay(path) {
  if (!path) return null;
  const file = await open(path, 'r');
  let bytes;
  try {
    const info = await file.stat();
    if (!info.isFile() || info.size > maxBytes) throw new Error('Invalid unfamiliar-object capture size');
    bytes = await file.readFile();
  } finally {
    await file.close();
  }
  const { version, frames } = JSON.parse(bytes);
  if (version !== 1 || !Array.isArray(frames) || frames.length < 2 || frames.length > maxFrames) {
    throw new Error('Invalid unfamiliar-object capture format');
  }

  const first = frames[0];
  const provenance = { id, captureSha256: createHash('sha256').update(bytes).digest('hex'),
    session: first?.session, source: 'ROS_SENSOR_FIXTURE', clock: 'ROS_SIM', mapFrame: first?.frame,
    environment: 'Recorded Gazebo simulation' };
  const incidents = new Map();
  const images = new Map();
  const samples = [];
  let previousFrame;
  for (const raw of frames) {
    const frame = acceptWorld(raw);
    if (!frame || frame.mode !== 'SIMULATION' || frame.source !== provenance.source || frame.clock !== provenance.clock
      || frame.session !== provenance.session || frame.frame !== provenance.mapFrame || frame.site !== first.site
      || (previousFrame && (frame.stampMs <= previousFrame.stampMs || frame.sequence <= previousFrame.sequence))) {
      throw new Error('Invalid unfamiliar-object source sequence');
    }
    previousFrame = frame;

    const incoming = frame.obstructionIncident;
    let incident = incoming && incidents.get(incoming.incident_id);
    const isFirst = incoming && !incident && incoming.observation.first.stampMs === frame.camera.stampMs;
    if (isFirst) {
      incident = incoming;
      incidents.set(incident.incident_id, incident);
    }
    if (!isDeepStrictEqual(incident, incoming)) incident = null;

    const previous = samples.at(-1);
    const event = isFirst ? 'obstruction-confirmed'
      : !incident && previous?.assistance ? 'obstruction-observation-ended' : null;
    const recentEvents = [...(previous?.recentEvents ?? [])];
    if (event) recentEvents.push({ id: `${frame.session}:${frame.sequence}:${event}`, kind: event, sourceStampMs: frame.stampMs });

    let cameraEvidence = null;
    if (incident) {
      images.set(frame.sequence, Buffer.from(frame.camera.jpeg, 'base64'));
      cameraEvidence = { url: `/api/v1/behavior-replay/unfamiliar/${frame.sequence}.jpg`,
        bounds: frame.obstruction.bounds, stampMs: frame.camera.stampMs };
    }
    samples.push({
      provenance, site: frame.site, cursorMs: frame.stampMs - first.stampMs, sourceStampMs: frame.stampMs,
      sensors: {
        camera: sensorObservation(frame.camera, raw.camera, frame.stampMs, 1000),
        lidar: sensorObservation(frame.cloud?.points.length ? frame.cloud : null, raw.cloud, frame.stampMs, 1000),
        localization: sensorObservation(frame.pose, raw.pose, frame.stampMs, 1200),
      },
      mission: null, supervisor: null, obstruction: { state: incident ? 'confirmed' : 'unknown', identity: 'unknown' },
      assistance: incident ? { id: incident.incident_id, operatorEvent: incident } : null,
      cameraEvidence, event, recentEvents: recentEvents.slice(-5),
    });
  }
  return { recording: { id, label: 'Unfamiliar object · Doorway', samples }, images };
}
