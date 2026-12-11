import assert from 'node:assert/strict';
import test from 'node:test';
import { answerQuestion, supervisorExplanation } from '../src/behavior-context.js';

const sha = letter => letter.repeat(64);
function nominal() {
  return {
    schema_version: 1, run_id: 'a'.repeat(32), mission_id: `receiving_to_storage:${'a'.repeat(32)}`,
    case: 'nominal', fixture_sha256: sha('a'),
    route: {
      id: 'receiving_to_storage', frame: 'map',
      from: { station: 'receiving', pose_xy_yaw: [0, 0, 0] },
      to: { station: 'storage', pose_xy_yaw: [2, 0, 0] },
    },
    site: { id: 'small_warehouse', map_assets_sha256: { map_yaml: sha('b'), map_image: sha('c') } },
    profile: {
      id: 'guarded_warehouse_2d', revision_sha256: sha('d'), environment: 'gazebo_harmonic_ros_jazzy',
      supervised: true, amcl: true, scan_occlusion: true, dds: 'loopback_udp',
    },
    goal: {
      action: '/navigate_to_pose', id: 'b'.repeat(32),
      request: { wall_monotonic_s: 1500.02, sim_source_s: 20.1 },
      admission: { accepted: true, wall_monotonic_s: 1500.05, sim_observed_s: 20.12 },
      terminal: { status: 4, error_code: 0, reason: 'NAV2_SUCCEEDED', wall_monotonic_s: 1508, sim_observed_s: 27.5 },
    },
    supervisor: { topic: '/motion_supervisor/status', first_inhibit: null },
    sensor: { topic: '/scan', injected_fault: null, scan_at_boundary: null },
    verification: { passed: true, checks: {}, cleanup_confirmed: true },
  };
}

function frozen() {
  const input = nominal();
  input.case = 'frozen';
  input.run_id = 'c'.repeat(32);
  input.mission_id = `receiving_to_storage:${input.run_id}`;
  input.goal.terminal = { status: 6, error_code: 60008, reason: 'SCAN_OCCLUSION_STALE',
    wall_monotonic_s: 1504, sim_observed_s: 23 };
  input.supervisor.first_inhibit = { state: 'INHIBITED', inhibited: true, health_reason: 'SCAN_STALE',
    wall_monotonic_s: 1502, sim_observed_s: 21 };
  input.sensor.injected_fault = 'frozen';
  input.sensor.fault_wall_monotonic_s = 1501;
  input.sensor.fault_sim_observed_s = 20.8;
  input.verification.checks.restored_input_did_not_reacquire_or_resume = true;
  input.verification.passed = false;
  input.stop = { standstill_gate_passed: false, zero_after_fault_wall_s: 0.531, standstill_after_fault_wall_s: null };
  return input;
}

const load = () => import('../server/warehouse-behavior.mjs');

test('blocked Storage keeps the costmap observation separate from the recorded action result', async () => {
  const { warehouseBehavior } = await load();
  const run = nominal();
  run.case = 'blocked';
  run.obstruction = { source: '/global_costmap/costmap', station: 'storage', value: 100,
    wall_monotonic_s: 1500, sim_source_s: 20 };
  run.goal.terminal = { status: 6, error_code: 60003, reason: 'INITIAL_NAV2_VELOCITY_TIMEOUT',
    wall_monotonic_s: 1505, sim_observed_s: 23 };
  run.clearance = { wall_monotonic_s: 1507, sim_source_s: 24, zero_drive_samples: 12 };
  const { id, samples } = warehouseBehavior(run, sha('e'), 'blocked');
  assert.equal(id, 'warehouse-blocked');
  assert.equal(samples[0].event, 'obstruction-confirmed');
  assert.equal(samples[0].mission.phase, 'planned');
  assert.equal(samples[0].sourceStampMs, 20000);
  assert.equal(samples[1].mission.phase, 'requested');
  const abort = samples.find(sample => sample.event === 'mission-interrupted');
  assert.equal(abort.obstruction.state, 'confirmed');
  assert.equal(abort.healthReason, null);
  assert.equal(abort.supervisor.reason, run.goal.terminal.reason);
  assert.equal(abort.supervisor.sourceStampMs, null);
  const incident = abort.assistance.operatorEvent;
  assert.equal(incident.incident_id, abort.assistance.id);
  assert.equal(incident.type, 'operator_assistance_requested');
  assert.equal(incident.run_id, run.run_id);
  assert.equal(incident.goal_id, run.goal.id);
  assert.equal(incident.provenance.captureSha256, sha('e'));
  assert.equal(incident.action_result.reason, run.goal.terminal.reason);
  assert.equal(incident.action_result.clocks.ros_sim_source_ms, null);
  assert.equal(incident.action_result.clocks.ros_sim_observed_ms, 23000);
  assert.equal(incident.observation.event_id, samples[0].recentEvents[0].id);
  assert.equal(incident.observation.clocks.ros_sim_source_ms, 20000);
  assert.equal(incident.observation.value, 100);
  assert.equal(incident.observation.identity, 'unknown');
  assert.equal(incident.observation.track_id, null);
  assert.equal(incident.observation.current_occupancy, 'unknown');
  assert.match(incident.text, /unidentified obstruction was recorded at Storage/);
  assert.equal(samples[0].assistance, null);
  assert.equal(answerQuestion(abort, 'Why did you stop?').text, supervisorExplanation(abort));
  assert.match(supervisorExplanation(abort), /first velocity command/);
  assert.equal(samples.at(-1).mission.phase, 'interrupted');
  assert.equal(samples.at(-1).event, 'storage-cleared');
  assert.equal(samples.at(-1).obstruction.state, 'unknown');
  assert.equal(samples.at(-1).recentEvents.filter(event => event.kind === 'assistance-requested').length, 1);
  assert.deepEqual(samples.at(-1).assistance.operatorEvent, incident);
  assert.throws(() => warehouseBehavior({ ...run, obstruction: { ...run.obstruction, wall_monotonic_s: 1506 } },
    sha('e'), 'blocked'), /obstruction/);
  assert.throws(() => warehouseBehavior({ ...run, obstruction: { ...run.obstruction, sim_source_s: null } },
    sha('e'), 'blocked'), /obstruction/);
});

