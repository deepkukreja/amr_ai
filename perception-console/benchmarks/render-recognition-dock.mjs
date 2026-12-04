import { mkdir, writeFile } from 'node:fs/promises';
import { createRequire } from 'node:module';
import { join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { createServer } from 'vite';

const output = process.argv[2] && resolve(process.argv[2]);
if (!output) throw new Error('Usage: node benchmarks/render-recognition-dock.mjs OUTPUT_DIR');
const require = createRequire(import.meta.url);
const { chromium } = require(process.env.RBW_PLAYWRIGHT_MODULE || 'playwright');
const server = await createServer({
  root: fileURLToPath(new URL('../', import.meta.url)), configFile: false, logLevel: 'error',
  server: { host: '127.0.0.1', port: 4198, strictPort: true },
});
let browser;
try {
  await server.listen();
  browser = await chromium.launch({ channel: process.env.RBW_CHROMIUM_CHANNEL || 'msedge', args: ['--enable-unsafe-swiftshader'] });
  const page = await browser.newPage();
  const origin = 'http://127.0.0.1:4198';
  await page.route(`${origin}/render`, route => route.fulfill({ contentType: 'text/html', body: '<!doctype html><title>Dock fixture capture</title>' }));
  await page.goto(`${origin}/render`);
  await page.evaluate(async () => {
    const { createTrialRenderer } = await import('/src/camera-trial-renderer.js');
    window.dock = { renderer: createTrialRenderer(), canvas: document.createElement('canvas') };
  });
  for (const view of ['rear', 'front']) {
    const directory = join(output, view);
    await mkdir(directory, { recursive: true });
    for (let start = 0; start < 120; start += 15) {
      const frames = await page.evaluate(({ view, start }) => {
        const { renderer, canvas } = window.dock;
        return Array.from({ length: 15 }, (_, offset) => {
          renderer.paintFeed(canvas, view, 'reverse', {
            profile: { width: 640, height: 360 }, stampMs: 3000 + (start + offset) * 1000 / 15,
          });
          return canvas.toDataURL('image/png').split(',')[1];
        });
      }, { view, start });
      await Promise.all(frames.map((frame, index) =>
        writeFile(join(directory, `frame-${String(start + index).padStart(3, '0')}.png`), Buffer.from(frame, 'base64'))));
    }
  }
  await page.evaluate(() => window.dock.renderer.dispose());
} finally {
  await Promise.allSettled([server.close(), browser?.close()]);
}
