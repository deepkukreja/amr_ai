import React, { useEffect, useRef, useState } from 'react';
import { ArrowRight, Camera } from 'lucide-react';
import { watchLiveCamera } from './live-camera.js';
import './live-camera.css';

const statuses = {
  waiting: 'Waiting for video',
  receiving: 'Receiving video',
  interrupted: 'Feed interrupted',
  unsupported: 'Video unavailable in this browser',
};
const sourceStatuses = {
  updating: 'Image updating',
  held: 'Image held',
  unverified: 'Source updates unverified',
};
const reviewLinks = [
  ['/cameras/scene', 'Perception replay', 'Review simulated traffic, the recorded doorway crossing, or ROS detections.'],
  ['/cameras/replay', 'Camera simulation', 'Try front, rear and side views on a simulated route.'],
  ['/cameras/study/recorded', 'Recognition test', 'Identify hazards in recorded camera clips.'],
];

function CameraFeed({ camera, focused, showSource }) {
  const video = useRef(null);
  const [{ state, source }, setStatus] = useState({ state: 'waiting' });
  useEffect(() => watchLiveCamera(video.current, camera.whep, (state, source) => setStatus({ state, source }),
    camera.sourceProgress === true), [camera.whep, camera.sourceProgress]);
  const held = source === 'held';

  return <section className="live-camera-panel panel" aria-label={camera.label} data-camera={camera.id}
    data-state={state} data-source-state={source} data-focused={focused}>
    <header className="panel-header">
      <div>
        <h2>{camera.label}</h2>
        {showSource && <small>{camera.source === 'fixture' ? 'Test footage' : 'Local feed'}</small>}
      </div>
      <div className="live-camera-status" role="status">
        <span>{held || source === 'updating' ? sourceStatuses[source] : statuses[state]}</span>
        {held && <small>Video connected</small>}
        {source === 'unverified' && <small>{sourceStatuses.unverified}</small>}
      </div>
    </header>
    <div className="live-camera-stage">
      <video ref={video} autoPlay muted playsInline aria-label={`${camera.label} video`} disablePictureInPicture />
      {(state !== 'receiving' || held) && <div className="live-camera-message">
        {held ? 'Waiting for a new camera image…' : state === 'interrupted' ? 'Reconnecting…'
          : state === 'waiting' ? 'Waiting for the camera source…' : 'Open in a browser with WebRTC video support.'}
      </div>}
    </div>
  </section>;
}

export default function LiveCamera() {
  const [result, setResult] = useState({ loading: true });
  const [focused, setFocused] = useState(null);
  useEffect(() => {
    const controller = new AbortController();
    fetch('/api/v1/config', { signal: controller.signal })
      .then(async response => {
        if (!response.ok) throw new Error('Config unavailable');
        const config = await response.json();
        if (config.version !== 1) throw new Error('Config unavailable');
        setResult({ cameras: config.liveCameras ?? (config.liveCamera ? [config.liveCamera] : []) });
      })
      .catch(() => { if (!controller.signal.aborted) setResult({ error: true }); });
    return () => controller.abort();
  }, []);

  const { cameras = [], loading, error } = result;
  const active = focused ?? cameras[0]?.id;
  const multiCamera = cameras.length > 1;
  const testOnly = cameras.every(camera => camera.source === 'fixture');
  const mixedSources = multiCamera && cameras[0].source !== cameras[1].source;
  return <main className="console-screen live-camera">
      <div className="console-heading">
        <div>
          <h1>Camera feeds</h1>
          {cameras.length > 0 && <p>{testOnly ? 'Test footage streamed in real time' : mixedSources ? 'Local feeds and test footage' : 'Local robot video'}</p>}
        </div>
        {cameras.length > 0 && <span className="live-camera-count">{cameras.length} {cameras.length === 1 ? 'feed' : 'feeds'} configured</span>}
      </div>
      <div className="live-camera-workspace">
        <section className="live-camera-live operator-surface" aria-labelledby="live-camera-title">
          <div className="live-camera-toolbar operator-dock">
            <h2 id="live-camera-title">Live view</h2>
            {multiCamera && <div className="operator-switch" role="group" aria-label="Focus camera">
              {cameras.map(camera => <button key={camera.id} type="button" aria-pressed={camera.id === active}
                onClick={() => setFocused(camera.id)}>{camera.label}</button>)}
            </div>}
          </div>
          {cameras.length ? <div className="live-camera-feeds" data-multiple={multiCamera}>
            {cameras.map(camera => <CameraFeed key={camera.id} camera={camera} focused={camera.id === active} showSource={mixedSources} />)}
          </div> : <div className="live-camera-empty" role="status">
            <Camera size={28} strokeWidth={1.5} aria-hidden="true" />
            <strong>{loading ? 'Checking camera setup…' : error ? 'Camera setup unavailable' : 'No camera feeds connected'}</strong>
            {error && <span>Reload the page to retry.</span>}
          </div>}
        </section>
        <aside className="live-camera-review operator-surface" aria-labelledby="camera-review-title">
          <div className="operator-panel-heading"><h2 id="camera-review-title">Replay and review</h2></div>
          <ul>
            {reviewLinks.map(([href, label, description]) => <li key={href}>
              <a href={href}>
                <span><strong>{label}</strong><small>{description}</small></span>
                <ArrowRight size={17} aria-hidden="true" />
              </a>
            </li>)}
          </ul>
        </aside>
      </div>
    </main>;
}
