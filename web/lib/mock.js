// Virtual board: speaks the firmware's line protocol with a simulated stage, KS-20-like switch,
// load cell and U1 / U2. Runs on simulated time: step(ms) advances it; the page drives it with a
// timer, the tests call it directly.

const LIM_UP = 15_000_000;      // nm, encoder frame
const STUB = -2_500_000;        // first contact
const TRAVEL = 3_500_000;

/**
 * Switch force at carriage position pos (encoder frame, nm), mgf.
 *   preloadMgf, slopeMgfPerMm, travelNm, stubNm   spring: preload at contact, rising to the bottom
 *   rampNm        the contact rise (tip, load cell and stem compliance): 0 -> preload over this travel
 *                 (0 here: a step; the virtual board uses 40 µm)
 *   bump          tactile: { atMm, mgf, widthMm } a smooth bump added to the press
 *   frictionMgf   release (dir -1) is lower by this in the spring part (hysteresis)
 * The bottom is a hard wall, 10 mgf/nm, the same for press and release.
 */
export function switchForceMgf(pos, s = {}, dir = 1) {
  const preload = s.preloadMgf ?? 30000;
  const slope = s.slopeMgfPerMm ?? 15000;
  const travel = s.travelNm ?? TRAVEL;
  const stub = s.stubNm ?? STUB;
  const ramp = s.rampNm ?? 0;
  if (pos >= stub) return 0;
  const x = stub - pos;
  const xs = Math.min(x, travel);
  let f = preload + (slope * xs) / 1e6;
  if (s.bump) {
    const u = (xs / 1e6 - s.bump.atMm) / s.bump.widthMm;
    f += s.bump.mgf * Math.exp(-u * u) * (dir < 0 ? 0.3 : 1);
  }
  if (dir < 0) f -= s.frictionMgf ?? 4000;
  if (x < ramp) f = Math.min(f, (preload * x) / ramp);
  if (x > travel) f += (x - travel) * 10;   // 10 mgf/nm: hard bottom
  return Math.max(f, 0);
}

/** U1 code: dipole-like rise over the travel, rest 1810 and bottom 658 (sim/results/summary.md) */
export function hallCode(pos, s = {}) {
  const stub = s.stubNm ?? STUB;
  const travel = (s.travelNm ?? TRAVEL) / 1e6;
  const x = Math.min(Math.max((stub - pos) / 1e6, 0), travel + 0.2);
  const db = 4.37;                          // effective distance at the bottom, mm
  const full = 1390;                        // counts below Vcc/2 at the bottom
  return Math.round(2048 - full * (db / (db + travel - x)) ** 3);
}

/**
 * Options:
 *   sw       switch parameters (switchForceMgf / hallCode), noSwitch: true = nothing under the tip
 *   t0       initial board time, µs (start near 2^32 to cross the rollover)
 *   lossy    transport faults on stream lines while a PRESS runs:
 *            { dropEvery } the board refuses every n-th line and counts it (lost=)
 *            { silentEvery } every n-th line vanishes after the board (USB, host): not counted
 *            { corruptEvery } every n-th line arrives with a damaged number
 *            { truncateEvery } an F line at every n-th stream line arrives cut to "F <t>"
 *            { silentF } F lines at every n-th stream line vanish (a short force record)
 *            { silentC } C lines at every n-th stream line vanish (a hole in the force curve)
 *            (these apply while a PRESS or a FORCE runs)
 */
export class MockBoard {
  constructor({ onLine, seed = 1, sw = {}, t0 = 1_000_000, lossy = {} } = {}) {
    this.onLine = onLine || (() => {});
    this.sw = { rampNm: 40_000, ...sw };
    this.lossy = lossy;
    this.nStream = 0;
    this.lost = 0;
    this.pos = 0;
    this.t = t0;
    this.homed = false;
    this.home = 0;
    this.stub = null;
    this.state = 'IDLE';
    this.stream = false;
    this.job = null;
    this.load = null;   // wobble spring: { angleDeg } or null
    this.rng = seed >>> 0 || 1;
    this.tare = 0;
    this.dir = 1;       // press (moving down) or release (moving up): the switch's hysteresis
  }

