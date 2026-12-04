import { createHash } from 'node:crypto';
import { open } from 'node:fs/promises';
import { join } from 'node:path';
import { qualityLabels, recognitionCases } from '../src/camera-recognition.js';

async function readBounded(path, limit) {
  const file = await open(path, 'r');
  try {
    const info = await file.stat();
    if (!info.isFile() || info.size < 1 || info.size > limit) throw new Error('Invalid recognition asset size');
    const bytes = await file.readFile();
    if (bytes.length !== info.size) throw new Error('Recognition asset changed during load');
    return bytes;
  } finally {
    await file.close();
  }
}

export async function loadRecognitionPack(directory) {
  if (!directory) return null;
  const manifest = await readBounded(join(directory, 'pack.json'), 16 * 1024);
  const clips = recognitionCases(JSON.parse(manifest));
  const version = createHash('sha256').update(JSON.stringify(clips));
  const media = new Map();
  for (const { id } of clips) {
    for (const quality of Object.keys(qualityLabels)) {
      const filename = `${id}-${quality}.mp4`;
      const bytes = await readBounded(join(directory, filename), 1024 * 1024);
      if (bytes.toString('ascii', 4, 8) !== 'ftyp') throw new Error('Invalid recognition video container');
      version.update(createHash('sha256').update(bytes).digest());
      media.set(`${id}/${quality}.mp4`, bytes);
    }
  }
  return { descriptor: { version: 1, id: version.digest('hex'), clips }, media };
}
