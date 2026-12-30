// Force curve (FORCE run, DESIGN 3.6.1): press and release force against travel, 시작압 (initial
// force) and 바닥압 (bottom-out force) detection, total travel, hysteresis, CSV.  Pure functions on
// parsed lines (protocol.js), no DOM.  Travel x is mm from the ZERO contact (3 gf), + down.
import { linfit, interp } from './analysis.js';

export const FC = {
  contactGf: 3,            // the firmware's ZERO contact threshold (ZERO_CONTACT_MGF): travel 0
  slopeHalfMm: 0.025,      // local slope: least squares over x ± 0.025 mm (window 0.05 mm)
  steepGfPerMm: 150,       // |dF/dx| at or above this is "steep" (contact rise, bottom-out)
  fitMm: 0.08,             // initial line over x_s0 + [0, 0.08] mm, spring line over x_b0 - [0.08, 0] mm
  belowGf: 2,              // contact-rise samples: at least 2 gf below the initial line
  bottomBandGf: 5,         // bottom line: F in [F(x_b0) + 5, F_end - 5] gf
  refineMm: 0.05,          // an intersection farther than this from the coarse knee is not used
  hystHalfMm: 0.05,        // hysteresis: each curve's local line over x_mid ± 0.05 mm
};

/** C lines -> { press: [{x, f}], release: [{x, f}] } in mm / gf, in arrival order */
export function splitCurve(samples) {
  const press = [];
  const release = [];
  for (const s of samples) {
    const p = { x: s.x / 1e6, f: s.mgf / 1000 };
    if (s.d === 1) press.push(p);
    else if (s.d === -1) release.push(p);
  }
  return { press, release };
}

/** points of pts with x in [lo, hi] as [x, f] pairs */
const within = (pts, lo, hi) => pts.filter((p) => p.x >= lo && p.x <= hi).map((p) => [p.x, p.f]);

/**
 * Local slope at sample i: least-squares line over the samples with |x - x_i| <= half.
 * Returns { k, f } (gf/mm, fitted force at x_i); k = Infinity when the samples share one x
 * (a vertical part), null with fewer than 3 samples.
 */
export function localSlope(pts, i, half = FC.slopeHalfMm) {
  if (pts.length < 3) return null;
  const x0 = pts[i].x;
  const w = within(pts, x0 - half, x0 + half);
  if (w.length < 3) return null;
  const fit = linfit(w);
  if (!fit) return { k: Infinity, f: pts[i].f };
  return { k: fit.k, f: fit.k * x0 + fit.b };
}

const steep = (s) => s !== null && Math.abs(s.k) >= FC.steepGfPerMm;

/** windows widen with a coarse grid (FORCE step > 20 µm) so each holds >= 3 samples */
function windows(stepMm = 0.01) {
  const half = Math.max(FC.slopeHalfMm, 1.25 * stepMm);
  return { half, fit: Math.max(FC.fitMm, 4 * stepMm), refine: Math.max(FC.refineMm, 2 * half), hyst: Math.max(FC.hystHalfMm, 2 * stepMm) };
}

/** intersection x of y = a.k x + a.b and y = b.k x + b.b; a vertical line is { x } */
function cross(a, b) {
  if (!a || !b) return NaN;
  if ('x' in a) return a.x;
  if ('x' in b) return b.x;
  if (a.k === b.k) return NaN;
  return (b.b - a.b) / (a.k - b.k);
}
/** fit [x, f] pairs; nearly coincident x (a vertical wall) -> { x: mean } */
function lineOrWall(w) {
  if (w.length < 2) return null;
  const xs = w.map((p) => p[0]);
  const span = Math.max(...xs) - Math.min(...xs);
  if (span < 1e-4) return { x: xs.reduce((s, x) => s + x, 0) / xs.length };
  return linfit(w);
}

/**
 * 시작압 (initial force) on the press curve:
 *   1. i_c = first sample at travel >= 0 with F >= 3 gf (the ZERO contact: travel 0 is where ZERO
 *      saw 3 gf, so noise above the contact cannot start the search).
 *   2. coarse knee x_s0 = first sample from i_c on whose local slope (least squares over
 *      ±0.025 mm) is below 150 gf/mm: just past the end of the steep contact rise.
 *   3. initial line = fit over x_s0 + [0, 0.08] mm; contact line = fit of the samples from i_c
 *      that lie >= 2 gf below the initial line (the rise itself).  x_s = their intersection (kept
 *      only within ±0.05 mm of x_s0, otherwise x_s0), 시작압 = the initial line at x_s.
 */
