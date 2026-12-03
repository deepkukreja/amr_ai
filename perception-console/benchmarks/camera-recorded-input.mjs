import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { launch } from './camera-gateway-tools.mjs';
import { annexBVideoSlices } from './camera-recorded-link.mjs';

const ffmpeg = process.env.RBW_FFMPEG || 'ffmpeg';
const variants = ['full-260', 'full-150', 'preview-60'];

export function loadRecording(directory) {
  const report = JSON.parse(readFileSync(resolve(directory, 'report.json'), 'utf8'));
  assert.deepEqual([report.width, report.height, report.fps], [640, 360, 15]);
  function readSourceSlots(profile) {
    const rows = readFileSync(resolve(directory, `${profile}.timing`), 'utf8').trim().split(/\r?\n/);
    assert.equal(rows.length, report.frames, `${profile} timing rows`);
    return rows.map((line, index) => {
      const [slot, source] = line.split(/\s+/).map(Number);
      assert.ok(slot === index && Number.isInteger(source) && source >= 0, `${profile} source slot ${index}`);
      return source;
    });
  }
  const reference = readSourceSlots('reference');
  const media = Object.fromEntries(variants.map(profile => {
    const file = resolve(directory, `${profile}.mp4`);
    const raw = execFileSync(ffmpeg, ['-nostdin', '-v', 'error', '-i', file, '-map', '0:v:0',
      '-c:v', 'copy', '-bsf:v', 'h264_mp4toannexb', '-f', 'h264', 'pipe:1'], { maxBuffer: 16 * 1024 * 1024 });
    const slices = annexBVideoSlices(raw);
    assert.equal(slices.length, report.frames, `${profile} must have one H.264 slice per frame`);
    const slots = readSourceSlots(profile).map(source => {
      assert.ok(source < reference.length, `${profile} references an unavailable frame`);
      return reference[source];
    });
    const asset = new Map();
    for (const [index, slice] of slices.entries()) {
      const hash = createHash('sha256').update(slice).digest('hex');
      const held = index > 0 && slots[index] === slots[index - 1];
      if (asset.has(hash) && asset.get(hash) !== held) asset.set(hash, null);
      else asset.set(hash, held);
    }
    const { actualKbps } = report.results.find(row => row.name === profile);
    return [profile, { file, actualKbps, asset }];
  }));
  return { name: report.input, frames: report.frames, media };
}

export function publishRecording(id, file, port) {
  return launch(ffmpeg, ['-nostdin', '-v', 'error', '-stream_loop', '-1', '-re', '-i', file, '-map', '0:v:0',
    '-c:v', 'copy', '-f', 'rtsp', '-rtsp_transport', 'tcp', '-pkt_size', '1200', `rtsp://127.0.0.1:${port}/${id}-fixture`]);
}
