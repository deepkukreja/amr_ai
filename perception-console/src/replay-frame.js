export function replayFrameAt(recording, cursor) {
  const { frames } = recording;
  let low = 0;
  let high = frames.length;
  while (low < high) {
    const middle = Math.floor((low + high) / 2);
    if (frames[middle].stampMs <= cursor) low = middle + 1;
    else high = middle;
  }
  return frames[Math.max(0, low - 1)];
}
