import React, { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { ArrowLeft, Pause, Play } from 'lucide-react';
import wordmark from './wordmark.webp';
import { createRgbdViewport } from './rgbd-renderer.js';
import './rgbd-replay.css';

function Camera({ frame, width, height }) {
  return <section className="panel" aria-label="Recorded RGB" data-frame={frame.index}>
    <div className="panel-header"><h2>Camera</h2><span>{frame.boxes.length} person {frame.boxes.length === 1 ? 'box' : 'boxes'}</span></div>
    <div className="rgbd-camera">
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
    </div>
    <div className="rgbd-caption">YOLO26s · COCO person</div>
  </section>;
}

function DepthScene({ frame, view, worldFrames }) {
  const host = useRef(null);
  const viewport = useRef(null);
  const [failed, setFailed] = useState(false);
  useLayoutEffect(() => {
    try {
      viewport.current = createRgbdViewport(host.current, () => setFailed(true), worldFrames);
    } catch {
      setFailed(true);
    }
    return () => {
      viewport.current?.dispose();
      viewport.current = null;
    };
  }, [worldFrames]);
  useLayoutEffect(() => {
    if (!failed) viewport.current?.show(frame, view);
  }, [frame, view, failed]);
  const missingPose = worldFrames && !frame.pose;
  const ranges = missingPose ? [] : frame.ranges;
  const message = missingPose ? 'Camera pose unavailable' : !frame.depth ? 'No depth samples for this frame' : '';
  return <section className="panel" aria-label={worldFrames ? 'Dataset-world 3D' : 'Camera-relative 3D'} data-frame={frame.index}
    data-depth-state={frame.depth ? 'available' : 'unavailable'}
    data-pose-state={worldFrames ? missingPose ? 'unavailable' : 'available' : undefined} data-range-count={ranges.length}>
    <div className="panel-header">
      <h2>{worldFrames ? 'Recorded world' : '3D depth'}</h2>
      <span>{missingPose ? 'Pose unavailable' : frame.depth ? `${frame.depth.length.toLocaleString()} samples` : 'Depth unavailable'}</span>
    </div>
    <div className="rgbd-scene">
      <div ref={host} className="rgbd-viewport" hidden={failed} aria-hidden="true" />
      {(failed || message) && <p>{failed ? '3D renderer unavailable' : frame.fault ? `Test dropout · ${message}` : message}</p>}
    </div>
    <div className="rgbd-caption">
      <span className="rgbd-depth-key" /> {worldFrames ? 'Person mask depth' : 'Depth at box centre'}
      <span className="mono">
        {ranges.length ? ranges.map(point => `${point[2].toFixed(2)} m`).join(' · ')
          : worldFrames && frame.boxes.length ? 'Unavailable' : '—'}
      </span>
    </div>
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
  const [view, setView] = useState(worldFrames ? 'overhead' : 'perspective');
  const [error, setError] = useState(false);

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
  }, [frames, request]);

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
  return <>
    <div className="rgbd-controls">
      <button type="button" disabled={!last} onClick={() => {
        if (!playing && request === last) setRequest(0);
        setPlaying(!playing);
      }}>{playing ? <Pause size={16} aria-hidden="true" /> : <Play size={16} aria-hidden="true" />}
        {playing ? 'Pause' : 'Play'}
      </button>
      <input type="range" aria-label="Replay position" min="0" max={last} value={request}
        aria-valuetext={`Dataset frame ${frames[request].index}`} onChange={event => {
          setPlaying(false);
          setRequest(Number(event.target.value));
        }} />
      <span className="mono" data-replay-position="">Frame {frame?.index ?? '—'} / {frames[last].index}</span>
      <select aria-label="3D viewpoint" value={view} onChange={event => setView(event.target.value)}>
        <option value="perspective">Perspective</option>
        <option value="overhead">Overhead</option>
      </select>
    </div>
    {frame ? <div className="rgbd-grid">
      <Camera frame={frame} width={width} height={height} />
      <DepthScene frame={frame} view={view} worldFrames={worldFrames} />
    </div> : <p role={error ? 'alert' : 'status'}>{error ? 'Camera frame unavailable. Choose another frame.' : 'Loading camera frame…'}</p>}
  </>;
}

export default function RgbdReplay() {
  const [recording, setRecording] = useState(null);
  const [error, setError] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    fetch('/api/v1/rgbd', { signal: controller.signal }).then(response => {
      if (!response.ok) throw new Error('Recording unavailable');
      return response.json();
    }).then(setRecording).catch(() => {
      if (!controller.signal.aborted) setError(true);
    });
    return () => controller.abort();
  }, []);
  const world = recording?.space === 'DATASET_WORLD';
  return <>
    <header className="topbar">
      <div className="brand">
        <img className="brand-wordmark" src={wordmark} alt="Robot Buildworks" />
        <span className="brand-context">Perception console</span>
      </div>
      <a className="survey-link" href="/"><ArrowLeft size={15} aria-hidden="true" /> Console</a>
    </header>
    <main className="rgbd">
      <div className="rgbd-heading">
        <div><h1>{world ? 'RGB-D world replay' : 'RGB-D detection replay'}</h1><p>THUD++ · Store, Capture 2</p></div>
        <span className="mode-badge" data-mode="replay"><span className="small-dot" /> Recorded</span>
      </div>
      {recording ? <Player recording={recording} /> :
        <p role={error ? 'alert' : 'status'}>{error ? 'RGB-D recording unavailable on this bridge.' : 'Loading RGB-D recording…'}</p>}
      <footer className="footer mono">
        <span>{world ? 'Dataset-world geometry · Recorded camera path' : 'Camera-relative geometry'}</span>
        <span>Dataset frame index · Replay timing</span>
      </footer>
    </main>
  </>;
}
