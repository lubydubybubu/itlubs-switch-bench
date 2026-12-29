// Press analysis (DESIGN 3.2–3.4): stroke from the two force knees, U1 counts / mV / nominal mT at
// rest and bottom, ΔB per 0.1 mm, preload and bottom force; batch statistics; magnetic wobble.
// Pure functions on parsed lines (protocol.js), no DOM.

export const U1 = {
  vccMv: 3300,
  codes: 4096,
  zeroMv: 1650,          // Vcc / 2 (ratiometric)
  mvPerMt: 16,           // MT9102ET at 3.3 V, catalogue value: results in mT are nominal
};
export const S_X_UT_PER_UM = -0.827;   // U2 Bx per magnet offset (sim, nominal), µT/µm

export const codeToMv = (c) => (c * U1.vccMv) / U1.codes;
/** nominal field towards the sensor (N pole coming down lowers the output) */
export const codeToMt = (c) => (U1.zeroMv - codeToMv(c)) / U1.mvPerMt;

/** Linear interpolation of y at x on points sorted by x. */
export function interp(xs, ys, x) {
  if (!xs.length) return NaN;
  if (x <= xs[0]) return ys[0];
  if (x >= xs[xs.length - 1]) return ys[ys.length - 1];
  let lo = 0;
  let hi = xs.length - 1;
  while (hi - lo > 1) {
    const m = (lo + hi) >> 1;
    if (xs[m] <= x) lo = m;
    else hi = m;
  }
  const f = (x - xs[lo]) / (xs[hi] - xs[lo] || 1);
  return ys[lo] + f * (ys[hi] - ys[lo]);
}

export function linfit(pts) {
  const n = pts.length;
  if (n < 2) return null;
  let sx = 0, sy = 0, sxx = 0, sxy = 0;
  for (const [x, y] of pts) { sx += x; sy += y; sxx += x * x; sxy += x * y; }
  const d = n * sxx - sx * sx;
  if (d === 0) return null;
  const k = (n * sxy - sx * sy) / d;
  return { k, b: (sy - k * sx) / n };
}

/**
 * Unwrap the board's 32-bit µs time stamps (rollover every 71.6 min) in arrival order, so that
 * lines straddling the rollover sort correctly.  Lines of different kinds may arrive slightly out
 * of time order (F and M carry their capture time), so each stamp is placed in the 2^32 window
 * nearest the previous one.  Returns copies with `t` unwrapped.
 */
export function unwrapTimes(lines) {
  const W = 2 ** 32;
  let base = 0;
  let prev = null;
  return lines.map((l) => {
    if (!Number.isFinite(l.t)) return l;
    let t = base + l.t;
    if (prev !== null) {
      if (t < prev - W / 2) { base += W; t += W; }
      else if (t > prev + W / 2) { t -= W; }      // a late line from before the rollover
    }
    if (prev === null || t > prev) prev = t;
    return { ...l, t };
  });
}

export const STROKE_HYST_NM = 20_000;   // a reversal must exceed 20 µm (10 A/B counts)

/**
 * Split a PRESS recording into down strokes.
 * Direction is tracked with hysteresis: a run keeps its direction through plateaus (slow speeds
 * hold one 1953 nm encoder count for many samples) until the position turns back by more than
 * STROKE_HYST_NM.  A down stroke runs from a top turning point to the next bottom turning point.
 * @param {Array} lines parsed S and F lines of one PRESS, in arrival order
 * @returns {Array<{s: Array, f: Array}>} per down stroke: S samples and F samples with z (nm)
 */
export function downStrokes(lines, { hystNm = STROKE_HYST_NM } = {}) {
  const u = unwrapTimes(lines.filter((l) => l.type === 'S' || l.type === 'F'));
  const S = u.filter((l) => l.type === 'S').sort((a, b) => a.t - b.t);
  const F = u.filter((l) => l.type === 'F').sort((a, b) => a.t - b.t);
  if (S.length < 3) return [];
  const ts = S.map((x) => x.t);
  const zs = S.map((x) => x.z);
  // turning points: [index, kind] with kind +1 = top (start of a descent), -1 = bottom
  const turns = [];
  let dir = 0;
  let hi = 0;   // index of the highest sample since the last bottom
  let lo = 0;   // index of the lowest sample since the last top
  for (let i = 1; i < S.length; i++) {
    if (zs[i] > zs[hi]) hi = i;
    if (zs[i] < zs[lo]) lo = i;
    if (dir <= 0 && zs[i] > zs[lo] + hystNm) {        // confirmed rise: lo was a bottom
      if (dir < 0) turns.push([lo, -1]);
      dir = 1;
      hi = i;
    } else if (dir >= 0 && zs[i] < zs[hi] - hystNm) { // confirmed descent: hi was a top
      turns.push([hi, 1]);
      dir = -1;
      lo = i;
    }
  }
  if (dir < 0) turns.push([lo, -1]);                  // ended on the way down (or at the bottom)
  const strokes = [];
  for (let k = 0; k + 1 < turns.length; k++) {
    if (turns[k][1] !== 1 || turns[k + 1][1] !== -1) continue;
    const s = S.slice(turns[k][0], turns[k + 1][0] + 1);
    if (s.length <= 20) continue;
    const t0 = s[0].t;
    const t1 = s[s.length - 1].t;
    strokes.push({ s, f: F.filter((f) => f.t >= t0 && f.t <= t1).map((f) => ({ ...f, z: interp(ts, zs, f.t) })) });
  }
  return strokes;
}

