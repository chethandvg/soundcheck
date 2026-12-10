// Makes the Opus clips (and an AAC-in-MP4 clip where Chrome offers it) with the browsers' own
// MediaRecorder, through the probe page's own recordTone. Run once; then python tools/build.py.
import fs from 'node:fs/promises';
import path from 'node:path';
import { ENGINES, PAGE, ROOT, launch, openPage, serve } from './lib.mjs';

const JOBS = [
  { engine: 'chromium', mime: 'audio/webm;codecs=opus', file: 'opus-chromium.webm' },
  { engine: 'firefox', mime: 'audio/ogg;codecs=opus', file: 'opus-firefox.ogg' },
  { engine: 'chrome', mime: 'audio/mp4;codecs=mp4a.40.2', file: 'aac-chrome.mp4' },
];

const server = await serve();
try {
  for (const job of JOBS) {
    const engine = ENGINES.find((e) => e.name === job.engine);
    const { browser, reason } = await launch(engine);
    if (!browser) { console.log(`${job.file}: ${engine.name} not available (${reason})`); continue; }
    try {
      const { page } = await openPage(browser);
      await page.goto(PAGE);
      await page.click('[data-tone="playback"]'); // creates the AudioContext inside a click
      const got = await page.evaluate(async (mime) => {
        if (!window.MediaRecorder || !MediaRecorder.isTypeSupported(mime)) return null;
        const p = window.__probe;
        await new Promise((r) => setTimeout(r, 300));
        const r = await p.recordTone(0.6, mime);
        return { mime: r.mime, b64: p.bytesB64(r.bytes), state: p.ctx.state };
      }, job.mime);
      if (!got) { console.log(`${job.file}: ${engine.name} cannot record ${job.mime}`); continue; }
      const bytes = Buffer.from(got.b64, 'base64');
      await fs.writeFile(path.join(ROOT, 'clips', job.file), bytes);
      console.log(`${job.file}: ${bytes.length} bytes, ${got.mime}, audio ${got.state} (${engine.label} ${browser.version()})`);
    } finally {
      await browser.close();
    }
  }
} finally {
  server.close();
}
