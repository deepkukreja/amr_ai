export function createReceiverFeedback() {
  let bitrate = 60;
  let floor = Infinity;
  let lastAck = -Infinity;
  let elevated = 0;
  let healthySince = null;
  let nextProbe = -Infinity;

  return (now, acknowledgements) => {
    for (const { at, rttMs } of acknowledgements) {
      if (!Number.isFinite(rttMs) || rttMs < 0 || at <= lastAck || at > now) continue;
      lastAck = at;
      floor = Math.min(floor, rttMs);
      elevated = rttMs > floor + 65 ? elevated + 1 : 0;
    }
    const stale = now - lastAck > 450;
    if (stale || elevated >= 3) {
      if (bitrate > 60) nextProbe = now + 12_000;
      bitrate = 60;
      healthySince = null;
      return { kbps: bitrate, reason: stale ? 'ack-timeout' : 'queue-delay' };
    }
    healthySince = elevated ? null : healthySince ?? now;
    const stableFor = healthySince === null ? 0 : now - healthySince;
    if (bitrate === 60 && now >= nextProbe && stableFor >= 3000) {
      bitrate = 150;
      healthySince = now;
      return { kbps: bitrate, reason: 'probe' };
    }
    if (bitrate === 150 && stableFor >= 1500) {
      bitrate = 260;
      return { kbps: bitrate, reason: 'probe-held' };
    }
    return { kbps: bitrate, reason: 'hold' };
  };
}
