import assert from 'node:assert/strict';
import test from 'node:test';

const load = () => import('../benchmarks/check-offline-speech.mjs');

test('the typed baseline and supplied transcription are scored separately against the same replay snapshot', async () => {
  const { speechCases, scoreSpeechCase } = await load();
  const [destination] = speechCases;
  const context = { mission: { phase: 'accepted', destination: { en: 'Storage' } } };
  const baseline = scoreSpeechCase(destination, context);
  assert.equal(baseline.referencePass, true);
  assert.equal(baseline.transcript, null);
  assert.equal(baseline.matchesTyped, null);
  assert.equal(baseline.transcriptionMs, null);
  const matching = scoreSpeechCase(destination, context, { text: 'where are you going.', elapsedMs: 40 });
  assert.equal(matching.matchesTyped, true);
  assert.equal(matching.transcript, 'where are you going.');
  assert.equal(matching.transcriptionMs, 40);
  const wrong = scoreSpeechCase(destination, context, { text: 'Where is the storage', elapsedMs: 45 });
  assert.equal(wrong.matchesTyped, false);
  const wrongState = scoreSpeechCase(destination, null, { text: destination.question, elapsedMs: 40 });
  assert.equal(wrongState.referencePass, false);
  assert.equal(wrongState.matchesTyped, true);
});

test('a movement-like transcript receives only the query guidance even with a valid Storage destination', async () => {
  const { speechCases, scoreSpeechCase } = await load();
  const control = speechCases.find(item => item.id === 'movement-control');
  const context = { mission: { phase: 'accepted', destination: { en: 'Storage' } } };
  const result = scoreSpeechCase(control, context, { text: 'Go to Storage.', elapsedMs: 40 });
  assert.equal(result.referencePass, true);
  assert.equal(result.matchesTyped, true);
  assert.match(result.reply.text, /^You can ask/);
  assert.doesNotMatch(result.reply.text, /headed to Storage/);
});
