import { createInterface } from 'node:readline';
import { loadWarehouseBehavior } from '../server/warehouse-behavior.mjs';
import { answerQuestion } from '../src/behavior-context.js';

const [nominalPath, frozenPath] = process.argv.slice(2);
const [nominal, frozen] = await Promise.all([
  loadWarehouseBehavior(nominalPath, 'nominal'),
  loadWarehouseBehavior(frozenPath, 'frozen'),
]);
if (nominal?.samples[0].provenance.captureSha256 !== '9f7f92ead2742dc4d9da20b328069c25dfcb41d134ce4a472e3bc440f2fd69b8'
  || frozen?.samples[0].provenance.captureSha256 !== '7e20338f9703c0dcdbda09359729a554d2a9d4f4dc001ce463b729d3dbbee5a1') {
  throw new Error('Use the pinned quiet-nominal and quiet-timing-baseline warehouse records.');
}
const states = new Map([
  ['nominal', nominal.samples.find(sample => sample.event === 'goal-accepted')],
  ['interrupted', frozen.samples.find(sample => sample.event === 'mission-interrupted')],
  ['restored', frozen.samples.find(sample => sample.event === 'input-restored')],
]);
const clocks = event => ({
  fixture_monotonic_ms: event?.wallMs ?? null,
  ros_sim_source_ms: event?.sourceStampMs ?? null,
  ros_sim_observed_ms: event?.simObservedMs ?? null,
});
const metadata = sample => ({
  site: sample.site,
  mission_id: sample.mission.id,
  run_id: sample.provenance.session,
  goal_id: sample.provenance.goalId,
  destination: sample.mission.destination.pose,
  event: sample.event,
  provenance: sample.provenance,
  clocks: clocks(sample.recentEvents.find(event => event.kind === sample.event)),
});
const interrupted = states.get('interrupted');
const assistance = interrupted?.assistance;
if (!states.get('nominal') || !states.get('restored') || !assistance?.id) {
  throw new Error('A required bench snapshot or assistance identity is unavailable.');
}
const destination = interrupted.mission.destination.en;
console.log(JSON.stringify({
  sources: Object.fromEntries([...states].map(([phase, state]) => [phase, metadata(state)])),
  assistance: {
    version: 1,
    type: 'operator_assistance_requested',
    incident_id: assistance.id,
    event_id: assistance.id,
    ...metadata(interrupted),
    clocks: clocks(assistance),
    supervisor_reason: interrupted.supervisor?.reason ?? null,
    supervisor_health: interrupted.healthReason ?? null,
    text: `Operator assistance needed. The mission to ${destination} is interrupted.`
      + (interrupted.healthReason === 'SCAN_STALE' ? ' The supervisor reports stale LiDAR.' : ''),
  },
}));

for await (const line of createInterface({ input: process.stdin, crlfDelay: Infinity })) {
  const { phase, fresh, transcript } = JSON.parse(line);
  const sample = states.get(phase);
  if (!sample || typeof fresh !== 'boolean' || typeof transcript !== 'string') {
    throw new Error('Invalid read-only bench query.');
  }
  console.log(JSON.stringify({
    ...answerQuestion(fresh ? sample : null, transcript), source: metadata(sample), state_available: fresh,
  }));
}
