import assert from 'node:assert/strict';
import { mkdtemp, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';
import { createBridge } from '../server/bridge.mjs';
import { replayAudioPlan } from '../server/replay-audio.mjs';
import { answerOperatorQuestion, answerQuestion } from '../src/behavior-context.js';

const frozen = { supervisor: { reason: 'SCAN_OCCLUSION_STALE' }, recentEvents: [] };
const blocked = { supervisor: { reason: 'INITIAL_NAV2_VELOCITY_TIMEOUT' }, recentEvents: [] };
const recovered = { ...frozen, recentEvents: [{ kind: 'input-restored' }] };
const observed = { cameraEvidence: {}, assistance: { operatorEvent: { text: 'Recorded alert.',
  observation: { first: { rangeM: 1.779 } } } }, recentEvents: [{ kind: 'obstruction-confirmed' }] };
const ended = { recentEvents: [{ kind: 'obstruction-observation-ended' }] };

test('operator audio follows the selected replay frame and uses English regardless of question language', () => {
  const samples = [frozen, blocked, recovered, observed, ended];
  const plan = replayAudioPlan([{ samples }]);
  assert.equal(plan.size, 5);
  assert.ok([...plan.values()].every(clip => clip.lang === 'en'));
  for (const [sample, english, hindi] of [
    [frozen, 'Why did you stop?', 'आप क्यों रुके?'],
    [blocked, 'Why did you stop?', 'आप क्यों रुके?'],
    [recovered, 'What happened just now?', 'अभी क्या हुआ?'],
    [observed, 'What happened just now?', 'अभी क्या हुआ?'],
    [ended, 'What happened just now?', 'अभी क्या हुआ?'],
  ]) {
    const expected = answerOperatorQuestion(sample, english);
    assert.deepEqual(answerOperatorQuestion(sample, hindi), expected);
    assert.equal(answerQuestion(sample, hindi).lang, 'hi');
    assert.ok([...plan.values()].some(clip => clip.lang === 'en' && clip.text === expected.text));
  }
  assert.equal(replayAudioPlan([{ samples: [{ recentEvents: [] }] }]).size, 0);
});

test('the bridge serves only local speech files referenced by its configured recordings', async t => {
  const directory = await mkdtemp(join(tmpdir(), 'fleet-replay-speech-'));
  t.after(() => rm(directory, { recursive: true, force: true }));
  const file = [...replayAudioPlan([{ samples: [frozen] }]).keys()][0];
  await writeFile(join(directory, file), 'unreferenced asset');
  const server = createBridge({ replayAudioDirectory: directory });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  t.after(() => new Promise(resolve => server.close(resolve)));
  const endpoint = `http://127.0.0.1:${server.address().port}/api/v1/behavior-replay/audio/${file}`;
  assert.equal((await fetch(endpoint)).status, 404);
  assert.equal((await fetch(endpoint, { method: 'POST' })).status, 405);
});
