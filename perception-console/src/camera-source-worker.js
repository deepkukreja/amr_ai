import { sourceSample } from './camera-source-progress.js';

self.addEventListener('rtctransform', ({ transformer }) => {
  transformer.readable.pipeThrough(new TransformStream({
    transform(frame, controller) {
      const { rtpTimestamp } = frame.getMetadata();
      const sample = sourceSample(new Uint8Array(frame.data));
      if (sample !== null && Number.isInteger(rtpTimestamp)) self.postMessage([rtpTimestamp, sample]);
      controller.enqueue(frame);
    },
  })).pipeTo(transformer.writable).catch(() => self.postMessage('failed'));
});
self.postMessage('ready');
