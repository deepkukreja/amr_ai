import React, { useEffect, useRef, useState } from 'react';
import { Pause, Play, RotateCcw } from 'lucide-react';
import { CameraHeader } from './CameraHeader.jsx';
import { actorInRoute, surroundFrameAt } from './surround-replay.js';
import { paintSurround } from './surround-scene.js';
import './surround-replay.css';

const seconds = milliseconds => (milliseconds / 1000).toFixed(1) + ' s';

function SceneCanvas({ frame, showReturns }) {
  const canvas = useRef(null);
  const latest = useRef({ frame, showReturns });
  useEffect(() => {
    latest.current = { frame, showReturns };
    paintSurround(canvas.current, frame, showReturns);
  }, [frame, showReturns]);
  useEffect(() => {
    const target = canvas.current;
    const observer = new ResizeObserver(() => paintSurround(target, latest.current.frame, latest.current.showReturns));
    observer.observe(target);
    return () => observer.disconnect();
  }, []);
  return <canvas ref={canvas} role="img" aria-label="Angled map with robot position, route and recorded surroundings" />;
}

function CrossingPlayer({ recording }) {
  const crossing = recording.frames.find(actorInRoute);
  const crossingLead = crossing ? Math.max(0, crossing.stampMs - 1000) : 0;
  const [time, setTime] = useState(crossingLead);
  const [playing, setPlaying] = useState(false);
  const [showReturns, setShowReturns] = useState(true);
  const cursor = useRef(crossingLead);
  const { durationMs } = recording;
  const frame = surroundFrameAt(recording, time);
  const inRoute = actorInRoute(frame);
  const routeAvailable = Boolean(frame.pose && frame.nav?.planned?.length > 1);
  const observation = !frame.actor ? 'Person reference unavailable' : !routeAvailable ? 'Scripted route unavailable'
    : inRoute ? 'Person on the route' : 'Person outside the route';
  const [actorX, actorY] = frame.actor?.position ?? [];

  useEffect(() => {
    if (!playing) return;
    const from = cursor.current;
    const start = performance.now();
    let animation;
    function tick(now) {
      const next = Math.min(durationMs, from + now - start);
      cursor.current = next;
      setTime(next);
      if (next === durationMs) setPlaying(false);
      else animation = requestAnimationFrame(tick);
    }
    animation = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(animation);
  }, [playing, durationMs]);

  function seek(value) {
    setPlaying(false);
    cursor.current = value;
    setTime(value);
  }

  function togglePlayback() {
    if (!playing && cursor.current >= durationMs) {
      cursor.current = crossingLead;
      setTime(crossingLead);
    }
    setPlaying(!playing);
  }

  return <div className="surround-layout" data-scene-frame={frame.stampMs}>
    <section className="surround-world" aria-labelledby="surround-view-title"
      data-actor-x={actorX?.toFixed(3)} data-actor-y={actorY?.toFixed(3)} data-in-route={inRoute}
      data-lidar={frame.cloud ? 'available' : 'unavailable'}>
      <header className="surround-panel-header">
        <h2 id="surround-view-title">Surround view</h2>
        <button type="button" className="surround-toggle" aria-pressed={showReturns}
          disabled={!frame.cloud} onClick={() => setShowReturns(current => !current)}>LiDAR returns</button>
      </header>
      <div className="surround-canvas"><SceneCanvas frame={frame} showReturns={showReturns} />
        {!frame.pose && <p role="status">Robot position unavailable</p>}
      </div>
      <div className="surround-controls" aria-label="Replay controls">
        <button type="button" className="surround-play" aria-label={playing ? 'Pause replay' : 'Play replay'} onClick={togglePlayback}>
          {playing ? <Pause size={18} aria-hidden="true" /> : <Play size={18} aria-hidden="true" />}
        </button>
        <button type="button" className="surround-reset" aria-label="Restart from the beginning" onClick={() => seek(0)}>
          <RotateCcw size={17} aria-hidden="true" />
        </button>
        <input type="range" min={0} max={durationMs} step="any" value={time} aria-label="Replay time"
          aria-valuetext={seconds(time)} onChange={event => seek(Number(event.target.value))} />
        <span className="surround-time">{seconds(time)} / {seconds(durationMs)}</span>
      </div>
      <div className="surround-legend">
        <span><i className="surround-route-key" />Scripted route</span>
        <span><i className="surround-return-key" />Recorded LiDAR</span>
        <span><i className="surround-actor-key" />Simulated person</span>
      </div>
    </section>
    <aside className="surround-evidence" aria-label="Crossing evidence">
      <section className="surround-camera" aria-labelledby="surround-camera-title" data-camera-stamp={frame.camera?.stampMs}>
        <header className="surround-panel-header">
          <h2 id="surround-camera-title">Front camera</h2>
          <span>Recording</span>
        </header>
        <div className="surround-camera-frame">
          {frame.camera ? <img alt="Recorded front camera at the replay time"
            src={`data:image/jpeg;base64,${frame.camera.jpeg}`} /> : <p role="status">Front camera unavailable</p>}
        </div>
      </section>
      <section className="surround-observation" data-crossing={inRoute ? 'overlap' : frame.actor && routeAvailable ? 'outside' : 'unavailable'}>
        <div className="surround-observation-title">
          <span className="surround-indicator" aria-hidden="true" />
          <h2>{observation}</h2>
        </div>
        {frame.actor && <p>Person position from the Gazebo reference track.</p>}
        {crossing && <button type="button" className="surround-jump" onClick={() => seek(crossingLead)}>Jump to crossing</button>}
      </section>
    </aside>
  </div>;
}

export default function SurroundReplay() {
  const [recording, setRecording] = useState(undefined);
  useEffect(() => {
    const controller = new AbortController();
    fetch('/api/v1/replay?scenario=doorway-replay', { signal: controller.signal })
      .then(response => {
        if (!response.ok) throw new Error('Replay unavailable');
        return response.json();
      })
      .then(payload => {
        if (payload.version !== 1 || payload.scenario !== 'doorway-replay' || payload.sourceMode !== 'GAZEBO_DOORWAY' ||
          payload.frames?.length < 2 || !Array.isArray(payload.frames) || !Number.isFinite(payload.durationMs)) {
          throw new Error('Invalid doorway recording');
        }
        setRecording(payload);
      })
      .catch(() => { if (!controller.signal.aborted) setRecording(null); });
    return () => controller.abort();
  }, []);
  return <>
    <CameraHeader />
    <main className="surround-page">
      <div className="surround-heading">
        <div><h1>Doorway crossing</h1><p>Recorded Gazebo simulation</p></div>
      </div>
      {recording === undefined && <p role="status">Loading replay…</p>}
      {recording === null && <p className="surround-empty" role="status">Load the doorway recording to review the crossing.</p>}
      {recording && <CrossingPlayer recording={recording} />}
    </main>
  </>;
}
