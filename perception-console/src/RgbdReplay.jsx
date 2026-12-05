import React, { useEffect, useLayoutEffect, useMemo, useRef, useState, useSyncExternalStore } from 'react';
import { Box, Camera as CameraIcon, Columns2, Maximize2, Pause, Play, RotateCcw, StepBack, StepForward, X } from 'lucide-react';
import { createRgbdViewport } from './rgbd-renderer.js';
import { worldPoint, worldTrack } from './rgbd-geometry.js';
import './rgbd-replay.css';

const layouts = [
  ['split', 'Split', Columns2],
  ['camera', 'Camera', CameraIcon],
  ['depth', 'Depth', Box],
];
const narrowScreen = window.matchMedia('(max-width: 860px)');
function subscribeToScreenSize(callback) {
  narrowScreen.addEventListener('change', callback);
  return () => narrowScreen.removeEventListener('change', callback);
}
const isNarrowScreen = () => narrowScreen.matches;

function replayTime(milliseconds) {
  const tenths = Math.round(milliseconds / 100);
  const seconds = Math.floor(tenths / 10);
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}.${tenths % 10}`;
}

function CameraImage({ frame, width, height }) {
  return <div className="rgbd-camera" style={{ aspectRatio: width / height }}>
      <img src={frame.image} alt="Recorded indoor scene from the moving camera" />
      <svg viewBox={`0 0 ${width} ${height}`} aria-hidden="true">
        {frame.boxes.map(({ xyxy: [x0, y0, x1, y1], score }, index) => {
          const labelY = Math.max(0, y0 - 27);
          return <g key={index} data-person-box="">
            <rect className="rgbd-box" x={x0} y={y0} width={x1 - x0} height={y1 - y0} />
            <rect className="rgbd-box-label" x={Math.min(x0, width - 126)} y={labelY} width="126" height="27" />
            <text x={Math.min(x0, width - 126) + 8} y={labelY + 19}>Person {Math.round(score * 100)}%</text>
          </g>;
        })}
      </svg>
  </div>;
}

function Camera(props) {
  const { frame } = props;
  const dialog = useRef(null);
  const [enlarged, setEnlarged] = useState(false);
  useLayoutEffect(() => { if (enlarged) dialog.current.showModal(); }, [enlarged]);
  return <section className="panel rgbd-camera-panel" aria-label="Recorded RGB" data-frame={frame.index}>
    <div className="panel-header">
      <h2>Front camera</h2>
      <button className="rgbd-action" type="button" onClick={() => setEnlarged(true)}>
        <Maximize2 size={15} aria-hidden="true" /> Enlarge
      </button>
    </div>
    <CameraImage {...props} />
    <div className="rgbd-caption">
      <span>{frame.boxes.length} {frame.boxes.length === 1 ? 'person detected' : 'people detected'}</span>
      <span className="rgbd-caption-detail">YOLO26s</span>
    </div>
    {enlarged && <dialog ref={dialog} className="rgbd-camera-dialog" aria-label="Enlarged front camera" onClose={() => setEnlarged(false)}>
      <div className="panel-header">
        <h2>Front camera</h2>
        <button className="rgbd-action" type="button" onClick={() => dialog.current.close()}>
          <X size={16} aria-hidden="true" /> Close
        </button>
      </div>
      <CameraImage {...props} />
    </dialog>}
  </section>;
}

function DepthOverview({ frame, worldFrames, sitePoints }) {
  const track = useMemo(() => worldFrames ? worldTrack(worldFrames) : [], [worldFrames]);
  const x = track.map(point => point[0]);
  const z = track.map(point => point[2]);
  const centreX = x.length ? (Math.min(...x) + Math.max(...x)) / 2 : 0;
  const centreZ = z.length ? (Math.min(...z) + Math.max(...z)) / 2 : 3;
  const extent = x.length ? Math.max(Math.max(...x) - Math.min(...x), Math.max(...z) - Math.min(...z)) + 4 : 9;
  const plot = ([px, , pz]) => [300 + (px - centreX) * 360 / extent, 210 - (pz - centreZ) * 360 / extent];
  const pointPath = points => points.map((point, i) => `${i % 2 ? 'L' : 'M'}${plot(point).join(',')}`).join('');
  const place = points => worldFrames ? frame.pose ? points.map(point => worldPoint(point, frame.pose)) : [] : points;
  const step = sitePoints ? Math.ceil(sitePoints.length / 2400) : 1;
  const sitePath = useMemo(() => {
    if (!sitePoints) return '';
    return sitePoints.filter((_, index) => index % step === 0).map(([px, , pz]) =>
      `M${(300 + (px - centreX) * 360 / extent).toFixed(1)},${(210 - (pz - centreZ) * 360 / extent).toFixed(1)}h.01`).join('');
  }, [sitePoints, step, centreX, centreZ, extent]);
  return <svg className="rgbd-viewport" viewBox="0 0 600 420" role="img" aria-label="2D overhead depth view">
    {sitePath && <path d={sitePath} stroke="#698080" strokeWidth="1.7" strokeLinecap="round" fill="none" data-site-overview="" />}
    <path d={pointPath(track)} stroke="#67aecf" strokeWidth="2" fill="none" />
    <g fill="#b3cfd9">{place(frame.depth ?? []).map((point, index) => {
      const [cx, cy] = plot(point);
      return <circle key={index} cx={cx} cy={cy} r="1.6" />;
    })}</g>
    <g fill="#ffad60">{place(frame.ranges).map((point, index) => {
      const [cx, cy] = plot(point);
      return <circle key={index} cx={cx} cy={cy} r="5" />;
    })}</g>
    {place([[0, 0, 0]]).map(point => {
      const [cx, cy] = plot(point);
      return <circle key="camera" cx={cx} cy={cy} r="4" fill="#e9f2f8" />;
    })}
  </svg>;
}

function DepthScene({ frame, view, setView, worldFrames, siteContext, showSite, setShowSite }) {
  const host = useRef(null);
  const viewport = useRef(null);
  const [failed, setFailed] = useState(false);
  useLayoutEffect(() => {
    try {
      viewport.current = createRgbdViewport(host.current, () => setFailed(true), worldFrames, siteContext?.points);
    } catch {
      setFailed(true);
    }
    return () => {
      viewport.current?.dispose();
      viewport.current = null;
    };
  }, [worldFrames, siteContext]);
  useLayoutEffect(() => {
    if (!failed) viewport.current?.show(frame, view, showSite);
  }, [frame, view, failed, showSite]);
  const missingPose = worldFrames && !frame.pose;
  const ranges = missingPose ? [] : frame.ranges;
  const message = missingPose ? 'Camera pose unavailable' : !frame.depth ? 'No depth samples for this frame' : '';
  const viewpoints = worldFrames
    ? [['follow', 'Follow'], ['overhead', 'Overhead'], ['perspective', 'Perspective']]
    : [['perspective', 'Perspective'], ['overhead', 'Overhead']];
  return <section className="panel rgbd-world-panel" aria-label={worldFrames ? 'Dataset-world 3D' : 'Camera-relative 3D'} data-frame={frame.index}
    data-depth-state={frame.depth ? 'available' : 'unavailable'}
    data-site-visible={siteContext != null && showSite}
    data-pose-state={worldFrames ? missingPose ? 'unavailable' : 'available' : undefined} data-range-count={ranges.length}>
    <div className="panel-header">
      <h2>{worldFrames ? '3D world' : '3D depth'}</h2>
      {failed ? <span className="rgbd-view-fallback">2D overhead</span> : <div className="rgbd-viewpoints" role="group" aria-label="3D viewpoint">
        {viewpoints.map(([id, name]) => <button key={id} type="button" aria-pressed={view === id} onClick={() => setView(id)}>{name}</button>)}
      </div>}
    </div>
    <div className="rgbd-scene">
      <div ref={host} className="rgbd-viewport" hidden={failed} aria-hidden="true" />
      {failed && <DepthOverview frame={frame} worldFrames={worldFrames} sitePoints={showSite ? siteContext?.points : undefined} />}
      {message && <p>{frame.fault ? `Test dropout · ${message}` : message}</p>}
    </div>
    <div className="rgbd-caption">
      <div className="rgbd-legend">
        <span><i className="rgbd-sample-key" /> Current depth</span>
        {worldFrames && <span><i className="rgbd-path-key" /> Camera path</span>}
      </div>
      <span className="rgbd-caption-detail">
        <i className="rgbd-depth-key" /> {worldFrames ? 'Person depth' : 'Depth at box centre'}{' '}
        {ranges.length ? ranges.map(point => `${point[2].toFixed(2)} m`).join(' · ')
          : worldFrames && frame.boxes.length ? 'Unavailable' : '—'}
      </span>
    </div>
    {siteContext && <div className="rgbd-site-control">
      <button type="button" className="rgbd-action" aria-pressed={showSite} onClick={() => setShowSite(!showSite)}>
        <i className="rgbd-site-key" aria-hidden="true" /> Recorded site
      </button>
      <small>{siteContext.sampledFrames} recorded viewpoints</small>
    </div>}
  </section>;
}

function Player({ recording }) {
  const { frames, width, height } = recording;
  const worldFrames = recording.space === 'DATASET_WORLD' ? frames : null;
  const last = frames.length - 1;
  const [request, setRequest] = useState(() => Math.max(0, frames.findIndex(frame =>
    frame.ranges.length && (!worldFrames || frame.pose))));
  const [displayed, setDisplayed] = useState(null);
  const [playing, setPlaying] = useState(false);
  const [view, setView] = useState(worldFrames ? 'follow' : 'perspective');
  const [showSite, setShowSite] = useState(Boolean(recording.siteContext));
  const [preferredLayout, setLayout] = useState(null);
  const [error, setError] = useState(false);
  const [retry, setRetry] = useState(0);
  const narrow = useSyncExternalStore(subscribeToScreenSize, isNarrowScreen);
  const layout = preferredLayout ?? (narrow ? 'camera' : 'split');

  useEffect(() => {
    let active = true;
    const image = new Image();
    image.src = frames[request].image;
    image.decode().then(() => {
      if (active) {
        setDisplayed(request);
        setError(false);
      }
    }).catch(() => {
      if (active) {
        setPlaying(false);
        setDisplayed(null);
        setError(true);
      }
    });
    return () => { active = false; };
  }, [frames, request, retry]);

  useEffect(() => {
    if (!playing || displayed !== request) return;
    const interval = request === last ? 0 : frames[request + 1].stampMs - frames[request].stampMs;
    const timer = setTimeout(() => {
      if (request < last) setRequest(request + 1);
      else setPlaying(false);
    }, interval);
    return () => clearTimeout(timer);
  }, [playing, frames, displayed, request, last]);

  const frame = displayed === null ? null : frames[displayed];
  function seek(position) {
    setPlaying(false);
    setRequest(position);
  }

  return <div className="operator-surface rgbd-workbench">
    <div className="rgbd-toolbar operator-dock">
      <span className="rgbd-toolbar-label" aria-hidden="true">Layout</span>
      <div className="rgbd-layouts operator-switch" role="group" aria-label="Replay layout">
        {layouts.map(([id, label, Icon]) => <button key={id} type="button" aria-pressed={layout === id}
          onClick={() => setLayout(id)}><Icon size={16} aria-hidden="true" />{label}</button>)}
      </div>
    </div>
    {frame ? <div className="rgbd-grid" data-layout={layout}>
      {layout !== 'camera' && <DepthScene frame={frame} view={view} setView={setView} worldFrames={worldFrames}
        siteContext={recording.siteContext} showSite={showSite} setShowSite={setShowSite} />}
      {layout !== 'depth' && <Camera frame={frame} width={width} height={height} />}
    </div> : <div className="rgbd-placeholder">
      <p role={error ? 'alert' : 'status'}>{error ? 'Camera frame unavailable. Choose another frame or retry.' : 'Loading camera frame…'}</p>
      {error && <button className="rgbd-action" type="button" onClick={() => setRetry(retry + 1)}>Retry frame</button>}
    </div>}
    <section className="rgbd-controls" aria-label="Playback">
      <div className="rgbd-transport">
        <button type="button" aria-label="Previous frame" title="Previous frame" disabled={request === 0}
          onClick={() => seek(request - 1)}><StepBack size={17} aria-hidden="true" /></button>
        <button className="rgbd-play" type="button" disabled={!last} onClick={() => {
          if (!playing && request === last) setRequest(0);
          setPlaying(!playing);
        }}>{playing ? <Pause size={17} aria-hidden="true" /> : <Play size={17} aria-hidden="true" />}
          {playing ? 'Pause' : 'Play'}
        </button>
        <button type="button" aria-label="Next frame" title="Next frame" disabled={request === last}
          onClick={() => seek(request + 1)}><StepForward size={17} aria-hidden="true" /></button>
      </div>
      <input type="range" className="console-range" aria-label="Replay position" min="0" max={last} value={request} disabled={!last}
        style={{ '--progress': `${last ? 100 * request / last : 0}%` }}
        aria-valuetext={`${replayTime(frames[request].stampMs)}, frame ${frames[request].index}`}
        onChange={event => seek(Number(event.target.value))} />
      <span className="rgbd-time" data-replay-position="">
        <strong>{frame ? replayTime(frame.stampMs) : '—'} <span>/ {replayTime(frames[last].stampMs)}</span></strong>
        <small>Frame {frame?.index ?? '—'} / {frames[last].index}</small>
      </span>
    </section>
  </div>;
}

export default function RgbdReplay() {
  const [recording, setRecording] = useState(null);
  const [error, setError] = useState(false);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    fetch('/api/v1/rgbd', { signal: controller.signal }).then(response => {
      if (!response.ok) throw new Error('Recording unavailable');
      return response.json();
    }).then(setRecording).catch(() => {
      if (!controller.signal.aborted) setError(true);
    });
    return () => controller.abort();
  }, [attempt]);
  const world = recording?.space === 'DATASET_WORLD';
  return <>
    <main className="console-screen rgbd console-page">
      <div className="console-heading rgbd-heading">
        <div><h1>RGB-D replay</h1><p>THUD++ Store Capture 2 · Recorded</p></div>
      </div>
      {recording ? <Player recording={recording} /> : <div className="rgbd-placeholder">
        <p role={error ? 'alert' : 'status'}>{error ? 'This bridge could not load an RGB-D recording.' : 'Loading RGB-D recording…'}</p>
        {error && <button className="rgbd-action" type="button" onClick={() => { setError(false); setAttempt(attempt + 1); }}>
          <RotateCcw size={15} aria-hidden="true" /> Retry recording
        </button>}
      </div>}
      {recording && <footer className="rgbd-source-note">
        {recording.siteContext ? 'Recorded site combines multiple viewpoints. Current depth and person markers follow the selected frame.'
          : world ? 'Dataset world coordinates and recorded camera poses' : 'Camera-relative depth coordinates'}
      </footer>}
    </main>
  </>;
}
