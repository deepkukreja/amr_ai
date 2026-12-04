const markerId = Uint8Array.of(0xc6, 0x2a, 0xa9, 0x89, 0xf2, 0xbd, 0x4f, 0xe7, 0xba, 0x10, 0x6b, 0x2e, 0x36, 0xf2, 0x4d, 0x81);
const payloadLength = markerId.length + 8;
const holdMs = 800;

function markerSample(bytes) {
  // Only the dedicated SEI NAL with one v1 message is part of this contract.
  const rbsp = [];
  let zeros = 0;
  for (const byte of bytes) {
    if (zeros === 2 && byte === 3) {
      zeros = 0;
      continue;
    }
    rbsp.push(byte);
    zeros = byte === 0 ? zeros + 1 : 0;
  }
  if (rbsp.length !== 2 + payloadLength + 1 || rbsp[0] !== 5 || rbsp[1] !== payloadLength ||
      rbsp.at(-1) !== 0x80 || !markerId.every((byte, index) => byte === rbsp[index + 2])) return null;
  let sample = 0;
  for (const byte of rbsp.slice(2 + markerId.length, -1)) sample = sample * 256 + byte;
  return Number.isSafeInteger(sample) ? sample : null;
}

export function sourceSample(bytes) {
  let start = bytes.length;
  let sample = null;
  for (let index = 2; index + 1 < bytes.length; index++) {
    if (bytes[index] !== 1 || bytes[index - 1] || bytes[index - 2]) continue;
    if ((bytes[start] & 31) === 6) {
      let end = index - 2;
      while (end > start && bytes[end - 1] === 0) end--;
      if (end - start <= 40) {
        const found = markerSample(bytes.subarray(start + 1, end));
        if (found !== null) {
          if (sample !== null) return null;
          sample = found;
        }
      }
    }
    start = index + 1;
    const kind = bytes[start] & 31;
    if (kind >= 1 && kind <= 5) return sample;
    index += 2;
  }
  return null;
}

export function createSourceProgress() {
  const pending = new Map();
  let awaiting;
  let highest = -1;
  let lastMatch = -Infinity;
  let lastAdvance = -Infinity;
  let hasAdvanced = false;

  function match(sample, at) {
    if (sample < highest) return;
    lastMatch = at;
    if (sample > highest) {
      hasAdvanced = highest >= 0;
      highest = sample;
      lastAdvance = at;
    }
  }

  return {
    record(timestamp, sample, at) {
      if (awaiting?.timestamp === timestamp) {
        if (at - awaiting.at < holdMs) match(sample, awaiting.at);
        awaiting = undefined;
      } else {
        pending.set(timestamp, { sample, at });
        if (pending.size > 64) pending.delete(pending.keys().next().value);
      }
    },
    present(timestamp, at) {
      awaiting = undefined;
      if (!Number.isInteger(timestamp)) return;
      const marker = pending.get(timestamp);
      pending.delete(timestamp);
      if (!marker || at - marker.at >= holdMs) {
        awaiting = { timestamp, at };
        return;
      }
      match(marker.sample, at);
    },
    state(now) {
      if (now - lastMatch >= holdMs) return 'unverified';
      if (now - lastAdvance >= holdMs) return 'held';
      return hasAdvanced ? 'updating' : 'unverified';
    },
  };
}
