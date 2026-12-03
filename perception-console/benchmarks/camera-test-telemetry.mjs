import { createSocket } from 'node:dgram';
import { once } from 'node:events';

const host = '127.0.0.1';
const payloadBytes = 600;
const intervalMs = 50;
const paddingBytes = 688;

export async function openTestTelemetry(relay, { videoProbes = false } = {}) {
  const sender = createSocket('udp4');
  const reader = createSocket('udp4');
  const rows = [];
  let acknowledgements = [];
  let errors = 0;
  let closed = false;
  let padding = false;
  await Promise.all([sender, reader].map(async socket => {
    socket.bind(0, host);
    await once(socket, 'listening');
    socket.on('error', () => errors++);
  }));
  const senderPort = sender.address().port;
  const readerPort = reader.address().port;

  reader.on('message', (packet, remote) => {
    if (remote.address !== host || remote.port !== senderPort || packet.length < 4) return;
    const row = rows[packet.readUInt32BE(0)];
    if (!row || row.arrivedAt !== undefined || packet.length !== row.size) return;
    row.arrivedAt = performance.now();
    const ack = packet.subarray(0, 4);
    relay.uplink(() => { if (!closed) reader.send(ack, senderPort, host); });
  });
  sender.on('message', (packet, remote) => {
    if (remote.address !== host || remote.port !== readerPort || packet.length !== 4) return;
    const row = rows[packet.readUInt32BE(0)];
    if (!row || row.ackedAt !== undefined) return;
    row.ackedAt = performance.now();
    if (row.traffic === 'padding') acknowledgements.push({ at: row.ackedAt, padding: true });
    else if (!videoProbes || row.traffic === 'video') acknowledgements.push({ at: row.ackedAt, rttMs: row.ackedAt - row.sentAt });
  });
  function send(traffic, size) {
    const packet = Buffer.alloc(size);
    packet.writeUInt32BE(rows.length, 0);
    rows.push({ sentAt: performance.now(), traffic, size });
    relay.downlink(packet, () => { if (!closed) sender.send(packet, readerPort, host); }, traffic === 'padding' ? 'video' : traffic);
  }
  const timer = setInterval(() => {
    send('telemetry', payloadBytes);
    if (videoProbes) send('video', 84);
    if (padding) send('padding', paddingBytes);
  }, intervalMs);

  return {
    setPadding(active) { padding = active; },
    acknowledgements() {
      const samples = acknowledgements;
      acknowledgements = [];
      return samples;
    },
    summarize(from, until, traffic = 'telemetry') {
      const sent = rows.filter(row => row.traffic === traffic && row.sentAt >= from && row.sentAt < until);
      const delivered = sent.filter(row => row.arrivedAt !== undefined);
      const delays = delivered.map(row => row.arrivedAt - row.sentAt).sort((a, b) => a - b);
      const wireBytes = sent.reduce((sum, row) => sum + row.size + 28, 0);
      return { sent: sent.length, delivered: delivered.length, acked: sent.filter(row => row.ackedAt !== undefined).length, errors,
        offeredKbps: Math.round(wireBytes * 8 / (until - from)),
        p95DeliveryMs: delays.length ? Math.round(delays[Math.ceil(delays.length * 0.95) - 1]) : null };
    },
    stop() { clearInterval(timer); },
    close() { closed = true; clearInterval(timer); sender.close(); reader.close(); },
  };
}
