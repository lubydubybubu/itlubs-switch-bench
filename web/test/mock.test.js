import { test } from 'node:test';
import assert from 'node:assert/strict';
import { MockBoard } from '../lib/mock.js';
import { parseLine } from '../lib/protocol.js';
import { downStrokes, analyseStroke, wobble } from '../lib/analysis.js';

function board() {
  const lines = [];
  const b = new MockBoard({ onLine: (l) => lines.push(parseLine(l)) });
  // step until a new line matches (only lines added since the call are checked)
  const until = (pred, max = 200000) => {
    let seen = lines.length;
    for (let i = 0; i < max; i++) {
      b.step(1);
      for (; seen < lines.length; seen++) if (pred(lines[seen])) return true;
    }
    return false;
  };
  return { b, lines, until };
}

test('virtual board: home, zero, press, analysis end to end', () => {
  const { b, lines, until } = board();
  b.write('HELLO');
  assert.equal(lines.at(-1).type, 'HELLO');
  b.write('PRESS 500');
  assert.equal(lines.at(-1).reason, 'not_zeroed');
  b.write('HOME');
  assert.ok(until((l) => l.type === 'DONE' && l.cmd === 'HOME'));
  b.write('ZERO');
  assert.ok(until((l) => l.type === 'DONE' && l.cmd === 'ZERO'));
  lines.length = 0;
  b.write('PRESS 500 150 3');
  assert.ok(until((l) => l.type === 'DONE' && l.cmd === 'PRESS'));
  // U2 in press mode during the run: Z-only B lines at 1 kHz, no M lines
  assert.ok(lines.filter((l) => l.type === 'B').length > 100);
  assert.equal(lines.filter((l) => l.type === 'M').length, 0);
  const strokes = downStrokes(lines);
  assert.equal(strokes.length, 3);
  for (const s of strokes) {
    const r = analyseStroke(s);
    assert.ok(r.ok, r.reason);
    assert.ok(Math.abs(r.strokeMm - 3.5) < 0.01, `stroke ${r.strokeMm}`);
    assert.ok(Math.abs(r.preloadGf - 30) < 1);
  }
  b.write('PRESS 2000');
  assert.equal(lines.at(-1).reason, 'speed');
});

test('virtual board: wobble holds see the spring', () => {
  const { b, lines, until } = board();
  const hold = () => { lines.length = 0; b.write('HOLD 200'); until((l) => l.type === 'HOLD'); return lines.find((l) => l.type === 'HOLD'); };
  const before = hold();
  b.load = { angleDeg: 90 };
  const loaded = hold();
  b.load = null;
  const after = hold();
  assert.equal(before.n, 50);
  const w = wobble(before, loaded, after);
  assert.ok(Math.abs(w.dbyUt - 25) < 3, `dBy ${w.dbyUt}`);
  assert.ok(Math.abs(w.dbxUt) < 3, `dBx ${w.dbxUt}`);
});
