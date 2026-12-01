#!/usr/bin/env node
// Run the DiSCo virtual-scanner page's script headlessly against its generated data (docs/studio/disco_data/):
// it loads without a console error; every combination of the three effects (relaxation, wall contact, myelin field)
// x pulse (b = 0 included) x b-value draws its strands and its three slices at 0, 90, 180 and 270 degrees; with the
// field off, the b = 0 and spherical images are identical at every angle, with it on they are not; a linear
// acquisition's images differ between 0 and 90 degrees, and with the field off the one-direction ones repeat at 180
// within one quantisation step; the difference view of diffusion only against itself is zero everywhere and says
// "effect of" only when exactly one effect is on; voxels outside the DiSCo mask are dimmed, not hidden; the page's
// decoded values match 36 voxels read straight from the npz files by tools/gen_disco_viewer.py (check.json), to half
// a quantisation step; forbidden words never appear in the page or its data. A second run fakes a delivery that
// leaves one setting out (an OGSE beyond the scanner's gradient, listed under outside_envelope) and gives one class a
// true b off its shell: the switch greys the setting out, the limits panel names it, and the readout prints the true b.
//
// Run: node tools/check_disco_viewer.js [data_dir]     (default docs/studio/disco_data; exit status = failures)
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const STUDIO = path.resolve(__dirname, '..', 'docs', 'studio');
const html = fs.readFileSync(path.join(STUDIO, 'disco.html'), 'utf8');
const script = html.slice(html.indexOf('<script>') + 8, html.lastIndexOf('</script>'));
const DATA = path.resolve(process.argv[2] || path.join(STUDIO, 'disco_data'));
const check = JSON.parse(fs.readFileSync(path.join(DATA, 'check.json'), 'utf8'));

class Ctx {
  constructor(c) { this.canvas = c; this.ops = 0; this.puts = 0; }
  createImageData(w, h) { return { width: w, height: h, data: new Uint8ClampedArray(4 * w * h) }; }
  putImageData(im) { this.puts++; this.canvas.pixels = im.data; }
}
for (const m of ['clearRect', 'fillRect', 'beginPath', 'moveTo', 'lineTo', 'stroke', 'fill', 'arc', 'fillText', 'setLineDash',
                 'save', 'restore', 'translate', 'rotate', 'scale', 'setTransform', 'closePath', 'drawImage'])
  Ctx.prototype[m] = function () { if (m === 'drawImage' || m === 'stroke') this.ops++; };
