import React, { useEffect, useId, useRef, useState } from 'react';
import { Bike, Camera, ChevronDown, Crosshair, List, Pause, Play, RotateCcw, ScanLine, TriangleAlert } from 'lucide-react';
import { actorInRoute, surroundFrameAt } from './surround-replay.js';
import { driveFrameAt, rosSurroundFrame, trafficDurationMs, trafficFrameAt } from './surround-objects.js';
import { paintSurround } from './surround-scene.js';
import { createSurroundScene } from './surround-3d.js';
import './surround-replay.css';

const seconds = milliseconds => (milliseconds / 1000).toFixed(1) + ' s';
const idleFrame = { pose: null };

function SceneCanvas({ frame, showReturns }) {
  const canvas = useRef(null);
  const paint = useRef(null);
  const latest = useRef({ frame, showReturns });
  const [flat, setFlat] = useState(false);
  useEffect(() => {
    const target = canvas.current;
    let scene;
    if (!flat) {
      try {
        scene = createSurroundScene(target);
      } catch {
        setFlat(true);
        return;
      }
    }
    paint.current = scene ? scene.render : (frame, returns) => paintSurround(target, frame, returns);
    const draw = () => paint.current?.(latest.current.frame, latest.current.showReturns);
    const contextLost = event => { event.preventDefault(); setFlat(true); };
    target.addEventListener('webglcontextlost', contextLost);
    draw();
    target.dataset.renderer = flat ? 'flat' : 'perspective';
    const observer = new ResizeObserver(draw);
    observer.observe(target);
    return () => {
      observer.disconnect();
      target.removeEventListener('webglcontextlost', contextLost);
      paint.current = null;
      scene?.dispose();
    };
  }, [flat]);
  useEffect(() => {
    latest.current = { frame, showReturns };
    paint.current?.(frame, showReturns);
  }, [frame, showReturns]);
  return <canvas key={String(flat)} ref={canvas} role="img" aria-label="Surround scene with robot, route and surrounding objects" />;
}

function ObjectDetails({ objects, panel, panelId, twoWheelerGroup, returnFocus }) {
  const summary = useRef(null);
  const labels = [...new Set(objects
    .filter(({ category }) => category !== 'animal' && category !== 'two-wheeler').map(({ label }) => label))];
  const twoWheelers = objects.filter(({ category }) => category === 'two-wheeler');
  const twoWheelerLabels = [...new Set(twoWheelers.map(({ label }) => label))];
  const animals = objects.filter(({ category }) => category === 'animal');

  function closeOnEscape(event) {
    if (event.key !== 'Escape' || !event.currentTarget.open) return;
    event.preventDefault();
    event.currentTarget.open = false;
    (returnFocus.current ?? summary.current)?.focus();
    returnFocus.current = null;
  }

  return <details ref={panel} id={panelId} className="surround-object-details" onKeyDown={closeOnEscape}>
    <summary ref={summary} aria-label="Objects" title="Objects" onClick={() => { returnFocus.current = null; }}>
      <List size={17} aria-hidden="true" /><span>Objects</span>
    </summary>
    <div className="surround-object-panel">
      {labels.length > 0 && <ul className="surround-objects" aria-label="Object classes">
        {labels.map(label => <li key={label}>{label}</li>)}
      </ul>}
      {twoWheelers.length > 0 && <details ref={twoWheelerGroup} className="surround-two-wheelers">
        <summary>
          <span>Two-wheelers</span>
          <span className="surround-group-count">{twoWheelers.length}</span>
          <ChevronDown size={15} aria-hidden="true" />
        </summary>
        <ul className="surround-objects" aria-label="Two-wheeler classes">
          {twoWheelerLabels.map(label => <li key={label}>{label}</li>)}
        </ul>
      </details>}
      {animals.length > 0 && <section className="surround-animal-details">
        <h2>{animals.length === 1 ? '1 animal' : `${animals.length} animals`}</h2>
        <ul aria-label="Animal details">
          {animals.map(({ id, species, score, rangeM, footprintM }, index) => <li key={id ?? index}>
            <strong>{species ?? 'Species unconfirmed'}</strong>
            {species && Number.isFinite(score) && <span>{Math.round(score * 100)}% class score</span>}
            {Number.isFinite(rangeM) && <span>{rangeM.toFixed(1)} m away</span>}
            {footprintM && <span>{footprintM.map(value => value.toFixed(2)).join(' × ')} m simulated footprint</span>}
          </li>)}
        </ul>
      </section>}
    </div>
  </details>;
}

