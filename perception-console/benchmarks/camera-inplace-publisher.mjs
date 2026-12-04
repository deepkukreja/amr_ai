import assert from 'node:assert/strict';
import { createInterface } from 'node:readline';
import { fileURLToPath } from 'node:url';
import { launch, readiness } from './camera-gateway-tools.mjs';

export function publishInPlace(id, bitrate, port, { previewProfile = false, rawI420, tracePictures = false, sourceProgress = false } = {}) {
  const command = process.env.RBW_GST_FIXTURE_COMMAND
    ? JSON.parse(process.env.RBW_GST_FIXTURE_COMMAND)
    : ['python3', fileURLToPath(new URL('./camera-gstreamer.py', import.meta.url))];
  assert.ok(Array.isArray(command) && command.length && command.every(part => typeof part === 'string' && part));
  const [binary, ...args] = command;
  const source = launch(binary, [...args, '--bitrate', String(bitrate), ...(previewProfile ? ['--preview-profile'] : []),
    ...(rawI420 ? ['--raw-i420', rawI420] : []), ...(tracePictures ? ['--trace-pictures'] : []),
    ...(sourceProgress ? ['--source-progress'] : [])],
    process.env, { stdin: 'pipe', captureStdout: false });
  const mux = launch(process.env.RBW_FFMPEG || 'ffmpeg', ['-nostdin', '-hide_banner', '-loglevel', 'warning',
    '-fflags', '+genpts', '-probesize', '32768', '-analyzeduration', '100000', '-r', '15', '-f', 'h264',
    '-i', 'pipe:0', '-an', '-c:v', 'copy', '-f', 'rtsp', '-rtsp_transport', 'tcp', '-pkt_size', '1200',
    `rtsp://127.0.0.1:${port}/${id}-fixture`], process.env, { stdin: 'pipe' });
  let bytes = 0;
  let sequence = 0;
  let sourceSequence = 0;
  let pipeError;
  const pictures = new Map();
  if (tracePictures) {
    createInterface({ input: source.stderr }).on('line', line => {
      const match = /^picture ([a-f0-9]{64}) (\d+) (\d+)$/.exec(line);
      if (!match) return;
      const [hash, sample, revision] = match.slice(1);
      const prior = pictures.get(hash);
      const picture = { sample: Number(sample), revision: Number(revision) };
      pictures.set(hash, prior === undefined || (prior?.sample === picture.sample && prior.revision === picture.revision) ? picture : null);
    });
  }
  source.stdout.on('data', chunk => { bytes += chunk.length; });
  source.stdout.pipe(mux.stdin);
  for (const stream of [source.stdin, mux.stdin]) stream.on('error', error => { pipeError = error.message; });

  return {
    bytes: () => bytes,
    pictures,
    revision: () => sequence,
    previewStats() {
      const match = [...source.diagnostics().matchAll(/^sample (sink_[01]) (\d+) (\d+x\d+) (\d+\/\d+) (\d+)$/gm)].at(-1);
      return match ? { mode: match[1] === 'sink_1' ? 'preview' : 'full', sampled: Number(match[2]),
        size: match[3], cadence: match[4], elapsedMs: Number(match[5]) } : null;
    },
    diagnostics: () => [source.diagnostics(), mux.diagnostics(), pipeError].filter(Boolean).join('\n'),
    async setSourceMode(mode) {
      assert.ok(sourceProgress && ['hold', 'unmarked', 'advance'].includes(mode));
      const requestId = ++sourceSequence;
      await new Promise((resolve, reject) => source.stdin.write(`source ${requestId} ${mode}\n`, error => error ? reject(error) : resolve()));
      await readiness(source, new RegExp(`^source ${requestId} ${mode} ready$`, 'm'));
    },
    async setBitrate(kbps) {
      const requestId = ++sequence;
      await new Promise((resolve, reject) => source.stdin.write(`${requestId} ${kbps}\n`, error => error ? reject(error) : resolve()));
      const response = new RegExp(`^bitrate ${requestId} ${kbps} pid \\d+$`, 'm');
      await readiness(source, response);
      return Number(source.diagnostics().match(response)[0].split(' ').at(-1));
    },
    async stop() {
      source.stdin.end();
      const deadline = setTimeout(() => { void source.stop(); }, 1500);
      try {
        await source.done;
      } finally {
        clearTimeout(deadline);
        await mux.stop();
      }
    },
  };
}
