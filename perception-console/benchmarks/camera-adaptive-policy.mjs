export const telemetryAllowanceKbps = 120;

export function videoLinkBudget(totalKbps) {
  return Number.isFinite(totalKbps) ? Math.max(0, totalKbps - telemetryAllowanceKbps) : 0;
}

export function createAuxiliaryPolicy() {
  let profile = 'preview';
  let recoverySince = null;
  let lastSample = null;

  return (totalKbps, timeMs) => {
    const budget = videoLinkBudget(totalKbps);
    const ordered = Number.isFinite(timeMs) && (lastSample === null || timeMs > lastSample);
    const resumed = lastSample !== null && timeMs - lastSample > 750;
    if (!ordered || resumed || budget < 600) profile = 'preview';
    if (!ordered || resumed || budget < 650) recoverySince = null;
    if (!ordered) return profile;

    lastSample = timeMs;
    if (budget >= 650) {
      recoverySince ??= timeMs;
      if (timeMs - recoverySince >= 3000) profile = 'full';
    }
    return profile;
  };
}
