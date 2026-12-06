import React, { useEffect, useState } from 'react';
import { answerQuestion, behaviorEventText, supervisorExplanation } from './behavior-context.js';
import './behavior-replay.css';

const seconds = stampMs => `${(stampMs / 1000).toFixed(3)} s`;
const languages = { en: 'en', hi: 'hi', hinglish: 'hi-Latn' };

function SensorStatus({ observation }) {
  if (observation.state === 'observed') return <>Observed · {seconds(observation.stampMs)} ROS sim</>;
  const detail = { missing: 'sample unavailable', stale: 'stale sample', untimed: 'outcome has no timestamp' };
  return <>Unknown · {detail[observation.evidence]}</>;
}

function OperatorStatus({ sample }) {
  const { provenance, mission, site, sensors, obstruction, supervisor, assistance, recentEvents } = sample;
  return <section className="behavior-panel" aria-labelledby="behavior-status">
    <h2 id="behavior-status">Operator status</h2>
    <dl className="behavior-facts">
      <dt>Site</dt><dd>{site ?? 'Unknown'}</dd>
      <dt>Mission</dt><dd>{mission?.name ?? 'Unknown'}
        {mission?.phase === 'interrupted' && ' · Interrupted'}</dd>
      <dt>Destination</dt><dd>{mission?.destination.en ?? 'Unknown'}</dd>
      <dt>Front camera</dt><dd><SensorStatus observation={sensors.camera} /></dd>
      <dt>LiDAR</dt><dd><SensorStatus observation={sensors.lidar} /></dd>
      <dt>Localization</dt><dd><SensorStatus observation={sensors.localization} /></dd>
      <dt>Route obstruction</dt><dd>{obstruction.state === 'confirmed' ? 'Confirmed · identity unknown' : 'Unknown'}</dd>
      <dt>Supervisor outcome</dt><dd>{supervisorExplanation(sample)}
        {supervisor && <code>{supervisor.reason}</code>}</dd>
    </dl>
    <div role="status" className={assistance ? 'behavior-assistance' : undefined}>
      {assistance && <><strong>Operator assistance requested</strong>
        <p>Please review the supervisor status before starting another goal.</p></>}
    </div>
    <h3>Recent events</h3>
    {recentEvents.length ? <ol className="behavior-events">{recentEvents.map(event =>
      <li key={event.id}>{behaviorEventText(event)}
        <small>{event.sourceStampMs === null ? 'Recorded outcome · timestamp unavailable' : `${seconds(event.sourceStampMs)} ROS sim`}</small></li>,
    )}</ol> : <p>No recent events.</p>}
    <details className="behavior-provenance">
      <summary>Recording provenance</summary>
      <dl className="behavior-facts">
        <dt>Recording</dt><dd><a href={`/?source=${provenance.id}`}>{provenance.id}</a></dd>
        <dt>Environment</dt><dd>{provenance.environment}</dd>
        <dt>World source</dt><dd>{provenance.source} · {provenance.clock}</dd>
        <dt>Session</dt><dd><code>{provenance.session}</code></dd>
        <dt>World frame</dt><dd>{provenance.mapFrame}</dd>
        <dt>Acquisition</dt><dd>{sample.sourceStampMs === null ? 'Unknown' : seconds(sample.sourceStampMs)}</dd>
        <dt>Capture SHA-256</dt><dd><code>{provenance.captureSha256}</code></dd>
        <dt>Mission source</dt><dd>{mission?.origin ?? 'Unknown'}</dd>
        {mission?.destination.pose && <><dt>Goal pose</dt><dd>
          {mission.destination.pose.xM} m, {mission.destination.pose.yM} m, {mission.destination.pose.yawRad} rad in {mission.destination.pose.frame}
        </dd></>}
        {supervisor && <><dt>Outcome source</dt><dd>{supervisor.source} · ABORTED ({supervisor.status}) · error {supervisor.errorCode}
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
  const { samples } = recording;
  const sample = samples[position];
  const next = samples[position + 1];
  const milestones = [
    ['First confirmed obstruction', samples.findIndex(item => item.obstruction.state === 'confirmed')],
    ['Camera loss', samples.findIndex(item => item.recentEvents.some(event => event.kind === 'camera-lost'))],
    ['Recorded outcome', samples.findIndex(item => item.supervisor)],
  ].filter(([, index]) => index >= 0);
  const positionText = sample.supervisor ? 'Recorded outcome · time unknown' : `${seconds(sample.cursorMs)} into recording`;
  useEffect(() => {
    if (!playing || !next) return;
    const timer = setTimeout(() => {
      setPosition(position + 1);
      if (position + 2 === samples.length) setPlaying(false);
    }, next.cursorMs - sample.cursorMs || 200);
    return () => clearTimeout(timer);
  }, [playing, position, sample, next, samples.length]);

  function seek(index) {
    setPlaying(false);
    setReply(null);
    setPosition(index);
  }

  return <>
    <section className="behavior-panel behavior-playback" aria-label="Replay controls">
      <button type="button" onClick={() => {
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