function SurroundStage({ frame, observation, inRoute = false, children }) {
  const [showReturns, setShowReturns] = useState(false);
  const [showCamera, setShowCamera] = useState(false);
  const [actorX, actorY] = frame.actor?.position ?? [];
  const objects = frame.sceneObjects ?? [];
  const twoWheelerCount = objects.filter(({ category }) => category === 'two-wheeler').length;
  const panelId = useId();
  const objectPanel = useRef(null);
  const twoWheelerGroup = useRef(null);
  const returnFocus = useRef(null);

  function showTwoWheelers(event) {
    returnFocus.current = event.currentTarget;
    objectPanel.current.open = true;
    twoWheelerGroup.current.open = true;
    twoWheelerGroup.current.firstElementChild.focus();
  }

  return <section className="surround-world" aria-label="Surround view" data-scene-frame={frame.stampMs}
      data-actor-x={actorX?.toFixed(3)} data-actor-y={actorY?.toFixed(3)} data-in-route={inRoute}
      data-lidar={frame.cloud ? 'available' : 'unavailable'} data-source={frame.provenance}
      data-presentation={frame.presentation}>
    <div className="surround-stage">
      <div className="surround-canvas"><SceneCanvas frame={frame} showReturns={showReturns} /></div>
      <div className="surround-overlay">
        <div className="surround-observation" data-crossing={inRoute ? 'overlap' : 'outside'}>
          {inRoute ? <TriangleAlert size={15} aria-hidden="true" /> : <span aria-hidden="true" />}
          <p role="status">{observation}</p>
        </div>
        {frame.provenance !== 'TRAFFIC_FIXTURE' && <div className="surround-layers" role="group" aria-label="View options">
          <button type="button" className="surround-toggle" aria-label="Front camera" aria-pressed={showCamera}
            onClick={() => setShowCamera(current => !current)}>
            <Camera size={17} aria-hidden="true" /><span>Camera</span>
          </button>
          <button type="button" className="surround-toggle" aria-label="LiDAR returns" aria-pressed={showReturns}
            disabled={!frame.cloud} onClick={() => setShowReturns(current => !current)}>
            <ScanLine size={17} aria-hidden="true" /><span>LiDAR</span>
          </button>
        </div>}
      </div>
      {twoWheelerCount > 0 && <button type="button" className="surround-scene-category" onClick={showTwoWheelers}
          aria-controls={panelId}>
        <Bike size={17} aria-hidden="true" />
        {twoWheelerCount === 1 ? '1 two-wheeler' : `${twoWheelerCount} two-wheelers`}
      </button>}
      {showCamera && <section className="surround-camera" aria-labelledby="surround-camera-title" data-camera-stamp={frame.camera?.stampMs}>
        <header className="surround-panel-header">
          <h2 id="surround-camera-title">{frame.provenance === 'GAZEBO_DOORWAY' ? 'Recorded front camera' : 'Front camera'}</h2>
        </header>
        <div className="surround-camera-frame">
          {frame.camera ? <img alt="Front camera at the scene time"
            src={`data:image/jpeg;base64,${frame.camera.jpeg}`} /> : <p role="status">Front camera unavailable</p>}
        </div>
      </section>}
    </div>
    {(children || objects.length > 0) && <div className="surround-toolbar">
      {children}
      {objects.length > 0 && <ObjectDetails objects={objects} panel={objectPanel} panelId={panelId}
        twoWheelerGroup={twoWheelerGroup} returnFocus={returnFocus} />}
    </div>}
  </section>;
}

function ReplayPlayer({ recording, drive = false }) {
  const crossing = recording?.frames.find(actorInRoute);
  const crossingLead = crossing ? Math.max(0, crossing.stampMs - 1000) : 0;
  const [time, setTime] = useState(crossingLead);
  const [playing, setPlaying] = useState(false);
  const cursor = useRef(crossingLead);
  const durationMs = recording?.durationMs ?? trafficDurationMs;
  const simulatedFrameAt = drive ? driveFrameAt : trafficFrameAt;
  const frame = recording ? surroundFrameAt(recording, time) : simulatedFrameAt(time);
  const inRoute = recording ? actorInRoute(frame) : frame.pedestrianCrossing;
  const observation = recording
    ? !frame.pose ? 'Robot position unavailable'
      : !frame.actor ? 'Person reference unavailable' : frame.nav?.planned?.length < 2 ? 'Scripted route unavailable'
      : inRoute ? 'Simulator reference · Person crossing' : 'Simulator reference · Person beside the route'
    : inRoute ? 'Simulation · Pedestrian at the crossing'
    : drive ? 'Driving simulation' : 'Campus service lane simulation';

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

  return <SurroundStage frame={frame} observation={observation} inRoute={inRoute}>
    <div className="surround-controls" role="group" aria-label="Replay controls">
      <button type="button" className="surround-play" aria-label={playing ? 'Pause replay' : 'Play replay'} onClick={togglePlayback}>
        {playing ? <Pause size={18} aria-hidden="true" /> : <Play size={18} aria-hidden="true" />}
      </button>
      <button type="button" className="surround-reset" aria-label="Restart from the beginning" onClick={() => seek(0)}>
        <RotateCcw size={17} aria-hidden="true" />
      </button>
      <input type="range" min={0} max={durationMs} step="any" value={time} aria-label="Replay time"
        aria-valuetext={seconds(time)} onChange={event => seek(Number(event.target.value))} />
      <span className="surround-time">{seconds(time)} / {seconds(durationMs)}</span>
      {crossing && <button type="button" className="surround-jump" aria-label="Jump to crossing" onClick={() => seek(crossingLead)}>
        <Crosshair size={17} aria-hidden="true" /><span>Jump to crossing</span>
      </button>}
    </div>
  </SurroundStage>;
}

