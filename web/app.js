// Page wiring: transports, buttons, tables, charts. Logic that can be tested lives in lib/.
import { parseLine, cmd, PROTO_VERSION } from './lib/protocol.js';
import { stats, wobble, codeToMv, codeToMt } from './lib/analysis.js';
import { PressSession } from './lib/run.js';
import { drawChart } from './lib/chart.js';
import { SerialTransport, MockTransport } from './lib/serial.js';

const $ = (id) => document.getElementById(id);
const st = {
  t: null,          // transport
  mock: false,
  board: null,      // last STATUS
  press: new PressSession(),   // PRESS request -> recording -> verdict
  results: [],      // per-stroke results of the last PRESS
  summary: null,
  runOk: false,     // the last run is valid (complete, nothing lost): only then batchable
  batch: [],
  wob: { step: 0, before: null, loaded: null },
};

function log(s) {
  const el = $('log');
  el.textContent = `${new Date().toLocaleTimeString()} ${s}\n${el.textContent}`.slice(0, 20000);
}

function setConnected(on, label) {
  $('connPill').textContent = on ? label : '연결 안 됨';
  $('connPill').dataset.kind = on ? 'on' : 'off';
  for (const id of ['btnClose', 'btnStop', 'btnClear', 'btnHome', 'btnZero', 'btnRaise', 'btnPress', 'btnWobble']) $(id).disabled = !on;
  $('btnSerial').disabled = on;
  $('btnMock').disabled = on;
}

function send(line) {
  if (!st.t) return;
  st.t.send(line);
  if (line !== 'HB' && line !== 'STATUS') log(`> ${line}`);
}

function onLine(line) {
  const m = parseLine(line);
  if (!m) return;
  const run = st.press.feed(m);
  if (run) finishPress(run);
  if (m.type === 'S' || m.type === 'F' || m.type === 'M' || m.type === 'B') {
    if (m.type === 'S') $('chipZ').textContent = `z ${(m.z / 1e6).toFixed(3)} mm`;
    return;
  }
  if (m.type === 'BAD') {
    log(`깨진 줄: ${m.line.slice(0, 80)}`);
    return;
  }
  if (m.type === 'STATUS') {
    st.board = m;
    $('chipState').textContent = `${m.st}${m.homed ? '' : ' (원점 전)'}${m.encWarn ? ' · 엔코더 경고' : ''}`;
    $('chipZ').textContent = `z ${(m.z / 1e6).toFixed(3)} mm`;
    $('connPill').dataset.kind = m.st === 'FAULT' ? 'fault' : 'on';
    return;
  }
  log(`< ${line}`);
  switch (m.type) {
    case 'HELLO':
      if (m.proto !== PROTO_VERSION) log(`프로토콜 ${m.proto} (페이지는 ${PROTO_VERSION}): 펌웨어를 맞추세요`);
      break;
    case 'CARD':
      $('chipCard').textContent = m.present
        ? `카드 ${m.sn} ${m.u1}${m.u2 === 1 ? (m.u2_found === 1 ? ' + U2' : ' + U2 (응답 없음)') : ''}`
        : `카드 없음${m.status && m.status !== 'absent' ? ` (${m.status})` : ''}`;
      break;
    case 'FAULT':
      $('connPill').dataset.kind = 'fault';
      log(`고장: ${m.fault}. '정지'는 움직임만 멈춥니다. 원인을 없앤 뒤 '고장 해제'를 누르고, 영점을 다시 잡습니다.`);
      break;
    case 'RETREAT':
      log(m.done ? '로드셀 고장: 1 mm 물러남' : `물러나기 중단: ${m.fault}`);
      break;
    case 'HOLD':
      wobbleHold(m);
      break;
    default:
      break;
  }
}

async function connect(kind) {
  const T = kind === 'mock' ? MockTransport : SerialTransport;
  if (kind === 'serial' && !SerialTransport.available()) {
    log('이 브라우저에는 Web Serial이 없습니다(Chrome / Edge 데스크톱).');
    return;
  }
  const t = new T(onLine, () => { st.t = null; st.press.cancel(); setConnected(false); log('연결 끊김'); });
  try {
    await t.open();
  } catch (e) {
    log(`연결 실패: ${e.message}`);
    return;
  }
  st.t = t;
  st.mock = kind === 'mock';
  setConnected(true, st.mock ? '가상 장치' : '보드');
  send(cmd.hello());
  send(cmd.card());
  send(cmd.status());
  st.poll = setInterval(() => st.t && send(cmd.status()), 500);
}

