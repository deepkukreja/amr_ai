import { replayAudioPlan } from '../server/replay-audio.mjs';

const url = new URL('/api/v1/behavior-replay', process.argv[2] ?? 'http://127.0.0.1:4197');
if (url.protocol !== 'http:' || !['127.0.0.1', 'localhost'].includes(url.hostname)) {
  throw new Error('Pass a local Fleet replay URL');
}
const response = await fetch(url, { redirect: 'error' });
if (!response.ok) throw new Error(`Replay bridge returned ${response.status}`);
const { version, recordings } = await response.json();
if (version !== 1) throw new Error('Unsupported replay version');
const clips = [...replayAudioPlan(recordings).values()];
console.log(JSON.stringify(clips, null, 2));