  noise(amp) {
    // xorshift32, deterministic
    let x = this.rng;
    x ^= x << 13; x >>>= 0;
    x ^= x >>> 17;
    x ^= x << 5; x >>>= 0;
    this.rng = x;
    return ((x / 0xffffffff) * 2 - 1) * amp;
  }

  z() { return this.homed ? this.pos - this.home : this.pos; }
  out(s) { this.onLine(s); }
  /** a stream line through the (optionally lossy) transport */
  outStream(s) {
    const k = ++this.nStream;
    const { dropEvery, silentEvery, corruptEvery, truncateEvery, silentF, silentC } =
      this.state === 'PRESSING' || this.state === 'FORCE' ? this.lossy : {};
    if (truncateEvery && s[0] === 'F' && k % truncateEvery === 0) { this.onLine(s.split(' ').slice(0, 2).join(' ')); return; }
    if (silentF && s[0] === 'F' && k % silentF === 0) return;
    if (dropEvery && k % dropEvery === 0) { this.lost += 1; return; }
    if (silentC && s[0] === 'C' && k % silentC === 0) return;
    if (silentEvery && k % silentEvery === 0) return;
    if (corruptEvery && k % corruptEvery === 0) { this.onLine(s.replace(/ (-?\d)(\d*)$/, ' $1.$2x')); return; }
    this.onLine(s);
  }
  endPress(err) {
    const j = this.job;
    const tail = `n=${j.done} lost=${this.lost - j.lost0} missed=0`;
    this.state = 'IDLE';
    this.job = null;
    this.out(err ? `ERR PRESS ${err} ${tail}` : `DONE PRESS ${tail}`);
  }

  endForce(err) {
    const j = this.job;
    const tail = `n=${j.n} lost=${this.lost - j.lost0} missed=0`;
    this.state = 'IDLE';
    this.job = null;
    this.out(err ? `ERR FORCE ${err} ${tail}` : `DONE FORCE ${tail}`);
  }

  /** the firmware's C sampling rule (app.c fc_sample): first sample, next grid cell, or 2 gf */
  forceSample(dir, f, force = false) {
    const j = this.job;
    const x = this.stub - this.z();
    const cell = (v) => Math.floor(v / j.step);
    if (!force && j.any) {
      const next = dir > 0 ? cell(x) > cell(j.lastX) : cell(x) < cell(j.lastX);
      if (!next && Math.abs(f - j.lastF) < 2000) return;
    }
    this.outStream(`C ${(this.t - 300) >>> 0} ${dir} ${Math.round(x)} ${Math.round(f)}`);
    j.n += 1;
    j.any = true;
    j.lastX = x;
    j.lastF = Math.round(f);
  }