class El {
  constructor(tag) { this.tag = tag; this.children = []; this.dataset = {}; this.style = {}; this.handlers = {};
    this.textContent = ''; this.innerHTML = ''; this.value = '0'; this.href = '';
    this._cls = new Set(); this.classList = { toggle: (c, on) => (on ? this._cls.add(c) : this._cls.delete(c)), add: c => this._cls.add(c), remove: c => this._cls.delete(c) };
    this.width = 300; this.height = 300; this._ctx = null; }
  getContext() { return this._ctx ??= new Ctx(this); }
  getBoundingClientRect() { return { left: 0, top: 0, width: this.width, height: this.height }; }
  addEventListener(ev, f) { (this.handlers[ev] ??= []).push(f); }
  fire(ev, e = {}) { for (const f of this.handlers[ev] || []) f({ target: this, ...e }); }
  querySelectorAll(sel) { return this.children.filter(c => sel !== 'button' || c.tag === 'button'); }
}
function boot(mutate = j => j) {
  const els = {};
  const document = { querySelector: s => els[s] ??= new El(s), createElement: t => new El(t), documentElement: new El('html') };
  const mk = (id, attr, vals) => { const p = document.querySelector(id); for (const v of vals) { const b = new El('button'); b.dataset[attr] = v; p.children.push(b); } };
  mk('#acq', 'a', ['pgse', 'ogse', 'planar', 'spherical', 's0']);
  mk('#tiers', 't', ['R', 'C', 'F', '']);
  mk('#bval', 'b', ['1000', '1925', '3094']);
  const consoleErrors = [];
  const pageConsole = { log: console.log, info: console.log, warn: (...a) => consoleErrors.push(['warn', ...a]), error: (...a) => consoleErrors.push(['error', ...a]) };
  const window = { devicePixelRatio: 1, addEventListener() {}, __disco: null };   // no requestAnimationFrame: the check drives it
  const fetch = async rel => {
    const p = path.join(DATA, rel.replace(/^disco_data\//, ''));
    if (!fs.existsSync(p)) throw new Error('missing ' + rel);
    if (rel.endsWith('.json')) return { json: async () => { const j = JSON.parse(fs.readFileSync(p, 'utf8')); return rel.endsWith('index.json') ? mutate(j) : j; } };
    const buf = fs.readFileSync(p); return { arrayBuffer: async () => buf.buffer.slice(buf.byteOffset, buf.byteOffset + buf.byteLength) };
  };
  const sandbox = { document, window, fetch, console: pageConsole, JSON, Math, Object, Array, String, Number, isNaN, NaN, Infinity,
                    Float32Array, Int32Array, Uint32Array, Uint16Array, Uint8Array, Uint8ClampedArray, ArrayBuffer, Error };
  vm.createContext(sandbox);
  return { els, window, sandbox, consoleErrors };
}
const failures = [];
const fail = m => { failures.push(m); console.log('FAIL', m); };
const pass = m => console.log('pass', m);
const ACQ = ['pgse', 'ogse', 'planar', 'spherical', 's0'], BS = [1000, 1925, 3094], SL = ['axial', 'xz', 'yz'];
const COMBOS = []; for (const f of [0, 1]) for (const c of [0, 1]) for (const r of [0, 1]) COMBOS.push({ R: !!r, C: !!c, F: !!f, name: `r${r}c${c}f${f}` });
const bsOf = acq => (acq === 's0' ? [0] : BS);
let has = () => true;   // set once the page loads: a delivery may leave a setting out
const snap = D => Object.fromEntries(SL.map(s => [s, Uint8ClampedArray.from(D.images[s])]));
const maxDiff = (a, b) => { let m = 0; for (let i = 0; i < a.length; i++) m = Math.max(m, Math.abs(a[i] - b[i])); return m; };

async function load(mutate) {
  const env = boot(mutate);
  try { await vm.runInContext(script, env.sandbox); } catch (e) { fail('the page script threw: ' + e); }
  for (let i = 0; i < 50 && !env.window.__disco; i++) await new Promise(r => setTimeout(r, 50));
  if (!env.window.__disco) { fail('the page did not finish loading'); console.log(env.consoleErrors); process.exit(failures.length); }
  return env;
}
(async () => {
  const { els, window, consoleErrors } = await load();
  const D = window.__disco;
  const IX = D.index;
  has = (acq, b, combo) => IX.sets.some(s => s.combo === combo && s.acq === acq && s.b === b);
  if (IX.sets.length !== 8 * 13) fail(`expected 8 combinations x 13 acquisitions, got ${IX.sets.length} sets`);
  // 1. loaded, banner and texts
  if (IX.stand_in && !els['#banner']._cls.has('on')) fail('stand-in data but the banner is hidden');
  if (!IX.stand_in && els['#banner']._cls.has('on')) fail('real data but the banner shows');
  if (!els['#limits'].textContent) fail('the limits panel is empty');
  const rt = els['#realtext'].textContent;
  if (IX.stand_in && !/synthetic stand-in data/.test(rt)) fail('stand-in data but the page text claims the stored simulation: ' + rt);
  if (!IX.stand_in && !/computed once from the stored simulation/.test(rt)) fail('real data but the page text does not say so: ' + rt);
  const md = fs.readFileSync(path.join(STUDIO, 'disco.md'), 'utf8');
  const status = md.slice(md.indexOf('<!-- disco-status:begin'), md.indexOf('<!-- disco-status:end -->'));
  if (IX.stand_in && !/Stand-in data, for layout only/.test(status)) fail('disco.md: stand-in data but the stand-in notice is missing');
  if (!IX.stand_in && /Stand-in/.test(status)) fail('disco.md: real data but the stand-in notice is still there');
  if (!IX.stand_in && !/What is real here/.test(status)) fail('disco.md: real data but the status block is empty');
  if (!/^\s*$/.test(md.slice(md.indexOf('<!-- disco-status:end -->')).split('**How the page works.**')[0].replace('<!-- disco-status:end -->',''))) fail('disco.md: text between the status block and the next paragraph');
  if (/computed once from the stored simulation/.test(md.replace(status, ''))) fail('disco.md claims the stored simulation outside the status block');
  for (const s of ['computed once from the stored simulation; nothing here is simulated in your browser.',
                   'https://huggingface.co/spaces/rfick/disco-replay', 'STAND-IN DATA — not DiSCo; layout test only',
                   'Gradient and main field are both fixed in the scanner while the phantom turns: the field (B0) at 7 T across the axis of rotation.',
                   'With the myelin field on, the b = 0 image changes over the turn above twice its noise floor in about a third of the voxels inside the DiSCo mask; elsewhere the change is smaller than this phantom resolves.',
                   'shown at 40 % brightness', '>difference with diffusion only<', '>Relaxation<', '>Wall contact<', '>Myelin field<', '>b = 0<'])
    if (!html.includes(s)) fail('the page lacks: ' + s);
  pass(`loaded: ${IX.sets.length} sets (8 combinations) x ${IX.angles_deg.length} angles, ${IX.strands.n} strands, stand_in=${IX.stand_in}`);
  // 2. the buttons switch the state; default all effects on, difference off
  if (!(D.state.R && D.state.C && D.state.F) || D.state.diff) fail('default state is not all effects on, difference off');
  for (const b of els['#acq'].children) { b.fire('click'); if (D.state.acq !== b.dataset.a) fail('pulse button ' + b.dataset.a); }
  els['#acq'].children[0].fire('click');
  for (const b of els['#bval'].children) { b.fire('click'); if (D.state.b !== Number(b.dataset.b)) fail('b button ' + b.dataset.b); }
  for (const b of els['#tiers'].children) { const k = b.dataset.t || 'diff', was = D.state[k]; b.fire('click');
    if (D.state[k] === was) fail('toggle ' + k); b.fire('click'); if (D.state[k] !== was) fail('toggle ' + k + ' back'); }
  els['#acq'].children.find(b => b.dataset.a === 's0').fire('click');
  if (!els['#bval'].children.every(b => b.disabled)) fail('b = 0: the b-value buttons are not greyed out');
  if (/b = \d/.test(els['#readout'].innerHTML.replace('(b = 0)', ''))) fail('b = 0: the readout prints a b-value: ' + els['#readout'].innerHTML);
  els['#ang'].fire('input', { target: Object.assign(els['#ang'], { value: '40' }) });
  if (D.state.deg !== 40 || D.state.playing) fail('the angle slider');
  pass('pulse, b, effect and difference toggles switch the state; b = 0 greys out the b-values');
  // 3. every combination x pulse x b at 0, 90, 180, 270 draws strands and three non-empty slices
  let nDraw = 0;
  for (const cb of COMBOS) for (const acq of ACQ) for (const b of bsOf(acq)) for (const deg of [0, 90, 180, 270]) {
    if (!has(acq, b, cb.name)) { if (!(IX.absent || []).some(a => a.acq === acq && a.shell === b)) fail(`${cb.name} ${acq} b${b}: missing`); continue; }
    const before = D.drawOps(); D.set({ R: cb.R, C: cb.C, F: cb.F, acq, b: b || 1000, deg, playing: false, diff: false });
    if (D.comboOf(D.state) !== cb.name) fail('combination ' + cb.name);
    if (D.drawOps() - before < 4) fail(`${cb.name} ${acq} b${b} ${deg}°: nothing drawn`);
    for (const s of SL) { const px = D.images[s]; let on = 0, lo = 255, hi = 0;
      for (let i = 0; i < px.length; i += 4) if (px[i + 3]) { on++; lo = Math.min(lo, px[i]); hi = Math.max(hi, px[i]); }
      // b = 0 and spherical may be flat; a linear image must show structure
      if (!on || (hi === lo && acq !== 'spherical' && acq !== 's0')) fail(`${cb.name} ${acq} b${b} ${deg}° ${s}: blank or flat slice`); }
    nDraw++;
  }
  pass(`${nDraw} combination x pulse x b x angle states drew strands and three slices`);
  // 4. b = 0 and spherical: identical at every angle with the field off; not all identical with it on
  const NA = IX.angles_deg.length, a180 = D.frameOf(180), N = IX.grid;
  { let nOff = 0, nOn = 0;
    for (const cb of COMBOS) for (const acq of ['spherical', 's0']) for (const b of bsOf(acq)) {
      if (!has(acq, b, cb.name)) continue;
      D.set({ R: cb.R, C: cb.C, F: cb.F, acq, b: b || 1000, deg: 0, diff: false }); const ref = snap(D); let m = 0;
      for (let a = 1; a < NA; a++) { D.set({ deg: a * 360 / NA }); const now = snap(D); for (const s of SL) m = Math.max(m, maxDiff(ref[s], now[s])); }
      if (!cb.F && m) fail(`${cb.name} ${acq} b${b}: field off but the image changes with the angle (max ${m})`);
      if (cb.F && !m) fail(`${cb.name} ${acq} b${b}: field on but the image is identical at every angle`);
      cb.F ? nOn++ : nOff++; }
    pass(`b = 0 and spherical: identical at all ${NA} angles in ${nOff} field-off sets, changing with the angle in ${nOn} field-on sets`); }
  // 5. linear: differ 0 vs 90; with the field off the one-direction encodings repeat at 180 within one quantum
  for (const acq of ['pgse', 'ogse', 'planar']) for (const b of BS) {
    let d90min = Infinity, d180off = 0, d180on = 0, n = 0;
    for (const cb of COMBOS) { if (!has(acq, b, cb.name)) continue; n++;
      D.set({ R: cb.R, C: cb.C, F: cb.F, acq, b, deg: 0, diff: false }); const i0 = snap(D); D.set({ deg: 90 }); const i90 = snap(D);
      d90min = Math.min(d90min, Math.max(...SL.map(s => maxDiff(i0[s], i90[s]))));
      let d180 = 0; for (const s of SL) { const A = D.slice(acq, b, 0, s, cb.name), B = D.slice(acq, b, a180, s, cb.name);
        for (let i = 0; i < A.length; i++) { if ((A[i] === 0) !== (B[i] === 0)) d180 = Infinity; else d180 = Math.max(d180, Math.abs(A[i] - B[i])); } }
      if (cb.F) d180on = Math.max(d180on, d180); else d180off = Math.max(d180off, d180); }
    if (!n) { pass(`${acq} b${b}: absent from this delivery, skipped`); continue; }
    if (!(d90min > 8)) fail(`${acq} b${b}: 0° and 90° look the same in some combination (min over combinations of max pixel diff ${d90min})`);
    // only the one-direction (linear) encodings must repeat at the half turn with the field off; the planar series
    // has period 360° (the lead, 29 Nov 2026), and with the field on B0 turning makes no such promise
    const half = acq !== 'planar';
    if (half && !(d180off <= 1)) fail(`${acq} b${b}: field off, 180° does not repeat 0° (max ${d180off} quanta)`);
    if (d90min > 8 && (!half || d180off <= 1)) pass(`${acq} b${b}: 0° vs 90° pixel diff >= ${d90min} in every combination; 0° vs 180° max ${d180off} quanta field off, ${d180on} field on (not required)`);
  }
  // 6. the difference view: diffusion only against itself is zero; its label; dimming outside the DiSCo mask
  { let nz = 0, cnt = 0;
    for (const acq of ACQ) for (const b of bsOf(acq)) { if (!has(acq, b, IX.reference)) continue;
      for (let a = 0; a < NA; a++) for (const s of SL) { const d = D.diffSlice(acq, b, a, s, IX.reference);
        for (let i = 0; i < d.length; i++) if (d[i] === d[i]) { cnt++; if (d[i] !== 0) nz++; } } }
    nz ? fail(`difference of diffusion only with itself: ${nz} non-zero values`) : pass(`difference of diffusion only with itself: zero on all ${cnt} values`);
    D.set({ R: false, C: false, F: false, acq: 'pgse', b: 1925, deg: 0, diff: true });
    const zero = Object.values(D.images).every(px => { for (let i = 0; i < px.length; i += 4) if (px[i + 3] && !(px[i] === 110 || px[i] === Math.round(110 * 0.4))) return false; return true; });
    zero ? pass('difference view of diffusion only draws the zero colour everywhere') : fail('difference view of diffusion only is not uniformly zero');
    for (const cb of COMBOS) { D.set({ R: cb.R, C: cb.C, F: cb.F }); const lab = D.diffLabel(), k = [cb.R, cb.C, cb.F].filter(Boolean).length;
      if (!lab.startsWith('difference with diffusion only')) fail(`${cb.name}: difference label: ${lab}`);
      if ((k === 1) !== /effect of/.test(lab)) fail(`${cb.name}: "effect of" ${k === 1 ? 'missing' : 'used'} with ${k} effects on: ${lab}`);
      if (!els['#scaleNote'].textContent.startsWith(lab)) fail(`${cb.name}: the difference legend does not carry its label`); }
    pass('difference label says "effect of" exactly when one effect is on');
    D.set({ R: true, C: true, F: true, acq: 'pgse', b: 1925, deg: 0, diff: false });
    if (!/Window S\/M0 0 to \d\.\d\d/.test(els['#scaleNote'].textContent)) fail('the image legend does not state its window: ' + els['#scaleNote'].textContent);
    // dimming: in the stored data, mask-but-not-roi voxels are drawn at 40 %, never hidden
    const roiF = fs.readFileSync(path.join(DATA, IX.roi.file)); let dimmed = 0, hidden = 0, bright = 0;
    D.set({ R: false, C: false, F: false, acq: 's0', deg: 0, diff: false });   // S/M0 = 1 everywhere: full white inside
    SL.forEach((s, k) => { const q = D.slice('s0', 0, 0, s, IX.reference), px = D.images[s];
      for (let r = 0; r < N; r++) for (let c = 0; c < N; c++) { const i = r * N + c, o = 4 * ((N - 1 - r) * N + c);
        if (q[i] === 0) continue; if (!px[o + 3]) hidden++; else if (roiF[k * N * N + i]) bright = Math.max(bright, px[o]); else if (px[o] <= Math.round(255 * 0.4)) dimmed++; else hidden += 1000; } });
    (hidden || !dimmed || bright < 250) ? fail(`dimming: hidden ${hidden}, dimmed ${dimmed}, brightest inside ${bright}`)
      : pass(`dimming: ${dimmed} voxels outside the DiSCo mask drawn at 40 %, none hidden`); }
  // 7. decoded values against the npz files
  let e = 0, worst = null;
  for (const v of check.voxels) { const got = D.value(v.acq, v.b, v.angle_index, v.slice, v.row, v.col, v.combo);
    const want = Math.min(1, Math.max(0, v.value)); const d = Math.abs(got - want); if (!(d <= e)) { e = d; worst = { ...v, got }; } }
  const nCombo = new Set(check.voxels.map(v => v.combo)).size;
  e <= check.tol && check.voxels.length >= 36 && nCombo === 8
    ? pass(`page values vs the npz files: max |diff| ${e.toExponential(2)} on ${check.voxels.length} voxels in ${nCombo} combinations (tol ${check.tol.toExponential(2)})`)
    : fail(`page values differ from the npz files by ${e} on ${check.voxels.length} voxels / ${nCombo} combinations ${JSON.stringify(worst)}`);
  // 8. forbidden strings in the page and its (text) data
  { const FORBID = [/guarantee/i, /T4/, /NVIDIA/i, /\/tmp\//, /kaggle/i];
    const texts = { 'disco.html': html, 'disco.md': md };
    for (const f of fs.readdirSync(DATA)) if (/\.json$/.test(f)) texts[f] = fs.readFileSync(path.join(DATA, f), 'utf8');
    let bad = 0; for (const [f, t] of Object.entries(texts)) for (const re of FORBID) if (re.test(t)) { bad++; fail(`${f} contains ${re}`); }
    if (!bad) pass(`no forbidden string in ${Object.keys(texts).join(', ')}`); }
  // 9. console
  consoleErrors.length ? fail('console: ' + JSON.stringify(consoleErrors)) : pass('no console errors or warnings');
  // 10. a delivery with a setting left out, and a true b off its shell
  const F = await load(j => { j.sets = j.sets.filter(s => !(s.acq === 'ogse' && s.b === 3094));
    j.absent = [...(j.absent || []), { acq: 'ogse', shell: 3094, outside_envelope: { acquisition: 'ogse', b: 3094, figure: 'G 1.2 T/m', limit: 'G_max 0.8 T/m' } }];
    for (const p of j.sets) if (p.acq === 'pgse' && p.b === 3094) p.b_true = 3091.4; return j; });
  const E = F.els, FD = F.window.__disco;
  FD.set({ acq: 'pgse', b: 3094, deg: 0 });
  /b = 3091 s\/mm²/.test(E['#readout'].innerHTML) ? pass('readout prints the true b (3091) for the 3094 shell')
    : fail('readout does not print the true b: ' + E['#readout'].innerHTML);
  E['#acq'].children.find(b => b.dataset.a === 'ogse').fire('click');
  const b3 = E['#bval'].children.find(b => b.dataset.b === '3094');
  if (FD.state.acq !== 'ogse') fail('could not select OGSE in the fixture');
  if (FD.state.b === 3094) fail('OGSE kept the absent b 3094 selected');
  if (!b3.disabled || !b3.innerHTML.includes("beyond this scanner's gradient")) fail('the absent setting is not greyed out with its text');
  b3.fire('click'); if (FD.state.b === 3094) fail('a click on the absent setting selected it');
  if (!E['#bnote'].textContent.includes('G_max 0.8 T/m')) fail('the switch note lacks the limit: ' + E['#bnote'].textContent);
  if (!E['#limits'].textContent.includes("beyond this scanner's gradient")) fail('the limits panel does not name the absent setting');
  E['#acq'].children.find(b => b.dataset.a === 'pgse').fire('click');
  if (b3.disabled) fail('b 3094 stays greyed out for PGSE');
  F.consoleErrors.length ? fail('fixture console: ' + JSON.stringify(F.consoleErrors)) : null;
  pass(`absent-setting fixture: OGSE b 3094 greyed out, fell back to b ${FD.state.b} for OGSE, limits panel names it`);
  console.log(failures.length ? `${failures.length} FAILURE(S)` : 'all checks pass');
  process.exit(failures.length);
})();
