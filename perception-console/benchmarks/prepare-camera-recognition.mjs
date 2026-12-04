import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { copyFileSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { qualityLabels, recognitionCases, recognitionFps } from '../src/camera-recognition.js';

const [dockArg, gazeboArg, outdoorArg, outArg] = process.argv.slice(2);
assert.ok(outArg && process.argv.length === 6,
  'Usage: node benchmarks/prepare-camera-recognition.mjs DOCK_FRAMES DOORWAY_REPLAY JAAD_0004 OUTPUT_DIR');
const out = resolve(outArg);
const dock = resolve(dockArg);
const outdoor = resolve(outdoorArg);
const doorway = readFileSync(gazeboArg);
const sha = data => createHash('sha256').update(data).digest('hex');
assert.equal(sha(doorway), '696e2960c8dcace879c9c67cedca4bd42a340de9f4b03eb576136c4b761819bb',
  'This doorway annotation belongs to the reviewed Gazebo replay');
assert.equal(sha(readFileSync(outdoor)), 'cd0a93a1fc015fde80ceef014633f7b0a0c43ac4d842f5de28aca209e778ea30',
  'This annotation belongs to the reviewed JAAD 0004 video');

const samples = join(out, 'doorway-frames');
mkdirSync(samples, { recursive: true });
const doorwayFrames = JSON.parse(doorway).frames.slice(51, 81);
assert.equal(doorwayFrames.length, 30);
doorwayFrames.forEach(({ camera, stampMs }, index) => {
  assert.equal(stampMs, doorwayFrames[0].stampMs + index * 200);
  assert.ok(camera?.jpeg.startsWith('/9j/'));
  writeFileSync(join(samples, `frame-${String(index).padStart(3, '0')}.jpg`), Buffer.from(camera.jpeg, 'base64'));
});

function lossless(name, frameDir, fps, frames, extension) {
  const path = join(out, `${name}.mkv`);
  execFileSync(process.env.RBW_FFMPEG || 'ffmpeg', ['-nostdin', '-v', 'error', '-framerate', String(fps),
    '-i', join(frameDir, `frame-%03d.${extension}`), '-frames:v', String(frames), '-an', '-c:v', 'ffv1', '-threads:v', '1', '-y', path],
  { windowsHide: true });
  return path;
}

const cases = [
  { id: 'reverse-dock', view: 'rear', source: 'fixture', reference: 'Robot Buildworks reverse dock, rear, fixture 3–11 s',
    frames: 120, answer: 'barrier', onsetFrame: 0, input: lossless('dock', join(dock, 'rear'), recognitionFps, 120, 'png') },
  { id: 'doorway-crossing', view: 'front', source: 'gazebo', reference: 'Gazebo doorway pass 4, samples 51–80 at 5 fps, entry at sample 59',
    frames: 90, answer: 'person', onsetFrame: 24, input: lossless('doorway', samples, 5, 30, 'jpg') },
  { id: 'forecourt-crossing', view: 'front', source: 'dataset', reference: 'JAAD video_0004, visible pedestrian entry near the white car',
    frames: 90, answer: 'person', onsetFrame: 28, input: outdoor },
  { id: 'clear-view', view: 'front', source: 'fixture', reference: 'Robot Buildworks reverse dock, front, fixture 3–11 s',
    frames: 120, answer: null, onsetFrame: null, input: lossless('clear', join(dock, 'front'), recognitionFps, 120, 'png') },
];
const clips = recognitionCases({ version: 1, clips: cases });
const encoder = fileURLToPath(new URL('./camera-recorded-preview.mjs', import.meta.url));
const pack = join(out, 'pack');
mkdirSync(pack, { recursive: true });
const evidence = [];
for (const clip of cases) {
  const resultDir = join(out, 'encodes', clip.id);
  execFileSync(process.execPath, [encoder, clip.input, resultDir], { windowsHide: true });
  const report = JSON.parse(readFileSync(join(resultDir, 'report.json'), 'utf8'));
  assert.deepEqual([report.width, report.height, report.fps, report.frames], [640, 360, recognitionFps, clip.frames]);
  for (const quality of Object.keys(qualityLabels)) {
    copyFileSync(join(resultDir, `${quality}.mp4`), join(pack, `${clip.id}-${quality}.mp4`));
    const result = report.results.find(item => item.name === quality);
    evidence.push({ clip: clip.id, quality, actualKbps: result.actualKbps });
  }
}
writeFileSync(join(pack, 'pack.json'), `${JSON.stringify({ version: 1, clips }, null, 2)}\n`);
console.log(JSON.stringify({ pack, evidence }, null, 2));