// ---------------------------------------------------------------- press
function startPress() {
  let line;
  try {
    line = cmd.press(Number($('speed').value), Number($('fstop').value), Number($('count').value));
  } catch (e) {
    log(`입력 확인: ${e.message}`);
    return;
  }
  // a second click while a press is requested or running must not touch the recording
  if (!st.t || !st.press.request()) {
    log('누름이 진행 중입니다');
    return;
  }
  send(line);
}

function finishPress(run) {
  if (run.refused) {
    log(`누름 거절: ${run.reasons.join(', ')}`);
    return;
  }
  st.results = run.results;
  st.summary = run.summary;
  st.runOk = run.ok;
  const bad = st.results.filter((r) => !r.ok);
  if (bad.length) log(`분석에서 뺀 누름 ${bad.length}회: ${bad.map((r) => r.reason).join(', ')}`);
  if (!run.ok) log(`이 기록은 배치에 넣지 않습니다: ${run.reasons.join(', ')}`);
  renderPress();
  $('btnAddBatch').disabled = !(st.runOk && st.summary.n);
}

function fmt(v, d = 2) { return Number.isFinite(v) ? v.toFixed(d) : '—'; }

function renderPress() {
  const s = st.summary;
  const rows = [
    ['스트로크', s.strokeMm, 3, 'mm', 1],
    ['자유 높이(접촉 z)', s.contactZ, 3, 'mm', 1e-6],
    ['예압', s.preloadGf, 1, 'gf', 1],
    ['바닥 힘', s.bottomGf, 1, 'gf', 1],
    ['쉼 U1', s.hallRest, 1, '카운트', 1],
    ['바닥 U1', s.hallBottom, 1, '카운트', 1],
    ['0.1 mm당 (처음)', s.d01First, 1, '카운트', 1],
    ['0.1 mm당 (중간)', s.d01Mid, 1, '카운트', 1],
    ['0.1 mm당 (끝)', s.d01Last, 1, '카운트', 1],
  ];
  const tb = $('pressTable').tBodies[0];
  tb.replaceChildren();
  for (const [name, v, d, unit, k] of rows) {
    const tr = tb.insertRow();
    for (const c of [name, fmt(v.mean * k, d), fmt(v.sd * k, d), fmt(v.range * k, d), unit]) tr.insertCell().textContent = c;
  }
  const extra = [
    ['쉼 U1', codeToMv(s.hallRest.mean), codeToMt(s.hallRest.mean)],
    ['바닥 U1', codeToMv(s.hallBottom.mean), codeToMt(s.hallBottom.mean)],
  ];
  for (const [name, mv, mt] of extra) {
    const tr = tb.insertRow();
    for (const c of [`${name} (mV / mT 공칭)`, fmt(mv, 0), '', fmt(mt, 1), 'mV / mT']) tr.insertCell().textContent = c;
  }
  const ok = st.results.filter((r) => r.ok);
  drawChart($('chartB'), ok.map((r, i) => ({ label: `#${i + 1}`, points: r.curve.x.map((x, k) => [x, r.curve.hall[k]]) })),
    { xLabel: '이동 mm', yLabel: 'U1 카운트' });
  drawChart($('chartF'), ok.map((r, i) => ({ label: `#${i + 1}`, points: r.curve.force })),
    { xLabel: '이동 mm', yLabel: 'gf' });
  drawChart($('chartD'), ok.slice(0, 1).map((r) => {
    const pts = [];
    for (let x = 0; x <= r.strokeMm - 0.1; x += 0.05) {
      const at = (xx) => r.curve.hall[r.curve.x.findIndex((v) => v >= xx)] ?? NaN;
      pts.push([Number(x.toFixed(2)), at(x) - at(x + 0.1)]);
    }
    return { label: '첫 누름', points: pts.filter((p) => Number.isFinite(p[1])) };
  }), { xLabel: '이동 mm', yLabel: '카운트 / 0.1 mm' });
}

