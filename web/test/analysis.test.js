import { test } from 'node:test';
import assert from 'node:assert/strict';
import { interp, linfit, stats, wobble, codeToMv, codeToMt, downStrokes, analyseStroke, summarise, unwrapTimes } from '../lib/analysis.js';
import { switchForceMgf, hallCode } from '../lib/mock.js';

test('helpers', () => {
  assert.equal(interp([0, 1, 2], [0, 10, 20], 1.5), 15);
  assert.equal(interp([0, 1], [5, 6], -1), 5);
  const f = linfit([[0, 1], [1, 3], [2, 5]]);
  assert.ok(Math.abs(f.k - 2) < 1e-12 && Math.abs(f.b - 1) < 1e-12);
  const s = stats([1, 2, 3, 4]);
  assert.equal(s.mean, 2.5); assert.ok(Math.abs(s.sd - 1.2909944) < 1e-6); assert.equal(s.range, 3);
  assert.ok(Math.abs(s.cv - 51.639) < 1e-3);
  assert.equal(stats([]).n, 0);
  assert.equal(Math.round(codeToMv(4096 / 2)), 1650);
  assert.ok(Math.abs(codeToMt(658) - 70.0) < 0.1);   // DESIGN: bottom code 658 = 0.530 V ~ 70 mT nominal
});

// synthetic press: down at 0.5 mm/s from 0.5 mm above the stub until 150 gf, then up
function synth({ cycles = 2, stub = -17_500_000, travel = 3_500_000, preload = 30000, slope = 15000 } = {}) {
  const sw = { stubNm: stub, travelNm: travel, preloadMgf: preload, slopeMgfPerMm: slope };
  const lines = [];
  let t = 0;
  let z = stub + 500_000;
  for (let c = 0; c < cycles; c++) {
    for (;;) {
      t += 1000; z -= 500;
      const f = switchForceMgf(z, sw);
      lines.push({ type: 'S', t, z, hall: hallCode(z, sw) }, { type: 'F', t: t - 300, code: 0, mgf: f });
      if (f >= 150000) break;
    }
    while (z < stub + 500_000) {
      t += 1000; z += 500;
      lines.push({ type: 'S', t, z, hall: hallCode(z, sw) }, { type: 'F', t: t - 300, code: 0, mgf: switchForceMgf(z, sw) });
    }
  }
  return lines;
}

test('stroke from the two knees, preload, counts', () => {
  const strokes = downStrokes(synth());
  assert.equal(strokes.length, 2);
  const r = analyseStroke(strokes[0]);
  assert.ok(r.ok, r.reason);
  assert.equal(r.knee, 'fit');
  assert.ok(Math.abs(r.strokeMm - 3.5) < 0.005, `stroke ${r.strokeMm}`);
  assert.ok(Math.abs(r.preloadGf - 30) < 0.5, `preload ${r.preloadGf}`);
  assert.ok(Math.abs(r.bottomGf - 82.5) < 1, `bottom ${r.bottomGf}`);
  assert.ok(Math.abs(r.contactZ - -17_500_000) < 500, `contact ${r.contactZ}`);   // the 30 gf preload jump is at the stub
  assert.equal(r.hallRest, 1810);
  assert.ok(Math.abs(r.hallBottom - 658) <= 2, `bottom code ${r.hallBottom}`);
  assert.ok(r.d01.first >= 8 && r.d01.first <= 11, `first ${r.d01.first}`);   // ~10 counts / 0.1 mm near rest
  assert.ok(r.d01.last >= 80 && r.d01.last <= 100, `last ${r.d01.last}`);    // ~86 near the bottom
  const s = summarise(strokes.map((x) => analyseStroke(x)));
  assert.equal(s.n, 2);
  assert.ok(s.strokeMm.sd < 0.002);
});

test('a shorter switch reads shorter', () => {
  const r = analyseStroke(downStrokes(synth({ travel: 3_300_000, cycles: 1 }))[0]);
  assert.ok(Math.abs(r.strokeMm - 3.3) < 0.005);
});

test('no contact', () => {
  const lines = [];
  for (let i = 0; i < 100; i++) lines.push({ type: 'S', t: i * 1000, z: -i * 500, hall: 1810 }, { type: 'F', t: i * 1000, mgf: 0 });
  const st = downStrokes(lines);
  assert.equal(analyseStroke(st[0]).ok, false);
});

test('wobble: loaded minus the mean of the two unloaded windows', () => {
  const w = wobble({ bx: 1000, by: 0 }, { bx: 9270, by: 500 }, { bx: 1540, by: 0 });
  assert.ok(Math.abs(w.dbxUt - 8.0) < 1e-9);
  assert.ok(Math.abs(w.dbyUt - 0.5) < 1e-9);
  assert.ok(Math.abs(w.xUm - 8.0 / -0.827) < 1e-9);
  assert.ok(Math.abs(w.driftUt - 0.54) < 1e-9);
});