function DoorwayReplay() {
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
  if (recording === undefined) return <p role="status">Loading replay…</p>;
  if (recording === null) return <p className="surround-empty" role="status">Load the doorway recording to review the crossing.</p>;
  return <ReplayPlayer recording={recording} />;
}

function RosSurround() {
  const [frame, setFrame] = useState(null);
  const [status, setStatus] = useState('Connecting to ROS…');
  useEffect(() => {
    const controller = new AbortController();
    let stream, timeout;
    function clear(message) {
      clearTimeout(timeout);
      setFrame(null);
      setStatus(message);
    }
    fetch('/api/v1/config', { signal: controller.signal }).then(response => {
      if (!response.ok) throw new Error('Console unavailable');
      return response.json();
    }).then(config => {
      if (controller.signal.aborted) return;
      if (!config.scenarios?.some(scenario => scenario.id === 'ros-world')) {
        clear('ROS source unavailable');
        return;
      }
      stream = new EventSource('/api/v1/world?scenario=ros-world');
      timeout = setTimeout(() => clear('Waiting for ROS data'), 1800);
      stream.onerror = () => clear('ROS disconnected');
      stream.addEventListener('world', event => {
        const world = JSON.parse(event.data);
        if (world.version !== 1 || world.scenario !== 'ros-world' || world.provenance !== 'ROS_STREAM') return;
        clearTimeout(timeout);
        setFrame(rosSurroundFrame(world));
        timeout = setTimeout(() => clear('ROS data stale'), 1800);
      });
    }).catch(() => { if (!controller.signal.aborted) clear('ROS source unavailable'); });
    return () => { controller.abort(); stream?.close(); clearTimeout(timeout); };
  }, []);
  const simulated = frame?.mode === 'SIMULATION';
  const observation = !frame ? status : !frame.pose ? 'Robot position unavailable'
    : frame.objectStatus === 'unavailable' ? '3D detections unavailable'
    : frame.objectStatus === 'empty' ? 'No objects reported'
    : simulated ? 'ROS simulation · Illustrative class models' : 'ROS ranged detections · Illustrative class models';
  return <SurroundStage frame={frame ?? idleFrame} observation={observation} />;
}

const sources = [
  ['drive', 'Drive replay'],
  ['traffic', 'Campus service lane'],
  ['doorway', 'Doorway crossing'],
  ['ros', 'ROS stream'],
];

export default function SurroundReplay() {
  const [source, setSource] = useState(() => {
    const value = new URLSearchParams(window.location.search).get('source');
    return sources.some(([id]) => id === value) ? value : 'drive';
  });
  function changeSource(event) {
    const value = event.target.value;
    setSource(value);
    const url = new URL(window.location.href);
    if (value === 'drive') url.searchParams.delete('source');
    else url.searchParams.set('source', value);
    window.history.replaceState(null, '', url);
  }
  const traffic = source === 'drive' || source === 'traffic';
  return <main className="console-screen surround-page">
      <div className="console-heading surround-heading">
        <div>
          <h1>{traffic ? 'AMR 100' : source === 'doorway' ? 'Doorway crossing' : 'Surround view'}</h1>
          {!traffic && <p>{source === 'doorway' ? 'Gazebo replay' : 'ROS · Read only'}</p>}
        </div>
      </div>
      <div className="operator-surface replay-deck">
        <div className="operator-dock">
          <h2>Surround view</h2>
          <label className="replay-source-label"><span>Source</span>
            <select className="surround-source" aria-label="Scene source" value={source} onChange={changeSource}>
              {sources.map(([id, label]) => <option key={id} value={id}>{label}</option>)}
            </select>
          </label>
        </div>
        {traffic && <ReplayPlayer key={source} drive={source === 'drive'} />}
        {source === 'doorway' && <DoorwayReplay />}
        {source === 'ros' && <RosSurround />}
      </div>
    </main>;
}
