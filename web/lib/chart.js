// Minimal canvas line chart (no libraries). niceTicks() is pure and tested.

export function niceTicks(min, max, count = 5) {
  if (!Number.isFinite(min) || !Number.isFinite(max)) return [];
  if (min === max) { min -= 1; max += 1; }
  const raw = (max - min) / count;
  const mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 5, 10].map((m) => m * mag).find((s) => s >= raw) ?? 10 * mag;
  const out = [];
  for (let v = Math.ceil(min / step) * step; v <= max + step * 1e-9; v += step) out.push(Number(v.toPrecision(12)));
  return out;
}

export function extent(series, key) {
  let lo = Infinity;
  let hi = -Infinity;
  for (const s of series) for (const p of s.points) { lo = Math.min(lo, p[key]); hi = Math.max(hi, p[key]); }
  return [lo, hi];
}

/**
 * @param {HTMLCanvasElement} canvas
 * @param {Array<{label: string, points: Array<[number, number]>, cls?: number}>} series
 * @param {{xLabel: string, yLabel: string}} axes
 */
export function drawChart(canvas, series, axes) {
  const dpr = globalThis.devicePixelRatio || 1;
  const w = canvas.clientWidth || 480;
  const h = canvas.clientHeight || 260;
  canvas.width = Math.round(w * dpr);
  canvas.height = Math.round(h * dpr);
  const g = canvas.getContext('2d');
  g.setTransform(dpr, 0, 0, dpr, 0, 0);
  const css = getComputedStyle(canvas);
  const fg = css.getPropertyValue('--chart-fg').trim() || '#444';
  const grid = css.getPropertyValue('--chart-grid').trim() || '#ddd';
  const colors = [1, 2, 3, 4].map((i) => css.getPropertyValue(`--chart-${i}`).trim() || '#36c');
  g.clearRect(0, 0, w, h);
  const pad = { l: 56, r: 12, t: 12, b: 36 };
  const pts = series.filter((s) => s.points.length);
  if (!pts.length) {
    g.fillStyle = fg;
    g.font = '13px system-ui, sans-serif';
    g.fillText('데이터 없음', pad.l, h / 2);
    return;
  }
  const [x0, x1] = extent(pts, 0);
  const [y0, y1] = extent(pts, 1);
  const xt = niceTicks(x0, x1);
  const yt = niceTicks(y0, y1);
  const xa = Math.min(x0, xt[0] ?? x0);
  const xb = Math.max(x1, xt[xt.length - 1] ?? x1);
  const ya = Math.min(y0, yt[0] ?? y0);
  const yb = Math.max(y1, yt[yt.length - 1] ?? y1);
  const X = (v) => pad.l + ((v - xa) / (xb - xa || 1)) * (w - pad.l - pad.r);
  const Y = (v) => h - pad.b - ((v - ya) / (yb - ya || 1)) * (h - pad.t - pad.b);
  g.font = '11px system-ui, sans-serif';
  g.strokeStyle = grid;
  g.fillStyle = fg;
  g.lineWidth = 1;
  for (const v of xt) {
    g.beginPath(); g.moveTo(X(v), pad.t); g.lineTo(X(v), h - pad.b); g.stroke();
    g.fillText(String(v), X(v) - 8, h - pad.b + 14);
  }
  for (const v of yt) {
    g.beginPath(); g.moveTo(pad.l, Y(v)); g.lineTo(w - pad.r, Y(v)); g.stroke();
    g.fillText(String(v), 4, Y(v) + 4);
  }
  g.fillText(axes.xLabel, w - pad.r - g.measureText(axes.xLabel).width, h - 4);
  g.fillText(axes.yLabel, pad.l + 4, pad.t + 10);
  pts.forEach((s, i) => {
    g.strokeStyle = colors[(s.cls ?? i) % colors.length];
    g.lineWidth = 1.5;
    g.beginPath();
    s.points.forEach(([x, y], k) => (k ? g.lineTo(X(x), Y(y)) : g.moveTo(X(x), Y(y))));
    g.stroke();
  });
}
