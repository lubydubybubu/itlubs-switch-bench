// Force curve (FORCE): 시작압 / 바닥압 detection on synthetic curves (linear, tactile bump, noisy),
// hysteresis, CSV, the C line protocol and the virtual board end to end.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { switchForceMgf, MockBoard } from '../lib/mock.js';
import { parseLine, cmd } from '../lib/protocol.js';
import {
  analyseForceCurve, detectInitial, detectBottom, splitCurve, toCsv, forceAxes, ForceSession, FC, forceVerdict,
} from '../lib/forcecurve.js';

const STUB = -2_500_000;

/** deterministic gaussian noise (xorshift32 + Box-Muller) */
function rng(seed) {
  let x = seed >>> 0 || 1;
  const u = () => {
    x ^= x << 13; x >>>= 0; x ^= x >>> 17; x ^= x << 5; x >>>= 0;
    return (x + 0.5) / 2 ** 32;
  };
  return () => Math.sqrt(-2 * Math.log(u())) * Math.cos(2 * Math.PI * u());
}

/**
 * A FORCE run sampled with the firmware's rule (app.c fc_sample): from 0.5 mm above the contact
 * down in 0.1 µm ticks (0.1 mm/s at 1 kHz) to F_limit, then back up; a C sample on the first
 * reading of a direction, on each new 10 µm grid cell, or after a 2 gf change.  The travel origin is
 * the ZERO contact: the first position where the press force exceeds 3 gf.
 */
function synth(sw, { limitGf = 100, stepUm = 10, noiseGf = 0, seed = 1, encNm = 0 } = {}) {
  const g = rng(seed);
  const f = (pos, dir) => switchForceMgf(pos, sw, dir) + (noiseGf ? g() * noiseGf * 1000 : 0);
  let stub = STUB;   // ZERO: walk down until > 3 gf
  while (switchForceMgf(stub, sw, 1) <= 3000) stub -= 100;
  const q = (x) => (encNm ? Math.round(x / encNm) * encNm : x);
  const samples = [];
  const step = stepUm * 1000;
  let last = null;
  const sample = (dir, pos, force = false) => {
    const x = q(stub - pos);
    const mgf = Math.round(f(pos, dir));
    if (!force && last && last.d === dir) {
      const next = dir > 0 ? Math.floor(x / step) > Math.floor(last.x / step) : Math.floor(x / step) < Math.floor(last.x / step);
      if (!next && Math.abs(mgf - last.mgf) < 2000) return mgf;
    }
    last = { type: 'C', d: dir, x: Math.round(x), mgf };
    samples.push(last);
    return mgf;
  };
  const top = stub + 500_000;
  let pos = top;
  for (;;) {
    pos -= 100;
    if (sample(1, pos) >= limitGf * 1000 || pos < stub - 5_000_000) break;
  }
  while (pos < top) { pos += 100; sample(-1, pos); }
  return samples;
}

const LINEAR = { rampNm: 40_000 };                         // 30 gf + 15 gf/mm, bottom 3.5 mm
const TACTILE = { rampNm: 40_000, bump: { atMm: 0.4, mgf: 25_000, widthMm: 0.2 } };
// the reference picture's shape: ~36 gf at the top, ~50 gf at 3.5 mm, release a few gf lower
const REFERENCE = { rampNm: 80_000, preloadMgf: 36_000, slopeMgfPerMm: 4000, frictionMgf: 4000 };

const near = (v, want, tol, what) => assert.ok(Math.abs(v - want) <= tol, `${what} ${v} (want ${want} ± ${tol})`);

test('linear switch: 시작압 at the end of the contact rise, 바닥압 where the curve goes vertical', () => {
  const r = analyseForceCurve(splitCurve(synth(LINEAR)));
  assert.ok(r.ok, r.reason);
  // contact (3 gf) is 4 µm into the 40 µm ramp: the knee is at 36 µm, 30 + 15 x 0.04 = 30.6 gf
  near(r.initialMm, 0.036, 0.005, '시작 위치');
  near(r.initialGf, 30.6, 0.3, '시작압');
  near(r.travelMm, 3.496, 0.005, '총 이동거리');
  near(r.bottomGf, 82.5, 0.3, '바닥압');
  near(r.hystGf, 4.0, 0.2, '히스테리시스');
  near(r.midMm, (0.036 + 3.496) / 2, 0.01, '중간');
  assert.ok(r.peakGf >= 100 && r.peakGf < 102.1);
});

test('reference-like curve (36 gf -> 50 gf over 3.5 mm)', () => {
  const r = analyseForceCurve(splitCurve(synth(REFERENCE)));
  assert.ok(r.ok, r.reason);
  near(r.initialGf, 36.3, 0.5, '시작압');
  near(r.bottomGf, 50.0, 0.3, '바닥압');
  near(r.travelMm, 3.497, 0.006, '총 이동거리');
  near(r.hystGf, 4.0, 0.2, '히스테리시스');
});

