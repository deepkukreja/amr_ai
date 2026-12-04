import React from 'react';
import { ArrowLeft } from 'lucide-react';
import wordmark from './wordmark.webp';
import './camera-workspace.css';

export function CameraHeader({ home = false }) {
  return <header className="camera-header">
    <div className="camera-header-inner">
      <img className="brand-wordmark" src={wordmark} alt="Robot Buildworks" />
      <a className="camera-back" href={home ? '/' : '/cameras'}>
        <ArrowLeft size={16} aria-hidden="true" />
        {home ? 'Console' : 'Cameras'}
      </a>
    </div>
  </header>;
}
