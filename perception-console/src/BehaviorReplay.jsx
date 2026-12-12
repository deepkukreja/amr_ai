import React, { useEffect, useRef, useState } from 'react';
import { answerQuestion, behaviorEventText, supervisorExplanation } from './behavior-context.js';
import { MarkedObstructionImage } from './MarkedObstructionImage.jsx';
import './behavior-replay.css';

const seconds = stampMs => `${(stampMs / 1000).toFixed(3)} s`;
const languages = { en: 'en', hi: 'hi', hinglish: 'hi-Latn' };
const audioLanguage = { en: 'English', hi: 'हिंदी' };
const phaseLabels = {
  planned: 'Planned', requested: 'Requested', accepted: 'Accepted', rejected: 'Rejected',
  interrupted: 'Interrupted', completed: 'Completed', canceled: 'Canceled',
};
const terminalLabels = { 4: 'SUCCEEDED', 5: 'CANCELED', 6: 'ABORTED' };
const settleLabels = { wheel: 'Wheel odometry', pose: 'Gazebo pose', supervisor: 'Supervisor status' };

function eventTime(event) {
  if (event.sourceStampMs !== null) return `${seconds(event.sourceStampMs)} ROS sim source`;
  if (event.simObservedMs != null) return `${seconds(event.simObservedMs)} ROS sim observed by fixture`;
  return event.wallMs != null ? 'Fixture monotonic time only' : 'Recorded event · timestamp unavailable';
}

function SensorStatus({ observation }) {
  if (observation.state === 'observed') return <>Observed · {seconds(observation.stampMs)} ROS sim</>;
  const detail = { missing: 'sample unavailable', stale: 'stale sample', untimed: 'outcome has no timestamp' };
  return <>Unknown · {detail[observation.evidence] ?? 'sample unavailable'}</>;
}

function OperatorStatus({ sample }) {
  const { provenance, mission, site, sensors, obstruction, supervisor, assistance, recentEvents, cameraEvidence } = sample;
  const incident = assistance?.operatorEvent;
  return <section className="behavior-panel" aria-labelledby="behavior-status">
    <h2 id="behavior-status">Operator status</h2>
    <dl className="behavior-facts">
      <dt>Site</dt><dd>{site ?? 'Unknown'}</dd>
      <dt>Mission</dt><dd>{mission?.name ?? 'Unknown'}
        {phaseLabels[mission?.phase] && ` · ${phaseLabels[mission.phase]}`}</dd>
      <dt>Destination</dt><dd>{mission?.destination.en ?? 'Unknown'}</dd>
      <dt>Front camera</dt><dd><SensorStatus observation={sensors.camera} /></dd>
      <dt>LiDAR</dt><dd><SensorStatus observation={sensors.lidar} /></dd>
      <dt>Localization</dt><dd><SensorStatus observation={sensors.localization} /></dd>
      <dt>Route obstruction</dt><dd>{obstruction.state === 'confirmed'
        ? (incident && !cameraEvidence ? 'Previously observed · identity unknown' : 'Confirmed · identity unknown') : 'Unknown'}</dd>
      <dt>Supervisor outcome</dt><dd>{supervisorExplanation(sample)}
        {supervisor && <code>{supervisor.reason}</code>}</dd>
      {sample.healthReason && <><dt>Supervisor health</dt><dd><code>{sample.healthReason}</code></dd></>}
      {sample.verification && <><dt>Fixture checks</dt><dd>{sample.verification.passed ? 'Passed' : 'Failed'}
        {sample.verification.standstillPassed === false && ' · Standstill gate did not pass'}</dd></>}
      {sample.verification && supervisor && <><dt>Arrival</dt>
        <dd>{sample.arrival ? `Observed · ${eventTime(sample.arrival)}` : 'Unknown'}</dd></>}
      {sample.verification?.faultInjected && <>
        <dt>Drive output zero</dt><dd>{sample.verification.zeroAfterFaultS === null
          ? 'Unknown' : `${sample.verification.zeroAfterFaultS.toFixed(3)} s after freeze`}</dd>
        <dt>Wheel standstill</dt><dd>{sample.verification.standstillAfterFaultS === null
          ? 'Unknown' : `${sample.verification.standstillAfterFaultS.toFixed(3)} s after freeze`}</dd>
      </>}
    </dl>
    {sample.terminalSettle && <section aria-label="Terminal-settle observations">
      <h3>Terminal-settle observations</h3>
      <ul className="behavior-events">
        {Object.entries(sample.terminalSettle).filter(([, observation]) => observation).map(([key, observation]) =>
          <li key={key}>{settleLabels[key]} · {seconds(observation.afterTerminalMs)} after action result receipt
            <small>{eventTime(observation)}</small>
          </li>)}
      </ul>
    </section>}
    <div role="status" className={assistance ? 'behavior-assistance' : undefined}>
      {assistance && <><strong>Operator assistance requested</strong>
        {incident ? <>
          <p>{incident.text}</p>
          <dl className="behavior-facts">
            <dt>Incident ID</dt><dd><code>{incident.incident_id}</code></dd>
            <dt>Obstruction acquisition</dt>
            <dd>{cameraEvidence ? `${seconds(cameraEvidence.stampMs)} ROS sim source · synchronized camera and LiDAR`
              : `${seconds(incident.observation.clocks.ros_sim_source_ms)} ROS sim source · costmap value ${incident.observation.value}`}</dd>
          </dl>
          {cameraEvidence && <MarkedObstructionImage src={cameraEvidence.url} bounds={cameraEvidence.bounds} />}
        </> : <p>Please review the supervisor status before starting another goal.</p>}</>}
    </div>
    <h3>Recent events</h3>
    {recentEvents.length ? <ol className="behavior-events">{recentEvents.map(event =>
      <li key={event.id}>{behaviorEventText(event)}
        <small>{eventTime(event)}</small></li>,
    )}</ol> : <p>No recent events.</p>}
    <details className="behavior-provenance">
      <summary>Recording provenance</summary>
      <dl className="behavior-facts">
        <dt>Recording</dt><dd>{['doorway-replay', 'crossing-slam'].includes(provenance.id)
          ? <a href={`/?source=${provenance.id}`}>{provenance.id}</a> : provenance.id}</dd>
        <dt>Environment</dt><dd>{provenance.environment}</dd>
        <dt>World source</dt><dd>{provenance.source} · {provenance.clock}</dd>
        <dt>Session</dt><dd><code>{provenance.session}</code></dd>
        <dt>World frame</dt><dd>{provenance.mapFrame}</dd>
        <dt>Acquisition</dt><dd>{sample.sourceStampMs === null ? 'Unknown' : `${seconds(sample.sourceStampMs)} ROS sim source`}</dd>
        {provenance.goalId && <><dt>Goal ID</dt><dd><code>{provenance.goalId}</code></dd></>}
        {provenance.fixtureSha256 && <><dt>Fixture SHA-256</dt><dd><code>{provenance.fixtureSha256}</code></dd>
          <dt>Profile SHA-256</dt><dd><code>{provenance.profileSha256}</code></dd></>}
        <dt>Capture SHA-256</dt><dd><code>{provenance.captureSha256}</code></dd>
        <dt>Mission source</dt><dd>{mission?.origin ?? 'Unknown'}</dd>
        {provenance.goalId !== undefined && <><dt>Mission ID</dt><dd><code>{mission.id}</code></dd></>}
        {mission?.destination.pose && <><dt>Goal pose</dt><dd>
          {mission.destination.pose.xM} m, {mission.destination.pose.yM} m, {mission.destination.pose.yawRad} rad in {mission.destination.pose.frame}
        </dd></>}
        {supervisor && <><dt>Outcome source</dt><dd>{supervisor.source} · {terminalLabels[supervisor.status]} ({supervisor.status}) · error {supervisor.errorCode}
          <code>{supervisor.sha256}</code></dd></>}
      </dl>
    </details>
  </section>;
}

