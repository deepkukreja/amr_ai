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

async function receiveVideo(whep, video, signal) {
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
  peer.addTransceiver('video', { direction: 'recvonly' });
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

export function watchLiveCamera(video, whep, onState) {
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
    let frame;
    let lastMediaTime = -Infinity;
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
    function present(_now, { mediaTime }) {
      if (signal.aborted) return;
      if (mediaTime > lastMediaTime) {
        if (lastMediaTime === -Infinity) onState('receiving');
        hasVideo = true;
        lastMediaTime = mediaTime;
        clearTimeout(timeout);
        timeout = setTimeout(retry, frameTimeoutMs);
      }
      frame = video.requestVideoFrameCallback(present);
    }
    timeout = setTimeout(retry, firstFrameTimeoutMs);
    frame = video.requestVideoFrameCallback(present);
    receiveVideo(whep, video, signal).catch(retry);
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
