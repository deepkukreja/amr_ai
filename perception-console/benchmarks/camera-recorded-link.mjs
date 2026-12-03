export function annexBVideoSlices(bytes) {
  const slices = [];
  let start = bytes.length;
  function add(end) {
    const kind = bytes[start] & 31;
    if (kind !== 1 && kind !== 5) return;
    while (end > start && bytes[end - 1] === 0) end--;
    slices.push(bytes.subarray(start, end));
  }
  for (let index = 2; index < bytes.length; index++) {
    if (bytes[index] === 1 && bytes[index - 1] === 0 && bytes[index - 2] === 0) {
      add(index - 2);
      start = index + 1;
      index += 2;
    }
  }
  add(bytes.length);
  return slices;
}

export function observedSourceFrames(pictures, fingerprints, asset, from, until) {
  const result = { matched: 0, freshSamples: 0, heldSamples: 0, unknown: 0 };
  for (const [time, timestamp] of pictures) {
    if (time < from || time >= until) continue;
    const held = asset.get(fingerprints[timestamp]);
    if (typeof held !== 'boolean') {
      result.unknown++;
      continue;
    }
    result.matched++;
    if (held) result.heldSamples++;
    else result.freshSamples++;
  }
  return result;
}