test('nominal warehouse run uses request, admission and terminal evidence with separate clocks', async () => {
  const { warehouseBehavior } = await load();
  const { samples } = warehouseBehavior(nominal(), sha('e'), 'nominal');
  assert.equal(samples[0].mission.phase, 'requested');
  assert.equal(samples[0].sourceStampMs, 20100);
  assert.equal(samples[1].mission.phase, 'accepted');
  assert.equal(samples[1].sourceStampMs, null);
  assert.equal(samples[1].recentEvents.at(-1).simObservedMs, 20120);
  assert.match(answerQuestion(samples[1], 'Where are you going?').text, /Storage/);
  assert.match(answerQuestion(samples[1], 'आप कहाँ जा रहे हैं?').text, /स्टोरेज/);
  assert.match(answerQuestion(samples[1], 'Tum kahan ja rahe ho?').text, /Storage/);
  const last = samples.at(-1);
  assert.equal(last.mission.phase, 'completed');
  assert.match(answerQuestion(last, 'Where are you going?').text, /reached Storage/);
  assert.equal(last.supervisor.reason, 'NAV2_SUCCEEDED');
  assert.equal(last.sensors.camera.state, 'unknown');
  assert.equal(last.assistance, null);
});

test('frozen scan binds interruption and assistance to the run, then shows untimed recovery', async () => {
  const { warehouseBehavior } = await load();
  const { samples } = warehouseBehavior(frozen(), sha('e'), 'frozen');
  const stale = samples.find(sample => sample.sensors.lidar.evidence === 'stale');
  assert.equal(stale.assistance, null);
  assert.match(supervisorExplanation(stale), /stale LiDAR scan/);
  const terminal = samples.find(sample => sample.supervisor);
  assert.equal(terminal.supervisor.reason, 'SCAN_OCCLUSION_STALE');
  assert.deepEqual(terminal.verification, {
    passed: false, faultInjected: true, standstillPassed: false, zeroAfterFaultS: 0.531, standstillAfterFaultS: null,
  });
  assert.equal(terminal.assistance.reason, terminal.supervisor.reason);
  assert.equal(answerQuestion(terminal, 'Why did you stop?').text, supervisorExplanation(terminal));
  const last = samples.at(-1);
  assert.equal(last.mission.phase, 'interrupted');
  assert.equal(last.sensors.lidar.state, 'unknown');
  assert.equal(last.recentEvents.at(-1).kind, 'input-restored');
  assert.equal(last.recentEvents.at(-1).sourceStampMs, null);
  assert.equal(last.recentEvents.at(-1).simObservedMs, null);
  assert.equal(last.recentEvents.filter(event => event.kind === 'assistance-requested').length, 1);
  assert.equal(last.assistance.id, terminal.assistance.id);
  assert.match(answerQuestion(last, 'Abhi kya hua?').text, /resume nahi hua/);
});