  write(line) {
    const w = line.trim().split(/\s+/);
    const a = w.slice(1).map(Number);
    const busy = () => { this.out(`ERR ${w[0]} busy st=${this.state}`); return true; };
    switch (w[0]) {
      case '': case 'HB': return;
      case 'HELLO': this.out('HELLO switch-bench fw=mock proto=1'); return;
      case 'STATUS':
        this.out(`STATUS st=${this.state} z=${Math.round(this.z())} homed=${this.homed ? 1 : 0} fault=NONE f=${Math.round(this.force())} hall=${hallCode(this.pos, this.sw)} stub=${this.stub ?? 0} u2=1 lc=1 armed=${this.job && this.job.kind !== 'hold' ? 1 : 0} lost=${this.lost} missed=0 ssi=1 enc_warn=0 card=SB000001 u2_err=0`);
        return;
      case 'CARD': this.out('CARD sn=SB000001 u1=MT9102ET u2=1 u2_found=1 sens=16000 zero=2048 gain=1000000 die=1330'); return;
      case 'STREAM': this.stream = a[0] === 1; this.out(`OK STREAM ${this.stream ? 1 : 0}`); return;
      case 'CLEAR': this.out('OK CLEAR'); return;
      case 'STOP':
        if (this.job?.kind === 'press') this.endPress('stopped');
        if (this.job?.kind === 'force') this.endForce('stopped');
        this.job = null; this.state = 'IDLE'; this.out('OK STOP'); return;
      case 'HOME':
        if (this.state !== 'IDLE') return void busy();
        this.state = 'HOMING';
        this.out('OK HOME');
        this.job = { kind: 'home', phase: 0 };
        return;
      case 'ZERO':
        if (this.state !== 'IDLE') return void busy();
        if (!this.homed) { this.out('ERR ZERO not_homed'); return; }
        this.tare = 0;
        this.state = 'ZEROING';
        this.out('OK ZERO');
        this.job = { kind: 'zero', phase: 0 };
        return;
      case 'PRESS': {
        if (this.state !== 'IDLE') return void busy();
        if (!this.homed || this.stub === null) { this.out('ERR PRESS not_zeroed'); return; }
        // limits in wire units, as the firmware
        const [vu, fg, n] = [a[0], a[1] ?? 150, a[2] ?? 1];
        if (!(Number.isInteger(vu) && vu >= 1 && vu <= 1000)) { this.out('ERR PRESS speed'); return; }
        if (!(Number.isInteger(fg) && fg >= 10 && fg <= 240)) { this.out('ERR PRESS fstop'); return; }
        if (!(Number.isInteger(n) && n >= 1 && n <= 100)) { this.out('ERR PRESS count'); return; }
        const v = vu * 1000;
        const fs = fg * 1000;
        this.state = 'PRESSING';
        this.out(`OK PRESS v=${v} fstop=${fs} n=${n}`);
        this.job = { kind: 'press', phase: 0, v, fs, n, done: 0, failed: false, top: this.pos, lost0: this.lost };
        return;
      }
      case 'FORCE': {
        if (this.state !== 'IDLE') return void busy();
        if (!this.homed || this.stub === null) { this.out('ERR FORCE not_zeroed'); return; }
        if (w.length > 4 || !a.every(Number.isInteger)) { this.out('ERR FORCE bad_args'); return; }
        const [vu, lg, su] = [a[0] ?? 100, a[1] ?? 100, a[2] ?? 10];
        if (!(vu >= 10 && vu <= 200)) { this.out('ERR FORCE speed'); return; }
        if (!(lg >= 20 && lg <= 200)) { this.out('ERR FORCE flimit'); return; }
        if (!(su >= 2 && su <= 100)) { this.out('ERR FORCE step'); return; }
        if (this.z() < this.stub + 300_000) { this.out('ERR FORCE start_too_low'); return; }
        this.state = 'FORCE';
        this.out(`OK FORCE v=${vu * 1000} flimit=${lg * 1000} step=${su * 1000} cap=${lg * 1000 + 20000}`);
        this.job = { kind: 'force', phase: 0, v: vu * 1000, lim: lg * 1000, step: su * 1000, top: this.pos,
          n: 0, any: false, lastX: 0, lastF: 0, failed: false, lost0: this.lost };
        return;
      }
      case 'RAISE':
        if (this.state !== 'IDLE') return void busy();
        this.state = 'MOVING';
        this.out('OK RAISE');
        this.job = { kind: 'move', target: Math.min(this.pos + a[0] * 1000, this.homed ? this.home : Infinity), v: 2_000_000 };
        return;
      case 'HOLD':
        if (this.state !== 'IDLE') return void busy();
        this.out('OK HOLD');
        this.job = { kind: 'hold', left: a[0], n: 0, sum: [0, 0, 0] };
        return;
      default:
        this.out(`ERR ${w[0] || '?'} bad_args`);
    }
  }

  swForce(pos, dir = 1) { return this.sw.noSwitch ? 0 : switchForceMgf(pos, this.sw, dir); }
  force() { return this.swForce(this.pos, this.dir) + this.noise(this.sw.noiseMgf ?? 80); }

  /** U2 field in nT (bench axes): Bz from the magnet, Bx/By from the wobble spring's push */
  u2() {
    const bz = 5_400_000 + (2048 - hallCode(this.pos, this.sw)) * 3000;
    let bx = 150 + this.noise(6000);
    let by = -80 + this.noise(6000);
    if (this.load) {
      const r = 25_000;   // nT for ~10 gf on a typical stem
      bx += r * Math.cos((this.load.angleDeg * Math.PI) / 180);
      by += r * Math.sin((this.load.angleDeg * Math.PI) / 180);
    }
    return [Math.round(bx), Math.round(by), Math.round(bz)];
  }

  moveToward(target, v) {
    const d = target - this.pos;
    const s = v / 1000;
    if (d) this.dir = d < 0 ? 1 : -1;
    if (Math.abs(d) <= s) { this.pos = target; return true; }
    this.pos += Math.sign(d) * s;
    return false;
  }

