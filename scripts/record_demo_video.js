// 웹 데모의 '예시 대화 재생'(키 없이)을 Playwright로 녹화해 docs/demo.mp4 · docs/demo.gif 를 만든다.
//
//   npm i playwright-core            (브라우저는 설치된 Edge 를 쓴다: channel 'msedge', 없으면 BROWSER_CHANNEL=chrome)
//   uvicorn app.main:app --port 8000
//   node scripts/record_demo_video.js
//
// 화면을 5fps 로 캡처한 뒤 시스템 ffmpeg 로 묶는다 (Playwright 전용 ffmpeg 를 내려받지 않아도 된다).
const { chromium } = require('playwright-core');
const { execFileSync } = require('child_process');
const fs = require('fs');
const path = require('path');

const FPS = 5;
const ROOT = path.join(__dirname, '..');
const URL = process.env.DEMO_URL || 'http://localhost:8000/';
const frames = path.join(ROOT, 'data', 'demo_frames');
fs.rmSync(frames, { recursive: true, force: true });
fs.mkdirSync(frames, { recursive: true });
let n = 0;

async function hold(page, ms) {
  const end = Date.now() + ms;
  while (Date.now() < end) {
    const t0 = Date.now();
    await page.screenshot({ path: path.join(frames, `f${String(n++).padStart(5, '0')}.png`) });
    const left = 1000 / FPS - (Date.now() - t0);
    if (left > 0) await page.waitForTimeout(left);
  }
}

(async () => {
  const browser = await chromium.launch({ channel: process.env.BROWSER_CHANNEL || 'msedge' });
  const page = await browser.newPage({ viewport: { width: 1280, height: 800 }, colorScheme: 'light' });
  await page.goto(URL);
  await page.waitForTimeout(800);
  await hold(page, 2500);
  await page.click('#startReplay');
  await hold(page, 1500);
  const total = await page.evaluate(() => S.replay.events.length);
  for (let i = 0; i < total; i++) {
    await page.click('#rpNext');
    await hold(page, 1300);
  }
  await hold(page, 3000);
  await browser.close();
  console.log(`${n} frames (${(n / FPS).toFixed(0)}s), ${total} events`);

  const input = ['-y', '-loglevel', 'error', '-framerate', String(FPS), '-i', path.join(frames, 'f%05d.png')];
  execFileSync('ffmpeg', [...input, '-vf', 'fps=10,format=yuv420p', '-c:v', 'libx264', '-crf', '24',
    '-movflags', '+faststart', path.join(ROOT, 'docs', 'demo.mp4')]);
  execFileSync('ffmpeg', [...input, '-vf', 'scale=960:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=128:stats_mode=diff[p];' +
    '[b][p]paletteuse=dither=none:diff_mode=rectangle', path.join(ROOT, 'docs', 'demo.gif')]);
  console.log('wrote docs/demo.mp4, docs/demo.gif');
})();
