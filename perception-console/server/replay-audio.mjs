import { createHash } from 'node:crypto';
import { stat } from 'node:fs/promises';
import { join } from 'node:path';
import { answerQuestion } from '../src/behavior-context.js';

const outcomeReasons = new Set(['SCAN_OCCLUSION_STALE', 'INITIAL_NAV2_VELOCITY_TIMEOUT']);
const observationEvents = new Set(['input-restored', 'storage-cleared', 'obstruction-observation-ended']);
const questions = {
  en: { reason: 'Why did you stop?', recent: 'What happened just now?' },
  hi: { reason: 'आप क्यों रुके?', recent: 'अभी क्या हुआ?' },
};

function sampleClips(sample) {
  const event = sample.recentEvents.at(-1)?.kind;
  const prompt = sample.cameraEvidence || observationEvents.has(event) ? 'recent'
    : outcomeReasons.has(sample.supervisor?.reason) ? 'reason' : null;
  if (!prompt) return [];
  return Object.values(questions).map(phrases => {
    const reply = answerQuestion(sample, phrases[prompt]);
    const key = createHash('sha256').update(JSON.stringify([reply.lang, reply.text])).digest('hex');
    return { ...reply, file: `${key}.wav` };
  });
}

export function replayAudioPlan(recordings) {
  return new Map(recordings.flatMap(recording => recording.samples.flatMap(sampleClips).map(clip => [clip.file, clip])));
}

export async function loadReplayAudio(recordings, directory) {
  const files = new Map();
  if (!directory) return { recordings, files };
  await Promise.all([...replayAudioPlan(recordings).keys()].map(async file => {
    const path = join(directory, file);
    const info = await stat(path).catch(() => null);
    if (info?.isFile() && info.size > 44 && info.size <= 2 * 1024 * 1024) files.set(file, path);
  }));
  if (!files.size) return { recordings, files };
  return { files, recordings: recordings.map(recording => ({ ...recording,
    samples: recording.samples.map(sample => {
      const spokenReplies = sampleClips(sample).filter(clip => files.has(clip.file))
        .map(({ lang, text, file }) => ({ lang, text, url: `/api/v1/behavior-replay/audio/${file}` }));
      return spokenReplies.length ? { ...sample, spokenReplies } : sample;
    }),
  })) };
}
