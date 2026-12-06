import assert from 'node:assert/strict';
import test from 'node:test';
import { consoleDestination, mainDestinations, toolDestinations } from '../src/console-navigation.js';

test('includes each operator destination once and highlights the active URL or camera alias', () => {
  const paths = [...mainDestinations, ...toolDestinations].map(({ path }) => path);
  assert.equal(paths.length, 10);
  assert.equal(new Set(paths).size, paths.length);
  assert.deepEqual(mainDestinations.map(({ path }) => path), ['/', '/cameras', '/cameras/scene']);
  assert.equal(consoleDestination('/cameras/live').path, '/cameras');
  assert.equal(consoleDestination('/cameras/study/recorded').label, 'Recognition test');
  assert.equal(consoleDestination('/survey').path, '/survey');
  assert.equal(consoleDestination('/behavior-replay').label, 'State-aware replay');
  assert.equal(consoleDestination('/unknown').path, '/');
});
