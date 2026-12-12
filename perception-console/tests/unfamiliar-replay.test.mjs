import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { mkdtemp, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';
import { createBridge } from '../server/bridge.mjs';
import { answerQuestion } from '../src/behavior-context.js';

const jpeg = '/9j/AA==';
const hash = bytes => createHash('sha256').update(bytes).digest('hex');
const first = { stampMs: 1200, centerM: [1, 0, 0], rangeM: 1.779, color: 'turquoise',
  imageSha256: hash(Buffer.from(jpeg, 'base64')) };

function frame(sequence, observed = true) {
  const stampMs = 1000 + sequence * 200;
  return {
    version: 1, mode: 'SIMULATION', source: 'ROS_SENSOR_FIXTURE', clock: 'ROS_SIM',
    session: 'unfamiliar-test', site: 'Doorway fixture', frame: 'map', sequence, stampMs,
    occupancy: { width: 1, height: 1, origin: [0, 0], yaw: 0, resolution: 1, cells: [0] },
    camera: { frame: 'front', stampMs, width: 20, height: 20, jpeg },
    cloud: { frame: 'map', stampMs, points: [[1, 0, 0], [1, 0, 1], [1, 0, 2]] },
    obstruction: observed ? { eventId: 1, trackId: 4, fixtureSha256: 'a'.repeat(64), support: 3, cameraFrame: 'front',
      cameraStampMs: stampMs, lidarStampMs: stampMs, bounds: [0.25, 0.25, 0.75, 0.75], first } : null,
  };
}

async function replay(t, frames) {
  const directory = await mkdtemp(join(tmpdir(), 'fleet-unfamiliar-'));
  t.after(() => rm(directory, { recursive: true, force: true }));
  const path = join(directory, 'capture.json');
  const capture = JSON.stringify({ version: 1, mapRevision: 'fixture', frames });
  await writeFile(path, capture);
  const server = createBridge({ unfamiliarReplayFile: path });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  t.after(() => new Promise(resolve => server.close(resolve)));
  const url = `http://127.0.0.1:${server.address().port}`;
  const { recordings } = await fetch(`${url}/api/v1/behavior-replay`).then(response => response.json());
  return { recordings, url, digest: hash(capture) };
}

test('unfamiliar replay shares the verified alert with the assistant and clears unpaired or stale frames', async t => {
  const unpaired = frame(3);
  unpaired.cloud.stampMs -= 200;
  const stale = frame(5);
  stale.stampMs += 1100;
  const frames = [frame(0, false), frame(1), frame(2), unpaired, frame(4), stale];
  const { recordings: [recording], url, digest } = await replay(t, frames);
  assert.equal(recording.id, 'unfamiliar-object');
  const [quiet, alert, repeat, mismatch, returns, expired] = recording.samples;
  assert.equal(quiet.assistance, null);
  assert.equal(alert.provenance.captureSha256, digest);
  const incident = alert.assistance.operatorEvent;
  assert.equal(incident.observation.identity, 'unknown');
  assert.equal(incident.observation.first.rangeM, 1.779);
  assert.equal(incident.incident_id, repeat.assistance.operatorEvent.incident_id);
  assert.equal(incident.incident_id, returns.assistance.operatorEvent.incident_id);
  assert.equal(repeat.recentEvents.filter(event => event.kind === 'obstruction-confirmed').length, 1);
  assert.equal(returns.recentEvents.filter(event => event.kind === 'obstruction-confirmed').length, 1);
  assert.equal(alert.supervisor, null);
  assert.equal(answerQuestion(alert, 'What happened just now?').text, incident.text);
  assert.match(answerQuestion(alert, 'अभी क्या हुआ?').text, /1\.8.*पहचान/);
  assert.match(answerQuestion(alert, 'Abhi kya hua?').text, /1\.8.*pehchaan/);
  assert.match(answerQuestion(alert, 'Why did you stop?').text, /reason for stopping is unknown/i);
  assert.notEqual(alert.cameraEvidence.url, repeat.cameraEvidence.url);
  for (const sample of [mismatch, expired]) {
    assert.equal(sample.assistance, null);
    assert.equal(sample.cameraEvidence, null);
    assert.match(answerQuestion(sample, 'What happened just now?').text, /no longer confirmed/i);
  }
  assert.equal(mismatch.sensors.camera.state, 'observed');
  assert.equal(mismatch.sensors.lidar.state, 'observed');
  assert.equal(expired.sensors.camera.evidence, 'stale');
  assert.equal(expired.sensors.lidar.evidence, 'stale');
  const imageUrl = new URL(alert.cameraEvidence.url, url);
  const image = await fetch(imageUrl);
  assert.equal(image.headers.get('content-type'), 'image/jpeg');
  assert.equal(hash(Buffer.from(await image.arrayBuffer())), first.imageSha256);
  assert.equal((await fetch(imageUrl, { method: 'POST' })).status, 405);
  assert.equal((await fetch(new URL('/api/v1/behavior-replay/unfamiliar/3.jpg', url))).status, 404);
});

test('unfamiliar replay never shows an alert whose claimed first image is absent or wrong', async t => {
  const badFirst = frame(1);
  badFirst.obstruction.first = { ...first, imageSha256: 'b'.repeat(64) };
  const { recordings: [recording] } = await replay(t, [frame(0, false), badFirst, frame(2)]);
  assert.ok(recording.samples.every(sample => !sample.assistance && !sample.cameraEvidence));
});
