import { spawn } from 'node:child_process';
import { setTimeout as delay } from 'node:timers/promises';

export function launch(binary, args, env = process.env, { stdin = 'ignore', captureStdout = true } = {}) {
  const child = spawn(binary, args, { env, stdio: [stdin, 'pipe', 'pipe'], windowsHide: true });
  let output = '';
  let ended;
  const collect = chunk => { output = (output + String(chunk)).slice(-12_000); };
  if (captureStdout) child.stdout.on('data', collect);
  child.stderr.on('data', collect);
  const done = new Promise(resolve => {
    child.once('error', error => resolve(ended = error.message));
    child.once('close', (code, signal) => resolve(ended = `exit ${code ?? signal}`));
  });
  return {
    stdin: child.stdin,
    stdout: child.stdout,
    stderr: child.stderr,
    done,
    diagnostics: () => `${binary}: ${ended ?? 'running'}\n${output}`,
    hasOutput: pattern => pattern.test(output) && !ended,
    async stop() {
      if (!ended) child.kill();
      await done;
    },
  };
}

export function publish(id, [width, height], { fps = 15, kbps, port = 18554 } = {}) {
  const rate = kbps ? ['-b:v', `${kbps}k`, '-maxrate', `${kbps}k`, '-bufsize', `${kbps / 2}k`,
    '-x264-params', 'nal-hrd=cbr'] : [];
  return launch(process.env.RBW_FFMPEG || 'ffmpeg', ['-nostdin', '-hide_banner', '-loglevel', 'warning',
    '-re', '-f', 'lavfi', '-i', `testsrc2=size=${width}x${height}:rate=${fps}`, '-an', '-c:v', 'libx264',
    '-threads:v', '1', '-preset', 'ultrafast', '-tune', 'zerolatency', '-profile:v', 'baseline', ...rate,
    '-pix_fmt', 'yuv420p', '-g', String(fps), '-bf', '0', '-f', 'rtsp', '-rtsp_transport', 'tcp', '-pkt_size', '1200',
    `rtsp://127.0.0.1:${port}/${id}-fixture`]);
}

export async function readiness(listener, pattern) {
  for (let attempt = 0; attempt < 40; attempt++) {
    if (listener.hasOutput(pattern)) return;
    await delay(100);
  }
  throw new Error(`Timed out waiting for gateway event ${pattern}`);
}