function Playback({ recording }) {
  const [position, setPosition] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [question, setQuestion] = useState('');
  const [reply, setReply] = useState(null);
  const [audioState, setAudioState] = useState(null);
  const audio = useRef(null);
  const playRequest = useRef(0);
  const { samples } = recording;
  const sample = samples[position];
  const next = samples[position + 1];
  const milestones = [
    ['First confirmed obstruction', samples.findIndex(item => item.obstruction.state === 'confirmed')],
    ['End of observation', samples.findIndex(item => item.event === 'obstruction-observation-ended')],
    ['Camera loss', samples.findIndex(item => item.recentEvents.some(event => event.kind === 'camera-lost'))],
    ['Goal admission', samples.findIndex(item => ['goal-accepted', 'goal-rejected'].includes(item.event))],
    ['Stale scan', samples.findIndex(item => item.event === 'scan-stale')],
    ['Recorded outcome', samples.findIndex(item => item.supervisor)],
    ['Terminal settle', samples.findIndex(item => item.event === 'terminal-settle')],
    ['Input restored', samples.findIndex(item => item.event === 'input-restored')],
    ['Storage cleared', samples.findIndex(item => item.event === 'storage-cleared')],
  ].filter(([, index]) => index >= 0);
  let positionText = `${seconds(sample.cursorMs)} into recording`;
  if (sample.phaseTime === 'fixture-monotonic') positionText = `${seconds(sample.cursorMs)} into recording · fixture clock`;
  if (sample.phaseTime === 'untimed') positionText = sample.event === 'input-restored'
    ? 'Recorded recovery · time unknown' : 'Fixture result · time unknown';
  if (sample.supervisor && !sample.phaseTime) positionText = 'Recorded outcome · time unknown';
  useEffect(() => {
    if (!playing || !next) return;
    const timer = setTimeout(() => {
      setPosition(position + 1);
      if (position + 2 === samples.length) setPlaying(false);
    }, next.cursorMs - sample.cursorMs || 200);
    return () => clearTimeout(timer);
  }, [playing, position, sample, next, samples.length]);
  useEffect(() => {
    const player = audio.current;
    return () => {
      playRequest.current++;
      player.pause();
      player.removeAttribute('src');
      player.load();
    };
  }, []);

  function stopSpeech() {
    playRequest.current++;
    const player = audio.current;
    if (player.hasAttribute('src')) {
      player.pause();
      player.removeAttribute('src');
      player.load();
    }
    setAudioState(null);
  }

  function speak(clip) {
    stopSpeech();
    const request = playRequest.current;
    setPlaying(false);
    setQuestion('');
    setReply(clip);
    setAudioState('playing');
    audio.current.src = clip.url;
    audio.current.play().catch(() => {
      if (playRequest.current === request) setAudioState('unavailable');
    });
  }

  function seek(index) {
    stopSpeech();
    setPlaying(false);
    setReply(null);
    setPosition(index);
  }

  return <>
    <section className="behavior-panel behavior-playback" aria-label="Replay controls">
      <button type="button" onClick={() => {
        stopSpeech();
        if (!next) setPosition(0);
        setReply(null);
        setPlaying(!playing);
      }}>{playing ? 'Pause' : 'Play'}</button>
      <button type="button" onClick={() => { seek(0); setQuestion(''); }}>Reset replay</button>
      <label className="behavior-slider">Playback position
        <input type="range" min="0" max={samples.length - 1} value={position} aria-valuetext={positionText}
          onChange={event => seek(Number(event.target.value))} />
      </label>
      <span>{positionText}</span>
      {milestones.length > 0 && <div className="behavior-jumps">
        {milestones.map(([label, index]) =>
          <button type="button" key={label} onClick={() => seek(index)}>{label}</button>)}
      </div>}
    </section>
    <div className="behavior-grid">
      <section className="behavior-panel" aria-labelledby="behavior-questions">
        <h2 id="behavior-questions">Ask the robot</h2>
        <p>Type in English, हिंदी or Hinglish.</p>
        <form onSubmit={event => {
          event.preventDefault();
          if (!question.trim()) return;
          stopSpeech();
          setPlaying(false);
          setReply(answerQuestion(sample, question));
        }}>
          <label htmlFor="behavior-question">Question</label>
          <div className="behavior-form">
            <input id="behavior-question" value={question} maxLength={200} required
              onChange={event => setQuestion(event.target.value)} />
            <button type="submit">Ask</button>
          </div>
        </form>
        <p className="behavior-reply" role="status" aria-label="Robot reply" lang={reply && languages[reply.lang]}>
          {reply?.text}
        </p>
        <audio ref={audio} preload="none" onEnded={() => setAudioState(null)} />
        {sample.spokenReplies?.length > 0 && <div className="behavior-speech" role="group" aria-label="Listen to replay outcome">
          <span>Listen to replay outcome</span>
          {sample.spokenReplies.map(clip => <button type="button" key={clip.lang} lang={languages[clip.lang]}
            onClick={() => speak(clip)}>{audioLanguage[clip.lang]}</button>)}
          {audioState === 'playing' && <button type="button" onClick={stopSpeech}>Stop audio</button>}
          {audioState === 'unavailable' && <span role="status">Replay audio unavailable.</span>}
        </div>}
        <details>
          <summary>Example questions</summary>
          <ul>
            <li>Where are you going?</li>
            <li lang="hi">आप क्यों रुके?</li>
            <li lang="hi-Latn">Abhi kya hua?</li>
          </ul>
        </details>
      </section>
      <OperatorStatus sample={sample} />
    </div>
  </>;
}

