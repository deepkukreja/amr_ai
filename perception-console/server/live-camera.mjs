export function liveCameraConfig(whep, source, id = 'front', sourceProgress = false) {
  if (!['fixture', 'bench'].includes(source) || typeof whep !== 'string') return null;
  if (!/^http:\/\/127\.0\.0\.1:\d{1,5}(?:\/[a-z0-9_-]+)+\/whep$/.test(whep)) return null;
  const url = URL.parse(whep);
  if (!url || url.port === '0') return null;
  return { id, label: id === 'rear' ? 'Rear camera' : 'Front camera', source, whep: url.href,
    ...(sourceProgress === true ? { sourceProgress: true } : {}) };
}

export function liveCameraSlots({ front, rear }) {
  const frontCamera = liveCameraConfig(front?.whep, front?.source, 'front', front?.sourceProgress);
  const rearCamera = liveCameraConfig(rear?.whep, rear?.source, 'rear', rear?.sourceProgress);
  return [frontCamera, rearCamera?.whep === frontCamera?.whep ? null : rearCamera].filter(Boolean);
}
