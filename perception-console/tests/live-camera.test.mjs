import assert from 'node:assert/strict';
import test from 'node:test';
import { liveCameraConfig, liveCameraSlots } from '../server/live-camera.mjs';
import { whepSession } from '../src/live-camera.js';

const localWhep = 'http://127.0.0.1:18889/front-fixture/whep';
const rearWhep = localWhep.replace('front-fixture', 'rear-fixture');

test('the camera slot is opt-in, loopback-only and explicitly labelled', () => {
  assert.equal(liveCameraConfig(undefined, 'fixture'), null);
  assert.equal(liveCameraConfig(localWhep), null);
  assert.deepEqual(liveCameraConfig(localWhep, 'fixture'), {
    id: 'front', label: 'Front camera', source: 'fixture', whep: localWhep,
  });
  assert.equal(liveCameraConfig(localWhep, 'bench').id, 'front');
  for (const url of [localWhep + '?token=secret', localWhep.replace('127.0.0.1', 'camera.example'),
    localWhep.replace('127.0.0.1', 'user:password@127.0.0.1'), localWhep.replace('front-fixture', 'front%2fwhep'),
    localWhep.replace('/whep', '/publish'), localWhep.replace('http:', 'ftp:')]) {
    assert.equal(liveCameraConfig(url, 'bench'), null);
  }
});

test('the front and rear slots can be configured and validated independently', () => {
  const front = { whep: localWhep, source: 'bench' };
  const rear = { whep: rearWhep, source: 'fixture' };
  assert.deepEqual(liveCameraSlots({ front, rear }), [
    { id: 'front', label: 'Front camera', ...front },
    { id: 'rear', label: 'Rear camera', ...rear },
  ]);
  assert.deepEqual(liveCameraSlots({ front: { whep: '/front/whep' }, rear }), [{ id: 'rear', label: 'Rear camera', ...rear }]);
  assert.deepEqual(liveCameraSlots({ front, rear: { ...rear, whep: localWhep } }), [{ id: 'front', label: 'Front camera', ...front }]);
  assert.deepEqual(liveCameraSlots({}), []);
});

test('WHEP teardown is confined to the negotiated session path at the configured endpoint', () => {
  assert.equal(whepSession(localWhep, '/front-fixture/whep/session-1'), `${localWhep}/session-1`);
  for (const location of [null, '/admin', '/front-fixture/whep/..', `${localWhep}/a/b`, `${localWhep}/id?key=x`,
    'http://127.0.0.1:4193/front-fixture/whep/session-1', '//example.com/front-fixture/whep/session-1']) {
    assert.throws(() => whepSession(localWhep, location), /Invalid camera session/);
  }
});

test('source progress is an explicit capability on each directional slot', () => {
  const [front, rear] = liveCameraSlots({
    front: { whep: localWhep, source: 'fixture', sourceProgress: true },
    rear: { whep: rearWhep, source: 'bench', sourceProgress: 'true' },
  });
  assert.equal(front.sourceProgress, true);
  assert.equal(rear.sourceProgress, undefined);
});