export default function BehaviorReplay() {
  const [recordings, setRecordings] = useState(null);
  const [selected, setSelected] = useState('');
  const [error, setError] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    fetch('/api/v1/behavior-replay', { signal: controller.signal })
      .then(response => {
        if (!response.ok) throw new Error('Behavior replay unavailable');
        return response.json();
      })
      .then(result => {
        if (result.version !== 1) throw new Error('Unsupported replay version');
        setRecordings(result.recordings);
      })
      .catch(error => { if (error.name !== 'AbortError') setError(true); });
    return () => controller.abort();
  }, []);
  const recording = recordings?.find(item => item.id === selected) ?? recordings?.[0];
  return <main className="console-screen behavior-replay">
    <div className="console-heading page-head">
      <div>
        <h1>State-aware replay</h1>
        <p className="console-context">Gazebo recordings · Read-only</p>
      </div>
      {recording && <label className="behavior-select">Recording
        <select value={recording.id} onChange={event => setSelected(event.target.value)}>
          {recordings.map(item => <option key={item.id} value={item.id}>{item.label}</option>)}
        </select>
      </label>}
    </div>
    {error ? <p role="alert">The replay bridge is unavailable.</p>
      : recording ? <Playback key={recording.id} recording={recording} />
        : <p role="status">{recordings ? 'No Gazebo recordings configured.' : 'Loading recordings…'}</p>}
  </main>;
}
