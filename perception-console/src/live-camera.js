import { createSourceProgress } from './camera-source-progress.js';

const frameTimeoutMs = 800;
const firstFrameTimeoutMs = 4500;
const retryMs = 750;

export function whepSession(whep, location) {
  const endpoint = new URL(whep);
  const session = location && URL.parse(location, endpoint);
  const prefix = `${endpoint.pathname}/`;
  if (!session || session.origin !== endpoint.origin || !session.pathname.startsWith(prefix) ||
    !/^[a-z0-9_-]+$/i.test(session.pathname.slice(prefix.length)) || session.username || session.password ||
    session.search || session.hash) throw new Error('Invalid camera session');
  return session.href;
}

async function prepareSourceProgress(onSample, signal) {
  if (!window.RTCRtpScriptTransform) return;
  let worker;
  let transform;
  let receiver;
  function stop() {
    if (!signal.aborted && transform && receiver.transform === transform) receiver.transform = null;
    worker?.terminate();
  }
  try {
    worker = new Worker(new URL('./camera-source-worker.js', import.meta.url), { type: 'module' });
    signal.addEventListener('abort', stop, { once: true });
    const ready = await new Promise(resolve => {
      const deadline = setTimeout(() => resolve(false), 1000);
      function finish(value) { clearTimeout(deadline); resolve(value); }
      worker.onmessage = event => finish(event.data === 'ready');
      worker.onerror = () => finish(false);
      signal.addEventListener('abort', () => finish(false), { once: true });
    });
    if (!ready || signal.aborted) {
      stop();
      return;
    }
    worker.onerror = stop;
    worker.onmessage = ({ data }) => {
      if (signal.aborted) return;
      if (data === 'failed') stop();
      else onSample(...data);
    };
    return target => {
      receiver = target;
      try {
        transform = new RTCRtpScriptTransform(worker);
        receiver.transform = transform;
      } catch {
        stop();
      }
    };
  } catch {
    stop();
  }
}

async function receiveVideo(whep, video, signal, onSample) {
  const peer = new RTCPeerConnection();
  let session;
  const releaseSession = () => {
    if (!session) return;
    fetch(session, { method: 'DELETE', redirect: 'error', signal: AbortSignal.timeout(2000), keepalive: true }).catch(() => {});
    session = undefined;
  };
  signal.addEventListener('abort', () => { peer.close(); releaseSession(); }, { once: true });
  peer.ontrack = ({ track }) => {
    if (!signal.aborted && track.kind === 'video') video.srcObject = new MediaStream([track]);
  };
  // Prepare the worker first so the receiver can get its transform in the same task.
  const attachSourceProgress = onSample ? await prepareSourceProgress(onSample, signal) : null;
  signal.throwIfAborted();
  const { receiver } = peer.addTransceiver('video', { direction: 'recvonly' });
  attachSourceProgress?.(receiver);
  await peer.setLocalDescription(await peer.createOffer());
  if (peer.iceGatheringState !== 'complete' && !signal.aborted) {
    await new Promise(resolve => {
      peer.addEventListener('icecandidate', event => { if (!event.candidate) resolve(); });
      signal.addEventListener('abort', resolve, { once: true });
    });
  }
  signal.throwIfAborted();
  const response = await fetch(whep, { method: 'POST', headers: { 'Content-Type': 'application/sdp' },
    body: peer.localDescription.sdp, signal, redirect: 'error' });
  if (response.status !== 201) throw new Error('Camera unavailable');
  session = whepSession(whep, response.headers.get('Location'));
  if (signal.aborted) releaseSession();
  signal.throwIfAborted();
  await peer.setRemoteDescription({ type: 'answer', sdp: await response.text() });
}

export function watchLiveCamera(video, whep, onState, observeSource = false) {
  if (!video.requestVideoFrameCallback || !window.RTCPeerConnection) {
    onState('unsupported');
    return () => {};
  }
  let timeout;
  let closeAttempt;
  let hasVideo = false;

  function stopAttempt() {
    clearTimeout(timeout);
    closeAttempt?.();
    closeAttempt = undefined;
    video.srcObject = null;
  }

  function start() {
    const controller = new AbortController();
    const { signal } = controller;
    const source = observeSource ? createSourceProgress() : null;
    let frame;
    let lastMediaTime = -Infinity;
    let sourceState;
    closeAttempt = () => {
      controller.abort();
      if (frame !== undefined) video.cancelVideoFrameCallback(frame);
    };
    function retry() {
      if (signal.aborted) return;
      stopAttempt();
      onState(hasVideo ? 'interrupted' : 'waiting');
      timeout = setTimeout(start, retryMs);
    }
    function reportSource(now) {
      const next = source?.state(now) ?? 'unverified';
      if (sourceState === next || lastMediaTime === -Infinity) return;
      sourceState = next;
      onState('receiving', next);
    }
    function present(now, { mediaTime, rtpTimestamp }) {
      if (signal.aborted) return;
      if (mediaTime > lastMediaTime) {
        hasVideo = true;
        lastMediaTime = mediaTime;
        source?.present(rtpTimestamp, now);
        reportSource(now);
        clearTimeout(timeout);
        timeout = setTimeout(retry, frameTimeoutMs);
      }
      frame = video.requestVideoFrameCallback(present);
    }
    timeout = setTimeout(retry, firstFrameTimeoutMs);
    frame = video.requestVideoFrameCallback(present);
    receiveVideo(whep, video, signal, source && ((timestamp, sample) => {
      const now = performance.now();
      source.record(timestamp, sample, now);
      reportSource(now);
    })).catch(retry);
  }

  function resumeVisible() {
    stopAttempt();
    if (!document.hidden) {
      onState('waiting');
      start();
    }
  }
  document.addEventListener('visibilitychange', resumeVisible);
  resumeVisible();
  return () => {
    document.removeEventListener('visibilitychange', resumeVisible);
    stopAttempt();
  };
}
