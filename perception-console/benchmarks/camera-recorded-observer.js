import { annexBVideoSlices } from './camera-recorded-link.mjs';

self.addEventListener('rtctransform', ({ transformer }) => {
  transformer.readable.pipeThrough(new TransformStream({
    transform(frame, controller) {
      const { rtpTimestamp } = frame.getMetadata();
      const slices = annexBVideoSlices(new Uint8Array(frame.data));
      if (Number.isInteger(rtpTimestamp) && slices.length === 1) {
        crypto.subtle.digest('SHA-256', slices[0]).then(hash => {
          self.postMessage([rtpTimestamp, Array.from(new Uint8Array(hash), byte => byte.toString(16).padStart(2, '0')).join('')]);
        });
      }
      controller.enqueue(frame);
    },
  })).pipeTo(transformer.writable);
});
