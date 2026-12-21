const { chromium } = require('playwright');
const fs = require('fs');
const { spawn } = require('child_process');

const [, , replayPath, planPath, outPath, onlyFrames] = process.argv;

(async () => {
  const plan = JSON.parse(fs.readFileSync(planPath, 'utf8'));
  const browser = await chromium.launch({ executablePath: process.env.CHROME_PATH || undefined, args: ['--allow-file-access-from-files'] });
  const page = await browser.newPage({ viewport: { width: 1080, height: 1920 }, deviceScaleFactor: 1 });
  page.on('pageerror', (e) => console.error('page error:', e.message));
  await page.goto('file://' + __dirname + '/page/index.html');
  const recs = {};
  if (fs.statSync(replayPath).isDirectory()) {
    for (const id of plan.recs) recs[id] = fs.readFileSync(replayPath + '/' + id + '.hbr2').toString('base64');
  } else {
    recs[0] = fs.readFileSync(replayPath).toString('base64');
  }
  await page.evaluate(([r, m]) => window.setup(r, m), [recs, plan.meta]);
  const frames = plan.frames;
  if (onlyFrames) {
    for (const n of onlyFrames.split(',').map(Number)) {
      await page.evaluate((st) => window.draw(st), frames[n]);
      await page.screenshot({ path: outPath.replace('.mp4', '') + '_' + n + '.jpg', type: 'jpeg', quality: 85 });
    }
    await browser.close();
    return;
  }
  const ff = spawn('ffmpeg', ['-y', '-loglevel', 'error', '-f', 'image2pipe', '-framerate', String(plan.fps), '-c:v', 'mjpeg', '-i', '-',
    '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '18', '-pix_fmt', 'yuv420p', '-r', String(plan.fps), outPath], { stdio: ['pipe', 'inherit', 'inherit'] });
  const t0 = Date.now();
  for (let n = 0; n < frames.length; n++) {
    await page.evaluate((st) => window.draw(st), frames[n]);
    const img = await page.screenshot({ type: 'jpeg', quality: 92 });
    if (!ff.stdin.write(img)) await new Promise((r) => ff.stdin.once('drain', r));
    if (n % 100 === 0) console.error('image', n, '/', frames.length, Math.round((Date.now() - t0) / 1000) + 's');
  }
  ff.stdin.end();
  await new Promise((r) => ff.on('close', r));
  await browser.close();
  console.error('termine en', Math.round((Date.now() - t0) / 1000), 's');
})();
