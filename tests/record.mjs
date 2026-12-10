// Makes the Opus clips, an AAC-in-MP4 clip where Chrome offers it, and two short videos with
// sound, with the browsers' own MediaRecorder, through the probe page's own recordTone. Run once;
// then python tools/build.py. `node tests/record.mjs video` makes only the files whose names
// start with "video".
import fs from 'node:fs/promises';
import path from 'node:path';
import { ENGINES, PAGE, ROOT, launch, openPage, serve } from './lib.mjs';

const JOBS = [
  { engine: 'chromium', mime: 'audio/webm;codecs=opus', file: 'opus-chromium.webm' },
  { engine: 'firefox', mime: 'audio/ogg;codecs=opus', file: 'opus-firefox.ogg' },
  { engine: 'chrome', mime: 'audio/mp4;codecs=mp4a.40.2', file: 'aac-chrome.mp4' },
  { engine: 'chromium', mime: 'video/webm;codecs=vp8,opus', file: 'video-chromium.webm', video: true },
  { engine: 'chrome', mime: 'video/mp4;codecs=avc1,mp4a.40.2', file: 'video-chrome.mp4', video: true },
];
const only = process.argv[2];

const server = await serve();
try {
  for (const job of JOBS) {
    if (only && !job.file.startsWith(only)) continue;
    const engine = ENGINES.find((e) => e.name === job.engine);
    const { browser, reason } = await launch(engine);
    if (!browser) { console.log(`${job.file}: ${engine.name} not available (${reason})`); continue; }
    try {
      const { page } = await openPage(browser);
      await page.goto(PAGE);
      await page.click('[data-tone="playback"]'); // creates the AudioContext inside a click
      const got = await page.evaluate(async ({ mime, video }) => {
        if (!window.MediaRecorder || !MediaRecorder.isTypeSupported(mime)) return null;
        const p = window.__probe;
        await new Promise((r) => setTimeout(r, 300));
        const r = await p.recordTone(0.6, mime, video);
        return { mime: r.mime, b64: p.bytesB64(r.bytes), state: p.ctx.state };
      }, { mime: job.mime, video: !!job.video });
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
