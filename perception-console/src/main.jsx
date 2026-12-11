import React, { lazy, Suspense, useEffect, useMemo, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import {
  Activity, BatteryMedium, CircleDot, Crosshair, Focus, Gauge, Layers, MapPin, Maximize, Minus,
  Pause, Play, Plus, RotateCcw, TriangleAlert,
  Video, Waypoints,
} from 'lucide-react';
import { createScene } from './scene.js';
import { CameraPreview } from './CameraPreview.jsx';
import { DepthPreview } from './DepthPreview.jsx';
import { replayFrameAt } from './replay-frame.js';
import { ConsoleHeader } from './ConsoleHeader.jsx';
import { consoleDestination, doorwaySource, doorwayWorkspace } from './console-navigation.js';
import { actorInRoute } from './surround-replay.js';
import '../../design/robot-buildworks-theme.css';
import './style.css';
import './console.css';
import './camera-workspace.css';
import './operator-workspace.css';

const additionalViews = [
  ['bird', 'Bird’s-eye'], ['cloud', 'Point cloud'], ['semantic', 'Semantic'], ['debug', 'Debug'],
];
const SurveyPilot = lazy(() => import('./SurveyPilot.jsx'));
const CameraTrial = lazy(() => import('./CameraTrial.jsx'));
const CameraStudy = lazy(() => import('./CameraStudy.jsx'));
const CameraRecognition = lazy(() => import('./CameraRecognition.jsx'));
const SurroundReplay = lazy(() => import('./SurroundReplay.jsx'));
const DoorwaySurround = lazy(() => import('./SurroundReplay.jsx').then(module => ({ default: module.DoorwaySurround })));
const CameraTransport = lazy(() => import('./CameraTransport.jsx'));
const LiveCamera = lazy(() => import('./LiveCamera.jsx'));
const RgbdReplay = lazy(() => import('./RgbdReplay.jsx'));
const BehaviorReplay = lazy(() => import('./BehaviorReplay.jsx'));
const radToDeg = radians => radians * 180 / Math.PI;
const hasCapturedMap = frame => ['GAZEBO', 'NAV2_PLAN', 'GAZEBO_DOORWAY', 'GAZEBO_SLAM'].includes(frame?.provenance);
const clock = (milliseconds = 0) => {
  const seconds = milliseconds / 1000;
  return `${String(Math.floor(seconds / 60)).padStart(2, '0')}:${(seconds % 60).toFixed(1).padStart(4, '0')}`;
};

async function api(path, signal) {
  const response = await fetch(`/api/v1/${path}`, { signal });
  if (!response.ok) throw new Error(`Bridge returned HTTP ${response.status}`);
  const payload = await response.json();
  if (payload.version !== 1) throw new Error('Unsupported bridge version');
  return payload;
}

function useScenario(config, scenario, replayMode) {
  const [live, setLive] = useState(null);
  const [recording, setRecording] = useState(null);
  const [state, setState] = useState('connecting');

  useEffect(() => {
    setLive(null);
    setRecording(null);
    setState('connecting');
    if (!config?.scenarios.some(option => option.id === scenario)) return;
    if (replayMode) {
      const controller = new AbortController();
      api(`replay?scenario=${scenario}`, controller.signal)
        .then(result => {
          if (scenario === doorwaySource && (result.scenario !== doorwaySource || result.sourceMode !== 'GAZEBO_DOORWAY'
            || !Array.isArray(result.frames) || result.frames.length < 2 || !Number.isFinite(result.durationMs))) {
            throw new Error('Invalid doorway recording');
          }
          setRecording(result);
          setState('ready');
        })
        .catch(error => { if (error.name !== 'AbortError') setState('offline'); });
      return () => controller.abort();
    }
    const stream = new EventSource(`/api/v1/world?scenario=${scenario}`);
    let lastArrival = performance.now();
    let sequence = -1;
    let session;
    stream.addEventListener('world', event => {
      const frame = JSON.parse(event.data);
      if (frame.version !== 1 || frame.scenario !== scenario
        || (frame.mode !== 'SIMULATION' && !(scenario === 'ros-world' && frame.mode === 'LIVE'))) return;
      if (frame.session === session && frame.sequence <= sequence) return;
      sequence = frame.sequence;
      session = frame.session;
      lastArrival = performance.now();
      setLive(frame);
      setState('ready');
    });
    stream.onerror = () => setState('offline');
    const watchdog = setInterval(() => {
      if (performance.now() - lastArrival > 1800) setState('offline');
    }, 500);
    return () => { stream.close(); clearInterval(watchdog); };
  }, [config, scenario, replayMode]);
  return { live, recording, state };
}

function IconButton({ icon: Icon, label, onClick, disabled }) {
  return <button className="icon-button" type="button" aria-label={label} title={label} onClick={onClick} disabled={disabled}>
    <Icon size={17} aria-hidden="true" />
  </button>;
}

function LiveObstruction({ frame }) {
  const { obstructionIncident: incident, obstruction, camera } = frame ?? {};
  if (!incident || !obstruction || !camera) return null;
  const [left, top, right, bottom] = obstruction.bounds;
  const box = { left: left * 100 + '%', top: top * 100 + '%',
    width: (right - left) * 100 + '%', height: (bottom - top) * 100 + '%' };
  return <section className="live-obstruction" aria-label="Live obstacle assistance">
    <div role="status" key={incident.incident_id}>
      <h2>Operator assistance requested</h2>
      <p>{incident.text}</p>
      <p>Camera and LiDAR · {(obstruction.cameraStampMs / 1000).toFixed(3)} s {frame.clock === 'ROS_SIM' ? 'simulation time' : 'ROS source time'}</p>
      <code>{incident.incident_id}</code>
    </div>
    <div className="live-obstruction-image">
      <img src={`data:image/jpeg;base64,${camera.jpeg}`} alt="Synchronized front camera view with the measured obstacle marked" />
      <span aria-hidden="true" style={box} />
    </div>
  </section>;
}

function WorldView({ profiles, environment, snapshot, view, setView, selected, transport, streamOnly, synchronized, slam, doorway }) {
  const canvas = useRef(null);
  const labels = useRef(null);
  const surface = useRef(null);
  const renderer = useRef(null);
  const frameRef = useRef(snapshot);
  const [rendererError, setRendererError] = useState('');
  frameRef.current = snapshot;

  useEffect(() => {
    if (!profiles) return;
    try {
      const viewport = createScene(canvas.current, labels.current, environment, profiles);
      renderer.current = viewport;
      if (frameRef.current) viewport.update(frameRef.current);
      return () => { viewport.dispose(); renderer.current = null; };
    } catch (error) {
      console.error('World view could not initialize', error);
      setRendererError('The 3D viewport requires WebGL 2. Telemetry and replay are still available.');
    }
  }, [profiles, environment]);
  useEffect(() => { if (snapshot) renderer.current?.update(snapshot); }, [snapshot]);
  useEffect(() => { renderer.current?.setMode(view); }, [view, profiles, environment]);
  useEffect(() => { renderer.current?.select(selected); }, [selected]);

  const obstacle = snapshot?.events[0];
  const depthView = view === 'depth';
  const imageView = depthView || view === 'camera';
  const showCloud = view === 'cloud' || view === 'debug';
  const captured = hasCapturedMap(snapshot);
  const stream = snapshot?.provenance === 'ROS_STREAM';
  const nav2 = snapshot?.provenance === 'NAV2_PLAN' || stream;
  const mappedDepth = stream || slam;
  const pose = snapshot?.robot.pose;
  const quickViews = [['follow', 'Follow'], ['occupancy', 'Map'], ...(!synchronized ? [['camera', 'Camera']] : [])];
  const quickViewActive = quickViews.some(([id]) => id === view);
  return <section className="panel world-panel" aria-label="World view" data-view={view} data-plan={nav2 || synchronized}
    data-source-stamp={synchronized ? snapshot?.sourceStampMs : undefined}
    data-crossing-anchor={snapshot?.crossing?.anchor ? 'visible' : undefined}
    data-cloud-count={synchronized || stream ? snapshot?.cloud?.points.length : undefined}
    data-map-depth-count={mappedDepth ? snapshot?.mapDepth?.points.length ?? 0 : undefined}>
    <div className="panel-header world-header">
      <h2>{doorway ? 'Site map' : 'World view'}</h2>
      {!doorway && <div className="world-view-actions">
        <div className="operator-switch" role="group" aria-label="Quick view">
          {quickViews.map(([id, label]) => <button key={id} type="button"
            aria-pressed={view === id} onClick={() => setView(id)}>{label}</button>)}
        </div>
        <label className="view-control"><span>View</span>
          <select aria-label="Visualization mode" value={quickViewActive ? '' : view} onChange={event => setView(event.target.value)}>
            <option value="" disabled>More views</option>
            {additionalViews.map(([id, label]) => <option key={id} value={id}>{label}</option>)}
            {(streamOnly || slam) && <option value="depth">Front depth</option>}
          </select>
        </label>
      </div>}
    </div>
    <div className="viewport" ref={surface} data-camera={imageView}>
      <div className="canvas-host" ref={canvas} />
      <div className="scene-labels" ref={labels} aria-hidden="true" />
      {!imageView && rendererError && <div className="viewport-message" role="status">{rendererError}</div>}
      {(!rendererError || imageView) && (!snapshot || transport === 'offline') && <div className="viewport-message" role="status">
        {transport === 'offline' ? 'World bridge disconnected. Last received frame may be shown.' : 'Waiting for the first world snapshot…'}
      </div>}
      {!rendererError && showCloud && snapshot && <div className="scene-info mono">
        {snapshot.cloud ? `${snapshot.cloud.points.length} LiDAR points` : 'LiDAR cloud unavailable'}
        {snapshot.mapDepth && <><br />{snapshot.mapDepth.points.length} map depth points · {
          Math.abs(snapshot.mapDepth.stampMs - snapshot.mapDepth.lidarStampMs)} ms skew</>}
        {view === 'debug' && <><br />{snapshot.frame} · #{snapshot.sequence}<br />
          {pose ? `X ${pose.x.toFixed(2)} · Y ${pose.y.toFixed(2)} · Yaw ${radToDeg(pose.yaw).toFixed(1)}°` : 'Pose unavailable'}</>}
      </div>}
      {depthView
        ? snapshot && transport !== 'offline' && <DepthPreview depth={snapshot.depth} />
        : !synchronized && <CameraPreview camera={snapshot?.camera} expanded={view === 'camera'} open={() => setView('camera')} />}
      {obstacle && <div className="viewport-warning"><TriangleAlert size={15} aria-hidden="true" /> {obstacle.label}</div>}
      {snapshot && <div className="legend">
        {view === 'occupancy' || captured || stream ? <>
          <span><i className="legend-square free" /> {synchronized && !slam ? 'Fixture floor' : 'Observed free'}</span>
          <span><i className="legend-square occupied" /> Occupied</span>
          <span><i className="legend-square unknown" /> Unknown</span>
          {nav2 && snapshot?.nav.planned.length > 0 && <span><i className="plan-ribbon" /> Nav2 planned path</span>}
          {synchronized && !slam && snapshot?.nav.planned.length > 0 && <span><i className="plan-ribbon" /> Scripted route</span>}
          {(stream || synchronized) && snapshot?.cloud && (view === 'follow' || showCloud) && <span><i className="lidar-returns" /> LiDAR returns</span>}
          {mappedDepth && snapshot?.mapDepth && (view === 'follow' || showCloud) && <span><i className="depth-returns" /> RGB-D depth</span>}
          {snapshot?.crossing?.anchor && <span><i className="ranged-return" /> Crossing target</span>}
          {stream && snapshot.objects?.items.length > 0 && view !== 'cloud' && <span><i className="ranged-return" /> Ranged detection</span>}
          {(view === 'follow' || view === 'bird') && synchronized && snapshot.actor && <span>Person · Simulator reference</span>}
          {doorway && snapshot.actor && <span><i className="doorway-person-key" />Simulator person</span>}
          {(view === 'follow' || view === 'bird') && stream && snapshot.objects?.items.length > 0 && <span>Illustrative class models</span>}
          {snapshot?.provenance === 'GAZEBO' && <span><i className="history" /> Gazebo truth history</span>}
        </> : view === 'follow' ? <>
          <span><i className="plan-ribbon" /> Planned route</span>
          {environment?.structures.some(shape => shape.kind === 'rack') && <span>Authored racks</span>}
          {snapshot.tracks.length > 0 && <span>Simulated tracks</span>}
        </> : <>
          <span><i className="planned" /> Planned route</span>
          <span><i className="local" /> Local trajectory</span>
          <span><i className="predicted" /> Steering prediction</span>
          <span><i className="history" /> Motion history</span>
        </>}
      </div>}
      <div className="camera-tools" aria-label="Viewport controls">
        <IconButton icon={Focus} label="Reset camera" onClick={() => renderer.current?.reset()} disabled={Boolean(rendererError)} />
        <IconButton icon={Plus} label="Zoom in" onClick={() => renderer.current?.zoom(0.82)} disabled={Boolean(rendererError)} />
        <IconButton icon={Minus} label="Zoom out" onClick={() => renderer.current?.zoom(1.22)} disabled={Boolean(rendererError)} />
        <IconButton icon={Maximize} label="Toggle fullscreen" onClick={() => {
          const transition = document.fullscreenElement ? document.exitFullscreen() : surface.current.requestFullscreen?.();
          transition?.catch(() => {});
        }} />
      </div>
    </div>
    <div className="viewport-footer mono">
      <span><span className={transport === 'ready' ? 'small-dot' : 'small-dot stale'} />{
        transport === 'ready' ? synchronized ? 'Synchronized replay' : stream ? 'ROS stream ready' : nav2 ? 'Nav2 plan loaded' : captured ? 'Gazebo capture loaded' : 'World stream ready'
          : transport === 'offline' ? 'Bridge disconnected' : 'Connecting'
      }</span>
      <span>{snapshot?.frame ?? 'Frame unavailable'}{snapshot ? `  /  #${String(snapshot.sequence).padStart(3, '0')}` : ''}</span>
      {!imageView && <span>Drag to orbit · Scroll to zoom</span>}
    </div>
  </section>;
}

function RecordedCamera({ snapshot, slam, crossing }) {
  const camera = snapshot?.camera;
  const target = snapshot?.crossing;
  const marker = snapshot?.obstruction?.marker;
  const obstructionBox = marker?.stampMs === camera?.stampMs ? marker?.box : undefined;
  const skew = camera && snapshot.cloud ? Math.abs(camera.stampMs - snapshot.cloud.stampMs) : null;
  return <section className="panel doorway-camera" aria-label="Recorded camera" data-camera-stamp={camera?.stampMs}>
    {camera
      ? <CameraPreview key={camera.stampMs} camera={camera} expanded label="Front camera"
        pathLabel={slam ? null : 'Calibrated route overlay'} targetBox={target?.box} obstructionBox={obstructionBox} />
      : <>
        <div className="camera-preview-title">Front camera</div>
        <div className="doorway-camera-gap" role="status">{snapshot ? 'Front camera unavailable' : 'Waiting for recording'}</div>
      </>}
    {crossing && snapshot && <div className="crossing-observation">
      <div><strong>Crossing target</strong><small>Simulated jacket mask</small></div>
      <div className="crossing-depth">
        {target?.anchor ? <><strong>{target.anchor.rangeM.toFixed(2)} m</strong><small>Optical depth</small></>
          : <span>{!camera ? 'Camera unavailable' : target ? 'Map anchor unavailable' : 'Mask absent'}</span>}
      </div>
    </div>}
    {snapshot && (slam ? <dl className="slam-sensors">
      <div><dt>SLAM map</dt><dd>Revision {snapshot.mapRevision}</dd></div>
      <div><dt>RGB-D in map</dt><dd data-unavailable={!snapshot.mapDepth}>
        {snapshot.mapDepth ? `${snapshot.mapDepth.points.length} points` : 'Alignment unavailable'}
      </dd></div>
      <div><dt>LiDAR in map</dt><dd>{snapshot.cloud ? `${snapshot.cloud.points.length} returns` : 'Unavailable'}</dd></div>
      <div><dt>Camera / LiDAR skew</dt><dd>{skew !== null ? `${skew} ms` : 'Unavailable'}</dd></div>
    </dl> : <div className="doorway-camera-meta mono">
      <span>Frame #{String(snapshot.sequence).padStart(3, '0')}</span>
      <span>{camera ? `Camera / LiDAR skew ${snapshot.sourceStampMs - camera.stampMs} ms` : 'Camera frame missing'}</span>
    </div>)}
  </section>;
}

const obstructionStatusCopy = {
  tentative: 'Confirming obstruction',
  confirmed: 'Obstruction confirmed',
  not_observed: 'No obstruction observed by LiDAR',
  ambiguous: 'Obstruction uncertain',
};

function DoorwayEvidence({ snapshot }) {
  const state = snapshot?.obstruction?.state ?? 'unavailable';
  const message = snapshot ? obstructionStatusCopy[state] ?? 'Obstruction evidence unavailable' : 'Waiting for recording';
  return <div className="doorway-evidence" role="status" aria-label="Obstruction evidence" data-state={state}>{message}</div>;
}

function RobotStatus({ frame }) {
  const robot = frame?.robot;
  const displayName = robot?.modelId === 'd3-prototype' ? 'AMR 100' : robot?.name;
  return <section className="inspector">
    <div className="panel-header"><h2>Robot state</h2><span className="robot-name">{displayName ?? 'Unavailable'}</span></div>
    <dl className="robot-readings">
      <div><dt><Gauge /> Speed</dt><dd>{robot?.speed != null ? <>{robot.speed.toFixed(2)} <small>m/s</small></> : '—'}</dd></div>
      <div><dt><BatteryMedium /> Battery</dt><dd>{robot?.battery != null ? <>{robot.battery.toFixed(0)}<small>%</small></> : '—'}</dd></div>
    </dl>
    <dl>
      <div><dt><CircleDot /> Steering</dt><dd>{robot?.steering != null ? `${radToDeg(robot.steering).toFixed(1)}°` : '—'}</dd></div>
      <div><dt><MapPin /> Localization</dt><dd className={robot?.localization.status === 'uncertain' ? 'warning-text' : 'data-text'}>
        {robot?.localization.varianceM2 != null ? <><span className="capitalized">{robot.localization.status}</span> <small>{robot.localization.varianceM2.toFixed(3)} m²</small></>
          : frame?.provenance === 'ROS_STREAM' ? robot.localization.status : '—'}
      </dd></div>
      <div><dt><Waypoints /> Navigation</dt><dd className={frame?.events.length ? 'warning-text' : ''}>{frame?.nav.state ?? '—'}</dd></div>
      <div><dt><MapPin /> Destination</dt><dd>{frame?.nav.destination ?? '—'}</dd></div>
    </dl>
  </section>;
}

function TrackList({ frame, selected, setSelected }) {
  const tracks = frame?.tracks ?? [];
  return <section className="inspector">
    <div className="panel-header"><h2>Tracked objects</h2><span className="caption mono">{tracks.length.toString().padStart(2, '0')}</span></div>
    <div className="object-table-wrap">
      <table className="object-table">
        <thead><tr><th>ID</th><th>Class</th><th>Range</th><th>Speed</th></tr></thead>
        <tbody>{tracks.map(track => {
          const pose = frame.robot.pose;
          const range = pose && Math.hypot(track.position[0] - pose.x, track.position[1] - pose.y);
          return <tr key={track.id} data-selected={selected === track.id} data-coasting={track.status === 'coasting'}>
            <td><button type="button" aria-pressed={selected === track.id} onClick={() => setSelected(selected === track.id ? '' : track.id)}>{track.id}</button></td>
            <td className={track.label === 'Forklift' ? 'warning-text' : track.label === 'Unknown' ? '' : 'data-text'}>{track.label}</td>
            <td>{range == null ? '—' : `${range.toFixed(1)} m`}</td><td>{Math.hypot(...track.velocity).toFixed(2)}</td>
          </tr>;
        })}</tbody>
      </table>
      {tracks.length === 0 && <p className="empty">{
        hasCapturedMap(frame) ? 'Tracks are unavailable in this capture' : frame ? 'No tracks in this frame' : 'Awaiting world data'
      }</p>}
      {selected && tracks.some(track => track.id === selected) && (() => {
        const track = tracks.find(item => item.id === selected);
        return <div className="track-details mono">{track.status} · {track.sources.join(' + ')} · {
          track.confidence === null ? 'class unconfirmed' : `${Math.round(track.confidence * 100)}% class score`
        }</div>;
      })()}
    </div>
  </section>;
}

function RangedObjects({ objects }) {
  return <section className="inspector">
    <div className="panel-header"><h2>Ranged detections</h2></div>
    {objects?.items.length > 0 ? <div className="object-table-wrap">
      <table className="object-table">
        <thead><tr><th>Class</th><th>Range from robot</th><th>Class score</th></tr></thead>
        <tbody>{objects.items.map((item, index) => <tr key={index}>
          <td className="detection-class">{item.classId}</td>
          <td>{item.rangeM.toFixed(2)} m</td>
          <td>{Math.round(item.score * 100)}%</td>
        </tr>)}</tbody>
      </table>
    </div> : <p className="empty">{objects ? 'No ranged detections' : 'Ranged detections unavailable'}</p>}
  </section>;
}

const sensorIcons = { lidar: Layers, rgbd: Video, odom: Waypoints, steer: Activity };

function Diagnostics({ frame, transport }) {
  const sensors = frame?.sensors ?? [];
  return <>
    <section className="inspector" aria-label="Sensor diagnostics">
      <div className="panel-header"><h2>Sensors</h2><span className="caption mono">{sensors.length
        ? frame?.mode === 'LIVE' ? 'LIVE INPUTS' : 'SIMULATED INPUTS' : 'NO DATA'}</span></div>
      <dl className="sensor-list">
        {sensors.map(sensor => {
          const Icon = sensorIcons[sensor.id] ?? Activity;
          const status = transport === 'offline' ? 'unknown' : sensor.status;
          return <div key={sensor.id}><dt><Icon /> {sensor.name}</dt><dd>
            <span className={status === 'fresh' ? 'data-text' : 'warning-text'}>{status}</span>
            <small>{status === 'fresh' && sensor.hz ? `${sensor.hz} Hz` : sensor.ageMs == null ? '—' : `${sensor.ageMs} ms`}</small>
          </dd></div>;
        })}
      </dl>
      {!sensors.length && <p className="empty">{hasCapturedMap(frame) ? 'Sensor health unavailable in this capture' : 'Awaiting sensor observations'}</p>}
    </section>
  </>;
}

function Inspector({ frame, selected, setSelected, transport }) {
  const [tab, setTab] = useState('Overview');
  const faults = frame?.sensors.filter(sensor => sensor.status !== 'fresh').length ?? 0;
  const ranged = frame?.provenance === 'ROS_STREAM';
  const objectCount = ranged ? frame.objects?.items.length ?? 0 : frame?.tracks.length ?? 0;
  return <aside className="panel side-rail" aria-label="Robot telemetry" data-offline={transport === 'offline'}>
    <div className="operator-panel-heading"><h2>Telemetry</h2><span data-offline={transport === 'offline'}>
      <i className="small-dot" />{transport === 'offline' ? 'Disconnected' : frame ? 'Frame available' : 'Waiting'}
    </span></div>
    <div className="inspector-switch" role="group" aria-label="Robot information">
      {['Overview', 'Objects', 'Diagnostics'].map(section => <button key={section} type="button" aria-pressed={tab === section}
        onClick={() => setTab(section)}>{section}{
          section === 'Objects' && objectCount > 0 ? ` ${objectCount}` : section === 'Diagnostics' && faults > 0 ? ` ${faults}` : ''
        }</button>)}
    </div>
    {tab === 'Overview' && <>
      <RobotStatus frame={frame} />
      <section className="inspector warning-panel">
        <div className="panel-header"><h2>Warnings</h2></div>
        {frame?.events.map(event => <p className="warning-line" key={event.code}>
          <TriangleAlert size={16} /> <span>{event.label}</span>
        </p>)}
        {frame?.events.length === 0 && <p className="empty">{hasCapturedMap(frame) ? 'Unavailable in this capture'
          : frame.provenance === 'ROS_STREAM' ? 'See Diagnostics for source health' : 'No active warnings'}</p>}
        {!frame && <p className="empty">Awaiting diagnostics</p>}
      </section>
    </>}
    {tab === 'Objects' && (ranged ? <RangedObjects objects={frame.objects} />
      : <TrackList frame={frame} selected={selected} setSelected={setSelected} />)}
    {tab === 'Diagnostics' && <Diagnostics frame={frame} transport={transport} />}
  </aside>;
}

function Timeline({ recording, snapshot, replay, ready, playing, setPlaying, cursor, setCursor, speed, setSpeed }) {
  const duration = recording?.durationMs ?? snapshot?.durationMs ?? 20000;
  const time = replay ? cursor : snapshot?.stampMs ?? 0;
  const synchronized = ['GAZEBO_DOORWAY', 'GAZEBO_SLAM'].includes(recording?.sourceMode);
  const action = replay ? (playing ? 'Pause' : 'Play') : (playing ? 'Freeze' : 'Resume');
  return <section className="panel timeline console-transport" aria-label="Scenario timeline">
    <div className="timeline-controls">
      <button className="transport-play" type="button"
        aria-label={replay ? `${action} playback` : `${action} view`} disabled={!ready} onClick={() => setPlaying(!playing)}>
        {playing ? <Pause size={16} aria-hidden="true" /> : <Play size={16} aria-hidden="true" />}{action}
      </button>
      <div className="timeline-track">
        {replay ? <input type="range" className="console-range" min="0" max={duration} step={synchronized ? 1 : 100} value={time} aria-label="Seek recording"
          style={{ '--progress': `${100 * time / duration}%` }}
          disabled={!recording} onChange={event => { setPlaying(false); setCursor(Number(event.target.value)); }} />
          : <progress max={duration} value={time} aria-label="Scenario progress" />}
        {recording?.events.map(event => <button key={event.code} type="button" className="event-marker"
          aria-label={`Seek to ${event.label}`} title={event.label} style={{ left: `${event.stampMs / duration * 100}%` }}
          onClick={() => { setPlaying(false); setCursor(synchronized ? event.stampMs : Math.min(duration,
            Math.ceil(event.stampMs / recording.intervalMs) * recording.intervalMs)); }} />)}
      </div>
      <span className="time-value">{replay && !recording ? '—' : <>{clock(time)} <span>/ {clock(duration)}</span></>}</span>
      {replay && <select aria-label="Playback speed" value={speed} disabled={!recording} onChange={event => setSpeed(Number(event.target.value))}>
        {[0.5, 1, 2, 4].map(rate => <option key={rate} value={rate}>{rate}×</option>)}
      </select>}
      {replay && <IconButton icon={RotateCcw} label="Restart recording" disabled={!recording} onClick={() => setCursor(0)} />}
    </div>
  </section>;
}

function App() {
  const [config, setConfig] = useState(null);
  const [setupError, setSetupError] = useState('');
  const [scenario, setScenario] = useState(() =>
    new URLSearchParams(location.search).get('source') === doorwaySource ? doorwaySource : 'pedestrian');
  const doorway = scenario === doorwaySource;
  const [view, setView] = useState('follow');
  const [focus, setFocus] = useState(() => {
    if (!doorway) return 'world';
    const requested = new URLSearchParams(location.search).get('view');
    return ['surround', 'camera'].includes(requested) ? requested : 'map';
  });
  const [replay, setReplay] = useState(doorway);
  const [playing, setPlaying] = useState(!doorway);
  const [frozen, setFrozen] = useState(null);
  const [cursor, setCursor] = useState(0);
  const [speed, setSpeed] = useState(1);
  const [selected, setSelected] = useState('');
  const { live, recording: loadedRecording, state } = useScenario(config, scenario, replay);
  const recording = loadedRecording?.scenario === scenario ? loadedRecording : null;
  const replayFrame = recording && (['GAZEBO_DOORWAY', 'GAZEBO_SLAM'].includes(recording.sourceMode)
    ? replayFrameAt(recording, cursor) : recording.frames[Math.min(recording.frames.length - 1, Math.floor(cursor / recording.intervalMs))]);
  const active = playing ? live : frozen ?? live;
  const option = config?.scenarios.find(item => item.id === scenario);
  const captured = doorway || option?.replayOnly;
  const synchronized = doorway || option?.synchronized;
  const crossing = Boolean(option?.crossing);
  const slam = crossing || option?.id === 'moving-slam';
  const snapshotOnly = option?.snapshotOnly;
  const streamOnly = option?.streamOnly;
  const world = replay ? replayFrame || null : active?.scenario === scenario ? active : null;
  const snapshot = streamOnly && state === 'offline' && world ? {
    ...world, cloud: null, camera: null, depth: null, mapDepth: null, objects: null, obstructionIncident: null,
    robot: { ...world.robot, pose: null, localization: { status: 'unavailable' } },
    nav: { ...world.nav, state: 'Plan unavailable', planned: [] },
  } : world;
  const environment = config?.environments[option?.site];
  const ready = state === 'ready';
  const transport = setupError ? 'offline' : state;
  const doorwayUnavailable = doorway && Boolean(config && (!option || transport === 'offline'));
  const crossingFrame = useMemo(() => doorway ? recording?.frames.find(actorInRoute) : null, [doorway, recording]);

  useEffect(() => {
    const controller = new AbortController();
    api('config', controller.signal).then(settings => {
      const requested = new URLSearchParams(location.search).get('source');
      const initial = settings.scenarios.find(item => item.id === requested);
      if (initial) {
        setScenario(initial.id);
        setReplay(Boolean(initial.replayOnly));
        setPlaying(!initial.replayOnly);
        setView(initial.replayOnly && !initial.snapshotOnly && !initial.synchronized ? 'occupancy' : 'follow');
      }
      setConfig(settings);
    }).catch(error => {
      if (error.name !== 'AbortError') setSetupError(error.message);
    });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    if (!replay || !playing || !recording) return;
    let start = performance.now();
    const timer = setInterval(() => {
      const now = performance.now();
      const interval = (now - start) * speed;
      start = now;
      setCursor(previous => Math.min(previous + interval, recording.durationMs));
    }, 50);
    return () => clearInterval(timer);
  }, [replay, playing, recording, speed]);
  useEffect(() => {
    if (replay && recording && cursor >= recording.durationMs && playing) setPlaying(false);
  }, [cursor, recording, replay, playing]);

  function togglePlay(value) {
    if (!replay && !value) setFrozen(live);
    if (replay && value && cursor >= recording.durationMs) setCursor(0);
    setPlaying(value);
  }

  function resetTimeline(nextMode, nextScenario = scenario) {
    setFocus(nextScenario === doorwaySource ? 'map' : 'world');
    setCursor(0);
    setSelected('');
    setFrozen(null);
    setPlaying(!nextMode);
  }

  function switchDoorwayView(next) {
    const url = new URL(location.href);
    url.searchParams.set('view', next);
    history.replaceState(null, '', url);
    setFocus(next);
  }

  const mode = streamOnly ? (state === 'offline' ? 'stale' : snapshot?.mode?.toLowerCase() ?? 'connecting')
    : replay ? 'replay' : 'simulation';
  const modeLabel = { stale: 'Stale', live: 'Live ROS', connecting: 'Connecting',
    replay: synchronized ? 'Recorded simulation' : 'Recorded', simulation: 'Simulation' };
  const site = streamOnly ? snapshot?.site ?? 'Waiting for ROS'
    : captured ? option?.siteName ?? (doorway ? 'Warehouse doorway' : 'Small warehouse') : environment?.name ?? 'Waiting for source';
  const timeline = !snapshotOnly && !streamOnly && !doorwayUnavailable && <Timeline recording={recording} snapshot={snapshot}
    replay={replay} ready={ready} playing={playing} setPlaying={togglePlay} cursor={cursor} setCursor={setCursor}
    speed={speed} setSpeed={setSpeed} />;
  const worldView = <WorldView key={scenario} profiles={config?.robotProfiles} environment={environment} snapshot={snapshot}
    view={doorway ? 'occupancy' : view} setView={setView} selected={selected} transport={transport}
    streamOnly={streamOnly} synchronized={synchronized} slam={slam} doorway={doorway} />;
  return <>
    <main className="console-screen console-page robot-console" data-paired={synchronized || undefined}>
      <div className="console-heading page-head">
        <div>
          <h1>{slam ? option.label : synchronized ? 'Doorway replay' : 'Robot view'}</h1>
          <p className="console-context"><span>{site}</span>
            <span className="operator-status" data-mode={mode}><i className="small-dot" />{modeLabel[mode]}</span></p>
        </div>
        <div className="source-controls">
          <div className="console-source">
            <label className="scenario-label" htmlFor="scenario">Source</label>
            <select id="scenario" value={scenario} disabled={!config} onChange={event => {
              const next = config.scenarios.find(item => item.id === event.target.value);
              const nextReplay = Boolean(next.replayOnly || (!next.streamOnly && !captured && replay));
              const url = new URL(location.href);
              url.searchParams.set('source', next.id);
              url.searchParams.delete('view');
              history.replaceState(null, '', url);
              setScenario(next.id);
              setReplay(nextReplay);
              if (next.streamOnly || next.replayOnly || view === 'depth') setView(next.replayOnly && !next.snapshotOnly
                && !next.synchronized ? 'occupancy' : 'follow');
              resetTimeline(nextReplay, next.id);
            }}>
              {!config && <option>Loading…</option>}
              {doorway && config && !option && <option value={doorwaySource} disabled>Doorway crossing</option>}
              {config && [['ROS', 'ROS stream'], ['Indoor', 'Indoor simulations'],
                ['Outdoor', 'Outdoor simulations'], ['Recording', 'Recordings']].map(([group, label]) => {
                const options = config.scenarios.filter(item =>
                  (item.streamOnly ? 'ROS' : item.replayOnly ? 'Recording' : config.environments[item.site]?.setting) === group);
                return options.length > 0 && <optgroup key={group} label={label}>
                  {options.map(item => <option key={item.id} value={item.id}>{item.label}</option>)}
                </optgroup>;
              })}
            </select>
          </div>
          {config && !streamOnly && !captured && <label className="switch-label"><span>Replay simulation</span><input type="checkbox" role="switch" checked={replay} onChange={event => {
            const enabled = event.target.checked;
            setReplay(enabled);
            resetTimeline(enabled);
          }} /><span className="switch-track" aria-hidden="true" /></label>}
        </div>
      </div>
      {setupError && <p className="setup-error" role="alert">Configuration unavailable. {setupError}. Reload after starting the bridge.</p>}
      {streamOnly && <LiveObstruction frame={snapshot} />}
      {synchronized && !doorway && <div className="workspace-switch" role="group" aria-label="Workspace view">
        <button type="button" aria-pressed={focus === 'world'} onClick={() => setFocus('world')}>World</button>
        <button type="button" aria-pressed={focus === 'camera'} onClick={() => setFocus('camera')}>Camera</button>
      </div>}
      {doorway ? doorwayUnavailable
        ? <p className="setup-error" role="status">Doorway recording unavailable</p>
        : <section className="operator-surface doorway-workspace" aria-label="Doorway workspace" data-workspace-view={focus}>
          <div className="operator-dock doorway-viewbar">
            <div className="operator-switch" role="group" aria-label="Workspace view">
              {[['map', 'Map'], ['surround', 'Surround'], ['camera', 'Cameras']].map(([id, label]) =>
                <button key={id} type="button" aria-pressed={focus === id} onClick={() => switchDoorwayView(id)}>{label}</button>)}
            </div>
            {crossingFrame && <button type="button" className="doorway-jump" onClick={() => {
              setPlaying(false);
              setCursor(crossingFrame.stampMs);
            }}><Crosshair size={15} aria-hidden="true" /><span>Jump to crossing</span></button>}
          </div>
          <DoorwayEvidence snapshot={snapshot} />
          {focus === 'map' && worldView}
          {focus === 'surround' && (snapshot ? <Suspense fallback={<p className="doorway-workspace-status" role="status">Loading surround view…</p>}>
            <DoorwaySurround frame={snapshot} />
          </Suspense> : <p className="doorway-workspace-status" role="status">Waiting for recording</p>)}
          {focus === 'camera' && <RecordedCamera snapshot={snapshot} slam={false} crossing={false} />}
        </section>
        : <div className="workspace" data-synchronized={synchronized} data-slam={slam || undefined} data-focus={focus}>
        <div className="robot-scene-deck">
          {worldView}
          {!synchronized && timeline}
        </div>
        {synchronized ? <RecordedCamera snapshot={snapshot} slam={slam} crossing={crossing} />
          : <Inspector frame={snapshot} selected={selected} setSelected={setSelected} transport={transport} />}
      </div>}
      {synchronized && timeline}
      <footer className="footer console-provenance"><span>{
        slam ? 'Gazebo recording · SLAM Toolbox map · ROS simulation time'
          : synchronized ? 'Gazebo RGB, LiDAR and rig pose · Fixture map'
          : streamOnly ? snapshot?.source === 'ROS_SENSOR_FIXTURE' ? 'ROS sensor fixture' : 'ROS read-only stream'
          : snapshotOnly ? snapshot?.source === 'ROS_CAPTURE' ? 'Recorded ROS map, pose and path' : 'Nav2 planner-only fixture'
          : captured ? 'Gazebo truth and wheel odometry' : replay ? 'recorded scenario' : 'scenario simulation'
      }</span></footer>
    </main>
  </>;
}

const pages = {
  '/survey': SurveyPilot, '/rgbd': RgbdReplay, '/cameras': LiveCamera, '/cameras/replay': CameraTrial,
  '/cameras/study': CameraStudy, '/cameras/transport': CameraTransport,
  '/cameras/study/recorded': CameraRecognition, '/cameras/scene': SurroundReplay,
  '/cameras/live': LiveCamera, '/behavior-replay': BehaviorReplay,
};
if (location.pathname === '/cameras/scene' && new URLSearchParams(location.search).get('source') === 'doorway') {
  history.replaceState(null, '', doorwayWorkspace);
}
const pathname = window.location.pathname;
const destination = consoleDestination(pathname);
const Page = pages[pathname] ?? App;
document.title = `${destination.label} | Robot Buildworks`;
createRoot(document.getElementById('root')).render(
  <div className="console-shell">
    <ConsoleHeader current={destination.path} />
    <div id="console-content" tabIndex={-1}>
      <Suspense fallback={<main className="console-screen"><p role="status">Loading console…</p></main>}><Page /></Suspense>
    </div>
  </div>,
);
