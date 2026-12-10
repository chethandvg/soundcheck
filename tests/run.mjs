// Opens index.html in every engine that is installed, runs the whole probe headless, and saves what
// each engine reports in results/<engine>.txt and .json. Prints one PASS/FAIL line per check and
// saves them in results/summary.txt. Exit code 1 if any check failed.
import fs from 'node:fs/promises';
import path from 'node:path';
import { ENGINES, ORIGIN, PAGE, ROOT, freeGB, launch, openPage, serve } from './lib.mjs';

await fs.mkdir(path.join(ROOT, 'results'), { recursive: true });

const only = process.argv[2] ? process.argv[2].split(',') : null;
const lines = [];
let failed = 0;
const say = (t) => { console.log(t); lines.push(t); };
const expect = (engine, name, ok, detail = '') => {
  if (!ok) failed++;
  say(`${ok ? 'PASS' : 'FAIL'} ${engine}: ${name}${detail ? ` (${detail})` : ''}`);
};
const row = (rows, group, key) => (rows.find((r) => r.group === group && r.key === key) || {}).value;

async function runEngine(engine, browser) {
  const name = engine.name;
  const isChromium = engine.type.name() === 'chromium';
  const { context, page } = await openPage(browser, isChromium ? ['clipboard-read', 'clipboard-write'] : []);
  const errors = [];
  const outside = [];
  page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()); });
  page.on('pageerror', (e) => errors.push(`uncaught: ${e.message}`));
  page.on('request', (r) => { const u = r.url(); if (!u.startsWith(ORIGIN) && !/^(data|blob):/.test(u)) outside.push(u); });

  await page.goto(PAGE);
  await page.selectOption('#listen', 'phone or laptop speaker');
  await page.click('#start');
  const finished = await page.waitForFunction(() => window.__probe.state.done, null, { timeout: 120000 })
    .then(() => true, () => false);
  expect(name, 'the probe ran to its end', finished);

  await page.click('[data-tone="playback"]');
  await page.click('[data-heard="playback"][data-v="yes"]');
  await page.click('[data-tone="ambient"]');

  // The tap analysis on made-up taps whose answer is known: 15 taps 80 ms late with small
  // jitter (median jitter 0), one click missed, one double tap and one stray tap ignored.
  const unit = await page.evaluate(() => {
    const I = window.__probe.TAP.interval;
    const clicks = Array.from({ length: 16 }, (_, i) => 10 + i * I);
    const jitter = [4, -6, 2, -3, 5, -1, 0, -4, 3, -2, 6, -5, 1, -2, 4].map((j) => j / 1000);
    const taps = clicks.slice(0, 15).map((c, i) => c + 0.08 + jitter[i]);
    taps.splice(4, 0, taps[3] + 0.01);
    taps.push(50);
    return window.__probe.analyseTaps(clicks, taps);
  });
  expect(name, 'tap analysis on known taps: 15 matched, median 80 ms',
    unit && unit.n === 15 && Math.abs(unit.median - 0.08) < 1e-9 && unit.flag === '', unit ? `n ${unit.n}, median ${(unit.median * 1000).toFixed(3)} ms` : 'no result');

  // Taps at a fixed delay after each of 16 clicks. Inside the range the test reads, the median is
  // the delay itself, with no flag (a negative one is flagged "negative"); past its upper end a
  // number is never given without a flag (the old nearest-click match gave -370 ms for 380 ms).
  const sweep = await page.evaluate(() => {
    const p = window.__probe;
    const clicks = Array.from({ length: 16 }, (_, i) => 10 + i * p.TAP.interval);
    return [-0.15, -0.05, 0.05, 0.25, 0.38, 0.45, 0.55, 0.65, 0.75, 0.85, 0.95].map((d) => {
      const r = p.analyseTaps(clicks, clicks.map((c) => c + d));
      return { d, n: r.n, median: r.median, flag: r.flag, range: r.range };
    });
  });
  const bad = sweep.filter(({ d, n, median, flag, range }) => (d >= range[0] && d <= range[1]
    ? n !== 16 || Math.abs(median - d) > 1e-9 || flag !== (d < 0 ? 'negative' : '')
    : flag === ''));
  expect(name, 'tap analysis at fixed delays from -150 to +950 ms: right number in range, a flag outside', bad.length === 0,
    sweep.map((r) => `${Math.round(r.d * 1000)}: ${(r.median * 1000).toFixed(0)}${r.flag ? ` ${r.flag}` : ''}`).join(', '));

  // The whole tap path with synthetic taps sent 50 ms after each click is due (no human, and no
  // real output device in a headless browser: this checks the code path, not a delay).
  const tap = await page.evaluate(async () => {
    const p = window.__probe;
    p.startTapTest();
    const run = p.tapRun;
    if (!run) return { noAudio: true };
    const pad = document.querySelector('#pad');
    for (const c of run.clicks) {
      setTimeout(() => pad.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true })), (c - p.ctx.currentTime) * 1000 + 50);
    }
    while (p.tapRun) await new Promise((r) => setTimeout(r, 100));
    return p.state.tapResult;
  });
  if (tap && tap.noAudio) say(`NOTE ${name}: no AudioContext, so the tap test cannot run here`);
  else {
    expect(name, 'tap test path with 16 synthetic taps', !!tap && tap.raw.n === 16 && tap.raw.flag === '',
      tap ? `matched ${tap.raw.n}, median ${(tap.raw.median * 1000).toFixed(1)} ms, SD ${(tap.raw.sd * 1000).toFixed(1)} ms` : 'no result');
    const labelled = await page.evaluate(() => window.__probe.rows.some((r) => r.group === 'Tap test' &&
      r.key === 'run 1 (phone or laptop speaker): delay from your taps (median)'));
    expect(name, 'the tap run keeps its own rows, named by run and output', labelled);
  }

  // What you listen with: the choice at the start is kept, the two lists are one choice, a later
  // change is logged, and the copied text names the page and the choice in its header.
  await page.selectOption('#tapOut', 'Bluetooth headphones');
  const listen = await page.evaluate(() => {
    const p = window.__probe;
    const text = p.resultsText();
    return {
      atStart: (p.rows.find((r) => r.group === 'Probe' && r.key === 'listening with (at the start)') || {}).value,
      top: document.querySelector('#listen').value,
      logged: p.rows.some((r) => r.group === 'Events' && r.value === 'listening with: Bluetooth headphones'),
      header: /^Page: http/m.test(text) && /^Listening with: Bluetooth headphones$/m.test(text),
    };
  });
  expect(name, 'what you listen with: kept from the start, one choice in both lists, a change logged, named in the header',
    listen.atStart === 'phone or laptop speaker' && listen.top === 'Bluetooth headphones' && listen.logged && listen.header,
    JSON.stringify(listen));

  // Your own files: a picked file is decoded on the device and only its ending, type and size are
  // kept. Here a WAV clip and a video clip stand in for the person's files.
  await page.setInputFiles('#ownFile', [path.join(ROOT, 'clips', 'tone.wav'), path.join(ROOT, 'clips', 'video-chrome.mp4')]);
  const own = await page.waitForFunction(() => {
    const p = window.__probe;
    const rows = p.rows.filter((r) => r.group === 'Your own files');
    return (rows.length >= 2 || rows.some((r) => r.key === 'decodeAudioData')) && { rows, text: p.resultsText() };
  }, null, { timeout: 30000 }).then((h) => h.jsonValue(), () => null);
  if (own && own.rows.some((r) => r.key === 'decodeAudioData')) say(`NOTE ${name}: no AudioContext, so your own files cannot be decoded here`);
  else {
    const wavRow = own && own.rows.find((r) => r.key.startsWith('file 1 (.wav'));
    const videoRow = own && own.rows.find((r) => r.key.startsWith('file 2 (.mp4'));
    expect(name, 'your own files: a WAV is decoded on the device, a video gets its own row, no file name kept',
      !!wavRow && /^yes/.test(wavRow.value) && !!videoRow && !/tone\.wav|video-chrome/.test(own.text),
      own ? own.rows.map((r) => `${r.key}: ${r.value.slice(0, 60)}`).join(' | ') : 'no rows');
  }

  await page.click('#memtest');
  const memDone = await page.waitForFunction(() => window.__probe.state.memDone, null, { timeout: 90000 }).then(() => true, () => false);
  expect(name, 'memory test finished', memDone);

  await page.click('#midi');
  await page.waitForFunction(() => window.__probe.rows.some((r) => r.group === 'MIDI' && r.key === 'devices'), null, { timeout: 30000 }).catch(() => {});

  await page.click('#copy');
  if (isChromium) {
    const same = await page.evaluate(async () => {
      // Windows hands clipboard text back with CR LF line ends.
      const strip = (t) => t.replace(/\r\n/g, '\n').replace(/^Copied: .*$/m, '');
      return strip(await navigator.clipboard.readText()) === strip(window.__probe.resultsText());
    });
    expect(name, 'Copy puts the results text on the clipboard', same);
  }

  // Leaving the page and coming back with the sound stopped, simulated (a second tab does not hide
  // a page in these headless engines): the page should log both and offer to start the sound again.
  const back = await page.evaluate(async () => {
    const p = window.__probe;
    if (!p.ctx) return null;
    const show = (v) => {
      Object.defineProperty(document, 'visibilityState', { value: v, configurable: true });
      document.dispatchEvent(new Event('visibilitychange'));
    };
    show('hidden');
    await p.ctx.suspend();
    show('visible');
    await new Promise((r) => setTimeout(r, 900));
    return !document.querySelector('#resume').hidden;
  });
  if (back === null) say(`NOTE ${name}: no AudioContext, so the coming-back check cannot run here`);
  else {
    expect(name, 'coming back with the sound stopped shows the start-again button (simulated)', back);
    await page.click('#resume');
    await page.waitForTimeout(600);
    const events = await page.evaluate(() => window.__probe.rows.filter((r) => r.group === 'Events').map((r) => r.value));
    expect(name, 'the start-again button starts the sound', events.some((v) => v === 'started again by a tap: audio running'), events.join(' | '));
  }

  const rows = await page.evaluate(() => window.__probe.rows.map(({ group, key, value }) => ({ group, key, value })));
  const text = await page.evaluate(() => window.__probe.resultsText());
  expect(name, 'nothing was requested from outside the page', outside.length === 0, outside.slice(0, 3).join(', '));
  expect(name, 'no uncaught errors', !errors.some((e) => e.startsWith('uncaught')), errors.filter((e) => e.startsWith('uncaught')).join(' | '));
  if (row(rows, 'Audio', 'AudioContext') === 'missing') say(`NOTE ${name}: no AudioContext, so no format could be decoded`);
  else expect(name, 'WAV is read by decodeAudioData', /^yes/.test(row(rows, 'Formats (decodeAudioData)', 'WAV (PCM 16-bit, 44.1 kHz)') || ''));
  const rms = row(rows, 'AudioWorklet and WebAssembly', 'wasm tone, RMS of the first 100 blocks');
  if (rms && /^\d/.test(rms)) {
    const v = parseFloat(rms);
    expect(name, 'wasm tone in the worklet has the expected level', Math.abs(v - 0.3536) < 0.005, `RMS ${v}`);
  } else say(`NOTE ${name}: the wasm tone did not run in the worklet: ${rms}`);

  let layout = null;
  if (name === 'chromium') {
    layout = {};
    for (const width of [320, 375, 1280]) {
      await page.setViewportSize({ width, height: 800 });
      layout[width] = await page.evaluate(() => [document.documentElement.scrollWidth, document.documentElement.clientWidth]);
      expect(name, `no sideways scrolling at ${width} px`, layout[width][0] <= layout[width][1], `scrollWidth ${layout[width][0]}, clientWidth ${layout[width][1]}`);
    }
    await page.setViewportSize({ width: 375, height: 800 });
    await page.screenshot({ path: path.join(ROOT, 'results', 'chromium-375.png'), fullPage: true });
    await page.emulateMedia({ colorScheme: 'dark' });
    await page.evaluate(() => window.scrollTo(0, 0));
    await page.screenshot({ path: path.join(ROOT, 'results', 'chromium-375-dark-top.png') });
  }

  if (name === 'chromium') await sessionCheck(browser);

  const version = browser.version();
  await fs.writeFile(path.join(ROOT, 'results', `${name}.txt`), `${engine.label} ${version}, headless, run ${new Date().toISOString()}\n${text}`);
  await fs.writeFile(path.join(ROOT, 'results', `${name}.json`), JSON.stringify({ engine: engine.label, version, rows, unit, tap, layout, consoleErrors: errors, outsideRequests: outside }, null, 2));
  await context.close();
  return { version, errors };
}

