import React, { useEffect, useState } from 'react';
import wordmark from './wordmark.webp';

const destinations = [
  ['replay', 'Replay', '/rgbd'],
  ['robot', 'Robot view', '/?source=pedestrian'],
  ['cameras', 'Cameras', '/cameras'],
  ['survey', 'Site survey', '/survey'],
];

export function ConsoleHeader({ page, replayAvailable }) {
  const [discoveredReplay, setDiscoveredReplay] = useState(false);
  useEffect(() => {
    if (replayAvailable !== undefined || page === 'replay') return;
    const controller = new AbortController();
    fetch('/api/v1/config', { signal: controller.signal })
      .then(response => response.ok ? response.json() : null)
      .then(config => setDiscoveredReplay(config?.version === 1 && Boolean(config.rgbdReplay)))
      .catch(() => {});
    return () => controller.abort();
  }, [page, replayAvailable]);
  const hasReplay = page === 'replay' || (replayAvailable ?? discoveredReplay);
  return <header className="console-header">
    <div className="console-header-inner">
      <div className="brand">
        <img className="brand-wordmark" src={wordmark} alt="Robot Buildworks" />
      </div>
      <nav className="console-nav" aria-label="Perception workspace">
        {destinations.filter(([id]) => id !== 'replay' || hasReplay).map(([id, label, href]) =>
          <a key={id} href={href} aria-current={page === id ? 'page' : undefined}>{label}</a>)}
      </nav>
    </div>
  </header>;
}
