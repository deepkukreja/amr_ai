import { createSocket } from 'node:dgram';
import { once } from 'node:events';

const host = '127.0.0.1';
const payloadBytes = 600;
const intervalMs = 50;

export async function openTestTelemetry(relay) {
  const sender = createSocket('udp4');
  const reader = createSocket('udp4');
  const rows = [];
  let acknowledgements = [];
  let errors = 0;
  let closed = false;
  await Promise.all([sender, reader].map(async socket => {
    socket.bind(0, host);
    await once(socket, 'listening');
    socket.on('error', () => errors++);
  }));
  const senderPort = sender.address().port;
  const readerPort = reader.address().port;

  reader.on('message', (packet, remote) => {
    if (remote.address !== host || remote.port !== senderPort || packet.length !== payloadBytes) return;
    const row = rows[packet.readUInt32BE(0)];
    if (!row || row.arrivedAt !== undefined) return;
    row.arrivedAt = performance.now();
    const ack = packet.subarray(0, 4);
    relay.uplink(() => { if (!closed) reader.send(ack, senderPort, host); });
  });
  sender.on('message', (packet, remote) => {
    if (remote.address !== host || remote.port !== readerPort || packet.length !== 4) return;
    const row = rows[packet.readUInt32BE(0)];
    if (!row || row.ackedAt !== undefined) return;
    row.ackedAt = performance.now();
    acknowledgements.push({ at: row.ackedAt, rttMs: row.ackedAt - row.sentAt });
  });
  const timer = setInterval(() => {
    const packet = Buffer.alloc(payloadBytes);
    packet.writeUInt32BE(rows.length, 0);
    rows.push({ sentAt: performance.now() });
    relay.downlink(packet, () => { if (!closed) sender.send(packet, readerPort, host); });
  }, intervalMs);

  return {
    acknowledgements() {
      const samples = acknowledgements;
      acknowledgements = [];
      return samples;
    },
    summarize(from, until) {
      const sent = rows.filter(row => row.sentAt >= from && row.sentAt < until);
      const delivered = sent.filter(row => row.arrivedAt !== undefined);
      const delays = delivered.map(row => row.arrivedAt - row.sentAt).sort((a, b) => a - b);
      return { sent: sent.length, delivered: delivered.length, acked: sent.filter(row => row.ackedAt !== undefined).length, errors,
        offeredKbps: Math.round(sent.length * (payloadBytes + 28) * 8 / (until - from)),
        p95DeliveryMs: delays.length ? Math.round(delays[Math.ceil(delays.length * 0.95) - 1]) : null };
    },
    stop() { clearInterval(timer); },
    close() { closed = true; clearInterval(timer); sender.close(); reader.close(); },
  };
}
