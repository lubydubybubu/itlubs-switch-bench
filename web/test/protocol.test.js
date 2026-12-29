import { test } from 'node:test';
import assert from 'node:assert/strict';
import { parseLine, cmd, LineSplitter, LIMITS } from '../lib/protocol.js';

test('sample lines', () => {
  assert.deepEqual(parseLine('S 1000 -17500000 1810'), { type: 'S', t: 1000, z: -17500000, hall: 1810 });
  assert.deepEqual(parseLine('F 700 64377 30004'), { type: 'F', t: 700, code: 64377, mgf: 30004 });
  assert.deepEqual(parseLine('M 900 41000 -2000 5400000'), { type: 'M', t: 900, bx: 41000, by: -2000, bz: 5400000 });
  assert.equal(parseLine('S 1 2').type, 'BAD');        // truncated: never silently ignored
  assert.equal(parseLine('F 123').type, 'BAD');
  assert.equal(parseLine('F 1 2 3 4').type, 'BAD');
  assert.equal(parseLine('M 1 2 3').type, 'BAD');
  assert.deepEqual(parseLine('B 950 -5400000'), { type: 'B', t: 950, bz: -5400000 });
  assert.equal(parseLine('B 950').type, 'BAD');
  assert.equal(parseLine('B 950 1 2').type, 'BAD');
  assert.equal(parseLine('S').type, 'BAD');
  assert.equal(parseLine('SPAM 1').type, 'UNKNOWN');
  assert.equal(parseLine('   '), null);
});

test('replies in the firmware formats (firmware/src/app.c)', () => {
  assert.deepEqual(parseLine('HELLO switch-bench fw=0.1.0 proto=1'), { type: 'HELLO', device: 'switch-bench', fw: '0.1.0', proto: 1 });
  const s = parseLine('STATUS st=IDLE z=-300000 homed=1 fault=NONE f=12 hall=1810 stub=-17500000 u2=0 lc=1');
  assert.equal(s.st, 'IDLE'); assert.equal(s.z, -300000); assert.equal(s.homed, true); assert.equal(s.u2, false); assert.equal(s.lc, true);
  assert.deepEqual(parseLine('HOLD n=50 bx=41000 by=-2000 bz=5400000'), { type: 'HOLD', n: 50, bx: 41000, by: -2000, bz: 5400000 });
  assert.deepEqual(parseLine('FAULT LOADCELL z=-17744140 f=33665'), { type: 'FAULT', fault: 'LOADCELL', z: -17744140, mgf: 33665 });
  assert.deepEqual(parseLine('CARD none'), { type: 'CARD', present: false });
  assert.deepEqual(parseLine('CARD none status=bad_crc u2_found=1'), { type: 'CARD', present: false, status: 'bad_crc', u2_found: 1 });
  const c = parseLine('CARD sn=SB000042 u1=MT9102ET u2=1 u2_found=0 sens=16000 zero=2048 gain=1001000 die=1330');
  assert.equal(c.sn, 'SB000042'); assert.equal(c.u1, 'MT9102ET'); assert.equal(c.u2, 1); assert.equal(c.u2_found, 0);
  assert.equal(c.sens, 16000); assert.equal(c.zero, 2048); assert.equal(c.gain, 1001000); assert.equal(c.die, 1330);
  assert.equal(parseLine('CARD sn=000123 u1=MT9101ET u2=0').sn, '000123');   // text stays text
  const s2 = parseLine('STATUS st=FAULT z=0 homed=1 fault=VBUS f=0 hall=0 stub=0 u2=1 lc=1 armed=0 lost=0 missed=0 zero=0 latched=200 ssi=1 enc_warn=1 card=SB000042 u2_err=3');
  assert.equal(s2.fault, 'VBUS'); assert.equal(s2.ssi, true); assert.equal(s2.encWarn, true); assert.equal(s2.card, 'SB000042'); assert.equal(s2.u2Err, 3);
  assert.equal(parseLine('FAULT OVERDUE z=-100 f=0').fault, 'OVERDUE');
  assert.deepEqual(parseLine('DONE ZERO stub=-17500000'), { type: 'DONE', cmd: 'ZERO', stub: -17500000 });
  assert.deepEqual(parseLine('ERR PRESS busy st=HOMING'), { type: 'ERR', cmd: 'PRESS', reason: 'busy', detail: 'st=HOMING', st: 'HOMING' });
  assert.deepEqual(parseLine('DONE PRESS n=3 lost=0 missed=2'), { type: 'DONE', cmd: 'PRESS', n: 3, lost: 0, missed: 2 });
  assert.deepEqual(parseLine('ERR PRESS no_fstop n=1 lost=0 missed=0'),
    { type: 'ERR', cmd: 'PRESS', reason: 'no_fstop', detail: 'n=1 lost=0 missed=0', n: 1, lost: 0, missed: 0 });
  assert.equal(parseLine('ERR ZERO tare_shift f=31000').f, 31000);
  assert.equal(parseLine('OK PRESS v=500000 fstop=150000 n=3').n, 3);
  assert.deepEqual(parseLine('RETREAT_DONE z=-17000000'), { type: 'RETREAT', done: true, z: -17000000 });
  assert.deepEqual(parseLine('RETREAT_ABORT HEARTBEAT z=-17500000'), { type: 'RETREAT', done: false, fault: 'HEARTBEAT', z: -17500000 });
  const st = parseLine('STATUS st=PRESSING z=1 homed=1 fault=NONE f=0 hall=1 stub=0 u2=0 lc=1 armed=1 lost=4 missed=0');
  assert.equal(st.armed, true); assert.equal(st.lost, 4);
});

