#!/usr/bin/env node
// Run the live Figure 3 page's script headlessly against its generated data (docs/studio/fig3_data.json): it loads
// without a console error; every stored read is drawn where the data puts it; the readout at each stored b equals the
// stored read to 3 decimals and names that b; with the dial at 0 every scan reads 1; play advances the dial and a
// touch stops it; the waveforms grow with the dial; forbidden words never appear in the page or its data.
//
// Run: node tools/check_fig3_live.js     (exit status = failures)
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const STUDIO = path.resolve(__dirname, '..', 'docs', 'studio');
const html = fs.readFileSync(path.join(STUDIO, 'fig3.html'), 'utf8');
const dataTxt = fs.readFileSync(path.join(STUDIO, 'fig3_data.json'), 'utf8');
const D = JSON.parse(dataTxt);
const script = html.slice(html.indexOf('<script>') + 8, html.lastIndexOf('</script>'));
let fails = 0;
const ok = (c, msg) => { console.log((c ? 'pass ' : 'FAIL ') + msg); if (!c) fails++; };

class El {
  constructor(id, tag) { this.id = id; this.tag = tag; this.attrs = {}; this.handlers = {}; this.textContent = ''; this.value = '0'; this.parentNode = null;
    this.classList = { add() {}, remove() {}, toggle() {} }; }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  getAttribute(k) { return this.attrs[k]; }
  addEventListener(ev, f) { (this.handlers[ev] ??= []).push(f); }
  fire(ev, e = {}) { for (const f of this.handlers[ev] || []) f({ target: this, pointerId: 1, ...e }); }
  getBoundingClientRect() { return { left: 0, top: 0, width: 420, height: 212 }; }
  set innerHTML(s) { this._html = s;
    for (const m of s.matchAll(/<(\w+) id="([^"]+)"([^>]*)>/g)) { const e = new El(m[2], m[1]);
      for (const a of m[3].matchAll(/([\w-]+)="([^"]*)"/g)) e.attrs[a[1]] = a[2];
      els[m[2]] = e; } }
  get innerHTML() { return this._html || ''; }
}
const els = { fig: new El('fig', 'svg'), dial: new El('dial', 'input'), what: new El('what', 'p') };
let rafQ = [], now = 0;
const consoleErrors = [];
const ctx = {
  document: { getElementById: id => els[id] || null, body: new El('body', 'body') },
  location: { search: '' }, URLSearchParams,
  window: {}, console: { log() {}, error: (...a) => consoleErrors.push(a), warn: (...a) => consoleErrors.push(a) },
  requestAnimationFrame: f => rafQ.push(f),
  fetch: async () => ({ json: async () => JSON.parse(dataTxt) }),
  Math, Number, String, JSON, Promise,
};
vm.createContext(ctx);
vm.runInContext(script, ctx);
const tick = ms => { now += ms; const q = rafQ; rafQ = []; q.forEach(f => f(now)); };

setImmediate(() => {
  const F = ctx.window.__fig3;
  ok(!!F && consoleErrors.length === 0, 'page loads without a console error' + (consoleErrors.length ? ': ' + JSON.stringify(consoleErrors) : ''));
  if (!F) process.exit(1);
  ok(F.S.playing === true, 'with no IntersectionObserver the dial plays on load');
  const b0 = F.S.b; tick(16); tick(500);
  ok(F.S.b > b0, `play advances the dial (b ${b0} -> ${Math.round(F.S.b / 1e6)} s/mm2)`);
  els.fig.fire('pointerdown', { target: els.plot, clientX: 200 });
  ok(F.S.playing === false, 'a touch on the plot stops play');
  const x0 = 46, x1 = 308, yT = 74, yB = 190, fxb = b => x0 + b / 3e9 * (x1 - x0), fys = S => yB - S * (yB - yT);
  let drawn = 0, total = 0, placed = true;
  for (const n of ['pulsed', 'oscillating', 'spherical']) {
    const s = D.scans[n];
    s.b_s_per_m2.forEach((b, k) => { total++; const c = els[`c-${n}-${k}`]; if (c) drawn++;
      if (!c || Math.abs(+c.attrs.cx - fxb(b)) > 0.06 || Math.abs(+c.attrs.cy - fys(s.replay[k])) > 0.06) placed = false; });
  }
  ok(drawn === total && total === 21, `every stored read is drawn (${drawn} of ${total})`);
  ok(placed, 'every stored read sits at its stored b and value');
  let match = true, bad = '';
  for (const n of ['pulsed', 'oscillating', 'spherical']) {
    const s = D.scans[n];
    s.b_s_per_m2.forEach((b, k) => { F.setB(b); const r = els[`r-${n}`];
      if (r.attrs['data-read'] !== s.replay[k].toFixed(3) || r.attrs['data-b'] !== String(Math.round(b / 1e6)) ||
          r.textContent !== (100 * s.replay[k]).toFixed(1) + ' % left' || els[`rb-${n}`].textContent !== `read at b = ${Math.round(b / 1e6)}`) { match = false; bad = `${n} ${k}: ${r.textContent}`; } });
  }
  ok(match, 'the readout at each stored b is that stored read, to 3 decimals, with its b' + (bad ? ' (' + bad + ')' : ''));
  F.setB(0);
  ok(['pulsed', 'oscillating', 'spherical'].every(n => els[`r-${n}`].attrs['data-read'] === '1.000'), 'with the dial at 0 every scan reads 1');
  ok(['pulsed', 'oscillating', 'spherical'].every(n => [0, 1, 2].every(a => (els[`w-${n}-${a}`].attrs.points || '').split(' ').filter(Boolean).every(q => Math.abs(+q.split(',')[1] - 39) < 0.06))),
     'with the dial at 0 every waveform is flat');
  const amp = () => { const p = els['w-pulsed-0'].attrs.points.split(' ').map(q => Math.abs(+q.split(',')[1] - 39)); return Math.max(...p); };
  F.setB(750e6); const a1 = amp(); F.setB(3e9); const a2 = amp();
  ok(Math.abs(a2 / a1 - 2) < 0.05, `the pulsed waveform grows as the square root of b (x${(a2 / a1).toFixed(3)} from b 750 to 3000)`);
  const lit = n => D.scans[n].b_s_per_m2.filter((_, k) => els[`c-${n}-${k}`].attrs.fill !== '#e8e1cf').length;
  F.setB(1200e6); ok(lit('pulsed') === 3 && lit('oscillating') === 3, 'stored reads light up once the dial passes them');
  const blob = (html + dataTxt).toLowerCase();
  // The escaped pattern matches a provider name kept out of published text.
  const forb = ['guarantee', 't4', 'nvidia', '/tmp/', '\x6b\x61\x67\x67\x6c\x65', '/home/'].filter(w => w === 't4' ? /\bt4\b/.test(blob) : blob.includes(w));
  ok(forb.length === 0, 'no forbidden word in the page or its data' + (forb.length ? ': ' + forb : ''));
  ok(!/live replay|simulated in your browser(?!.*nothing)/i.test(html.replace(/nothing is simulated in the browser/i, '')), 'the page never calls itself a live replay');
  console.log(fails ? `${fails} check(s) FAILED` : 'all checks pass');
  process.exit(fails);
});
