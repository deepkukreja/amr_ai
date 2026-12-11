import { createHash } from 'node:crypto';
import { open } from 'node:fs/promises';

const hex = (value, size) => typeof value === 'string' && value.length === size && /^[a-f0-9]+$/.test(value);
const seconds = value => Number.isFinite(value) && value >= 0;
const milliseconds = value => seconds(value) ? Math.round(value * 1000) : null;
const pose = (value, expected) => Array.isArray(value) && value.length === 3
  && value.every((coordinate, index) => coordinate === expected[index]);
const unknown = evidence => ({ state: 'unknown', evidence, stampMs: null });
const clocks = event => ({ fixture_monotonic_ms: event.wallMs, ros_sim_source_ms: event.sourceStampMs,
  ros_sim_observed_ms: event.simObservedMs });
const caseLabels = { nominal: 'Nominal', frozen: 'Frozen scan', blocked: 'Blocked Storage' };

function timing(sample, terminal) {
  if (!seconds(sample?.wall_monotonic_s) || sample.wall_monotonic_s < terminal.wall_monotonic_s) return null;
  return {
    wallMs: milliseconds(sample.wall_monotonic_s),
    sourceStampMs: milliseconds(sample.sim_source_s),
    simObservedMs: milliseconds(sample.sim_observed_s),
    afterTerminalMs: milliseconds(sample.wall_monotonic_s - terminal.wall_monotonic_s),
  };
}

function validate(input, expectedCase) {
  const { route, site, profile, goal, supervisor, sensor, verification } = input ?? {};
  if (input?.schema_version !== 1 || !Object.hasOwn(caseLabels, expectedCase) || input.case !== expectedCase
    || !hex(input.run_id, 32) || !hex(input.fixture_sha256, 64)
    || route?.id !== 'receiving_to_storage' || route.frame !== 'map'
    || input.mission_id !== `${route.id}:${input.run_id}`
    || route.from?.station !== 'receiving' || !pose(route.from.pose_xy_yaw, [0, 0, 0])
    || route.to?.station !== 'storage' || !pose(route.to.pose_xy_yaw, [2, 0, 0])
    || site?.id !== 'small_warehouse' || !hex(site.map_assets_sha256?.map_yaml, 64)
    || !hex(site.map_assets_sha256?.map_image, 64)
    || profile?.id !== 'guarded_warehouse_2d' || !hex(profile.revision_sha256, 64)
    || profile.environment !== 'gazebo_harmonic_ros_jazzy' || profile.supervised !== true
    || profile.amcl !== true || profile.scan_occlusion !== true || profile.dds !== 'loopback_udp'
    || goal?.action !== '/navigate_to_pose' || supervisor?.topic !== '/motion_supervisor/status'
    || sensor?.topic !== '/scan' || sensor.injected_fault !== (expectedCase === 'frozen' ? 'frozen' : null)
    || typeof verification?.passed !== 'boolean') throw new Error('Invalid warehouse run identity');
  const { request, admission, terminal } = goal;
  if (request && !seconds(request.wall_monotonic_s)) throw new Error('Invalid guarded request time');
  if (admission && (!request || !hex(goal.id, 32) || typeof admission.accepted !== 'boolean'
    || !seconds(admission.wall_monotonic_s) || admission.wall_monotonic_s < request.wall_monotonic_s)
    || terminal && admission?.accepted !== true) throw new Error('Invalid guarded admission');
  if (terminal && (!seconds(terminal.wall_monotonic_s) || terminal.wall_monotonic_s < admission.wall_monotonic_s
    || ![4, 5, 6].includes(terminal.status) || !Number.isInteger(terminal.error_code) || terminal.error_code < 0
    || typeof terminal.reason !== 'string' || !/^[A-Z0-9_]{1,96}$/.test(terminal.reason)
    || terminal.status === 4 && (terminal.reason !== 'NAV2_SUCCEEDED' || terminal.error_code !== 0))) {
    throw new Error('Invalid guarded terminal result');
  }
  if (expectedCase === 'blocked') {
    const { obstruction, clearance } = input;
    if (!request || obstruction?.source !== '/global_costmap/costmap' || obstruction.station !== route.to.station
      || obstruction.value !== 100 || !seconds(obstruction.sim_source_s)
      || !seconds(obstruction.wall_monotonic_s) || obstruction.wall_monotonic_s > request.wall_monotonic_s) {
      throw new Error('Invalid Storage obstruction observation');
    }
    if (clearance && (terminal?.status !== 6 || !seconds(clearance.wall_monotonic_s)
      || clearance.wall_monotonic_s < terminal.wall_monotonic_s || !seconds(clearance.sim_source_s)
      || !Number.isInteger(clearance.zero_drive_samples) || clearance.zero_drive_samples < 1)) {
      throw new Error('Invalid Storage clearance observation');
    }
  }
}

