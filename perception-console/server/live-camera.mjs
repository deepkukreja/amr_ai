export function liveCameraConfig(whep, source, id = 'front') {
  if (!['fixture', 'bench'].includes(source) || typeof whep !== 'string') return null;
  if (!/^http:\/\/127\.0\.0\.1:\d{1,5}(?:\/[a-z0-9_-]+)+\/whep$/.test(whep)) return null;
  const url = URL.parse(whep);
  if (!url || url.port === '0') return null;
  return { id, label: id === 'rear' ? 'Rear camera' : 'Front camera', source, whep: url.href };
}

export function liveCameraSlots({ front, rear }) {
  const frontCamera = liveCameraConfig(front?.whep, front?.source);
  const rearCamera = liveCameraConfig(rear?.whep, rear?.source, 'rear');
  return [frontCamera, rearCamera?.whep === frontCamera?.whep ? null : rearCamera].filter(Boolean);
}
