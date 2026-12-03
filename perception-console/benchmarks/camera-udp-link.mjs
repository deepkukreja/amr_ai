import { createSocket } from 'node:dgram';
import { once } from 'node:events';

const host = '127.0.0.1';

export function sharedPacketQueue(initialShape) {
  let shape = initialShape;
  let availableAt = 0;
  return {
    setShape(nextShape) { shape = nextShape; },
    reserve(now, payloadBytes) {
      const { rateKbps, maxQueueMs = 150, delayMs = 0 } = shape;
      const wireBytes = payloadBytes + 28;
      const start = Math.max(now, availableAt);
      const waitMs = start - now;
      const duration = rateKbps == null ? 0 : wireBytes * 8 / rateKbps;
      if (waitMs + duration > maxQueueMs) return null;
      availableAt = start + duration;
      return { wireBytes, waitMs, sendAt: availableAt + delayMs };
    },
  };
}

export function waitingTraffic(discipline) {
  const regular = [];
  const priority = [];
  return {
    push(packet) {
      const high = discipline === 'priority' && packet.traffic === 'telemetry';
      const queue = high ? priority : regular;
      const capacity = high ? 16 : discipline === 'priority' ? 112 : 128;
      if (queue.length >= capacity) return false;
      queue.push(packet);
      return true;
    },
    pop(availableAt) {
      const high = priority[0];
      const nextRegularAt = regular[0]?.at ?? Infinity;
      return high && high.at <= Math.max(availableAt, nextRegularAt) ? priority.shift() : regular.shift();
    },
  };
}

export async function openCameraUdpLink(gatewayPort, { discipline } = {}) {
  const clientSocket = createSocket('udp4');
  const peers = new Map();
  const timers = new Set();
  let delayMs = 0;
  const queue = sharedPacketQueue({});
  const waiting = discipline ? waitingTraffic(discipline) : null;
  let dispatchPending = false;
  let availableAt = 0;
  const counters = { offeredPackets: 0, offeredBytes: 0, forwardedBytes: 0, pendingBytes: 0,
    droppedPackets: 0, reversePackets: 0, errors: 0 };
  let waits = [];

  function schedule(at, send) {
    const delay = at - performance.now();
    if (delay <= 0) return send();
    const timer = setTimeout(() => { timers.delete(timer); send(); }, Math.ceil(delay));
    timers.add(timer);
  }

  function serialize({ packet, send, at }, now) {
    const delivery = now - at <= 150 ? queue.reserve(now, packet.length) : null;
    if (!delivery) {
      counters.droppedPackets++;
      return;
    }
    waits.push(now - at + delivery.waitMs);
    counters.pendingBytes += delivery.wireBytes;
    schedule(delivery.sendAt, () => {
      counters.pendingBytes -= delivery.wireBytes;
      counters.forwardedBytes += delivery.wireBytes;
      send();
    });
    return delivery.sendAt - delayMs;
  }

  function dispatch() {
    dispatchPending = false;
    for (let next = waiting.pop(availableAt); next; next = waiting.pop(availableAt)) {
      const available = serialize(next, Math.max(availableAt, next.at));
      if (available !== undefined) availableAt = available;
      if (availableAt > performance.now()) {
        dispatchPending = true;
        schedule(availableAt, dispatch);
        return;
      }
    }
  }

  function downlink(packet, send, traffic = 'video') {
    const at = performance.now();
    counters.offeredPackets++;
    counters.offeredBytes += packet.length + 28;
    const entry = { packet, send, at, traffic };
    if (!waiting) {
      serialize(entry, at);
    } else if (!waiting.push(entry)) {
      counters.droppedPackets++;
    } else if (!dispatchPending) {
      dispatch();
    }
  }

  const uplink = send => schedule(performance.now() + delayMs, send);

  clientSocket.on('message', (packet, client) => {
    if (client.address !== host) return;
    if (!peers.has(client.port)) {
      if (peers.size >= 64) return;
      const upstream = createSocket('udp4');
      upstream.on('error', () => counters.errors++);
      upstream.on('message', (media, address) => {
        if (address.address !== host || address.port !== gatewayPort) return;
        downlink(media, () => clientSocket.send(media, client.port, host));
      });
      upstream.bind(0, host);
      peers.set(client.port, upstream);
    }
    counters.reversePackets++;
    const upstream = peers.get(client.port);
    uplink(() => upstream.send(packet, gatewayPort, host));
  });
  clientSocket.bind(0, host);
  await once(clientSocket, 'listening');
  clientSocket.on('error', () => counters.errors++);

  return {
    port: clientSocket.address().port,
    downlink,
    uplink,
    apply(profile) {
      delayMs = profile.delayMs ?? 0;
      queue.setShape(profile);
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
