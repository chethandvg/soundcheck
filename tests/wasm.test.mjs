// Checks the built WebAssembly oscillator in node: no imports, the four exports, and a 440 Hz sine
// of amplitude 0.5 at 48 kHz that stays close to Math.sin and has the expected level.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const bytes = fs.readFileSync(path.join(root, 'wasm/target/wasm32-unknown-unknown/release/probe_tone.wasm'));
const mod = new WebAssembly.Module(bytes);
assert.deepEqual(WebAssembly.Module.imports(mod), []);
assert.deepEqual(WebAssembly.Module.exports(mod).map((e) => e.name).sort(), ['buf_ptr', 'memory', 'render', 'start']);
const e = new WebAssembly.Instance(mod, {}).exports;
const w = (2 * Math.PI * 440) / 48000;
e.start(Math.cos(w), Math.sin(w), 0.5);
let ss = 0;
let n = 0;
let worst = 0;
for (let b = 0; b < 100; b++) {
  assert.equal(e.render(128), 128);
  const v = new Float32Array(e.memory.buffer, e.buf_ptr(), 128);
  for (const x of v) {
    ss += x * x;
    worst = Math.max(worst, Math.abs(x - 0.5 * Math.sin(w * n)));
    n++;
  }
}
assert.equal(e.render(500), 128, 'render clamps to one block');
const rms = Math.sqrt(ss / n);
assert.ok(Math.abs(rms - 0.5 / Math.SQRT2) < 0.001, `RMS ${rms}`);
assert.ok(worst < 0.005, `largest difference from Math.sin ${worst}`);
console.log(`wasm ${bytes.length} bytes; RMS ${rms.toFixed(5)} over ${n} samples (0.5/sqrt(2) = ${(0.5 / Math.SQRT2).toFixed(5)}); largest difference from Math.sin ${worst.toExponential(2)}`);
