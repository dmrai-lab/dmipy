#!/usr/bin/env node
// Run the DiSCo virtual-scanner page's script headlessly against its generated data (docs/studio/disco_data/):
// it loads without a console error; every pulse x b-value draws its strands and its three slices at several angles;
// the spherical b-tensor's images are identical at every angle; a linear acquisition's images differ between 0 and
// 90 degrees, the linear ones repeat at 180 within one quantisation step (planar: period 360); and the page's decoded values match voxels read
// straight from frames.npz by tools/gen_disco_viewer.py (check.json), to half a quantisation step. A second run
// fakes a delivery that leaves one setting out (an OGSE beyond the scanner's gradient, listed under
// outside_envelope) and gives one class a true b off its shell: the switch greys the setting out, the limits panel
// names it, and the readout prints the true b.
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
  mk('#acq', 'a', ['pgse', 'ogse', 'planar', 'spherical']);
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
const ACQ = ['pgse', 'ogse', 'planar', 'spherical'], BS = [1000, 1925, 3094], SL = ['axial', 'xz', 'yz'];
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
  has = (acq, b) => IX.sets.some(s => s.acq === acq && s.b === b);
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
                   'https://huggingface.co/spaces/rfick/disco-replay', 'STAND-IN DATA — not DiSCo; layout test only'])
    if (!html.includes(s)) fail('the page lacks: ' + s);
  if (/guarantee/i.test(html)) fail('the page uses the word "guaranteed"');
  pass(`loaded: ${IX.sets.length} sets x ${IX.angles_deg.length} angles, ${IX.strands.n} strands, stand_in=${IX.stand_in}`);
  // 2. the buttons switch the state
  for (const b of els['#acq'].children) { b.fire('click'); if (D.state.acq !== b.dataset.a) fail('pulse button ' + b.dataset.a); }
  for (const b of els['#bval'].children) { b.fire('click'); if (D.state.b !== Number(b.dataset.b)) fail('b button ' + b.dataset.b); }
  els['#ang'].fire('input', { target: Object.assign(els['#ang'], { value: '40' }) });
  if (D.state.deg !== 40 || D.state.playing) fail('the angle slider');
  // 3. every pulse x b at several angles draws strands and three non-empty slices
  let nDraw = 0;
  for (const acq of ACQ) for (const b of BS) for (const deg of [0, 30, 90, 180, 270, 355]) {
    if (!has(acq, b)) continue;
    const before = D.drawOps(); D.set({ acq, b, deg, playing: false });
    if (D.drawOps() - before < 4) fail(`${acq} b${b} ${deg}°: nothing drawn`);
    for (const s of SL) { const px = D.images[s]; let on = 0, lo = 255, hi = 0;
      for (let i = 0; i < px.length; i += 4) if (px[i + 3]) { on++; lo = Math.min(lo, px[i]); hi = Math.max(hi, px[i]); }
      // a spherical image may be flat (the stand-in's is); a linear one must show structure
      if (!on || (hi === lo && acq !== 'spherical')) fail(`${acq} b${b} ${deg}° ${s}: blank or flat slice`); }
    nDraw++;
  }
  pass(`${nDraw} pulse x b x angle states drew strands and three slices`);
  // 4. spherical: identical at every angle
  for (const b of BS.filter(b => has('spherical', b))) { D.set({ acq: 'spherical', b, deg: 0 }); const ref = snap(D); let m = 0;
    for (const deg of [10, 90, 180, 250]) { D.set({ deg }); const now = snap(D); for (const s of SL) m = Math.max(m, maxDiff(ref[s], now[s])); }
    m ? fail(`spherical b${b}: the images change with the angle (max ${m})`) : pass(`spherical b${b}: identical at 0, 10, 90, 180, 250°`); }
  // 5. linear: differ 0 vs 90, repeat at 180 within one quantum
  const NA = IX.angles_deg.length, a90 = D.frameOf(90), a180 = D.frameOf(180), N = IX.grid;
  for (const acq of ['pgse', 'ogse', 'planar']) for (const b of BS) {
    if (!has(acq, b)) { pass(`${acq} b${b}: absent from this delivery, skipped`); continue; }
    D.set({ acq, b, deg: 0 }); const i0 = snap(D); D.set({ deg: 90 }); const i90 = snap(D);
    const d90 = Math.max(...SL.map(s => maxDiff(i0[s], i90[s])));
    let d180 = 0; for (const s of SL) { const A = D.slice(acq, b, 0, s), B = D.slice(acq, b, a180, s);
      for (let i = 0; i < A.length; i++) { if ((A[i] === 0) !== (B[i] === 0)) d180 = Infinity; else d180 = Math.max(d180, Math.abs(A[i] - B[i])); } }
    if (!(d90 > 8)) fail(`${acq} b${b}: 0° and 90° look the same (max pixel diff ${d90})`);
    // only the one-direction (linear) encodings must repeat at the half turn; the planar series has period 360°
    // in the real frames (the lead, 29 Nov 2026), so it is not held to it, and no frame is ever mirrored or reused
    const half = acq !== 'planar';
    if (half && !(d180 <= 1)) fail(`${acq} b${b}: 180° does not repeat 0° (max ${d180} quanta)`);
    if (d90 > 8 && (!half || d180 <= 1)) pass(`${acq} b${b}: 0° vs 90° max pixel diff ${d90}; 0° vs 180° max ${d180} quantum`);
  }
  // 6. decoded values against the npz
  let e = 0, worst = null;
  for (const v of check.voxels) { const got = D.value(v.acq, v.b, v.angle_index, v.slice, v.row, v.col);
    const want = Math.min(1, Math.max(0, v.value)); const d = Math.abs(got - want); if (!(d <= e)) { e = d; worst = { ...v, got }; } }
  e <= check.tol ? pass(`page values vs frames.npz: max |diff| ${e.toExponential(2)} on ${check.voxels.length} voxels (tol ${check.tol.toExponential(2)})`)
                 : fail(`page values differ from frames.npz by ${e} ${JSON.stringify(worst)}`);
  // 7. console
  consoleErrors.length ? fail('console: ' + JSON.stringify(consoleErrors)) : pass('no console errors or warnings');
  // 8. a delivery with a setting left out, and a true b off its shell
  const F = await load(j => { j.sets = j.sets.filter(s => !(s.acq === 'ogse' && s.b === 3094));
    j.absent = [...(j.absent || []), { acq: 'ogse', shell: 3094, outside_envelope: { acquisition: 'ogse', b: 3094, figure: 'G 1.2 T/m', limit: 'G_max 0.8 T/m' } }];
    const p = j.sets.find(s => s.acq === 'pgse' && s.b === 3094); p.b_true = 3091; return j; });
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
