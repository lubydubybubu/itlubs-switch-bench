// PressSession end to end against the virtual board: one terminal outcome, recording guard, and
// rejection of incomplete or lossy runs (lost / missed, malformed lines, sample gaps, stroke count).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { MockBoard } from '../lib/mock.js';
import { parseLine } from '../lib/protocol.js';
import { PressSession, verdict, MAX_S_GAP_US } from '../lib/run.js';

function rig(opts = {}, rewrite = (l) => l) {
  const ps = new PressSession();
  const runs = [];
  const raw = [];        // replies and events only (stream lines are not kept)
  const seen = new Set();
  const b = new MockBoard({
    ...opts,
    onLine: (l0) => {
      const l = rewrite(l0);
      if (!/^[SFM] /.test(l)) { raw.push(l); seen.add(l.split(' ').slice(0, 2).join(' ')); }
      const r = ps.feed(parseLine(l));
      if (r) runs.push(r);
    },
  });
  const until = (pred, max = 200000) => {
    for (let i = 0; i < max; i++) {
      if (pred()) return true;
      b.step(1);
    }
    return pred();
  };
  const ready = () => {
    b.write('HOME');
    assert.ok(until(() => seen.has('DONE HOME')));
    b.write('ZERO');
    assert.ok(until(() => seen.has('DONE ZERO')));
  };
  const press = (line) => {
    assert.equal(ps.request(), true);
    b.write(line);
    const n0 = runs.length;
    assert.ok(until(() => runs.length > n0));
    return runs.at(-1);
  };
  return { ps, b, runs, raw, until, ready, press };
}

test('a clean run is valid: n strokes, nothing lost', () => {
  const { ready, press, raw } = rig();
  ready();
  const r = press('PRESS 500 150 3');
  assert.deepEqual(r.reasons, []);
  assert.equal(r.ok, true);
  assert.equal(r.summary.n, 3);
  assert.ok(Math.abs(r.summary.strokeMm.mean - 3.5) < 0.01);
  assert.equal(raw.filter((l) => /^(DONE|ERR) PRESS/.test(l)).length, 1);
});

test('a second request while active is refused and keeps the recording', () => {
  const { ps, b, until, ready, runs } = rig();
  ready();
  assert.equal(ps.request(), true);
  b.write('PRESS 500 150 2');
  b.step(2000);
  const kept = ps.run.lines.length;
  assert.ok(kept > 1000);
  assert.equal(ps.request(), false);          // the page does not send, does not reset
  assert.equal(ps.run.lines.length, kept);
  // even if a busy reply arrives (another client), the recording is untouched
  ps.feed(parseLine('ERR PRESS busy st=PRESSING'));
  assert.ok(ps.run && ps.run.lines.length === kept);
  assert.ok(until(() => runs.length === 1));
  assert.equal(runs[0].ok, true, runs[0].reasons.join());
  assert.equal(runs[0].summary.n, 2);
});

test('refusals end the request without a run', () => {
  const { ps, b, runs } = rig();
  assert.equal(ps.request(), true);
  b.write('PRESS 500');
  assert.equal(runs.length, 1);
  assert.equal(runs[0].refused, true);
  assert.match(runs[0].reasons[0], /not_zeroed/);
  assert.equal(ps.active, false);
});

test('no F_stop: one ERR PRESS outcome, run rejected', () => {
  const { b, ready, press, raw } = rig();
  ready();
  b.sw.noSwitch = true;
  const r = press('PRESS 1000 150 3');
  assert.equal(r.ok, false);
  assert.match(r.reasons.join(), /no_fstop/);
  b.step(3000);
  assert.equal(raw.filter((l) => /^(DONE|ERR) PRESS/.test(l)).length, 1);
  assert.ok(!raw.some((l) => l.startsWith('DONE PRESS')));
});

test('STOP mid-press: ERR PRESS stopped, run rejected', () => {
  const { ps, b, ready, runs, until } = rig();
  ready();
  ps.request();
  b.write('PRESS 500 150 2');
  b.step(3000);
  b.write('STOP');
  assert.ok(until(() => runs.length === 1));
  assert.equal(runs[0].ok, false);
  assert.match(runs[0].reasons.join(), /stopped/);
});

