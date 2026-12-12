import React from 'react';

export function MarkedObstructionImage({ src, bounds }) {
  const [left, top, right, bottom] = bounds;
  const box = { left: `${left * 100}%`, top: `${top * 100}%`,
    width: `${(right - left) * 100}%`, height: `${(bottom - top) * 100}%` };
  return <div className="live-obstruction-image">
    <img src={src} alt="Synchronized front camera view with the measured obstacle marked" />
    <span aria-hidden="true" style={box} />
  </div>;
}