export function detectInitial(press, { stepMm } = {}) {
  const { half, fit, refine } = windows(stepMm);
  const ic = press.findIndex((p) => p.x >= 0 && p.f >= FC.contactGf);
  if (ic < 0) return { ok: false, reason: '접촉 없음' };
  let is0 = -1;
  for (let i = ic; i < press.length; i++) {
    const s = localSlope(press, i, half);
    if (s && !steep(s)) { is0 = i; break; }
  }
  if (is0 < 0) return { ok: false, reason: '시작 꺾임 없음' };
  const x0 = press[is0].x;
  const s0 = localSlope(press, is0, half);
  const init = linfit(within(press.slice(is0), x0, x0 + fit));
  const line = (x) => (init ? init.k * x + init.b : s0.f);
  const rise = lineOrWall(press.slice(ic, is0).filter((p) => p.f <= line(p.x) - FC.belowGf).map((p) => [p.x, p.f]));
  let x = cross(rise, init);
  if (!(Math.abs(x - x0) <= refine)) x = x0;
  return { ok: true, x, f: line(x), coarseX: x0, index: is0 };
}

/**
 * 바닥압 (bottom-out force) on the press curve:
 *   1. the last sample (the turning point at F_limit) must be steep, otherwise the run ended before
 *      the bottom (F_limit too low): no result.
 *   2. coarse knee x_b0 = walking back from the end, the first sample whose local slope is below
 *      150 gf/mm: where the curve stops being vertical.
 *   3. spring line = fit over x_b0 - [0.08, 0] mm; bottom line = fit of the samples after x_b0
 *      with F in [F(x_b0) + 5, F_end - 5] gf (a vertical wall when they share one x).  x_b = their
 *      intersection (kept only within ±0.05 mm of x_b0), 바닥압 = the spring line at x_b.
 * x_b is the total travel (총 이동거리) from the ZERO contact.
 */
export function detectBottom(press, { stepMm } = {}) {
  const { half, fit, refine } = windows(stepMm);
  const n = press.length;
  if (n < 5) return { ok: false, reason: '샘플 부족' };
  if (!steep(localSlope(press, n - 1, half))) return { ok: false, reason: '바닥 꺾임 없음 (F_limit가 바닥 전)' };
  let ib0 = -1;
  for (let i = n - 2; i >= 0; i--) {
    const s = localSlope(press, i, half);
    if (s && !steep(s)) { ib0 = i; break; }
  }
  if (ib0 < 0) return { ok: false, reason: '바닥 꺾임 없음' };
  const x0 = press[ib0].x;
  const s0 = localSlope(press, ib0, half);
  const spring = linfit(within(press.slice(0, ib0 + 1), x0 - fit, x0));
  const fEnd = press[n - 1].f;
  const fb0 = spring ? spring.k * x0 + spring.b : s0.f;
  const wall = lineOrWall(press.slice(ib0 + 1)
    .filter((p) => p.f >= fb0 + FC.bottomBandGf && p.f <= fEnd - FC.bottomBandGf).map((p) => [p.x, p.f]));
  let x = cross(spring, wall);
  if (!(Math.abs(x - x0) <= refine)) x = x0;
  const f = spring ? spring.k * x + spring.b : s0.f;
  return { ok: true, x, f, coarseX: x0, index: ib0 };
}

/** force of one curve at x: least-squares line over x ± half (interpolation if too few samples) */
export function forceAt(pts, x, half = FC.hystHalfMm) {
  const w = within(pts, x - half, x + half);
  const fit = w.length >= 3 ? linfit(w) : null;
  if (fit) return fit.k * x + fit.b;
  const s = [...pts].sort((a, b) => a.x - b.x);
  return interp(s.map((p) => p.x), s.map((p) => p.f), x);
}

/**
 * Whole curve -> results:
 *   initialGf / initialMm   시작압 and where
 *   bottomGf / travelMm     바닥압 and 총 이동거리 (bottom-out travel from the ZERO contact)
 *   hystGf at midMm         press - release force at x_mid = (x_s + x_b) / 2
 */
