import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { basename, resolve } from 'node:path';

const [inputArg, outputArg] = process.argv.slice(2);
assert.ok(inputArg && outputArg, 'Usage: node benchmarks/camera-recorded-preview.mjs INPUT OUTPUT_DIR');
const input = resolve(inputArg);
const output = resolve(outputArg);
mkdirSync(output, { recursive: true });

const fps = 15;
const width = 640;
const height = 360;
const profiles = [
  { name: 'full-260', kbps: 260, step: 1, scale: 1 },
  { name: 'full-150', kbps: 150, step: 1, scale: 1 },
  { name: 'full-60', kbps: 60, step: 1, scale: 1 },
  { name: 'spatial-60', kbps: 60, step: 1, scale: 2 },
  { name: 'preview-60', kbps: 60, step: 2, scale: 2 },
];
const ffmpeg = process.env.RBW_FFMPEG || 'ffmpeg';
const ffprobe = process.env.RBW_FFPROBE || 'ffprobe';

function run(binary, args) {
  return execFileSync(binary, args, { cwd: output, encoding: 'utf8', windowsHide: true });
}

function render(args) {
  return run(ffmpeg, ['-nostdin', '-v', 'error', '-filter_threads', '1', '-filter_complex_threads', '1', ...args]);
}

function timeline(name) {
  return ['-stats_enc_pre:v', `${name}.timing`, '-stats_enc_pre_fmt:v', '{n} {ni} {ti} {t}'];
}

function readTimeline(name) {
  const rows = readFileSync(resolve(output, `${name}.timing`), 'utf8').trim().split(/\r?\n/);
  return rows.map((line, index) => {
    const [slot, sourceFrame, sourceSeconds, displaySeconds] = line.split(/\s+/).map(Number);
    assert.ok(slot === index && sourceFrame >= 0 && Number.isFinite(sourceSeconds), `Missing source timing in ${name} at slot ${index}`);
    assert.ok(Math.abs(displaySeconds - index / fps) < 0.001, `Unexpected display time in ${name} at slot ${index}`);
    return { sourceFrame, sourceSeconds, displaySeconds };
  });
}

const reference = 'reference.mkv';
const fit = `scale=${width}:${height}:force_original_aspect_ratio=decrease:force_divisible_by=2,pad=${width}:${height}:(ow-iw)/2:(oh-ih)/2`;
render(['-i', input, '-map', '0:v:0', '-vf', `setpts=PTS-STARTPTS,fps=${fps},${fit},setsar=1,format=yuv420p`,
  '-c:v', 'ffv1', '-threads:v', '1', '-fps_mode', 'passthrough', ...timeline('reference'), '-y', reference]);
const referenceRows = readTimeline('reference');
assert.ok(referenceRows.length >= 2 && referenceRows.every(({ sourceFrame, sourceSeconds }, index) => !index ||
  (sourceFrame >= referenceRows[index - 1].sourceFrame && sourceSeconds >= referenceRows[index - 1].sourceSeconds)),
  'Source timestamps must advance in playback order.');

function summarize(scores) {
  const ordered = [...scores].sort((a, b) => a - b);
  return { mean: scores.reduce((sum, score) => sum + score, 0) / scores.length,
    p05: ordered[Math.ceil(scores.length * 0.05) - 1] };
}

const results = profiles.map(({ name, kbps, step, scale }) => {
  const path = `${name}.mp4`;
  const grid = `settb=1/${fps},setpts=N`;
  const filters = [grid];
  if (step === 2) filters.push("select='not(mod(n,2))'");
  if (scale === 2) filters.push(`scale=320:180,scale=${width}:${height}`);
  // The final held frame covers even-length inputs when the last source slot is dropped.
  if (step === 2) filters.push(`tpad=stop_mode=clone:stop_duration=0.14,fps=${fps}`);
  render(['-i', reference, '-vf', filters.join(','), '-frames:v', String(referenceRows.length), '-c:v', 'libx264',
    '-threads:v', '1', '-preset', 'ultrafast', '-tune', 'zerolatency', '-profile:v', 'baseline', '-bf', '0', '-g', '15',
    '-b:v', `${kbps}k`, '-maxrate', `${kbps}k`, '-bufsize', `${Math.round(kbps * 0.15)}k`,
    '-fps_mode', 'passthrough', ...timeline(name), '-movflags', '+faststart', '-y', path]);
  const rows = readTimeline(name);
  assert.equal(rows.length, referenceRows.length, `${name} display slot count`);
  const sourceFrames = rows.map(({ sourceFrame }, slot) => {
    assert.equal(sourceFrame, slot - slot % step, `${name} source frame at slot ${slot}`);
    return referenceRows[sourceFrame].sourceFrame;
  });
  const { streams: [stream] } = JSON.parse(run(ffprobe, ['-v', 'error', '-select_streams', 'v:0', '-count_frames',
    '-show_entries', 'stream=codec_name,width,height,avg_frame_rate,bit_rate,nb_read_frames', '-of', 'json', path]));
  assert.deepEqual([stream.codec_name, stream.width, stream.height, stream.avg_frame_rate, Number(stream.nb_read_frames)],
    ['h264', width, height, `${fps}/1`, referenceRows.length], `${name} decoded format`);
  const scores = Array.from(render(['-i', reference, '-i', path,
    '-filter_complex', `[0:v]${grid}[a];[1:v]${grid}[b];[a][b]ssim=stats_file=-:shortest=1`,
    '-f', 'null', '-']).matchAll(/\bAll:([\d.]+)/g), match => Number(match[1]));
  assert.equal(scores.length, referenceRows.length, `${name} comparison count`);
  return { name, targetKbps: kbps, actualKbps: Number(stream.bit_rate) / 1000,
    sourceWidth: width / scale, sourceHeight: height / scale, sourceFps: fps / step,
    distinctInputFrames: new Set(sourceFrames).size, allSlots: summarize(scores),
    evenSlots: summarize(scores.filter((_, slot) => slot % 2 === 0)) };
});

const report = { input: basename(input), width, height, fps, frames: referenceRows.length, results };
writeFileSync(resolve(output, 'report.json'), `${JSON.stringify(report, null, 2)}\n`);
console.log(JSON.stringify(report, null, 2));
