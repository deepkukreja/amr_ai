export const recognitionFps = 15;
export const qualityLabels = { 'full-260': 'Full · 260 kb/s target', 'preview-60': 'Auxiliary · 60 kb/s target' };
export const recognitionAnswers = { person: 'Person', barrier: 'Barrier', vehicle: 'Moving vehicle' };
export const recognitionSources = { fixture: 'Rendered simulation', gazebo: 'Gazebo recording', dataset: 'Road video dataset' };

export function recognitionCases(manifest) {
  if (manifest?.version !== 1 || !Array.isArray(manifest.clips) || manifest.clips.length !== 4) {
    throw new Error('Invalid recognition pack');
  }
  const ids = new Set();
  return manifest.clips.map(clip => {
    const { id, view, source, reference, frames, answer, onsetFrame } = clip ?? {};
    if (typeof id !== 'string' || !/^[a-z][a-z0-9-]{0,31}$/.test(id) || !['front', 'rear'].includes(view) ||
        !Object.hasOwn(recognitionSources, source) || typeof reference !== 'string' || !/^[\p{L}\p{N}][^\r\n]{0,159}$/u.test(reference) ||
        !Number.isInteger(frames) || frames < 45 || frames > 180 ||
        !(answer === null ? onsetFrame === null : Object.hasOwn(recognitionAnswers, answer) &&
          Number.isInteger(onsetFrame) && onsetFrame >= 0 && onsetFrame < frames - recognitionFps)) {
      throw new Error('Invalid recognition clip');
    }
    if (ids.has(id)) throw new Error('Duplicate recognition clip');
    ids.add(id);
    return { id, view, source, reference, frames, answer, onsetFrame };
  });
}

export function recognitionSchedule(clips, sequence) {
  if (!Number.isInteger(sequence) || sequence < 1 || sequence > 8) throw new RangeError('Choose a sequence from 1 to 8.');
  const group = sequence - 1;
  const qualities = Object.keys(qualityLabels);
  return [0, 1, 3, 2].map((offset, index) => ({
    clip: clips[(offset + group % 4) % 4], quality: qualities[(index + Math.floor(group / 4)) % 2],
  }));
}

export function scoreRecognition({ clip, quality }, answer, reactionMs) {
  const outcome = clip.answer === null ? (answer === null ? 'clear' : 'false-alarm')
    : answer === null ? 'missed' : reactionMs === null ? 'early' : answer === clip.answer ? 'correct' : 'incorrect';
  return { clip: clip.id, quality, answer, outcome, reactionMs: reactionMs === null ? null : Math.round(reactionMs) };
}

export function summarizeRecognition(records) {
  return Object.keys(qualityLabels).map(quality => {
    const runs = records.filter(row => row.quality === quality);
    const counts = Object.fromEntries(['correct', 'incorrect', 'early', 'missed', 'false-alarm', 'clear']
      .map(outcome => [outcome, runs.filter(row => row.outcome === outcome).length]));
    const times = runs.filter(row => row.outcome === 'correct').map(row => row.reactionMs).sort((a, b) => a - b);
    const middle = Math.floor(times.length / 2);
    const medianMs = !times.length ? null : (times[middle] + times[Math.ceil(times.length / 2) - 1]) / 2;
    return { quality, exposures: runs.length, hazards: counts.correct + counts.incorrect + counts.early + counts.missed,
      correct: counts.correct, incorrect: counts.incorrect + counts.early, missed: counts.missed,
      falseAlarms: counts['false-alarm'], clear: counts.clear, medianMs };
  });
}

export function recognitionCsv(session, clips) {
  const header = 'schema_version,session_id,pack,sequence,run,clip,view,source,quality,expected,answer,outcome,reaction_ms,display_width_css_px,retries,reference';
  const rows = session.records.map((row, index) => {
    const clip = clips.find(clip => clip.id === row.clip);
    return [1, session.id, session.pack, session.sequence, index + 1, clip.id, clip.view, clip.source, row.quality,
      clip.answer, row.answer, row.outcome, row.reactionMs, row.displayWidth, row.retries,
      `"${clip.reference.replaceAll('"', '""')}"`].join(',');
  });
  return [header, ...rows, ''].join('\n');
}
