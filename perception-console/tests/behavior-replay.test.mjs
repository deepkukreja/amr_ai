import assert from 'node:assert/strict';
import test from 'node:test';
import { createBridge } from '../server/bridge.mjs';

test('behavior replay is loopback read-only and requires configured recordings', async () => {
  const server = createBridge();
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  const url = `http://127.0.0.1:${server.address().port}/api/v1/behavior-replay`;
  try {
    assert.equal((await fetch(url, { method: 'POST' })).status, 405);
    const result = await fetch(url);
    assert.equal(result.status, 200);
    assert.deepEqual(await result.json(), { version: 1, recordings: [] });
  } finally {
    await new Promise(resolve => server.close(resolve));
  }
});

const provenance = {
  id: 'doorway-replay', captureSha256: 'a'.repeat(64), session: 'run-1',
  source: 'ROS_SENSOR_FIXTURE', clock: 'ROS_SIM', mapFrame: 'map',
};
const mission = {
  id: 'first', name: 'Doorway route', mode: 'scripted', origin: 'replay annotation',
  destination: { en: 'the far side of the doorway', hi: 'दरवाज़े के उस पार', hinglish: 'doorway ke us paar' },
};
const guarded = { ...provenance, id: 'crossing-slam', source: 'ROS_MONITOR' };
const guardedMission = { ...mission, id: 'guarded-first', mode: 'guarded' };
const outcome = {
  accepted: true, status: 6, errorCode: 60002, reason: 'LOCAL_INHIBIT_OR_STATUS_LOSS',
  sha256: 'b'.repeat(64), sourceStampMs: null,
};
function frame(stampMs, changes = {}, source = provenance) {
  const sourceStampMs = 6200 + stampMs;
  return {
    version: 1, mode: 'SIMULATION', scenario: source.id, source: source.source, clock: source.clock,
    session: source.session, site: 'Warehouse doorway · Gazebo', frame: source.mapFrame, stampMs, sourceStampMs,
    sequence: stampMs / 200,
    camera: { stampMs: sourceStampMs }, cloud: { stampMs: sourceStampMs, points: [[0, 0, 0]] },
    pose: { stampMs: sourceStampMs },
    ...changes,
  };
}
const load = () => import('../src/behavior-context.js');

test('typed destinations and recent events use the same record in three languages', async () => {
  const { reduceBehavior, answerQuestion } = await load();
  const first = reduceBehavior(null, { provenance, mission, frame: frame(0) });
  const gap = reduceBehavior(first, { provenance, mission, frame: frame(200, { camera: null }) });
  for (const [question, lang, destination] of [
    ['Where are you going?', 'en', /far side of the doorway/],
    ['आप कहाँ जा रहे हैं?', 'hi', /दरवाज़े के उस पार/],
    ['Tum kahan ja rahe ho?', 'hinglish', /doorway ke us paar/],
  ]) {
    const reply = answerQuestion(gap, question);
    assert.equal(reply.lang, lang);
    assert.match(reply.text, destination);
  }
  for (const [question, text] of [
    ['What happened just now?', /camera feed went missing/],
    ['अभी क्या हुआ?', /कैमरे का फ़ीड/],
    ['Abhi kya hua?', /camera feed gayab/],
  ]) assert.match(answerQuestion(gap, question).text, text);
  assert.equal(gap.sensors.camera.state, 'unknown');
  assert.equal(gap.sensors.lidar.state, 'observed');
  assert.equal(gap.supervisor, null);
  const repeated = reduceBehavior(gap, { provenance, mission, frame: frame(400, { camera: null }) });
  assert.deepEqual(repeated.recentEvents, gap.recentEvents);
  const resumed = reduceBehavior(repeated, { provenance, mission, frame: frame(600) });
  assert.deepEqual(resumed.recentEvents.map(event => event.kind), ['camera-lost', 'camera-restored']);
});

