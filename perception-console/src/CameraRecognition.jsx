import React, { useEffect, useRef, useState } from 'react';
import { ArrowLeft, Download } from 'lucide-react';
import { ConsoleHeader } from './ConsoleHeader.jsx';
import { qualityLabels, recognitionAnswers, recognitionCases, recognitionCsv, recognitionFps,
  recognitionSchedule, recognitionSources, scoreRecognition, summarizeRecognition } from './camera-recognition.js';
import './camera-trial.css';
import './camera-study.css';

const endpoint = '/api/v1/camera-recognition';

function RecognitionRun({ run, ordinal, pack, onRecord, onRetry }) {
  const { clip, quality } = run;
  const video = useRef(null);
  const markButton = useRef(null);
  const answerButton = useRef(null);
  const playback = useRef({ active: false, frame: -1, onset: null, callback: null, reaction: null });
  const [stage, setStage] = useState('loading');
  const [error, setError] = useState('');
  const [url, setUrl] = useState(null);

  function stop() {
    const state = playback.current;
    state.active = false;
    video.current.pause();
    if (state.callback !== null) video.current.cancelVideoFrameCallback(state.callback);
    state.callback = null;
  }

  function fail(message) {
    stop();
    setError(message);
    setStage('retry');
  }

  useEffect(() => {
    const controller = new AbortController();
    let objectUrl;
    fetch(`${endpoint}/${pack}/${clip.id}/${quality}.mp4`, { signal: controller.signal })
      .then(response => {
        if (!response.ok || response.headers.get('Content-Type') !== 'video/mp4') throw new Error('Video unavailable');
        return response.blob();
      }).then(blob => {
        if (controller.signal.aborted) return;
        objectUrl = URL.createObjectURL(blob);
        setUrl(objectUrl);
      }).catch(() => {
        if (!controller.signal.aborted) fail('This clip could not be loaded. Retry to continue.');
      });
    const media = video.current;
    const visibility = () => {
      if (document.hidden && playback.current.active) fail('The clip left the screen. Restart this run to score it.');
    };
    document.addEventListener('visibilitychange', visibility);
    return () => {
      controller.abort();
      document.removeEventListener('visibilitychange', visibility);
      const state = playback.current;
      state.active = false;
      if (state.callback !== null) media.cancelVideoFrameCallback(state.callback);
      media.pause();
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [pack, clip.id, quality]);

  useEffect(() => {
    if (stage === 'watching') markButton.current?.focus();
    if (stage === 'answer') answerButton.current?.focus();
  }, [stage]);

  function start() {
    if (stage !== 'ready' || document.hidden) return;
    const media = video.current;
    const state = playback.current;
    state.active = true;
    setStage('starting');
    function present(now, { mediaTime, expectedDisplayTime }) {
      if (!state.active) return;
      const frame = Math.round(mediaTime * recognitionFps);
      if (frame - state.frame > 4 || document.hidden) {
        fail('Video skipped frames or left the screen. Restart this run to score it.');
        return;
      }
      if (state.frame < 0) {
        state.displayWidth = media.clientWidth;
        setStage('watching');
      }
      state.frame = frame;
      if (clip.onsetFrame !== null && frame >= clip.onsetFrame) state.onset ??= expectedDisplayTime ?? now;
      state.callback = media.requestVideoFrameCallback(present);
    }
    state.callback = media.requestVideoFrameCallback(present);
    media.play().catch(() => { if (state.active) fail('The browser could not play this clip.'); });
  }

  function mark() {
    const state = playback.current;
    if (!state.active || stage !== 'watching') return;
    const now = performance.now();
    state.reaction = state.onset === null || now < state.onset ? null : now - state.onset;
    stop();
    setStage('answer');
  }

  function end() {
    const state = playback.current;
    if (!state.active) return;
    if (state.frame < clip.frames - 3 || (clip.onsetFrame !== null && state.onset === null)) {
      fail('The full clip did not reach the display. Restart this run to score it.');
      return;
    }
    stop();
    record(null);
  }

  function record(answer) {
    const { reaction, displayWidth } = playback.current;
    onRecord({ ...scoreRecognition(run, answer, reaction), displayWidth });
  }

  const direction = clip.view === 'front' ? 'Front' : 'Rear';
  return <>
    <section className="study-panel study-brief" aria-label={`Clip ${ordinal} of 4`}>
      <div>
        <div className="study-run-meta mono">Clip {ordinal} of 4 · {recognitionSources[clip.source]}</div>
        <h2>{direction} camera</h2>
      </div>
      <div className="study-buttons">
        {stage === 'ready' && <button type="button" className="study-primary" onClick={start}>Play clip</button>}
        {stage === 'watching' && <button type="button" className="study-primary" ref={markButton} onClick={mark}>Mark hazard</button>}
        {stage === 'retry' && <button type="button" className="study-primary" onClick={onRetry}>Retry clip</button>}
      </div>
    </section>
    {error && <p className="trial-error" role="alert">{error}</p>}
    <div className="recognition-video" hidden={stage === 'answer' || stage === 'retry'}>
      <video ref={video} src={url ?? undefined} muted playsInline preload="auto" disablePictureInPicture
        aria-label={`${direction} camera recording`}
        onLoadedData={() => {
          if (stage !== 'loading') return;
          const media = video.current;
          if (!media.requestVideoFrameCallback) {
            fail('This comparison needs a browser with video presentation callbacks.');
          } else if (media.videoWidth !== 640 || media.videoHeight !== 360 ||
            Math.abs(media.duration - clip.frames / recognitionFps) > 0.035) {
            fail('The video does not match the clip timing or size in this pack.');
          } else setStage('ready');
        }}
        onWaiting={() => {
          if (playback.current.active && playback.current.frame >= 0 && !video.current.ended) {
            fail('Playback paused unexpectedly. Restart this run to score it.');
          }
        }}
        onError={() => { if (url) fail('This clip could not be decoded.'); }} onEnded={end} />
      {stage !== 'watching' && <span className="recognition-video-cover" role="status">
        {stage === 'ready' ? 'Ready to play' : stage === 'starting' ? 'Starting video…' : 'Loading clip…'}
      </span>}
    </div>
    {stage === 'answer' && <section className="study-panel study-answer">
      <h2>What did you see?</h2>
      <div className="study-buttons">
        {Object.entries(recognitionAnswers).map(([id, label], index) =>
          <button type="button" className="study-button" ref={index === 0 ? answerButton : null} key={id}
            onClick={() => record(id)}>{label}</button>)}
      </div>
    </section>}
  </>;
}

function RecognitionResults({ session, clips, onReset }) {
  function download() {
    const url = URL.createObjectURL(new Blob([recognitionCsv(session, clips)], { type: 'text/csv;charset=utf-8' }));
    const link = document.createElement('a');
    link.href = url;
    link.download = `camera-recognition-${session.id.slice(0, 8)}.csv`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 0);
  }

  return <section className="study-panel study-results">
    <h2>Session results</h2>
    <p>Each quality used different clips in this session. Compare the same clips across sequences.
      Median time includes only correct identifications.</p>
    <div className="study-results-wrap">
      <table>
        <thead><tr><th scope="col">Encoding</th><th scope="col">Correct</th><th scope="col">Incorrect</th>
          <th scope="col">Missed</th><th scope="col">Clear clips</th><th scope="col">Median time</th></tr></thead>
        <tbody>{summarizeRecognition(session.records).map(row => <tr key={row.quality}>
          <th scope="row">{qualityLabels[row.quality]}</th>
          <td data-label="Correct">{row.correct}/{row.hazards}</td>
          <td data-label="Incorrect">{row.incorrect}</td>
          <td data-label="Missed">{row.missed}</td>
          <td data-label="Clear clips">{row.clear} clear · {row.falseAlarms} false alarms</td>
          <td data-label="Median time">{row.medianMs === null ? '—' : `${(row.medianMs / 1000).toFixed(2)} s`}</td>
        </tr>)}</tbody>
      </table>
    </div>
    <div className="study-buttons">
      <button type="button" className="study-primary" onClick={download}>
        <Download size={16} aria-hidden="true" /> Download CSV
      </button>
      <button type="button" className="study-button" onClick={onReset}>New session</button>
    </div>
  </section>;
}

export default function CameraRecognition() {
  const [pack, setPack] = useState(undefined);
  const [sequence, setSequence] = useState(1);
  const [session, setSession] = useState(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    fetch(endpoint, { signal: controller.signal }).then(async response => {
      if (!response.ok) throw new Error('Pack unavailable');
      const payload = await response.json();
      if (!/^[a-f0-9]{64}$/.test(payload.id)) throw new Error('Invalid pack revision');
      setPack({ id: payload.id, clips: recognitionCases(payload) });
    }).catch(() => { if (!controller.signal.aborted) setPack(null); });
    return () => controller.abort();
  }, []);
  const next = session?.records.length ?? 0;
  const run = session && recognitionSchedule(pack.clips, session.sequence)[next];

  return <>
    <ConsoleHeader page="cameras" />
    <main className="camera-trial camera-study console-page">
      <div className="trial-heading">
        <div><h1>Camera recognition</h1><p>Recorded video comparison</p></div>
        <a className="survey-link" href="/cameras/study"><ArrowLeft size={15} aria-hidden="true" /> Layout comparison</a>
      </div>
      {pack === undefined && <p className="study-panel" role="status">Checking the recording pack…</p>}
      {pack === null && <p className="study-panel" role="status">No compatible recording pack is loaded on this console.</p>}
      {pack && !session && <section className="study-panel study-setup">
        <h2>Watch four camera clips</h2>
        <p>Mark a person, moving vehicle, or barrier as soon as it enters or blocks the route in view.
          Let clear clips finish. Keep this tab visible during playback.</p>
        <div className="study-form">
          <label>Sequence<select value={sequence} onChange={event => setSequence(Number(event.target.value))}>
            {Array.from({ length: 8 }, (_, index) => <option key={index + 1}>{index + 1}</option>)}
          </select></label>
        </div>
        <button type="button" className="study-primary"
          onClick={() => setSession({ id: crypto.randomUUID(), pack: pack.id, sequence, records: [] })}>Begin comparison</button>
      </section>}
      {run && <RecognitionRun key={`${next}/${attempt}`} run={run} ordinal={next + 1} pack={pack.id}
        onRetry={() => setAttempt(current => current + 1)} onRecord={record => {
          setSession(current => current.records.length === next
            ? { ...current, records: [...current.records, { ...record, retries: attempt }] } : current);
          setAttempt(0);
        }} />}
      {session && !run && <RecognitionResults clips={pack.clips} session={session} onReset={() => setSession(null)} />}
    </main>
  </>;
}
