import React, { useEffect, useState } from 'react';
import { Box, Camera, ScanLine, Video } from 'lucide-react';
import wordmark from './wordmark.webp';

const destinations = [
  ['replay', 'Replay', '/rgbd', Video],
  ['robot', 'Robot view', '/?source=pedestrian', Box],
  ['cameras', 'Cameras', '/cameras', Camera],
  ['survey', 'Site survey', '/survey', ScanLine],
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
        <span className="brand-context">Perception console</span>
      </div>
      <nav className="console-nav" aria-label="Perception workspace">
        {destinations.filter(([id]) => id !== 'replay' || hasReplay).map(([id, label, href, Icon]) =>
          <a key={id} href={href} aria-current={page === id ? 'page' : undefined}>
            <Icon size={16} aria-hidden="true" />{label}
          </a>)}
      </nav>
    </div>
  </header>;
}
