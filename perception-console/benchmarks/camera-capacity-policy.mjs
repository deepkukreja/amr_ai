const quietMs = 1500;
const admissionMs = 2400;
const cooldownMs = 12000;
const requiredPaddingAcks = 32;
const dropWindowMs = 300;
const toleratedDrops = 3;

export function createCapacityPolicy() {
  let kbps = 60;
  let lastAck = -Infinity;
  let recentDrops = [];
  let quietSince = null;
  let offerAt = null;
  let paddingAcks = 0;
  let retryAt = -Infinity;

  return (now, acknowledgements, dropped = 0) => {
    for (const { at, rttMs, padding } of acknowledgements) {
      if (padding) {
        if (offerAt !== null && at > offerAt && at <= now) paddingAcks++;
        continue;
      }
      if (!Number.isFinite(rttMs) || rttMs < 0 || !(at > lastAck && at <= now)) continue;
      lastAck = at;
    }
    if (dropped > 0) recentDrops.push({ at: now, dropped });
    recentDrops = recentDrops.filter(sample => now - sample.at <= dropWindowMs);
    const congested = recentDrops.reduce((sum, sample) => sum + sample.dropped, 0) > toleratedDrops;
    const expired = now - lastAck > 350;
    if (expired || congested) {
      if (kbps === 150 || offerAt !== null) retryAt = now + cooldownMs;
      kbps = 60;
      offerAt = null;
      quietSince = null;
      return { kbps, probing: false, reason: expired ? 'ack-timeout' : 'queue-drops' };
    }
    if (kbps === 150) return { kbps, probing: false, reason: 'hold' };
    if (offerAt !== null) {
      if (now - offerAt < admissionMs) return { kbps, probing: true, reason: 'testing-headroom' };
      offerAt = null;
      quietSince = null;
      if (paddingAcks < requiredPaddingAcks) {
        retryAt = now + cooldownMs;
        return { kbps, probing: false, reason: 'probe-delivery' };
      }
      kbps = 150;
      return { kbps, probing: false, reason: 'sustained-headroom' };
    }
    if (now < retryAt) return { kbps, probing: false, reason: 'cooldown' };
    quietSince ??= now;
    if (now - quietSince >= quietMs) {
      offerAt = now;
      paddingAcks = 0;
      return { kbps, probing: true, reason: 'testing-headroom' };
    }
    return { kbps, probing: false, reason: 'hold' };
  };
}