// the board's A/B resolution: positions come in 1953.125 nm steps
const q = (z) => Math.round(z / 1953.125) * 1953.125;

test('slow strokes quantised to the encoder count stay one stroke (plateaus keep the direction)', () => {
  for (const v of [100, 150, 500]) {   // µm/s
    const lines = [];
    for (let i = 0; i < 10000; i++) lines.push({ type: 'S', t: 1000 + i * 1000, z: q(-i * v), hall: 1810 });
    const st = downStrokes(lines);
    assert.equal(st.length, 1, `${v} µm/s: ${st.length} strokes`);
    assert.ok(st[0].s.length > 9900, `${v} µm/s: ${st[0].s.length} samples`);
  }
  // with a stop and return: down, 50 ms dwell, up, down again -> two strokes
  const lines = [];
  let t = 0;
  const push = (z) => { t += 1000; lines.push({ type: 'S', t, z: q(z), hall: 1810 }); };
  for (let c = 0; c < 2; c++) {
    for (let i = 0; i <= 3000; i++) push(-i * 100);
    for (let i = 0; i < 50; i++) push(-300_000);
    for (let i = 3000; i >= 0; i--) push(-i * 100);
  }
  assert.equal(downStrokes(lines).length, 2);
  // encoder jitter of one count does not split a stroke
  const jit = [];
  for (let i = 0; i < 5000; i++) jit.push({ type: 'S', t: i * 1000, z: q(-i * 100) + (i % 7 === 0 ? 1953.125 : 0), hall: 1810 });
  assert.equal(downStrokes(jit).length, 1);
});

test('µs time stamps unwrap across the 2^32 rollover', () => {
  const W = 2 ** 32;
  assert.deepEqual(unwrapTimes([{ t: W - 1000 }, { t: 0 }, { t: W - 300 }, { t: 1000 }]).map((l) => l.t),
    [W - 1000, W, W - 300, W + 1000]);
  const sw = {};
  const lines = [];
  let z = -2_000_000;
  for (let i = 0; i < 8000; i++) {
    const t = W - 3_000_000 + i * 1000;   // crosses the rollover after 3 s
    z = i < 6000 ? -2_000_000 - i * 500 : -5_000_000 + (i - 6000) * 500;
    lines.push({ type: 'S', t: t % W, z: q(z), hall: hallCode(z, sw) });
    lines.push({ type: 'F', t: (t - 300 + W) % W, code: 0, mgf: switchForceMgf(z, sw) });
  }
  const st = downStrokes(lines);
  assert.equal(st.length, 1);
  assert.ok(st[0].s.length > 5900);
  for (let i = 1; i < st[0].s.length; i++) assert.ok(st[0].s[i].t > st[0].s[i - 1].t);
  assert.ok(st[0].f.length > 5900);
  assert.ok(st[0].f.every((f) => Number.isFinite(f.z)));
});

test('no bottom knee or a knee outside the data is not a result', () => {
  // linear spring, no bottom-out within the data: the force maximum is not a stroke
  const lines = [];
  for (let i = 0; i < 3000; i++) {
    const z = -2_000_000 - i * 1000;
    const x = Math.max(0, -2_500_000 - z);
    lines.push({ type: 'S', t: i * 1000, z, hall: 1810 }, { type: 'F', t: i * 1000, mgf: x > 0 ? 30000 + x * 0.015 : 0 });
  }
  const r = analyseStroke(downStrokes(lines)[0]);
  assert.equal(r.ok, false);
  assert.equal(r.knee, 'fmax');
  assert.equal(summarise([r]).n, 0);
  // stroke data from a force law in mm -> gf
  const stroke = (law, xmax) => {
    const f = [{ z: 1000, mgf: 0 }];
    for (let i = 1; i <= xmax * 1000; i++) f.push({ z: -i * 1e3, mgf: law(i / 1000) * 1000 });
    return { s: [{ z: 0, hall: 1 }, { z: -xmax * 1e6, hall: 1 }], f };
  };
  const good = analyseStroke(stroke((x) => (x < 3.0 ? 30 + 15 * x : 30 + 15 * x + 2000 * (x - 3.0)), 3.1));
  assert.equal(good.ok, true, good.reason);   // sanity: a real knee at 3.0 mm
  assert.ok(Math.abs(good.strokeMm - 3.0) < 0.01, `${good.strokeMm}`);
  // a step instead of a knee: the "bottom" line runs almost parallel and meets the travel line
  // far outside the recorded travel
  const step = analyseStroke(stroke((x) => (x < 2.6 ? 30 + 15 * x : 130 + 15 * 2.6 + 16 * (x - 2.6)), 4.0));
  assert.equal(step.ok, false);
  assert.equal(step.reason, '교점이 데이터 밖');
});
