# Soundcheck

What can your phone, tablet or computer do with sound in a browser? Open the page, tap once, and
it tells you.

**Open it: <https://chethandvg.github.io/soundcheck/>**

It is the device test for a DJ app for the browser that is being built as part of
[Frequencies of Life](https://chethandvg.github.io/frequencies-of-life/). Its answers decide which
devices the app supports, and how.

## What it checks

- **Device:** browser, screen, touch, processor threads, memory hints, and whether the page is a
  secure context.
- **Audio:** sample rate, block length, and the delays the browser reports (`baseLatency`,
  `outputLatency`).
- **Outputs:** whether the browser lets a page choose the output device. It checks only that the
  methods exist; it does not call them.
- **Audio session (iPhone):** whether the page can ask for the "playback" kind of sound, which
  plays with the silent switch on.
- **AudioWorklet and WebAssembly:** whether a small WebAssembly oscillator runs on the audio
  thread and gives the expected level.
- **Formats:** which of nine short clips `decodeAudioData` reads: WAV, AIFF, FLAC, MP3, AAC,
  Ogg Vorbis, Ogg Opus, WebM Opus and AAC in MP4.
- **Recording:** which types `MediaRecorder` offers, and whether a recording reads back.
- **Storage:** IndexedDB, the storage estimate, `persist()`, and the private file store (OPFS),
  from the page and from a worker.
- **MIDI and wake lock:** whether Web MIDI is there. An optional button lists connected
  controllers.
- **Memory test (optional):** how many 5-minute tracks fit in memory.
- **Tap test:** tap along with 16 clicks. The median says how late the sound reaches you, your own
  timing habit included. Run it once with a speaker or wired headphones and once with Bluetooth:
  the difference is the extra delay of Bluetooth.
- **Silent switch (iPhone):** play two tones with silent mode on and mark which one you heard.

## Your results stay with you

The page loads nothing from the internet and sends nothing anywhere. Its Content Security Policy
allows no outside address, and the checks below confirm that no request leaves the page. The
results stay on the screen until you press **Copy results** (or **Share results**).

What you copy holds your browser's user agent, screen size and language, the device model where
the browser gives it, what you said you listen with, and the names of any MIDI devices you chose
to list. Read it before you send
it to anyone.

The page needs https, because AudioWorklet works only in a secure context. GitHub Pages gives it.

## How to use it

1. Open the page with headphones or a speaker ready. On an iPhone, use Safari.
2. Choose what you are listening with. A page cannot see which device plays its sound, so it asks;
   the choice goes into the results, and a later change is noted there too. Then tap
   **Start the soundcheck**. You hear one short beep. A few checks may ask for permission
   (storage, MIDI); you may say no.
3. On an iPhone, do the silent switch test.
4. Do the tap test, once for each output you care about.
5. Tap **Copy results** and paste them where you need them.

## Build and check

The page is one self-contained file, `index.html`, built from `src/probe.html` with the clips and
the WebAssembly module inside it.

| Part | What it is |
| --- | --- |
| `src/probe.html` | the page's source |
| `wasm/` | the oscillator: Rust, `no_std`, no imports, numbers and one array as its interface |
| `tools/clips.py` | writes the WAV, AIFF, FLAC, MP3 and AAC clips with small encoders (Python standard library only) |
| `tools/vorbis-clip/` | encodes the Ogg Vorbis clip with [vorbis_rs](https://crates.io/crates/vorbis_rs) (BSD-3-Clause) |
| `tests/record.mjs` | has Chromium, Firefox and Chrome record the Opus and MP4 clips with their own `MediaRecorder` (run once; the clips are kept in `clips/`) |
| `tools/build.py` | builds `index.html` |
| `check.sh` | runs every check |

`bash check.sh` runs rustfmt and clippy, the oscillator's level in Node, the clips (each read back
by ffmpeg), ruff, colour contrast in both themes (WCAG 2), a search for outside addresses, and the
whole page headless in every installed browser engine through Playwright (Chromium, Chrome, Edge,
Firefox and WebKit). It needs Rust with the `wasm32-unknown-unknown` target, Python 3, Node 20 or
later (then `npm ci` and `npx playwright install`), ruff and ffmpeg. It was last run with Rust
1.99.1, Python 3.14.0 and Node 24.19.0 on Windows.

A headless browser has no real speakers and no person tapping, so the checks prove the page's
code paths, not real delays. Real answers come from real devices.

## Licence

Apache-2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE).