test('lines the board refused (lost=) reject the run', () => {
  const { ready, press } = rig({ lossy: { dropEvery: 211 } });
  ready();
  const r = press('PRESS 500 150 2');
  assert.equal(r.ok, false);
  assert.match(r.reasons.join(), /버린 줄 \d+/);
});

test('lines lost after the board (sample gaps) reject the run', () => {
  const { ready, press } = rig({ lossy: { silentEvery: 997 } });
  ready();
  const r = press('PRESS 500 150 2');
  assert.equal(r.ok, false);
  assert.match(r.reasons.join(), /샘플 틈/);
});

test('malformed lines are counted and reject the run', () => {
  const { ready, press } = rig({ lossy: { corruptEvery: 503 } });
  ready();
  const r = press('PRESS 500 150 2');
  assert.equal(r.ok, false);
  assert.match(r.reasons.join(), /깨진 줄 \d+/);
});

test('a truncated force record ("F 123") rejects the run (review round 2)', () => {
  let armed = false;
  let done = false;
  const { ready, press } = rig({}, (l) => {
    if (l.startsWith('OK PRESS')) armed = true;
    if (armed && !done && l.startsWith('F ')) { done = true; return 'F 123'; }   // the first F of the run
    return l;
  });
  ready();
  const r = press('PRESS 500 150 3');
  assert.equal(done, true);
  assert.equal(r.ok, false);
  assert.match(r.reasons.join(), /깨진 줄 1/);
});

test('truncated F lines from the transport are BAD and reject the run', () => {
  const { ready, press } = rig({ lossy: { truncateEvery: 401 } });
  ready();
  const r = press('PRESS 500 150 2');
  assert.equal(r.ok, false);
  assert.match(r.reasons.join(), /깨진 줄 \d+/);
});

test('a short force record (F lines missing) rejects the run', () => {
  const { ready, press } = rig({ lossy: { silentF: 7 } });   // ~1 in 7 F lines gone, S complete
  ready();
  const r = press('PRESS 500 150 2');
  assert.equal(r.ok, false);
  assert.match(r.reasons.join(), /힘 기록 (부족|틈)/);
});

test('a run across the 2^32 µs rollover is still valid', () => {
  const { ready, press } = rig({ t0: 2 ** 32 - 20_000_000 });   // rollover ~20 s in: during the presses
  ready();
  const r = press('PRESS 500 150 3');
  assert.deepEqual(r.reasons, []);
  assert.equal(r.summary.n, 3);
});

test('verdict: count, missed and stroke-count rules', () => {
  const run = { n: 2, lines: [], bad: 0, maxGapUs: 1000 };
  assert.match(verdict(run, { type: 'DONE', cmd: 'PRESS', n: 1, lost: 0, missed: 0 }).reasons.join(), /완료 1 \/ 2회/);
  assert.match(verdict(run, { type: 'DONE', cmd: 'PRESS', n: 2, lost: 0, missed: 3 }).reasons.join(), /놓친 로드셀 결과 3/);
  assert.match(verdict(run, { type: 'DONE', cmd: 'PRESS', n: 2, lost: 0, missed: 0 }).reasons.join(), /누름 0회 검출 \(요청 2회\)/);
  assert.match(verdict(run, { type: 'FAULT', fault: 'OVERLOAD' }).reasons.join(), /고장 OVERLOAD/);
  assert.equal(verdict({ ...run, maxGapUs: MAX_S_GAP_US + 1 }, { type: 'DONE', n: 2, lost: 0, missed: 0 }).ok, false);
  const fr = { ...run, nS: 1000, nF: 1000, maxFGapUs: 4000 };
  assert.match(verdict(fr, { type: 'DONE', n: 2, lost: 0, missed: 0 }).reasons.join(), /힘 기록 틈 4\.0 ms/);
  assert.match(verdict({ ...fr, nF: 900, maxFGapUs: 1000 }, { type: 'DONE', n: 2, lost: 0, missed: 0 }).reasons.join(), /힘 기록 부족 900 \/ 1000/);
});
