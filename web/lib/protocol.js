// Line protocol of firmware/ (firmware/README.md). Pure functions, no DOM.

export const PROTO_VERSION = 1;

const INT = /^-?\d+$/;
const isInt = (x) => typeof x === 'string' && INT.test(x);
/** fields of a sample line: exactly the expected count, all decimal integers, t an unsigned
 * 32-bit µs count.  Anything else (truncated, extra fields, bad numbers) is BAD, never ignored. */
function sample(w, names, line) {
  if (w.length !== names.length + 1) return { type: 'BAD', line };
  if (!w.slice(1).every(isInt)) return { type: 'BAD', line };
  const o = { type: w[0] };
  names.forEach((k, i) => { o[k] = Number(w[i + 1]); });
  if (o.t < 0 || o.t > 0xffffffff || !names.every((k) => Number.isSafeInteger(o[k]))) return { type: 'BAD', line };
  return o;
}

/** Parse one line from the board. Returns an object with a `type`, or null for blank lines.
 * A sample or terminal line whose numeric fields are not decimal integers is `{ type: 'BAD' }`. */
export function parseLine(line) {
  const s = line.trim();
  if (!s) return null;
  const w = s.split(/\s+/);
  switch (w[0]) {
    case 'S':
      return sample(w, ['t', 'z', 'hall'], s);
    case 'F':
      return sample(w, ['t', 'code', 'mgf'], s);
    case 'M':
      return sample(w, ['t', 'bx', 'by', 'bz'], s);
    case 'HELLO': {
      const kv = keyValues(w.slice(2));
      return { type: 'HELLO', device: w[1], fw: kv.fw, proto: Number(kv.proto) };
    }
    case 'STATUS': {
      const kv = keyValues(w.slice(1));
      return {
        type: 'STATUS', st: kv.st, z: Number(kv.z), homed: kv.homed === '1', fault: kv.fault,
        mgf: Number(kv.f), hall: Number(kv.hall), stub: Number(kv.stub), u2: kv.u2 === '1', lc: kv.lc === '1',
        armed: kv.armed === '1', lost: Number(kv.lost), missed: Number(kv.missed), zero: kv.zero === '1',
      };
    }
    case 'HOLD': {
      const kv = keyValues(w.slice(1));
      return { type: 'HOLD', n: Number(kv.n), bx: Number(kv.bx), by: Number(kv.by), bz: Number(kv.bz) };
    }
    case 'CARD':
      if (w[1] === 'none') return { type: 'CARD', present: false };
      return { type: 'CARD', present: true, ...keyValues(w.slice(1)) };
    case 'FAULT': {
      const kv = keyValues(w.slice(2));
      return { type: 'FAULT', fault: w[1], z: Number(kv.z), mgf: Number(kv.f) };
    }
    case 'OK':
      return { type: 'OK', cmd: w[1], rest: w.slice(2).join(' '), ...numbers(keyValues(w.slice(2))) };
    case 'DONE': {
      const kv = numbers(keyValues(w.slice(2)));
      if (w[1] === 'PRESS' && !RUN_FIELDS.every((k) => Number.isInteger(kv[k]))) return { type: 'BAD', line: s };
      return { type: 'DONE', cmd: w[1], ...kv };
    }
    case 'ERR': {
      // ERR <cmd> <reason> [k=v ...]; a PRESS run that ended in an error carries n, lost, missed
      const kv = numbers(keyValues(w.slice(3)));
      if (w[1] === 'PRESS' && 'n' in kv && !RUN_FIELDS.every((k) => Number.isInteger(kv[k]))) return { type: 'BAD', line: s };
      return { type: 'ERR', cmd: w[1], reason: w[2] ?? '', detail: w.slice(3).join(' '), ...kv };
    }
    case 'RETREAT_DONE':
      return { type: 'RETREAT', done: true, z: Number(keyValues(w.slice(1)).z) };
    case 'RETREAT_ABORT':
      return { type: 'RETREAT', done: false, fault: w[1], z: Number(keyValues(w.slice(2)).z) };
    default:
      break;
  }
  return { type: 'UNKNOWN', line: s };
}

const RUN_FIELDS = ['n', 'lost', 'missed'];
/** integer-looking values to numbers; anything else stays a string (a malformed number is then
 * not an integer, which the callers check) */
function numbers(kv) {
  const o = {};
  for (const [k, v] of Object.entries(kv)) o[k] = isInt(v) ? Number(v) : v;
  return o;
}

function keyValues(words) {
  const o = {};
  for (const x of words) {
    const i = x.indexOf('=');
    if (i > 0) o[x.slice(0, i)] = x.slice(i + 1);
  }
  return o;
}

// ---------------------------------------------------------------- commands (same limits as the firmware)
export const LIMITS = {
  speedUmS: [1, 1000],
  fstopGf: [10, 240],
  count: [1, 100],
  raiseUm: [1, 20000],
  holdMs: [50, 5000],
};

function check(name, v, [lo, hi]) {
  if (!Number.isInteger(v) || v < lo || v > hi) throw new RangeError(`${name}: ${v} (${lo}…${hi})`);
  return v;
}

export const cmd = {
  hello: () => 'HELLO',
  status: () => 'STATUS',
  home: () => 'HOME',
  zero: () => 'ZERO',
  stop: () => 'STOP',
  clear: () => 'CLEAR',
  hb: () => 'HB',
  card: () => 'CARD',
  stream: (on) => `STREAM ${on ? 1 : 0}`,
  press: (speedUmS, fstopGf = 150, count = 1) =>
    `PRESS ${check('속도', speedUmS, LIMITS.speedUmS)} ${check('F_stop', fstopGf, LIMITS.fstopGf)} ${check('횟수', count, LIMITS.count)}`,
  raise: (um) => `RAISE ${check('올림', um, LIMITS.raiseUm)}`,
  hold: (ms) => `HOLD ${check('창', ms, LIMITS.holdMs)}`,
  lcal: (ngf) => `LCAL ${check('이득', ngf, [1, 10000000])}`,
};

/** Splits a byte/text stream into lines. */
export class LineSplitter {
  constructor(onLine) {
    this.buf = '';
    this.onLine = onLine;
  }
  push(text) {
    this.buf += text;
    let i;
    while ((i = this.buf.indexOf('\n')) >= 0) {
      const line = this.buf.slice(0, i).replace(/\r$/, '');
      this.buf = this.buf.slice(i + 1);
      this.onLine(line);
    }
    if (this.buf.length > 4096) this.buf = '';   // no newline in 4 KB: garbage
  }
}