test('tactile bump: 시작압 stays at the top knee, 바닥압 unchanged', () => {
  const r = analyseForceCurve(splitCurve(synth(TACTILE)));
  assert.ok(r.ok, r.reason);
  near(r.initialMm, 0.036, 0.01, '시작 위치');
  // the corner is 31.6 gf (30.6 + the bump's 1 gf tail); the initial line is a 0.08 mm chord of the
  // convex bump flank, so 시작압 reads up to ~1 gf low on a tactile top (DESIGN 3.6.1)
  near(r.initialGf, 31.6, 1.0, '시작압');
  near(r.travelMm, 3.496, 0.005, '총 이동거리');
  near(r.bottomGf, 82.5, 0.3, '바닥압');
  // the bump is in the press curve, 30 % of it in the release: the bump peak is 46 gf vs 37 gf release
  const { press } = splitCurve(synth(TACTILE));
  const at04 = press.find((p) => p.x >= 0.4).f;
  near(at04, 30 + 6 + 25, 0.6, 'bump');
});

test('noisy (0.5 gf rms, 1.95 µm encoder counts): results within the stated tolerance over 10 seeds', () => {
  for (let seed = 1; seed <= 10; seed++) {
    for (const [sw, init] of [[LINEAR, 30.6], [TACTILE, 31.0]]) {
      const r = analyseForceCurve(splitCurve(synth(sw, { noiseGf: 0.5, seed, encNm: 1953.125 })));
      assert.ok(r.ok, `seed ${seed}: ${r.reason}`);
      near(r.initialGf, init, 1.0, `seed ${seed} 시작압`);
      near(r.bottomGf, 82.5, 1.0, `seed ${seed} 바닥압`);
      near(r.travelMm, 3.496, 0.01, `seed ${seed} 총 이동거리`);
      near(r.hystGf, 4.0, 0.6, `seed ${seed} 히스테리시스`);
    }
  }
});

test('heavy noise (1 gf rms, 7x the load-cell budget) still finds both knees', () => {
  for (let seed = 1; seed <= 5; seed++) {
    const r = analyseForceCurve(splitCurve(synth(LINEAR, { noiseGf: 1.0, seed })));
    assert.ok(r.ok, `seed ${seed}: ${r.reason}`);
    near(r.initialGf, 30.6, 2.5, '시작압');
    near(r.bottomGf, 82.5, 2.5, '바닥압');
    near(r.travelMm, 3.496, 0.03, '총 이동거리');
  }
});

test('F_limit before the bottom: no 바닥압 (never a spring point called bottom-out)', () => {
  const c = splitCurve(synth(LINEAR, { limitGf: 60 }));
  assert.equal(detectBottom(c.press).ok, false);
  const r = analyseForceCurve(c);
  assert.equal(r.ok, false);
  assert.match(r.reason, /바닥 꺾임 없음/);
  assert.ok(detectInitial(c.press).ok);
});

// review of #7: a press-only or cut-short release must never be a valid run with NaN hysteresis
test('release coverage: absent or truncated release is invalid, never ok with NaN', () => {
  const all = synth(LINEAR);
  const press = all.filter((c) => c.d === 1);
  const release = all.filter((c) => c.d === -1);
  const verdictOf = (samples) => forceVerdict({ stepNm: 10_000, samples, bad: 0 },
    { type: 'DONE', cmd: 'FORCE', n: samples.length, lost: 0, missed: 0 });
  const cases = [
    ['absent', press, /떼기 없음/],
    ['5 samples', [...press, ...release.slice(0, 5)], /떼기 샘플 부족/],
    ['stops at 2.5 mm', [...press, ...release.filter((c) => c.x >= 2_500_000)], /접촉 위까지 돌아오지 않음/],
    ['stops before the midpoint', [...press, ...release.filter((c) => c.x >= 1_900_000)], /돌아오지 않음/],
    ['starts at 1 mm', [...press, ...release.filter((c) => c.x <= 1_000_000)], /바닥에서 시작하지 않음/],
    ['hole at the midpoint', [...press, ...release.filter((c) => Math.abs(c.x - 1_766_000) > 60_000)], /중간 샘플 부족|이동 틈/],
  ];
  for (const [what, samples, why] of cases) {
    const v = verdictOf(samples);
    assert.equal(v.ok, false, what);
    assert.ok(v.reasons.some((r) => why.test(r)), `${what}: ${v.reasons.join(', ')}`);
    if (v.result.ok) for (const k of ['initialGf', 'bottomGf', 'travelMm', 'hystGf']) assert.ok(Number.isFinite(v.result[k]), `${what} ${k}`);
    assert.doesNotMatch(toCsv(v.curve, v.ok ? v.result : { ok: false, reason: v.reasons.join('; ') }), /hysteresis_gf/);
  }
  // the full run is valid and every number is finite
  const v = verdictOf(all);
  assert.ok(v.ok, v.reasons.join(', '));
  for (const k of ['initialGf', 'initialMm', 'bottomGf', 'travelMm', 'midMm', 'hystGf']) assert.ok(Number.isFinite(v.result[k]), k);
  // the analysis alone refuses a missing release too
  assert.equal(analyseForceCurve({ press: splitCurve(press).press, release: [] }).ok, false);
});

