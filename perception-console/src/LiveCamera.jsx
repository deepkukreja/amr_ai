import React, { useEffect, useRef, useState } from 'react';
import { ArrowRight, ChevronDown } from 'lucide-react';
import { CameraHeader } from './CameraHeader.jsx';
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
  return <>
    <CameraHeader home />
    <main className="live-camera">
      <div className="live-camera-heading">
        <div>
          <h1>Camera feeds</h1>
          {cameras.length > 0 && <p>{testOnly ? 'Test footage streamed in real time' : 'Local robot video'}</p>}
        </div>
        <div className="live-camera-actions">
          <a className="camera-action camera-action-secondary" href="/cameras/study/recorded">Recognition test</a>
          <a className="camera-action" href="/cameras/scene">Perception replay <ArrowRight size={17} aria-hidden="true" /></a>
        </div>
      </div>
      {multiCamera && <div className="live-camera-selector" role="group" aria-label="Focus camera">
        {cameras.map(camera => <button key={camera.id} type="button" aria-pressed={camera.id === active}
          onClick={() => setFocused(camera.id)}>{camera.label}</button>)}
      </div>}
      {cameras.length ? <div className="live-camera-feeds" data-multiple={multiCamera}>
        {cameras.map(camera => <CameraFeed key={camera.id} camera={camera} focused={camera.id === active} showSource={mixedSources} />)}
      </div> : <p className="live-camera-empty" role="status">{
        loading ? 'Checking camera setup…' : error ? 'Camera setup could not be loaded. Reload the page to retry.'
          : 'No camera feeds connected. You can still run the recorded test or open the simulator.'
      }</p>}
      <details className="camera-disclosure live-camera-tools">
        <summary>Simulation and diagnostics <ChevronDown size={16} aria-hidden="true" /></summary>
        <ul>
          <li><a href="/cameras/replay">Camera simulation</a><span>Try camera layouts on a simulated route.</span></li>
          <li><a href="/cameras/study">Layout comparison</a><span>Compare recognition across simulated layouts.</span></li>
          <li><a href="/cameras/transport">Transport benchmark</a><span>Measure local video delivery.</span></li>
        </ul>
      </details>
    </main>
  </>;
}