/**
 * One down stroke -> results. x = travel from contact (mm, + down).
 * contactGf: first contact threshold; knee: travel line over x in [0.3, 2.5] mm, bottom line over
 * F in [travel line + 20 gf, F_max - 20 gf] (DESIGN 3.2), stroke = their intersection.
 */
export function analyseStroke(stroke, { contactGf = 5 } = {}) {
  const f = stroke.f;
  const ic = f.findIndex((p) => p.mgf >= contactGf * 1000);
  if (ic < 1) return { ok: false, reason: '접촉 없음' };
  // contact z by interpolation across the threshold
  const a = f[ic - 1];
  const b = f[ic];
  const zc = a.z + ((contactGf * 1000 - a.mgf) / (b.mgf - a.mgf || 1)) * (b.z - a.z);
  const pts = f.slice(ic).map((p) => [(zc - p.z) / 1e6, p.mgf / 1000]);   // [mm, gf]
  const fmax = Math.max(...pts.map((p) => p[1]));
  const travel = linfit(pts.filter(([x]) => x >= 0.3 && x <= 2.5));
  if (!travel) return { ok: false, reason: '이동 구간 부족' };
  const bottomPts = pts.filter(([x, y]) => y >= travel.k * x + travel.b + 20 && y <= fmax - 20);
  const bottom = bottomPts.length >= 3 ? linfit(bottomPts) : null;
  if (!bottom || bottom.k <= travel.k) {
    // no bottom knee in the data (F_stop reached before bottom-out, or a linear trace): the
    // maximum-force point is not a stroke
    return { ok: false, knee: 'fmax', reason: '바닥 꺾임 없음', xAtFmax: pts.find((p) => p[1] >= fmax)[0] };
  }
  const knee = 'fit';
  const strokeMm = (travel.b - bottom.b) / (bottom.k - travel.k);
  const xMax = Math.max(...pts.map((p) => p[0]));
  if (!(strokeMm > 0.3 && strokeMm < xMax)) return { ok: false, knee, reason: '교점이 데이터 밖', strokeMm };
  // U1 counts against travel (S samples)
  const sx = [];
  const sh = [];
  for (const s of stroke.s) {
    const x = (zc - s.z) / 1e6;
    sx.push(x);
    sh.push(s.hall);
  }
  const order = sx.map((x, i) => i).sort((i, j) => sx[i] - sx[j]);
  const xs = order.map((i) => sx[i]);
  const hs = order.map((i) => sh[i]);
  const restHalls = stroke.s.filter((s) => s.z > zc).map((s) => s.hall).sort((p, q) => p - q);
  const hallRest = restHalls.length ? restHalls[restHalls.length >> 1] : interp(xs, hs, 0);
  const hallBottom = interp(xs, hs, strokeMm);
  // counts per 0.1 mm, positive while the output falls (N pole coming down, DESIGN 3.3)
  const d01 = (x) => interp(xs, hs, x) - interp(xs, hs, x + 0.1);
  return {
    ok: true,
    knee,
    contactZ: zc,                       // nm, homed frame: free height reference
    strokeMm,
    preloadGf: travel.b,
    travelSlopeGfPerMm: travel.k,
    bottomGf: travel.k * strokeMm + travel.b,
    fmaxGf: fmax,
    hallRest,
    hallBottom,
    d01: { first: d01(0), mid: d01(strokeMm / 2), last: d01(strokeMm - 0.1) },
    curve: { x: xs, hall: hs, force: pts },
  };
}

export function stats(values) {
  const v = values.filter((x) => Number.isFinite(x));
  const n = v.length;
  if (!n) return { n: 0, mean: NaN, sd: NaN, cv: NaN, min: NaN, max: NaN, range: NaN };
  const mean = v.reduce((s, x) => s + x, 0) / n;
  const sd = n > 1 ? Math.sqrt(v.reduce((s, x) => s + (x - mean) ** 2, 0) / (n - 1)) : 0;
  const min = Math.min(...v);
  const max = Math.max(...v);
  return { n, mean, sd, cv: mean !== 0 ? (100 * sd) / Math.abs(mean) : NaN, min, max, range: max - min };
}

/** Summary of all strokes of one switch (mean of the per-stroke values, and their spread). */
export function summarise(results) {
  const ok = results.filter((r) => r.ok);
  const pick = (f) => stats(ok.map(f));
  return {
    n: ok.length,
    strokeMm: pick((r) => r.strokeMm),
    contactZ: pick((r) => r.contactZ),
    preloadGf: pick((r) => r.preloadGf),
    bottomGf: pick((r) => r.bottomGf),
    hallRest: pick((r) => r.hallRest),
    hallBottom: pick((r) => r.hallBottom),
    d01First: pick((r) => r.d01.first),
    d01Mid: pick((r) => r.d01.mid),
    d01Last: pick((r) => r.d01.last),
  };
}

/**
 * Magnetic wobble at one rest point (DESIGN 5.1): loaded window minus the mean of the unloaded
 * windows before and after. HOLD values are nT; result in µT and magnet-equivalent µm (nominal S_x).
 */
export function wobble(before, loaded, after) {
  const dbx = (loaded.bx - (before.bx + after.bx) / 2) / 1000;
  const dby = (loaded.by - (before.by + after.by) / 2) / 1000;
  return {
    dbxUt: dbx,
    dbyUt: dby,
    xUm: dbx / S_X_UT_PER_UM,
    yUm: dby / S_X_UT_PER_UM,
    rUm: Math.hypot(dbx, dby) / Math.abs(S_X_UT_PER_UM),
    driftUt: Math.hypot(after.bx - before.bx, after.by - before.by) / 1000,
  };
}
