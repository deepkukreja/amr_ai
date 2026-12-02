export function liveCameraConfig(whep, source) {
  if (!['fixture', 'bench'].includes(source) || typeof whep !== 'string') return null;
  if (!/^http:\/\/127\.0\.0\.1:\d{1,5}(?:\/[a-z0-9_-]+)+\/whep$/.test(whep)) return null;
  const url = URL.parse(whep);
  if (!url || url.port === '0') return null;
  return { id: 'front', label: 'Front camera', source, whep: url.href };
}
