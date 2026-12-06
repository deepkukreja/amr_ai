import { createHash } from 'node:crypto';
import { open } from 'node:fs/promises';
import { reduceBehavior } from '../src/behavior-context.js';
import { doorwayReplay } from './doorway-replay.mjs';
import { crossingSlam } from './slam-replay.mjs';

// Local replay fixtures. The action log contains no goal ID, session or timestamp.
// Bind it to its capture by digest and present it only after the clip.
const doorwayDigest = '696e2960c8dcace879c9c67cedca4bd42a340de9f4b03eb576136c4b761819bb';
const crossingDigest = '9adae3bd65517f8baca03155f6cf6028f16dafeba653307aa6838119ef35ebe0';
const outcomeDigest = 'd3e95cc1939b380eed9fbe45dbe9f48fcdd5375fcb55b5c2f373511b316da4f5';

const missions = {
  [doorwayDigest]: {
    id: 'doorway-pass-4-route', name: 'Scripted doorway crossing', mode: 'scripted',
    origin: 'Recorded fixture route; destination label added for replay',
    destination: {
      en: 'the far side of the doorway', hi: 'दरवाज़े के उस पार', hinglish: 'doorway ke us paar',
    },
  },
  [crossingDigest]: {
    id: 'guarded-crossing-pass-1-goal', name: 'Guarded crossing trial', mode: 'guarded',
    origin: 'Recorded guarded goal request',
    destination: {
      en: 'the crossing waypoint', hi: 'क्रॉसिंग वेपॉइंट', hinglish: 'crossing waypoint tak',
      pose: { frame: 'map', xM: 1.4, yM: 0.2, yawRad: 0.35 },
    },
  },
};

async function guardedOutcome(path) {
  if (!path) return null;
  const file = await open(path, 'r');
  try {
    const info = await file.stat();
    if (!info.isFile() || info.size > 1024) return null;
    const bytes = await file.readFile();
    const sha256 = createHash('sha256').update(bytes).digest('hex');
    if (sha256 !== outcomeDigest) return null;
    const { accepted, status, error_code: errorCode, reason } = JSON.parse(bytes);
    return { accepted, status, errorCode, reason, sha256, sourceStampMs: null, source: 'GUARDED_GOAL_RESULT' };
  } finally {
    await file.close();
  }
}

function replayContext(recording, descriptor, mission, outcome) {
  const first = recording.frames[0];
  const provenance = {
    id: recording.scenario, captureSha256: recording.captureSha256, session: first.session,
    source: first.source, clock: first.clock, mapFrame: first.frame, environment: recording.sourceMode,
  };
  const samples = [];
  for (const frame of recording.frames) {
    samples.push(reduceBehavior(samples.at(-1), { provenance, mission, frame }));
  }
  if (outcome) {
    const frame = recording.frames.at(-1);
    samples.push(reduceBehavior(samples.at(-1), { provenance, mission, frame, outcome }));
  }
  return { id: descriptor.id, label: descriptor.label, samples };
}

export async function loadBehaviorReplay(doorway, crossing, outcomePath) {
  const [doorwayRecording, crossingRecording] = await Promise.all([doorway, crossing]);
  const recordings = [];
  if (doorwayRecording) {
    const mission = doorwayRecording.captureSha256 === doorwayDigest ? missions[doorwayDigest] : null;
    recordings.push(replayContext(doorwayRecording, doorwayReplay, mission, null));
  }
  if (crossingRecording) {
    const mission = crossingRecording.captureSha256 === crossingDigest ? missions[crossingDigest] : null;
    const outcome = mission ? await guardedOutcome(outcomePath).catch(error => {
      if (error.code !== 'ENOENT') console.warn('Guarded action result unavailable:', error.message);
      return null;
    }) : null;
    recordings.push(replayContext(crossingRecording, crossingSlam, mission, outcome));
  }
  return { version: 1, recordings };
}
