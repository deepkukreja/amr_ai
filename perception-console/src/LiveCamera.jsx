import React, { useEffect, useRef, useState } from 'react';
import { ArrowLeft } from 'lucide-react';
import { ConsoleHeader } from './ConsoleHeader.jsx';
import { watchLiveCamera } from './live-camera.js';
import './live-camera.css';

const statuses = {
  waiting: 'Waiting for video',
  receiving: 'Receiving video',
  interrupted: 'Feed interrupted',
  unsupported: 'Video unavailable in this browser',
};

function CameraFeed({ camera }) {
  const video = useRef(null);
  const [state, setState] = useState('waiting');
  useEffect(() => watchLiveCamera(video.current, camera.whep, setState), [camera.whep]);

  return <section className="live-camera-panel panel" aria-label={camera.label} data-camera={camera.id} data-state={state}>
    <header className="panel-header">
      <h2>{camera.label}</h2>
      <span className="live-camera-status" role="status">{statuses[state]}</span>
    </header>
    <div className="live-camera-stage">
      <video ref={video} autoPlay muted playsInline aria-label={`${camera.label} video`} disablePictureInPicture />
      {state !== 'receiving' && <div className="live-camera-message">
        {state === 'interrupted' ? 'Reconnecting…' : state === 'waiting' ? 'Waiting for the camera source…' : 'Open in a browser with WebRTC video support.'}
      </div>}
    </div>
  </section>;
}

export default function LiveCamera() {
  const [result, setResult] = useState({ loading: true });
  useEffect(() => {
    const controller = new AbortController();
    fetch('/api/v1/config', { signal: controller.signal })
      .then(async response => {
        if (!response.ok) throw new Error('Config unavailable');
        const config = await response.json();
        if (config.version !== 1) throw new Error('Config unavailable');
        setResult({ camera: config.liveCamera });
      })
      .catch(() => { if (!controller.signal.aborted) setResult({ error: true }); });
    return () => controller.abort();
  }, []);

  const { camera, loading, error } = result;
  return <>
    <ConsoleHeader page="cameras" />
    <main className="console-page live-camera">
      <div className="live-camera-heading">
        <div>
          <h1>Camera bench</h1>
          {camera && <p>{camera.source === 'fixture' ? 'Test footage streamed in real time' : 'Local camera feed'}</p>}
        </div>
        <a className="survey-link" href="/cameras"><ArrowLeft size={15} aria-hidden="true" /> Camera trial</a>
      </div>
      {camera ? <CameraFeed camera={camera} /> : <p className="panel live-camera-empty" role="status">{
        loading ? 'Checking camera setup…' : error ? 'Camera setup could not be loaded. Reload the page to retry.'
          : 'No camera feed configured. Start the console with a local camera source to open the front feed.'
      }</p>}
    </main>
  </>;
}
