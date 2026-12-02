import { createSocket } from 'node:dgram';
import { once } from 'node:events';

const host = '127.0.0.1';

export function sharedPacketQueue({ rateKbps, maxQueueMs = 150, delayMs = 0 }) {
  let availableAt = 0;
  return (now, payloadBytes) => {
    const wireBytes = payloadBytes + 28;
    const start = Math.max(now, availableAt);
    const waitMs = start - now;
    const duration = rateKbps ? wireBytes * 8 / rateKbps : 0;
    if (waitMs + duration > maxQueueMs) return null;
    availableAt = start + duration;
    return { wireBytes, waitMs, sendAt: availableAt + delayMs };
  };
}

export async function openCameraUdpLink(gatewayPort) {
  const clientSocket = createSocket('udp4');
  const peers = new Map();
  const timers = new Set();
  let delayMs = 0;
  let reserve = sharedPacketQueue({});
  const counters = { offeredPackets: 0, offeredBytes: 0, forwardedBytes: 0, droppedPackets: 0, reversePackets: 0, errors: 0 };
  let waits = [];

  function schedule(at, send) {
    const delay = at - performance.now();
    if (delay <= 0) return send();
    const timer = setTimeout(() => { timers.delete(timer); send(); }, Math.ceil(delay));
    timers.add(timer);
  }

  clientSocket.on('message', (packet, client) => {
    if (client.address !== host) return;
    if (!peers.has(client.port)) {
      if (peers.size >= 64) return;
      const upstream = createSocket('udp4');
      upstream.on('error', () => counters.errors++);
      upstream.on('message', (media, address) => {
        if (address.address !== host || address.port !== gatewayPort) return;
        const now = performance.now();
        counters.offeredPackets++;
        counters.offeredBytes += media.length + 28;
        const delivery = reserve(now, media.length);
        if (!delivery) {
          counters.droppedPackets++;
          return;
        }
        waits.push(delivery.waitMs);
        schedule(delivery.sendAt, () => {
          counters.forwardedBytes += delivery.wireBytes;
          clientSocket.send(media, client.port, host);
        });
      });
      upstream.bind(0, host);
      peers.set(client.port, upstream);
    }
    counters.reversePackets++;
    const upstream = peers.get(client.port);
    schedule(performance.now() + delayMs, () => upstream.send(packet, gatewayPort, host));
  });
  clientSocket.bind(0, host);
  await once(clientSocket, 'listening');
  clientSocket.on('error', () => counters.errors++);

  return {
    port: clientSocket.address().port,
    apply(profile) {
      delayMs = profile.delayMs ?? 0;
      reserve = sharedPacketQueue(profile);
    },
    read() {
      const snapshot = { ...counters, waits };
      waits = [];
      return snapshot;
    },
    close() {
      for (const timer of timers) clearTimeout(timer);
      for (const upstream of peers.values()) upstream.close();
      clientSocket.close();
    },
  };
}