test('invalid identity or causally inconsistent goal data cannot populate status', async () => {
  const { warehouseBehavior } = await load();
  assert.throws(() => warehouseBehavior(nominal(), sha('e'), 'frozen'), /identity/);
  assert.throws(() => warehouseBehavior({ ...nominal(), mission_id: frozen().mission_id }, sha('e'), 'nominal'), /identity/);
  const noAdmission = frozen();
  noAdmission.goal.admission = null;
  assert.throws(() => warehouseBehavior(noAdmission, sha('e'), 'frozen'), /admission/);
  const outOfOrder = nominal();
  outOfOrder.goal.terminal.wall_monotonic_s = 1490;
  assert.throws(() => warehouseBehavior(outOfOrder, sha('e'), 'nominal'), /terminal/);
  const noRecovery = frozen();
  noRecovery.verification.checks.restored_input_did_not_reacquire_or_resume = false;
  assert.ok(warehouseBehavior(noRecovery, sha('e'), 'frozen').samples.every(sample =>
    !sample.recentEvents.some(event => event.kind === 'input-restored')));
});

test('an incomplete fixture keeps the planned destination and reports unknown goal outcome', async () => {
  const { warehouseBehavior } = await load();
  const run = frozen();
  Object.assign(run.goal, { id: null, request: null, admission: null, terminal: null });
  run.supervisor.first_inhibit = null;
  const last = warehouseBehavior(run, sha('e'), 'frozen').samples.at(-1);
  assert.equal(last.mission.phase, 'planned');
  assert.equal(last.supervisor, null);
  assert.equal(last.assistance, null);
  assert.equal(last.verification.passed, false);
  assert.equal(last.verification.faultInjected, false);
  assert.equal(last.recentEvents.at(-1).kind, 'result-unavailable');
  assert.match(answerQuestion(last, 'Where are you going?').text, /planned.*Storage.*unknown/);
});

test('a nominal abort retains the independent stale-scan report, and settlement is an observation', async () => {
  const { warehouseBehavior } = await load();
  const run = nominal();
  run.goal.terminal = { ...run.goal.terminal, status: 6, error_code: 60002, reason: 'LOCAL_INHIBIT_OR_STATUS_LOSS' };
  run.supervisor.first_inhibit = { state: 'INHIBITED', inhibited: true, health_reason: 'SCAN_STALE',
    wall_monotonic_s: 1507.5, sim_observed_s: 27.2 };
  run.goal.truth_at_terminal_settle = { wall_monotonic_s: 1509, sim_source_s: 28.3, x: 0, y: 0, yaw: 0 };
  run.supervisor.at_terminal_settle = { wall_monotonic_s: 1509.1, sim_observed_s: 28.4,
    inhibited: false, state: 'IDLE', control_reason: 'INHIBIT_CLEARED' };
  run.stop = { at_terminal_settle: { wall_monotonic_s: 1508.6, sim_source_s: 28, speed: 0.0007, turn: 0 } };
  const { samples } = warehouseBehavior(run, sha('e'), 'nominal');
  const terminal = samples.find(sample => sample.event === 'mission-interrupted');
  assert.equal(terminal.healthReason, 'SCAN_STALE');
  assert.equal(terminal.recentEvents.find(event => event.kind === 'scan-stale').simObservedMs, 27200);
  assert.equal(terminal.sensors.lidar.state, 'unknown');
  assert.equal(terminal.arrival, null);
  assert.match(answerQuestion(terminal, 'Why did you stop?').text, /local inhibit or loss of the status signal/);
  const last = samples.at(-1);
  assert.equal(last.event, 'terminal-settle');
  assert.equal(last.mission.phase, 'interrupted');
  assert.equal(last.healthReason, null);
  assert.equal(last.assistance.reason, 'LOCAL_INHIBIT_OR_STATUS_LOSS');
  assert.equal(last.recentEvents.filter(event => event.kind === 'assistance-requested').length, 1);
  assert.equal(last.terminalSettle.wheel.sourceStampMs, 28000);
  assert.equal(last.terminalSettle.wheel.afterTerminalMs, 600);
  assert.equal(last.terminalSettle.supervisor.simObservedMs, 28400);
  assert.equal(last.terminalSettle.supervisor.sourceStampMs, null);
  assert.ok(samples.every(sample => sample.arrival === null && sample.event !== 'input-restored'));
  run.supervisor.first_inhibit.wall_monotonic_s = 1509;
  assert.ok(warehouseBehavior(run, sha('e'), 'nominal').samples.every(sample => sample.healthReason === null));
});