function addBatch() {
  if (!st.runOk || !st.summary?.n) return;
  st.batch.push({ name: $('sampleName').value || `#${st.batch.length + 1}`, s: st.summary });
  st.runOk = false;   // one run, one batch row
  $('btnAddBatch').disabled = true;
  renderBatch();
}

function renderBatch() {
  const cols = [(s) => s.strokeMm.mean, (s) => s.preloadGf.mean, (s) => s.bottomGf.mean, (s) => s.hallRest.mean,
    (s) => s.hallBottom.mean, (s) => codeToMt(s.hallBottom.mean)];
  const digits = [3, 1, 1, 1, 1, 1];
  const tb = $('batchTable').tBodies[0];
  tb.replaceChildren();
  for (const b of st.batch) {
    const tr = tb.insertRow();
    tr.insertCell().textContent = b.name;
    cols.forEach((f, i) => { tr.insertCell().textContent = fmt(f(b.s), digits[i]); });
  }
  const tf = $('batchTable').tFoot;
  tf.replaceChildren();
  for (const [label, key, d] of [['평균', 'mean', 0], ['σ', 'sd', 0], ['CV %', 'cv', 2], ['범위', 'range', 0]]) {
    const tr = tf.insertRow();
    tr.insertCell().textContent = label;
    cols.forEach((f, i) => {
      const v = stats(st.batch.map((b) => f(b.s)))[key];
      tr.insertCell().textContent = fmt(v, d || digits[i]);
    });
  }
}

// ---------------------------------------------------------------- wobble
const WOB_LABEL = ['무하중 재기', '스프링을 꽂고: 하중 재기', '스프링을 빼고: 무하중 재기'];

function wobbleClick() {
  const w = st.wob;
  if (st.mock && st.t?.board) {
    st.t.board.load = w.step === 1 ? { angleDeg: Number($('wobbleAngle').value) } : null;
  }
  $('btnWobble').disabled = true;
  send(cmd.hold(200));
}

function wobbleHold(h) {
  const w = st.wob;
  $('btnWobble').disabled = false;
  if (w.step === 0) w.before = h;
  else if (w.step === 1) w.loaded = h;
  else {
    const r = wobble(w.before, w.loaded, h);
    const tr = $('wobbleTable').tBodies[0].insertRow();
    for (const c of [`${$('wobbleAngle').value}°`, fmt(r.dbxUt, 2), fmt(r.dbyUt, 2), fmt(r.rUm, 1), fmt(r.driftUt, 2)]) {
      tr.insertCell().textContent = c;
    }
  }
  w.step = (w.step + 1) % 3;
  $('btnWobble').textContent = WOB_LABEL[w.step];
  $('wobbleStep').textContent = `${w.step + 1} / 3`;
}

// ---------------------------------------------------------------- start
function init() {
  for (let a = 0; a < 360; a += 30) $('wobbleAngle').add(new Option(`${a}°`, String(a)));
  $('btnSerial').addEventListener('click', () => connect('serial'));
  $('btnMock').addEventListener('click', () => connect('mock'));
  $('btnClose').addEventListener('click', () => { clearInterval(st.poll); st.t?.close(); });
  $('btnStop').addEventListener('click', () => send(cmd.stop()));
  $('btnClear').addEventListener('click', () => send(cmd.clear()));
  $('btnHome').addEventListener('click', () => send(cmd.home()));
  $('btnZero').addEventListener('click', () => send(cmd.zero()));
  $('btnRaise').addEventListener('click', () => {
    try { send(cmd.raise(Math.round(Number($('raiseMm').value) * 1000))); } catch (e) { log(`입력 확인: ${e.message}`); }
  });
  $('btnPress').addEventListener('click', startPress);
  $('btnAddBatch').addEventListener('click', addBatch);
  $('btnWobble').addEventListener('click', wobbleClick);
  if (!SerialTransport.available()) $('btnSerial').title = 'Web Serial 없음: Chrome / Edge 데스크톱에서 여세요';
  setConnected(false);
  renderBatch();
  for (const id of ['chartB', 'chartF', 'chartD']) drawChart($(id), [], { xLabel: '', yLabel: '' });
}

init();
