export function worldPoint([x, y, z], { matrix: m }) {
  return [
    m[0] * x + m[1] * y + m[2] * z + m[3],
    m[4] * x + m[5] * y + m[6] * z + m[7],
    m[8] * x + m[9] * y + m[10] * z + m[11],
  ];
}

export function worldTrack(frames) {
  const points = [];
  for (let i = 1; i < frames.length; i++) {
    const previous = frames[i - 1];
    const current = frames[i];
    if (previous.pose && current.pose && previous.index + 1 === current.index) {
      points.push(worldPoint([0, 0, 0], previous.pose), worldPoint([0, 0, 0], current.pose));
    }
  }
  return points;
}