export function analyseForceCurve({ press, release }, { stepMm } = {}) {
  if (press.length < 10) return { ok: false, reason: '누르기 샘플 부족' };
  const init = detectInitial(press, { stepMm });
  if (!init.ok) return { ok: false, reason: init.reason };
  const bot = detectBottom(press, { stepMm });
  if (!bot.ok) return { ok: false, reason: bot.reason, initial: init };
  if (!(bot.x > init.x + 0.1)) return { ok: false, reason: '시작점과 바닥점이 너무 가까움', initial: init, bottom: bot };
  const midMm = (init.x + bot.x) / 2;
  // the release must come back over the whole press span (bottom knee to above the contact) with
  // samples on both sides of the midpoint, else there is no hysteresis and no valid run
  const { hyst } = windows(stepMm);
  const cov = releaseCoverage(release, init.x, bot.x, midMm, hyst);
  if (!cov.ok) return { ok: false, reason: cov.reason, initial: init, bottom: bot };
  const fp = forceAt(press, midMm, hyst);
  const fr = forceAt(release, midMm, hyst);
  const out = {
    ok: true,
    initialGf: init.f,
    initialMm: init.x,
    bottomGf: bot.f,
    travelMm: bot.x,
    midMm,
    pressMidGf: fp,
    releaseMidGf: fr,
    hystGf: fp - fr,
    peakGf: Math.max(...press.map((p) => p.f)),
    initial: init,
    bottom: bot,
  };
  const bad = ['initialGf', 'initialMm', 'bottomGf', 'travelMm', 'midMm', 'pressMidGf', 'releaseMidGf', 'hystGf']
    .filter((k) => !Number.isFinite(out[k]));
  if (bad.length) return { ok: false, reason: `결과가 수가 아님: ${bad.join(', ')}`, initial: init, bottom: bot };
  return out;
}

/**
 * Release coverage: >= 10 release samples, the release reaches the bottom knee (max x >= x_b -
 * 0.05 mm) and returns above the contact (min x <= 0), and has >= 3 samples within the midpoint's
 * hysteresis window (±0.05 mm, ±2 grid steps on a coarse grid).
 */
export function releaseCoverage(release, xs, xb, xm, hyst = FC.hystHalfMm) {
  if (release.length < 10) return { ok: false, reason: release.length ? '떼기 샘플 부족' : '떼기 없음' };
  const xsR = release.map((p) => p.x);
  const lo = Math.min(...xsR);
  const hi = Math.max(...xsR);
  if (hi < xb - FC.refineMm) return { ok: false, reason: '떼기가 바닥에서 시작하지 않음' };
  if (lo > Math.min(0, xs)) return { ok: false, reason: '떼기가 접촉 위까지 돌아오지 않음' };
  if (release.filter((p) => Math.abs(p.x - xm) <= hyst).length < 3) return { ok: false, reason: '떼기 중간 샘플 부족' };
  return { ok: true };
}

/** CSV: result lines as '# key,value', then dir,travel_mm,force_gf rows (press, then release) */
export function toCsv(curve, result, meta = {}) {
  const num = (v, d) => (Number.isFinite(v) ? v.toFixed(d) : '');
  const out = ['# switch-bench force curve (DESIGN 3.6.1)'];
  for (const [k, v] of Object.entries(meta)) out.push(`# ${k},${String(v).replace(/[\r\n,]/g, ' ')}`);
  if (result?.ok) {
    out.push(`# initial_force_gf (시작압),${num(result.initialGf, 2)}`);
    out.push(`# initial_travel_mm,${num(result.initialMm, 4)}`);
    out.push(`# bottom_out_force_gf (바닥압),${num(result.bottomGf, 2)}`);
    out.push(`# total_travel_mm (총 이동거리),${num(result.travelMm, 4)}`);
    out.push(`# hysteresis_gf (at mid travel),${num(result.hystGf, 2)}`);
    out.push(`# mid_travel_mm,${num(result.midMm, 4)}`);
  } else if (result) {
    out.push(`# analysis_failed,${result.reason}`);
  }
  out.push('dir,travel_mm,force_gf');
  for (const p of curve.press) out.push(`press,${num(p.x, 4)},${num(p.f, 3)}`);
  for (const p of curve.release) out.push(`release,${num(p.x, 4)},${num(p.f, 3)}`);
  return `${out.join('\n')}\n`;
}

/** Chart axes like the reference: x 0..4.5 mm by 0.5, y 0..80 gf by 10; grown only when needed. */
export function forceAxes(result) {
  let xMax = 4.5;
  let yMax = 80;
  if (result?.ok) {
    if (result.travelMm > xMax - 0.2) xMax = Math.ceil((result.travelMm + 0.2) / 0.5) * 0.5;
    if (result.bottomGf > yMax - 10) yMax = Math.ceil((result.bottomGf + 10) / 10) * 10;
  }
  const xTicks = [];
  for (let v = 0; v <= xMax + 1e-9; v += 0.5) xTicks.push(Number(v.toFixed(1)));
  const yTicks = [];
  for (let v = 0; v <= yMax; v += 10) yTicks.push(v);
  return { xMax, yMax, xTicks, yTicks };
}

