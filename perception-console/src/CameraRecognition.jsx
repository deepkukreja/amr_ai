import React, { useEffect, useRef, useState } from 'react';
import { ChevronDown, Download, Flag, Play } from 'lucide-react';
import { doorwayWorkspace } from './console-navigation.js';
import { qualityLabels, recognitionAnswers, recognitionCases, recognitionCsv, recognitionFps,
  recognitionSchedule, recognitionSources, scoreRecognition, summarizeRecognition } from './camera-recognition.js';
import './camera-recognition.css';

const endpoint = '/api/v1/camera-recognition';

async function loadClip(pack, clip, quality, signal) {
  const response = await fetch(`${endpoint}/${pack}/${clip}/${quality}.mp4`, { signal });
  if (!response.ok || response.headers.get('Content-Type') !== 'video/mp4') throw new Error('Video unavailable');
  return response.blob();
}

function RecognitionRun({ run, ordinal, pack, onRecord, onRetry }) {
  const { clip, quality } = run;
  const video = useRef(null);
  const actionButton = useRef(null);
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
    loadClip(pack, clip.id, quality, controller.signal)
      .then(blob => {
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
    if (stage === 'answer') answerButton.current?.focus({ preventScroll: true });
    else actionButton.current?.focus({ preventScroll: true });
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
  return <section className="recognition-run" aria-label={`Clip ${ordinal} of 4`}>
    <div className="recognition-run-heading">
      <div>
        <p>Clip {ordinal} of 4</p>
        <h1>{direction} camera</h1>
      </div>
      <span>{recognitionSources[clip.source]}</span>
    </div>
    <progress className="recognition-progress" value={ordinal} max={4} aria-label="Current clip in session" />
    <div className="recognition-stage" data-stage={stage}>
      <video ref={video} src={url ?? undefined} muted playsInline preload="auto" disablePictureInPicture
        hidden={stage === 'answer' || stage === 'retry'}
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
      {(stage === 'loading' || stage === 'starting') && <div className="recognition-stage-cover">
        <p role="status">{stage === 'loading' ? 'Loading clip…' : 'Starting video…'}</p>
      </div>}
      {stage === 'ready' && <div className="recognition-stage-cover">
        <button type="button" className="camera-action" ref={actionButton} onClick={start}>
          <Play size={16} aria-hidden="true" /> Play clip
        </button>
      </div>}
      {stage === 'retry' && <div className="recognition-stage-cover">
        <p role="alert">{error}</p>
        <button type="button" className="camera-action" ref={actionButton} onClick={onRetry}>Retry clip</button>
      </div>}
      {stage === 'answer' && <div className="recognition-stage-cover recognition-answer">
        <h2>What did you see?</h2>
        <div className="recognition-actions">
          {Object.entries(recognitionAnswers).map(([id, label], index) =>
            <button type="button" className="camera-action camera-action-secondary" ref={index === 0 ? answerButton : null}
              key={id} onClick={() => record(id)}>{label}</button>)}
        </div>
      </div>}
    </div>
    {stage === 'watching' && <div className="recognition-view-controls">
      <p>Let the clip finish if the route is clear.</p>
      <button type="button" className="camera-action" ref={actionButton} onClick={mark}>
        <Flag size={16} aria-hidden="true" /> Mark hazard
      </button>
    </div>}
  </section>;
}

const outcomeLabels = {
  correct: 'Correct', incorrect: 'Wrong answer', early: 'Too early',
  missed: 'Missed', 'false-alarm': 'False alarm', clear: 'Clear',
};

function cueTime(seconds) {
  return seconds === null ? '—' : `${seconds.toFixed(2)} s`;
}

function ReviewPlayback({ pack, clip, quality }) {
  const video = useRef(null);
  const [url, setUrl] = useState(null);
  const [ready, setReady] = useState(false);
  const [error, setError] = useState(false);
  const onset = clip.onsetFrame === null ? null : clip.onsetFrame / recognitionFps;

  useEffect(() => {
    const controller = new AbortController();
    let objectUrl;
    loadClip(pack, clip.id, quality, controller.signal).then(blob => {
      if (controller.signal.aborted) return;
      objectUrl = URL.createObjectURL(blob);
      setUrl(objectUrl);
    }).catch(() => { if (!controller.signal.aborted) setError(true); });
    return () => {
      controller.abort();
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [pack, clip.id, quality]);

  return <>
    <div className="recognition-review-stage">
      {!error && <video ref={video} src={url || undefined} controls playsInline muted
        aria-label="Recorded clip playback" onLoadedMetadata={() => setReady(true)} onError={() => setError(true)} />}
      {error && <p role="status">This recording is unavailable for playback.</p>}
      {!error && !ready && <p role="status">Loading recording…</p>}
    </div>
    <div className="recognition-cue">
      <span>{onset === null ? 'Clear route throughout' : `Scoring cue at ${cueTime(onset)}`}</span>
      {onset !== null && <button type="button" className="camera-action camera-action-secondary" disabled={!ready || error}
        onClick={() => {
          video.current.pause();
          video.current.currentTime = onset;
        }}>Go to scoring cue</button>}
    </div>
  </>;
}

function RecognitionReview({ session, clips }) {
  const [selected, setSelected] = useState(0);
  const record = session.records[selected];
  const clip = clips.find(candidate => candidate.id === record.clip);

  return <section className="recognition-review operator-surface" aria-labelledby="recognition-review-title">
    <div className="operator-panel-heading"><h2 id="recognition-review-title">Review clips</h2></div>
    <div className="recognition-review-grid">
      <ol className="recognition-review-list">
        {session.records.map((item, index) => <li key={item.clip}>
          <button type="button" aria-pressed={selected === index} onClick={() => setSelected(index)}>
            <span>Clip {index + 1}</span>
            <small data-outcome={item.outcome}>{outcomeLabels[item.outcome]}</small>
          </button>
        </li>)}
      </ol>
      <div className="recognition-review-detail">
        <header>
          <h3>{clip.view === 'front' ? 'Front camera' : 'Rear camera'}</h3>
          <span>{qualityLabels[record.quality]}</span>
        </header>
        <ReviewPlayback key={record.clip} pack={session.pack} clip={clip} quality={record.quality} />
        <dl className="recognition-review-facts">
          <div><dt>Expected</dt><dd>{recognitionAnswers[clip.answer] ?? 'No hazard'}</dd></div>
          <div><dt>Your answer</dt><dd>{recognitionAnswers[record.answer] ?? 'No mark'}</dd></div>
          <div><dt>Time to mark</dt><dd>{cueTime(record.reactionMs === null ? null : record.reactionMs / 1000)}</dd></div>
        </dl>
        <footer>
          <span>{clip.reference}</span>
          {clip.id === 'doorway-crossing' && clip.source === 'gazebo' &&
            <a href={doorwayWorkspace} target="_blank" rel="noopener">Open doorway replay in a new tab</a>}
        </footer>
      </div>
    </div>
  </section>;
}

function RecognitionResults({ session, clips, onReset }) {
  const heading = useRef(null);
  useEffect(() => { heading.current?.focus(); }, []);
  function download() {
    const url = URL.createObjectURL(new Blob([recognitionCsv(session, clips)], { type: 'text/csv;charset=utf-8' }));
    const link = document.createElement('a');
    link.href = url;
    link.download = `camera-recognition-${session.id.slice(0, 8)}.csv`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 0);
  }

  return <section className="recognition-results">
    <div className="recognition-results-heading">
      <div>
        <h1 ref={heading} tabIndex={-1}>Session results</h1>
        <p>Sequence {session.sequence} · {session.records.length} clips completed</p>
      </div>
      <div className="recognition-actions">
        <button type="button" className="camera-action" onClick={download}>
          <Download size={16} aria-hidden="true" /> Download CSV
        </button>
        <button type="button" className="camera-action camera-action-secondary" onClick={onReset}>New session</button>
      </div>
    </div>
    <RecognitionReview session={session} clips={clips} />
    <div className="recognition-results-body operator-surface">
      <div className="operator-panel-heading"><h2>Results by encoding</h2></div>
      <table aria-label="Recognition outcomes by encoding">
        <thead><tr><th scope="col">Encoding</th><th scope="col">Correct</th><th scope="col">Incorrect</th>
          <th scope="col">Missed</th><th scope="col">Clear clips</th><th scope="col">Median time</th></tr></thead>
        <tbody>{summarizeRecognition(session.records).map(row => <tr key={row.quality}>
          <th scope="row">{qualityLabels[row.quality]}</th>
          <td data-label="Correct">{row.hazards ? `${row.correct}/${row.hazards}` : '—'}</td>
          <td data-label="Incorrect">{row.incorrect}</td>
          <td data-label="Missed">{row.missed}</td>
          <td data-label="Clear clips">{row.clear} clear / {row.falseAlarms} false alarms</td>
          <td data-label="Median time">{row.medianMs === null ? '—' : `${(row.medianMs / 1000).toFixed(2)} s`}</td>
        </tr>)}</tbody>
      </table>
      <p>Median time uses correct identifications. Incorrect includes early marks.</p>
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
    <main className="console-screen recognition-page">
      {!session && <section>
        <div className="console-heading"><h1>Recognition test</h1></div>
        <div className="operator-surface tool-setup">
          <div className="tool-brief">
            <h2>What to mark</h2>
            <p>Watch four short recordings. Mark a person, moving vehicle, or barrier as soon as it enters or blocks the route.</p>
            <p>Let clear clips finish and keep this tab visible.</p>
          </div>
          <div className="tool-controls">
            <h2>Recording session</h2>
            {pack === undefined && <p role="status">Checking for recordings…</p>}
            {pack === null && <>
              <p role="status">Recorded clips are unavailable in this console.</p>
              <a className="camera-action camera-action-secondary" href="/cameras/replay">Open camera simulation</a>
            </>}
            {pack && <>
              <details className="camera-disclosure recognition-settings">
                <summary>Session settings <ChevronDown size={16} aria-hidden="true" /></summary>
                <label>Sequence<select value={sequence} onChange={event => setSequence(Number(event.target.value))}>
                  {Array.from({ length: 8 }, (_, index) => <option key={index + 1}>{index + 1}</option>)}
                </select></label>
              </details>
              <button type="button" className="camera-action"
                onClick={() => setSession({ id: crypto.randomUUID(), pack: pack.id, sequence, records: [] })}>Start session</button>
            </>}
          </div>
        </div>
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
