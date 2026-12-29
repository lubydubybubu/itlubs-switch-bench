// Transports: Web Serial (the board) and the virtual board. Both deliver lines to onLine and take
// command lines with send(). A heartbeat (HB) goes out every 250 ms while connected: the firmware
// stops any motion if it hears nothing for 1 s.
import { LineSplitter } from './protocol.js';
import { MockBoard } from './mock.js';

export const HB_MS = 250;

export class SerialTransport {
  constructor(onLine, onClose) {
    this.onLine = onLine;
    this.onClose = onClose;
    this.port = null;
    this.writer = null;
    this.hb = null;
  }
  static available() { return typeof navigator !== 'undefined' && 'serial' in navigator; }
  async open() {
    this.port = await navigator.serial.requestPort();
    await this.port.open({ baudRate: 115200 });
    const enc = new TextEncoder();
    const w = this.port.writable.getWriter();
    this.writer = { write: (s) => w.write(enc.encode(s)), release: () => w.releaseLock() };
    this.hb = setInterval(() => this.send('HB'), HB_MS);
    this.readLoop();
  }
  async readLoop() {
    const split = new LineSplitter(this.onLine);
    const dec = new TextDecoder();
    const reader = this.port.readable.getReader();
    this.reader = reader;
    try {
      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        split.push(dec.decode(value, { stream: true }));
      }
    } catch (e) {
      // port lost (unplugged): fall through to close
    } finally {
      reader.releaseLock();
      this.close();
    }
  }
  send(line) {
    if (this.writer) this.writer.write(`${line}\n`);
  }
  async close() {
    clearInterval(this.hb);
    this.hb = null;
    if (!this.port) return;
    const p = this.port;
    this.port = null;
    try { await this.reader?.cancel(); } catch { /* already closed */ }
    try { this.writer?.release(); } catch { /* already released */ }
    try { await p.close(); } catch { /* already closed */ }
    this.writer = null;
    this.onClose?.();
  }
}

export class MockTransport {
  constructor(onLine, onClose) {
    this.board = new MockBoard({ onLine });
    this.onClose = onClose;
    this.timer = null;
  }
  async open() {
    // 20 ms of simulated time every 20 ms: real time
    this.timer = setInterval(() => this.board.step(20), 20);
  }
  send(line) { this.board.write(line); }
  async close() {
    clearInterval(this.timer);
    this.timer = null;
    this.onClose?.();
  }
}
