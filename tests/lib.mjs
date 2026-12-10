// Shared by tests/run.mjs and tests/record.mjs: the local server and the browser engines.
import fs from 'node:fs/promises';
import http from 'node:http';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium, firefox, webkit } from 'playwright';

export const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
export const PORT = 8861;
// 127.0.0.1 counts as a secure context, as localhost does.
export const ORIGIN = `http://127.0.0.1:${PORT}`;
export const PAGE = `${ORIGIN}/`;

export const ENGINES = [
  { name: 'chromium', type: chromium, label: 'Chromium (Playwright build)' },
  { name: 'chrome', type: chromium, channel: 'chrome', label: 'Google Chrome (installed)' },
  { name: 'msedge', type: chromium, channel: 'msedge', label: 'Microsoft Edge (installed)' },
  { name: 'firefox', type: firefox, label: 'Firefox (Playwright build)' },
  { name: 'webkit', type: webkit, label: 'WebKit (Playwright build for Windows)' },
];

// Serves only index.html, from this folder, on 127.0.0.1 (not reachable from the network).
export async function serve() {
  const server = http.createServer(async (req, res) => {
    if (req.method !== 'GET' || !['/', '/index.html'].includes(req.url)) {
      res.writeHead(404).end();
      return;
    }
    const body = await fs.readFile(path.join(ROOT, 'index.html'));
    res.writeHead(200, { 'content-type': 'text/html; charset=utf-8', 'cache-control': 'no-store' }).end(body);
  });
  await new Promise((resolve, reject) => {
    server.once('error', reject);
    server.listen(PORT, '127.0.0.1', resolve);
  });
  return server;
}

export const freeGB = () => os.freemem() / 2 ** 30;

// Launches one engine headless; returns null (with the reason) when it is not installed.
export async function launch(engine) {
  try {
    return { browser: await engine.type.launch({ headless: true, channel: engine.channel }) };
  } catch (e) {
    return { browser: null, reason: String(e.message || e).split('\n')[0] };
  }
}

// Test runs must stay silent on the laptop. Playwright mutes headless Chromium only, so every
// engine gets this script: anything the page connects to the speakers goes through one gain of 0
// first. The page itself is unchanged, and what it measures (inside the worklet, decoded clips,
// times) is taken before this point.
function muteSpeakers() {
  if (!window.AudioNode || !window.AudioDestinationNode) return;
  const connect = AudioNode.prototype.connect;
  const mutes = new WeakMap();
  AudioNode.prototype.connect = function (target, ...rest) {
    if (!(target instanceof AudioDestinationNode)) return connect.call(this, target, ...rest);
    let mute = mutes.get(target);
    if (!mute) {
      mute = target.context.createGain();
      mute.gain.value = 0;
      connect.call(mute, target);
      mutes.set(target, mute);
    }
    connect.call(this, mute, ...rest);
    return target;
  };
}

// A fresh context and page with the speakers muted; `init` adds test-only scripts before the page.
export async function openPage(browser, permissions = [], init = []) {
  const context = await browser.newContext();
  if (permissions.length) await context.grantPermissions(permissions, { origin: ORIGIN });
  for (const script of [muteSpeakers, ...init]) await context.addInitScript(script);
  return { context, page: await context.newPage() };
}