test('a confirmed geometric obstruction has unknown identity and cannot explain a stop', async () => {
  const { reduceBehavior, answerQuestion } = await load();
  const observation = reduceBehavior(null, { provenance, mission, frame: frame(0, {
    obstruction: { state: 'confirmed', marker: { stampMs: 6200 }, class: 'person' },
  }) });
  assert.equal(observation.obstruction.state, 'confirmed');
  assert.equal(observation.obstruction.identity, 'unknown');
  assert.deepEqual(observation.recentEvents.map(event => event.kind), ['obstruction-confirmed']);
  assert.match(answerQuestion(observation, 'Why did you stop?').text, /unknown/);
  assert.equal(observation.assistance, null);
  const noConfirmation = reduceBehavior(observation, { provenance, mission, frame: frame(200, {
    obstruction: { state: 'not_observed' },
  }) });
  assert.equal(noConfirmation.obstruction.state, 'unknown');
  const late = reduceBehavior(observation, { provenance, mission, cursorMs: 200, frame: frame(0, {
    obstruction: { state: 'confirmed', marker: { stampMs: 6200 } },
  }) });
  assert.equal(late.obstruction.state, 'unknown');
  assert.notEqual(late.obstruction.evidence, 'confirmed');
});

test('stale and missing observations are unknown and add no invented loss or recovery', async () => {
  const { reduceBehavior, answerQuestion } = await load();
  const first = reduceBehavior(null, { provenance, mission, frame: frame(0) });
  const staleCamera = reduceBehavior(first, { provenance, mission, frame: frame(200, { camera: { stampMs: 6200 } }) });
  assert.deepEqual(staleCamera.sensors.camera, { state: 'unknown', evidence: 'stale', stampMs: null });
  assert.deepEqual(staleCamera.recentEvents, []);
  const staleWorld = reduceBehavior(first, { provenance, mission, frame: frame(0), cursorMs: 260 });
  assert.equal(staleWorld.site, null);
  assert.equal(staleWorld.sensors.lidar.state, 'unknown');
  const future = reduceBehavior(null, { provenance, mission, frame: frame(400), cursorMs: 200 });
  assert.equal(future.mission, null);
  const absent = reduceBehavior(null, { provenance, mission, frame: null, cursorMs: 0 });
  assert.match(answerQuestion(absent, 'Where are you going?').text, /unknown/);
});

test('a guarded abort generates one automatic assistance event and the shared reason', async () => {
  const { reduceBehavior, answerQuestion, supervisorExplanation } = await load();
  const input = { provenance: guarded, mission: guardedMission, frame: frame(0, {}, guarded) };
  const first = reduceBehavior(null, input);
  const stopped = reduceBehavior(first, { ...input, outcome });
  const repeat = reduceBehavior(stopped, { ...input, outcome });
  assert.equal(stopped.mission.phase, 'interrupted');
  assert.equal(stopped.supervisor.reason, 'LOCAL_INHIBIT_OR_STATUS_LOSS');
  assert.equal(stopped.supervisor.sourceStampMs, null);
  assert.equal(stopped.sensors.camera.state, 'unknown');
  assert.equal(stopped.assistance.kind, 'assistance-requested');
  assert.deepEqual(repeat.recentEvents, stopped.recentEvents);
  assert.deepEqual(stopped.recentEvents.map(event => event.kind), ['mission-interrupted', 'assistance-requested']);
  assert.equal(answerQuestion(stopped, 'Why did you stop?').text, supervisorExplanation(stopped, 'en'));
  assert.match(answerQuestion(stopped, 'आप क्यों रुके?').text, /सुपरवाइज़र/);
  assert.match(answerQuestion(stopped, 'Aap kyun ruke?').text, /status signal/);
  assert.match(answerQuestion(stopped, 'What happened just now?').text, /mission was interrupted.*operator assistance/i);
  assert.equal(reduceBehavior(null, { ...input, outcome: { ...outcome, status: 5 } }).assistance, null);
  assert.equal(reduceBehavior(null, { ...input, provenance, mission, outcome }).assistance, null);
});

test('rewinding and mission or recording changes discard the previous incident and events', async () => {
  const { reduceBehavior } = await load();
  const input = { provenance: guarded, mission: guardedMission, frame: frame(400, {}, guarded) };
  const incident = reduceBehavior(null, { ...input, outcome });
  const rewind = reduceBehavior(incident, { ...input, frame: frame(0, {}, guarded) });
  const nextMission = reduceBehavior(incident, { ...input, mission: { ...guardedMission, id: 'new-goal' } });
  const nextCapture = reduceBehavior(incident, { provenance, mission, frame: frame(0) });
  for (const reset of [rewind, nextMission, nextCapture]) {
    assert.equal(reset.assistance, null);
    assert.equal(reset.supervisor, null);
    assert.deepEqual(reset.recentEvents, []);
  }
  const newIncident = reduceBehavior(nextMission, { ...input, mission: { ...guardedMission, id: 'new-goal' }, outcome });
  assert.notEqual(newIncident.assistance.id, incident.assistance.id);
});