test('no contact / too few samples', () => {
  assert.equal(detectInitial([{ x: 0, f: 0 }, { x: 0.01, f: 0.1 }]).ok, false);
  assert.equal(analyseForceCurve({ press: [], release: [] }).ok, false);
});

test('a coarser grid (50 µm) gives the same numbers', () => {
  const r = analyseForceCurve(splitCurve(synth(LINEAR, { stepUm: 50 })), { stepMm: 0.05 });
  assert.ok(r.ok, r.reason);
  near(r.initialGf, 30.6, 0.6, '시작압');
  near(r.bottomGf, 82.5, 0.5, '바닥압');
  near(r.travelMm, 3.496, 0.01, '총 이동거리');
});

test('CSV: results as comment lines, then press and release rows', () => {
  const curve = splitCurve(synth(LINEAR));
  const r = analyseForceCurve(curve);
  const csv = toCsv(curve, r, { sample: 'KS-20, #1', speed_um_s: 100 });
  const rows = csv.trim().split('\n');
  assert.equal(rows[0], '# switch-bench force curve (DESIGN 3.6.1)');
  assert.ok(rows.includes('# sample,KS-20  #1'));
  assert.ok(rows.some((l) => /^# initial_force_gf \(시작압\),30\.\d\d$/.test(l)));
  assert.ok(rows.some((l) => /^# bottom_out_force_gf \(바닥압\),82\.\d\d$/.test(l)));
  assert.ok(rows.some((l) => /^# total_travel_mm \(총 이동거리\),3\.49\d\d$/.test(l)));
  const h = rows.indexOf('dir,travel_mm,force_gf');
  assert.ok(h > 0);
  const data = rows.slice(h + 1);
  assert.equal(data.length, curve.press.length + curve.release.length);
  assert.match(data[0], /^press,-0\.\d{4},-?\d+\.\d{3}$/);
  assert.match(data.at(-1), /^release,/);
  assert.match(toCsv(curve, { ok: false, reason: '접촉 없음' }), /# analysis_failed,접촉 없음/);
});

test('chart axes: the reference 0–4.5 mm / 0–80 gf, grown only when needed', () => {
  const a = forceAxes({ ok: true, travelMm: 3.5, bottomGf: 50 });
  assert.equal(a.xMax, 4.5);
  assert.equal(a.yMax, 80);
  assert.deepEqual(a.xTicks, [0, 0.5, 1, 1.5, 2, 2.5, 3, 3.5, 4, 4.5]);
  assert.deepEqual(a.yTicks, [0, 10, 20, 30, 40, 50, 60, 70, 80]);
  const b = forceAxes({ ok: true, travelMm: 4.4, bottomGf: 82.5 });
  assert.equal(b.xMax, 5);
  assert.equal(b.yMax, 100);
  assert.equal(forceAxes(null).yMax, 80);
});

test('protocol: C lines, FORCE command limits, terminal lines', () => {
  assert.deepEqual(parseLine('C 4294967000 1 -500000 12'), { type: 'C', t: 4294967000, d: 1, x: -500000, mgf: 12 });
  assert.equal(parseLine('C 1 -1 3500000 100000').d, -1);
  assert.equal(parseLine('C 1 0 3500000 100000').type, 'BAD');      // direction is 1 or -1
  assert.equal(parseLine('C 1 1 3500000').type, 'BAD');
  assert.equal(parseLine('C 1 1 35x 1').type, 'BAD');
  assert.equal(cmd.force(), 'FORCE 100 100 10');
  assert.equal(cmd.force(200, 150, 5), 'FORCE 200 150 5');
  assert.throws(() => cmd.force(5));
  assert.throws(() => cmd.force(100, 201));
  assert.throws(() => cmd.force(100, 100, 1));
  assert.throws(() => cmd.force(100.5));
  const ok = parseLine('OK FORCE v=100000 flimit=100000 step=10000 cap=120000');
  assert.equal(ok.step, 10000);
  assert.equal(parseLine('DONE FORCE n=837 lost=0 missed=0').n, 837);
  assert.equal(parseLine('DONE FORCE n=837 lost=x missed=0').type, 'BAD');
  assert.equal(parseLine('ERR FORCE no_limit n=1 lost=0 missed=0').reason, 'no_limit');
  assert.equal(parseLine('ERR FORCE no_limit n=1 lost=? missed=0').type, 'BAD');
  assert.equal(parseLine('ERR FORCE flimit').reason, 'flimit');
});

// ---------------------------------------------------------------- virtual board end to end
function zeroed(opts = {}) {
  const lines = [];
  const fs = new ForceSession();
  let run = null;
  const b = new MockBoard({ ...opts, onLine: (l) => { const m = parseLine(l); lines.push(m); const r = fs.feed(m); if (r) run = r; } });
  const until = (pred, max = 300000) => {
    let seen = lines.length;
    for (let i = 0; i < max; i++) {
      b.step(1);
      for (; seen < lines.length; seen++) if (pred(lines[seen])) return true;
    }
    return false;
  };
  b.write('HOME');
  assert.ok(until((l) => l.type === 'DONE' && l.cmd === 'HOME'));
  b.write('ZERO');
  assert.ok(until((l) => l.type === 'DONE' && l.cmd === 'ZERO'));
  const force = (line) => {
    run = null;
    assert.ok(fs.request());
    assert.equal(fs.request(), false);   // a second click does not reset the recording
    b.write(line);
    for (let i = 0; i < 300000 && !run; i++) b.step(1);
    return run;
  };
  return { b, lines, force, until };
}

test('virtual board: FORCE end to end, press then release, results like the model', () => {
  const { lines, force } = zeroed();
  const run = force(cmd.force());
  assert.ok(run.ok, run.reasons.join(', '));
  assert.ok(lines.some((l) => l.type === 'OK' && l.cmd === 'FORCE' && l.flimit === 100000));
  near(run.result.initialGf, 30.6, 0.8, '시작압');
  near(run.result.bottomGf, 82.5, 0.8, '바닥압');
  near(run.result.travelMm, 3.496, 0.01, '총 이동거리');
  near(run.result.hystGf, 4.0, 0.5, '히스테리시스');
  assert.ok(run.curve.press.length > 400 && run.curve.release.length > 380);
  // U2 in press mode during the run, as for PRESS
  assert.ok(lines.filter((l) => l.type === 'B').length > 1000);
});

test('virtual board: a tactile switch', () => {
  const { force } = zeroed({ sw: { bump: { atMm: 0.4, mgf: 25_000, widthMm: 0.2 } } });
  const run = force(cmd.force(200, 120, 10));
  assert.ok(run.ok, run.reasons.join(', '));
  near(run.result.initialGf, 31.6, 1.0, '시작압');
  near(run.result.bottomGf, 82.5, 1.0, '바닥압');
});

test('virtual board: lost, silently missing and broken lines make the run invalid', () => {
  let run = zeroed({ lossy: { dropEvery: 50 } }).force(cmd.force(200));
  assert.equal(run.ok, false);
  assert.ok(run.reasons.some((r) => r.startsWith('보드가 버린 줄')), run.reasons.join(', '));
  run = zeroed({ lossy: { silentC: 101 } }).force(cmd.force(200));
  assert.equal(run.ok, false);
  assert.ok(run.reasons.some((r) => r.startsWith('받은 샘플')), run.reasons.join(', '));
  assert.ok(run.reasons.some((r) => r.startsWith('이동 틈')), run.reasons.join(', '));
  run = zeroed({ lossy: { corruptEvery: 97 } }).force(cmd.force(200));
  assert.equal(run.ok, false);
  assert.ok(run.reasons.some((r) => r.startsWith('깨진 줄')), run.reasons.join(', '));
});

test('virtual board: refusals, F_limit before the bottom, STOP', () => {
  const { b, lines, force, until } = zeroed();
  let run = force('FORCE 5');
  assert.equal(run.refused, true);
  assert.match(run.reasons[0], /speed/);
  run = force(cmd.force(200, 50));            // 50 gf is reached at 1.3 mm: the run ends normally but
  assert.equal(run.ok, false);                // there is no bottom-out to report
  assert.ok(run.reasons.some((r) => r.includes('바닥 꺾임 없음')), run.reasons.join(', '));
  const fs = new ForceSession();
  let res = null;
  assert.ok(fs.request());
  b.onLine = (l) => { const m = parseLine(l); lines.push(m); const r = fs.feed(m); if (r) res = r; };
  b.write(cmd.force(200));
  b.step(2000);
  b.write('STOP');
  assert.ok(res && !res.ok && res.reasons.some((r) => r.includes('stopped')));
  b.write('STATUS');
  assert.equal(lines.at(-1).st, 'IDLE');
  assert.equal(FC.contactGf, 3);              // the firmware's ZERO contact threshold
});
