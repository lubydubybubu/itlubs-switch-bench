// One PRESS request from the page to its verdict. Pure logic, no DOM: app.js feeds every parsed
// line to feed() and acts on the finished run it returns.
//
// - request() refuses while a request or run is active, so a second click cannot reset a
//   recording (the board would answer busy anyway).
// - Recording starts on `OK PRESS` (its n is authoritative) and ends on exactly one terminal
//   line: DONE PRESS, ERR PRESS or FAULT (firmware/README.md).
// - A run is valid only if it completed every cycle with nothing lost: lost = 0 and missed = 0 in
//   DONE PRESS, no malformed lines (wrong field count or bad numbers are BAD, not ignored), no
//   missing S sample (gap over MAX_S_GAP_US), a full force record (F count >= MIN_F_PER_S x S
//   count, no F gap over MAX_F_GAP_US), and one detected down stroke per requested cycle.  Invalid runs never reach the batch statistics.
import { downStrokes, analyseStroke, summarise } from './analysis.js';

export const MAX_S_GAP_US = 1500;   // S is 1 kHz: a gap of 2 ms is one missing sample
export const MAX_F_GAP_US = 3000;   // F is the ADS1220 at ~1000 SPS (clock tolerance): 3 ms = missing
export const MIN_F_PER_S = 0.95;    // force records per position sample over the run

export class PressSession {
  constructor() {
    this.pending = null;   // request sent, no OK yet
    this.run = null;       // recording
  }

  get active() { return this.pending !== null || this.run !== null; }

  /** true if a PRESS may be sent now (and marks it pending) */
  request() {
    if (this.active) return false;
    this.pending = { at: Date.now() };
    return true;
  }

  /** disconnect / reset: forget everything */
  cancel() {
    this.pending = null;
    this.run = null;
  }

  /**
   * Feed one parsed line (protocol.parseLine). Returns null, or a finished run:
   * { ok, refused, reasons[], n, results[], summary }.
   */
  feed(m) {
    if (!m) return null;
    if (this.pending) {
      if (m.type === 'OK' && m.cmd === 'PRESS') {
        this.pending = null;
        this.run = { n: Number.isInteger(m.n) ? m.n : NaN, lines: [], bad: 0, lastS: null, maxGapUs: 0,
          nS: 0, nF: 0, lastF: null, maxFGapUs: 0 };
        return null;
      }
      if ((m.type === 'ERR' && m.cmd === 'PRESS') || m.type === 'FAULT') {
        this.pending = null;
        const why = m.type === 'FAULT' ? `고장 ${m.fault}` : `거절: ${[m.reason, m.detail].filter(Boolean).join(' ')}`;
        return { ok: false, refused: true, reasons: [why], n: 0, results: [], summary: summarise([]) };
      }
      return null;
    }
    const r = this.run;
    if (!r) return null;
    switch (m.type) {
      case 'S':
        if (r.lastS !== null) {
          const gap = (m.t - r.lastS) >>> 0;   // modulo 2^32: rollover-safe
          if (gap > r.maxGapUs) r.maxGapUs = gap;
        }
        r.lastS = m.t;
        r.nS += 1;
        r.lines.push(m);
        return null;
      case 'F':
        if (r.lastF !== null) {
          const gap = (m.t - r.lastF) >>> 0;
          if (gap > r.maxFGapUs) r.maxFGapUs = gap;
        }
        r.lastF = m.t;
        r.nF += 1;
        r.lines.push(m);
        return null;
      case 'M':
      case 'B':
        r.lines.push(m);
        return null;
      case 'BAD':
        r.bad += 1;
        return null;
      case 'DONE':
        if (m.cmd !== 'PRESS') return null;
        return this.finish(m);
      case 'ERR':
        // a run's terminal ERR carries n / lost / missed; a bare refusal (busy, a duplicate
        // request from elsewhere) does not end the recording
        if (m.cmd !== 'PRESS' || !Number.isInteger(m.n)) return null;
        return this.finish(m);
      case 'FAULT':
        return this.finish(m);
      default:
        return null;
    }
  }

  finish(end) {
    const r = this.run;
    this.run = null;
    return verdict(r, end);
  }
}

export function verdict(r, end) {
  const reasons = [];
  if (end.type === 'FAULT') reasons.push(`고장 ${end.fault}`);
  else if (end.type === 'ERR') reasons.push(`누름 실패: ${end.reason}`);
  else if (end.n !== r.n) reasons.push(`완료 ${end.n} / ${r.n}회`);
  if (end.lost > 0) reasons.push(`보드가 버린 줄 ${end.lost}`);
  if (end.missed > 0) reasons.push(`놓친 로드셀 결과 ${end.missed}`);
  if (r.bad > 0) reasons.push(`깨진 줄 ${r.bad}`);
  if (r.maxGapUs > MAX_S_GAP_US) reasons.push(`샘플 틈 ${(r.maxGapUs / 1000).toFixed(1)} ms`);
  // force records: as many as position samples (both 1 kHz) and no hole in their time line
  const nS = r.nS ?? r.lines.filter((l) => l.type === 'S').length;
  const nF = r.nF ?? r.lines.filter((l) => l.type === 'F').length;
  if (nS > 0 && nF < nS * MIN_F_PER_S) reasons.push(`힘 기록 부족 ${nF} / ${nS}`);
  if ((r.maxFGapUs ?? 0) > MAX_F_GAP_US) reasons.push(`힘 기록 틈 ${(r.maxFGapUs / 1000).toFixed(1)} ms`);
  const strokes = downStrokes(r.lines);
  if (end.type === 'DONE' && strokes.length !== r.n) reasons.push(`누름 ${strokes.length}회 검출 (요청 ${r.n}회)`);
  const results = strokes.map((s) => analyseStroke(s));
  const summary = summarise(results);   // per-stroke failures (no knee, out of span) are left out
  if (!reasons.length && !summary.n) reasons.push('분석된 누름 없음');
  return { ok: reasons.length === 0 && summary.n > 0, refused: false, reasons, n: r.n, results, summary };
}
