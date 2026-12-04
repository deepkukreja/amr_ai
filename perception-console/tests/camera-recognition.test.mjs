import assert from 'node:assert/strict';
import test from 'node:test';
import { recognitionCases, recognitionSchedule, scoreRecognition, recognitionCsv, summarizeRecognition } from '../src/camera-recognition.js';

const clips = ['dock', 'door', 'outdoor', 'clear'].map((id, i) => ({
  id, view: i ? 'front' : 'rear', source: 'fixture', reference: 'Offline reference',
  frames: 90, answer: i === 3 ? null : i === 0 ? 'barrier' : 'person',
  onsetFrame: i === 3 ? null : 18,
}));

test('every sequence shows each clip once, and all eight balance the order and quality of every clip', () => {
  const schedules = Array.from({ length: 8 }, (_, i) => recognitionSchedule(clips, i + 1));
  for (const runs of schedules) {
    assert.equal(new Set(runs.map(run => run.clip.id)).size, 4);
    assert.equal(runs.filter(run => run.quality === 'full-260').length, 2);
  }
  for (const clip of clips) {
    const orderAndQuality = schedules.map(runs => {
      const position = runs.findIndex(run => run.clip.id === clip.id);
      return [position, runs[position].quality].join('/');
    });
    assert.equal(new Set(orderAndQuality).size, 8);
  }
  assert.throws(() => recognitionSchedule(clips, 9), RangeError);
});

test('scoring separates a miss, an early guess and a false alarm from recognition', () => {
  const [positive, , , negative] = clips;
  const rate = 'preview-60';
  const run = { clip: positive, quality: rate };
  const clear = { clip: negative, quality: rate };
  const records = [
    scoreRecognition(run, 'barrier', 430.6),
    scoreRecognition(run, 'person', 350),
    scoreRecognition(run, 'barrier', null),
    scoreRecognition(run, null, null),
    scoreRecognition(clear, 'barrier', null),
    scoreRecognition(clear, null, null),
  ];
  assert.deepEqual(records.map(row => row.outcome), ['correct', 'incorrect', 'early', 'missed', 'false-alarm', 'clear']);
  assert.deepEqual(records.map(row => row.reactionMs), [431, 350, null, null, null, null]);
  const summary = summarizeRecognition(records).find(row => row.quality === rate);
  assert.deepEqual(summary, { quality: rate, exposures: 6, hazards: 4, correct: 1, incorrect: 2,
    missed: 1, falseAlarms: 1, clear: 1, medianMs: 431 });
  assert.match(recognitionCsv({ id: 'S1', pack: 'abc', sequence: 1, records }, clips), /dock,rear,fixture,preview-60,barrier,barrier,correct,431/);
});

test('a local clip manifest rejects bad paths, duplicate clips, and an onset beyond the recording', () => {
  assert.deepEqual(recognitionCases({ version: 1, clips }), clips);
  for (const changed of [
    { id: '../door' }, { id: 'door' }, { onsetFrame: 90 }, { answer: null }, { frames: 0 }, { source: 'unknown' },
  ]) {
    assert.throws(() => recognitionCases({ version: 1, clips: [{ ...clips[0], ...changed }, ...clips.slice(1)] }), /Invalid|Duplicate/);
  }
});