export function warehouseBehavior(input, sha256, expectedCase) {
  validate(input, expectedCase);
  const { goal, sensor, supervisor, verification } = input;
  const blocked = expectedCase === 'blocked';
  const id = `warehouse-${expectedCase}`;
  const scope = `${input.mission_id}:${goal.id ?? 'no-goal-id'}`;
  const provenance = {
    id, captureSha256: sha256, session: input.run_id, source: 'RECEIVING_STORAGE_EVIDENCE',
    clock: 'HOST_MONOTONIC', mapFrame: input.route.frame, environment: input.profile.environment,
    fixtureSha256: input.fixture_sha256, profileSha256: input.profile.revision_sha256,
    mapAssets: input.site.map_assets_sha256, goalId: goal.id,
  };
  if (blocked && hex(input.probe_sha256, 64)) provenance.probeSha256 = input.probe_sha256;
  const site = 'Small warehouse';
  const mission = {
    id: input.mission_id, name: 'Receiving to Storage', mode: 'guarded', phase: 'planned',
    origin: goal.request ? 'Recorded guarded goal request' : 'Declared fixture route', destination: {
      en: 'Storage', hi: 'स्टोरेज', hinglish: 'Storage', pose: { frame: 'map', xM: 2, yM: 0, yawRad: 0 },
    },
  };
  const events = [];
  function record(kind, key, timing, extra = {}) {
    events.push({
      id: `${scope}:${kind}`, kind, key, ...extra,
      wallMs: milliseconds(timing?.wall_monotonic_s), sourceStampMs: milliseconds(timing?.sim_source_s),
      simObservedMs: milliseconds(timing?.sim_observed_s),
    });
  }
  if (blocked) record('obstruction-confirmed', 'obstruction', input.obstruction);
  if (goal.request) record('goal-requested', 'request', goal.request);
  if (goal.admission) record(goal.admission.accepted ? 'goal-accepted' : 'goal-rejected', 'admission', goal.admission);
  const faultAt = sensor.fault_wall_monotonic_s;
  const inhibit = supervisor.first_inhibit;
  const validFault = expectedCase === 'frozen' && goal.admission?.accepted === true && seconds(faultAt)
    && faultAt >= goal.admission.wall_monotonic_s && (!goal.terminal || faultAt <= goal.terminal.wall_monotonic_s);
  const inhibitStart = validFault ? faultAt : goal.admission?.wall_monotonic_s;
  const observedInhibit = goal.admission?.accepted === true && inhibit?.inhibited === true
    && inhibit.state === 'INHIBITED' && typeof inhibit.health_reason === 'string'
    && /^[A-Z0-9_]{1,96}$/.test(inhibit.health_reason)
    && seconds(inhibit.wall_monotonic_s) && inhibit.wall_monotonic_s >= inhibitStart
    && (validFault || goal.terminal && goal.terminal.status !== 4)
    && (!goal.terminal || inhibit.wall_monotonic_s <= goal.terminal.wall_monotonic_s);
  const stale = observedInhibit && inhibit.health_reason === 'SCAN_STALE';
  if (validFault) record('scan-frozen', 'fault', { wall_monotonic_s: faultAt, sim_observed_s: sensor.fault_sim_observed_s });
  if (observedInhibit) record(stale ? 'scan-stale' : 'supervisor-inhibit', 'inhibit', inhibit, { reason: inhibit.health_reason });
  let arrival = null;
  let terminalSettle = null;
  if (goal.terminal) {
    const kinds = { 4: 'mission-completed', 5: 'mission-canceled', 6: 'mission-interrupted' };
    record(kinds[goal.terminal.status], 'terminal', goal.terminal, { reason: goal.terminal.reason });
    if (goal.terminal.status === 4 && goal.arrival_score?.passed === true) arrival = timing(goal.arrival_truth, goal.terminal);
    const settle = {
      wheel: timing(input.stop?.at_terminal_settle, goal.terminal),
      pose: timing(goal.truth_at_terminal_settle, goal.terminal),
      supervisor: timing(supervisor.at_terminal_settle, goal.terminal),
    };
    const latest = Object.values(settle).filter(Boolean).sort((a, b) => b.wallMs - a.wallMs)[0];
    if (latest) {
      terminalSettle = settle;
      record('terminal-settle', 'settle', { wall_monotonic_s: latest.wallMs / 1000,
        sim_source_s: latest.sourceStampMs === null ? null : latest.sourceStampMs / 1000,
        sim_observed_s: latest.simObservedMs === null ? null : latest.simObservedMs / 1000 });
    }
  }
  if (!goal.terminal && goal.admission?.accepted !== false) record('result-unavailable', 'fixture-end', null);
  if (stale && goal.terminal && verification.checks?.restored_input_did_not_reacquire_or_resume === true) {
    record('input-restored', 'recovery', null);
  }
  if (blocked && input.clearance) record('storage-cleared', 'clearance', input.clearance);

  let phase = mission.phase;
  let result = null;
  let assistance = null;
  let healthReason = null;
  let lidar = unknown('missing');
  let obstruction = { state: 'unknown', identity: 'unknown', evidence: 'missing' };
  let measuredObstruction = null;
  let cursorMs = 0;
  const recentEvents = [];
  const samples = [];
  for (const event of events) {
    const { kind, key, sourceStampMs, simObservedMs } = event;
    if (event.wallMs !== null) cursorMs = event.wallMs - events[0].wallMs;
    recentEvents.push(event);
    if (key === 'obstruction') {
      obstruction = { state: 'confirmed', identity: 'unknown', evidence: 'costmap', stampMs: sourceStampMs };
      measuredObstruction = {
        event_id: event.id, source: input.obstruction.source, station: input.obstruction.station,
        value: input.obstruction.value, pose: mission.destination.pose, clocks: clocks(event),
        identity: 'unknown', track_id: null, current_occupancy: 'unknown',
      };
    }
    if (key === 'clearance') obstruction = { state: 'unknown', identity: 'unknown', evidence: 'storage-cleared', stampMs: sourceStampMs };
    if (key === 'request') phase = 'requested';
    if (key === 'admission') phase = goal.admission.accepted ? 'accepted' : 'rejected';
    if (key === 'inhibit') {
      healthReason = event.reason;
      if (stale) lidar = unknown('stale');
    }
    if (key === 'settle' && terminalSettle.supervisor && supervisor.at_terminal_settle.inhibited === false) {
      healthReason = null;
      lidar = unknown('missing');
    }
    if (key === 'terminal') {
      const { status, error_code, reason } = goal.terminal;
      phase = { 4: 'completed', 5: 'canceled', 6: 'interrupted' }[status];
      result = { accepted: true, status, errorCode: error_code, reason, sha256,
        sourceStampMs, source: 'GUARDED_GOAL_RESULT' };
      const localAbort = reason === 'LOCAL_INHIBIT_OR_STATUS_LOSS' && error_code === 60002;
      if (status === 6 && (stale || localAbort || blocked)) {
        assistance = { ...event, id: `${scope}:assistance-requested`, kind: 'assistance-requested' };
        if (measuredObstruction) {
          assistance.operatorEvent = {
            version: 1, type: 'operator_assistance_requested', incident_id: assistance.id, event_id: assistance.id,
            site, mission_id: mission.id, run_id: input.run_id, goal_id: goal.id, provenance,
            destination: mission.destination.pose, event: kind, clocks: clocks(assistance),
            supervisor_reason: reason, supervisor_health: healthReason,
            action_result: { status, error_code, reason, clocks: clocks(event) },
            observation: measuredObstruction,
            text: 'An unidentified obstruction was recorded at Storage. My mission was interrupted. I need operator assistance.',
          };
        }
        recentEvents.push(assistance);
      }
    }
    if (key === 'recovery') {
      lidar = unknown('missing');
      healthReason = null;
    }
    samples.push({
      scope, cursorMs, provenance, site, sourceStampMs, simObservedMs,
      phaseTime: event.wallMs === null ? 'untimed' : 'fixture-monotonic',
      mission: { ...mission, phase }, event: kind, healthReason,
      sensors: { camera: unknown('missing'), localization: unknown('missing'), lidar },
      obstruction,
      supervisor: result, assistance, recentEvents: recentEvents.slice(-5),
      arrival: result ? arrival : null,
      terminalSettle: key === 'settle' ? terminalSettle : null,
      verification: (result || key === 'fixture-end' || phase === 'rejected') ? { passed: verification.passed, faultInjected: validFault,
        standstillPassed: input.stop?.standstill_gate_passed === true ? true : input.stop?.standstill_gate_passed === false ? false : null,
        zeroAfterFaultS: seconds(input.stop?.zero_after_fault_wall_s) ? input.stop.zero_after_fault_wall_s : null,
        standstillAfterFaultS: seconds(input.stop?.standstill_after_fault_wall_s) ? input.stop.standstill_after_fault_wall_s : null,
      } : null,
    });
  }
  return { id, label: `Receiving to Storage · ${caseLabels[expectedCase]}`, samples };
}

export async function loadWarehouseBehavior(path, expectedCase) {
  if (!path) return null;
  const file = await open(path, 'r');
  try {
    const info = await file.stat();
    if (!info.isFile() || info.size > 128 * 1024) throw new Error('Warehouse run evidence is too large');
    const bytes = await file.readFile();
    return warehouseBehavior(JSON.parse(bytes), createHash('sha256').update(bytes).digest('hex'), expectedCase);
  } finally {
    await file.close();
  }
}