  step(ms = 1) {
    for (let i = 0; i < ms; i++) this.tick();
  }

  tick() {
    this.t += 1000;
    const j = this.job;
    let fNow = null;    // one force reading per tick, shared by the C and F lines
    if (j) {
      if (j.kind === 'home') {
        if (j.phase === 0 && this.moveToward(LIM_UP, 2_000_000)) j.phase = 1;
        else if (j.phase === 1) {
          this.home = LIM_UP; this.homed = true; this.pos = LIM_UP - 300_000;
          this.state = 'IDLE'; this.job = null; this.out('DONE HOME');
        }
      } else if (j.kind === 'zero') {
        if (j.phase === 0) {
          this.moveToward(this.home - 24_000_000, 200_000);
          if (this.swForce(this.pos) > 3000) {
            this.stub = Math.round(this.z());
            j.phase = 1;
          }
        } else if (this.moveToward(this.stub + this.home + 500_000, 500_000)) {
          this.state = 'IDLE'; this.job = null; this.out(`DONE ZERO stub=${this.stub}`);
        }
      } else if (j.kind === 'press') {
        if (j.phase === 0) {
          // down to F_stop, at most 5 mm below the stub
          if (this.moveToward(this.stub + this.home - 5_000_000, j.v)) { j.failed = true; j.phase = 1; }
          else if (this.swForce(this.pos) >= j.fs) j.phase = 1;
        } else if (this.moveToward(j.top, j.v)) {
          if (j.failed) this.endPress('no_fstop');
          else if (++j.done < j.n) j.phase = 0;
          else this.endPress(null);
        }
      } else if (j.kind === 'force') {
        if (j.phase === 0) {
          const end = this.moveToward(this.stub + this.home - 5_000_000, j.v);
          fNow = this.force();
          this.forceSample(1, fNow);
          if (fNow >= j.lim) {
            if (Math.round(fNow) !== j.lastF) this.forceSample(1, fNow, true);   // the turning point
            j.phase = 1;
            j.any = false;
          } else if (end) { j.failed = true; j.phase = 1; j.any = false; }
        } else {
          const end = this.moveToward(j.top, j.v);
          fNow = this.force();
          this.forceSample(-1, fNow);
          if (end) this.endForce(j.failed ? 'no_limit' : null);
        }
      } else if (j.kind === 'move') {
        if (this.moveToward(j.target, j.v)) { this.state = 'IDLE'; this.job = null; }
      }
    }
    const contact = this.state === 'PRESSING' || this.state === 'ZEROING' || this.state === 'FORCE' ||
      (j && j.kind === 'force');   // the tick that ended a FORCE run still streams
    const streaming = this.stream || contact;
    // U2 like the firmware: Z only at 1 kHz during touch-off, presses and force curves (B), XYZ at 250 Hz otherwise (M)
    const pressMode = contact;
    const u2Now = !pressMode && this.t % 4000 === 0;
    if (streaming) {
      const hall = hallCode(this.pos, this.sw) + Math.round(this.noise(1));
      this.outStream(`S ${this.t >>> 0} ${Math.round(this.z())} ${hall}`);
      const f = fNow ?? this.force();
      this.outStream(`F ${(this.t - 300) >>> 0} ${Math.round(f * 1e6 / 466000)} ${Math.round(f)}`);
    }
    if (pressMode && this.t % 1000 === 0) this.outStream(`B ${(this.t - 50) >>> 0} ${this.u2()[2]}`);
    if (u2Now) {
      const [bx, by, bz] = this.u2();
      if (streaming) this.outStream(`M ${(this.t - 100) >>> 0} ${bx} ${by} ${bz}`);
      if (this.job && this.job.kind === 'hold') {
        this.job.n += 1;
        this.job.sum[0] += bx; this.job.sum[1] += by; this.job.sum[2] += bz;
      }
    }
    if (this.job && this.job.kind === 'hold' && --this.job.left <= 0) {
      const h = this.job;
      const n = h.n || 1;
      this.out(`HOLD n=${h.n} bx=${Math.round(h.sum[0] / n)} by=${Math.round(h.sum[1] / n)} bz=${Math.round(h.sum[2] / n)}`);
      this.job = null;
    }
  }
}