// No engine here has navigator.audioSession, so a stand-in is put in for this check only (in its
// own context, so it never reaches the saved results). After the ambient tone, the page must go
// back to "playback": by itself after the tone, on the tap test's start, and on the start-again
// button. Whether Safari applies a change of type while sound is running is not checked here.
function fakeAudioSession() {
  let type = 'auto';
  const s = new EventTarget();
  Object.defineProperties(s, { type: { get: () => type, set: (v) => { type = String(v); } }, state: { get: () => 'active' } });
  Object.defineProperty(navigator, 'audioSession', { value: s, configurable: true });
}
async function sessionCheck(browser) {
  const { context, page } = await openPage(browser, [], [fakeAudioSession]);
  try {
    const type = () => page.evaluate(() => navigator.audioSession.type);
    await page.goto(PAGE);
    await page.click('#start');
    await page.waitForFunction(() => window.__probe.state.done, null, { timeout: 120000 });
    const notSaid = await page.evaluate(() => (window.__probe.rows.find((r) => r.group === 'Probe' && r.key === 'listening with (at the start)') || {}).value);
    expect('chromium', 'nothing chosen at the top is kept as "not said"', notSaid === 'not said', notSaid);
    const seen = { probe: await type() };
    await page.click('[data-tone="ambient"]');
    seen.ambientTone = await type();
    await page.waitForTimeout(1300);
    seen.afterTone = await type();
    await page.click('[data-tone="ambient"]');
    await page.click('#tapStart');
    seen.tapStart = await type();
    await page.evaluate(async () => {
      navigator.audioSession.type = 'ambient';
      await window.__probe.ctx.suspend();
      document.querySelector('#resume').hidden = false;
    });
    await page.click('#resume');
    seen.resume = await type();
    const want = { probe: 'playback', ambientTone: 'ambient', afterTone: 'playback', tapStart: 'playback', resume: 'playback' };
    expect('chromium', 'audio session (stand-in): back to "playback" after the ambient tone, on the tap test and on start-again',
      Object.keys(want).every((k) => seen[k] === want[k]), Object.entries(seen).map(([k, v]) => `${k} ${v}`).join(', '));
  } finally {
    await context.close();
  }
}

const server = await serve();
try {
  for (const engine of ENGINES) {
    if (only && !only.includes(engine.name)) continue;
    say(`-- ${engine.label}: free memory ${freeGB().toFixed(1)} GB`);
    const { browser, reason } = await launch(engine);
    if (!browser) { say(`SKIP ${engine.name}: not available (${reason})`); continue; }
    try {
      const { version, errors } = await runEngine(engine, browser);
      say(`   version ${version}; console errors: ${errors.length}${errors.length ? ` (first: ${errors[0].slice(0, 160)})` : ''}`);
    } catch (e) {
      expect(engine.name, 'run without a crash', false, String(e.message || e).split('\n')[0]);
    } finally {
      await browser.close();
    }
  }
} finally {
  server.close();
}
say(failed ? `${failed} check(s) FAILED` : 'all checks passed');
await fs.writeFile(path.join(ROOT, 'results', 'summary.txt'), `${lines.join('\n')}\n`);
process.exit(failed ? 1 : 0);