test('malformed numbers are BAD, not NaN (correct field count)', () => {
  for (const l of ['S 1000 -17500000 18x0', 'S 1000 1.5 1810', 'F 700 64377 NaN', 'S 1e3 2 3', 'M 900 1 2 0x10',
    'S -1 2 3', 'S 4294967296 2 3', 'F 700 99999999999999999 1', 'DONE PRESS n=3 lost=? missed=0', 'DONE PRESS n=3',
    'ERR PRESS stopped n=1 lost=1.5 missed=0']) {
    assert.equal(parseLine(l).type, 'BAD', l);
  }
  assert.deepEqual(parseLine('S 4294967295 -1 0'), { type: 'S', t: 4294967295, z: -1, hall: 0 });
  assert.equal(parseLine('ERR PRESS busy st=HOMING').type, 'ERR');   // no run fields: a refusal
});

test('commands keep the firmware limits', () => {
  assert.equal(cmd.press(500, 150, 20), 'PRESS 500 150 20');
  assert.equal(cmd.press(500), 'PRESS 500 150 1');
  assert.throws(() => cmd.press(1001));
  assert.throws(() => cmd.press(500, 241));
  assert.throws(() => cmd.press(500, 150, 0));
  assert.throws(() => cmd.press(0.5));
  assert.equal(cmd.clear(), 'CLEAR');
  assert.equal(cmd.raise(10000), 'RAISE 10000');
  assert.throws(() => cmd.raise(20001));
  assert.equal(cmd.hold(200), 'HOLD 200');
  assert.throws(() => cmd.hold(10));
  assert.deepEqual(LIMITS.fstopGf, [10, 240]);
  assert.equal(cmd.cardSet(42, 1, 1, 16000, 2048, 1001000, 1330), 'CARDSET 42 1 1 16000 2048 1001000 1330');
  assert.throws(() => cmd.cardSet(1000000, 1, 1, 16000, 2048, 1001000, 1330));   // sn is SB + 6 digits
  assert.throws(() => cmd.cardSet(42, 3, 1, 16000, 2048, 1001000, 1330));
  assert.throws(() => cmd.cardSet(42, 1, 1, 16000, 4096, 1001000, 1330));
  assert.throws(() => cmd.cardSet(42, 1, 1, 16000, 2048, 3000000, 1330));
  assert.throws(() => cmd.cardSet(42, 1, 1, 16000, 2048, 1001000, 5001));
});

test('line splitter', () => {
  const got = [];
  const sp = new LineSplitter((l) => got.push(l));
  sp.push('HEL'); sp.push('LO\r\nS 1 2 3\nF');
  assert.deepEqual(got, ['HELLO', 'S 1 2 3']);
  sp.push(' 1 2 3\n');
  assert.deepEqual(got.at(-1), 'F 1 2 3');
  sp.push('x'.repeat(5000));
  sp.push('\nOK\n');
  assert.equal(got.at(-1), 'OK');
});