// ---------------------------------------------------------------- one FORCE request -> verdict
export const DIR_PRESS = 1;
export const DIR_RELEASE = -1;
export const ENC_COUNT_NM = 1953.125;

export class ForceSession {
  constructor() {
    this.pending = null;
    this.run = null;
  }

  get active() { return this.pending !== null || this.run !== null; }

  request() {
    if (this.active) return false;
    this.pending = { at: Date.now() };
    return true;
  }

  cancel() {
    this.pending = null;
    this.run = null;
  }

  /** feed one parsed line; returns null or a finished run { ok, refused, reasons[], curve, result } */
  feed(m) {
    if (!m) return null;
    if (this.pending) {
      if (m.type === 'OK' && m.cmd === 'FORCE') {
        this.pending = null;
        this.run = { stepNm: Number.isInteger(m.step) ? m.step : NaN, samples: [], bad: 0 };
        return null;
      }
      if ((m.type === 'ERR' && m.cmd === 'FORCE') || m.type === 'FAULT') {
        this.pending = null;
        const why = m.type === 'FAULT' ? `고장 ${m.fault}` : `거절: ${[m.reason, m.detail].filter(Boolean).join(' ')}`;
        return { ok: false, refused: true, reasons: [why], curve: { press: [], release: [] }, result: null };
      }
      return null;
    }
    const r = this.run;
    if (!r) return null;
    switch (m.type) {
      case 'C':
        r.samples.push(m);
        return null;
      case 'BAD':
        r.bad += 1;
        return null;
      case 'DONE':
        return m.cmd === 'FORCE' ? this.finish(m) : null;
      case 'ERR':
        return m.cmd === 'FORCE' && Number.isInteger(m.n) ? this.finish(m) : null;
      case 'FAULT':
        return this.finish(m);
      default:
        return null;
    }
  }

  finish(end) {
    const r = this.run;
    this.run = null;
    return forceVerdict(r, end);
  }
}

/**
 * A run is valid only if it ended with DONE FORCE, nothing was lost (lost = 0, missed = 0, no
 * malformed line, n = the C lines received), the samples are one press run followed by one release
 * run, no step between neighbours exceeds the grid step + 2 encoder counts (a silently lost line),
 * and the analysis found both knees.
 */
export function forceVerdict(r, end) {
  const reasons = [];
  if (end.type === 'FAULT') reasons.push(`고장 ${end.fault}`);
  else if (end.type === 'ERR') reasons.push(`측정 실패: ${end.reason}`);
  if (end.lost > 0) reasons.push(`보드가 버린 줄 ${end.lost}`);
  if (end.missed > 0) reasons.push(`놓친 로드셀 결과 ${end.missed}`);
  if (r.bad > 0) reasons.push(`깨진 줄 ${r.bad}`);
  if (end.type === 'DONE' && end.n !== r.samples.length) reasons.push(`받은 샘플 ${r.samples.length} / ${end.n}`);
  const s = r.samples;
  let k = 0;
  while (k < s.length && s[k].d === DIR_PRESS) k++;
  const nPress = k;
  while (k < s.length && s[k].d === DIR_RELEASE) k++;
  if (k !== s.length) reasons.push('방향 순서가 누르기 → 떼기가 아님');
  if (nPress === 0) reasons.push('누르기 없음');
  if (s.length - nPress === 0) reasons.push('떼기 없음');
  if (Number.isFinite(r.stepNm)) {
    const maxGap = r.stepNm + 2 * ENC_COUNT_NM;
    let worst = 0;
    for (let i = 1; i < s.length; i++) if (i !== nPress) worst = Math.max(worst, Math.abs(s[i].x - s[i - 1].x));
    if (worst > maxGap) reasons.push(`이동 틈 ${(worst / 1000).toFixed(1)} µm (간격 ${r.stepNm / 1000} µm)`);
  }
  const curve = splitCurve(s);
  const result = analyseForceCurve(curve, { stepMm: Number.isFinite(r.stepNm) ? r.stepNm / 1e6 : undefined });
  if (!result.ok && end.type === 'DONE') reasons.push(`분석 실패: ${result.reason}`);
  // a run is valid only with every number finite (never ok with NaN)
  return { ok: reasons.length === 0 && result.ok, refused: false, reasons, curve, result };
}
