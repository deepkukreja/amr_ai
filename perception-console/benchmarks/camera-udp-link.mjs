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
  const groups = discipline === 'focus'
    ? [['telemetry', 16], ['focused', 80], ['video', 32]]
    : discipline === 'priority' ? [['telemetry', 16], ['video', 112]] : [['video', 128]];
  const queues = groups.map(([traffic, capacity]) => ({ traffic, capacity, packets: [] }));
  let focusedFlow;
  function queueFor(packet) {
    const traffic = packet.flow !== undefined && packet.flow === focusedFlow ? 'focused' : packet.traffic;
    return queues.find(queue => queue.traffic === traffic) ?? queues.at(-1);
  }
  return {
    push(packet) {
      const { packets, capacity } = queueFor(packet);
      if (packets.length >= capacity || queues.reduce((count, queue) => count + queue.packets.length, 0) >= 128) return false;
      packets.push(packet);
      return true;
    },
    setFocusedFlow(flow) {
      if (flow === focusedFlow || discipline !== 'focus') return;
      focusedFlow = flow;
      const pending = queues.slice(1).flatMap(queue => queue.packets.splice(0));
      pending.sort((a, b) => a.at - b.at);
      for (const packet of pending) queueFor(packet).packets.push(packet);
    },
    pop(availableAt) {
      const nextArrival = Math.min(...queues.map(queue => queue.packets[0]?.at ?? Infinity));
      const serviceAt = Math.max(availableAt, nextArrival);
      return queues.find(({ packets }) => packets[0]?.at <= serviceAt)?.packets.shift();
    },
  };
}

export async function openCameraUdpLink(gatewayPort, { discipline } = {}) {
  const trafficClasses = discipline === 'focus' ? ['video', 'focused'] : ['video'];
  const sockets = trafficClasses.map(traffic => ({ traffic, socket: createSocket('udp4') }));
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

  function downlink(packet, send, traffic = 'video', flow) {
    const at = performance.now();
    counters.offeredPackets++;
    counters.offeredBytes += packet.length + 28;
    const entry = { packet, send, at, traffic, flow };
    if (!waiting) {
      serialize(entry, at);
    } else if (!waiting.push(entry)) {
      counters.droppedPackets++;
    } else if (!dispatchPending) {
      dispatch();
    }
  }

  const uplink = send => schedule(performance.now() + delayMs, send);

  for (const { traffic, socket } of sockets) {
    socket.on('message', (packet, client) => {
      if (client.address !== host) return;
      const id = `${traffic}:${client.port}`;
      if (!peers.has(id)) {
        if (peers.size >= 64) return;
        const upstream = createSocket('udp4');
        const flow = socket.address().port;
        upstream.on('error', () => counters.errors++);
        upstream.on('message', (media, address) => {
          if (address.address !== host || address.port !== gatewayPort) return;
          downlink(media, () => socket.send(media, client.port, host), 'video', flow);
        });
        upstream.bind(0, host);
        peers.set(id, upstream);
      }
      counters.reversePackets++;
      const upstream = peers.get(id);
      uplink(() => upstream.send(packet, gatewayPort, host));
    });
    socket.bind(0, host);
    await once(socket, 'listening');
    socket.on('error', () => counters.errors++);
  }

  const [port, focusedPort] = sockets.map(({ socket }) => socket.address().port);
  if (focusedPort) waiting.setFocusedFlow(focusedPort);
  return {
    port,
    focusedPort,
    prioritize(portToFocus) {
      if (!focusedPort || ![port, focusedPort].includes(portToFocus)) throw new Error('Unknown focus flow');
      waiting.setFocusedFlow(portToFocus);
    },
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
      for (const { socket } of sockets) socket.close();
    },
  };
}
