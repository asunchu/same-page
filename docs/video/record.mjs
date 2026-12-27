// Records the Same Page demo. The board is the real page, and every drawing is a real `draw` call over MCP.
// The conversation is scripted: no model runs. Needs Google Chrome, ffmpeg and Python 3.
//   cd docs/video && npm install && npm run record
import { spawn, execFileSync } from 'node:child_process';
import { createServer } from 'node:http';
import { mkdtempSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { createInterface } from 'node:readline';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright-core';

const HERE = dirname(fileURLToPath(import.meta.url)), ROOT = join(HERE, '..', '..');
const work = mkdtempSync(join(tmpdir(), 'same-page-video-')), frames = join(work, 'frames');
mkdirSync(frames);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
// The README reports 3.5 s for a first drawing on Sonnet. The video must not look faster than that.
const DRAWING = 3600;

const freePort = () => new Promise((done) => { const s = createServer().listen(0, '127.0.0.1', () => { const { port } = s.address(); s.close(() => done(port)); }); });

// ---------- The real server, with its own port and an empty folder ----------
const port = await freePort();
const server = spawn('python3', [join(ROOT, 'plugin', 'server', 'same_page.py')], { env: { ...process.env, SAME_PAGE_DIR: join(work, 'boards'), SAME_PAGE_PORT: String(port) }, stdio: ['pipe', 'pipe', 'inherit'] });
const waiting = new Map();
createInterface({ input: server.stdout }).on('line', (l) => { const m = JSON.parse(l); waiting.get(m.id)?.(m); waiting.delete(m.id); });
let calls = 0;
const draw = async (board, args) => {
  const id = ++calls, answer = new Promise((r) => waiting.set(id, r));
  server.stdin.write(JSON.stringify({ jsonrpc: '2.0', id, method: 'tools/call', params: { name: 'draw', arguments: { board, ...args } } }) + '\n');
  const { result } = await answer;
  if (result.isError) throw new Error(result.content[0].text);
  return result.content[0].text;
};

// ---------- What is drawn ----------
const FIRST = { form: 'workflow', title: 'Why agents forget', say: 'The talk outgrows the memory.',
  items: 'talk: The talk gets longer\nfull: Its memory fills up | old parts get shortened\ngone: Your detail is lost | problem', links: 'talk > full > gone' };
const SECOND = { say: 'There are two ways to lose a detail.',
  items: 'fits: It all still fits\nmiss: The middle gets overlooked | problem', links: 'talk > fits > miss > gone' };
const HELP = { form: 'compare', title: 'What helps?', say: 'A bigger memory, or short notes?',
  items: '# Bigger memory\nLasts: Longer\nMiddle: Still missed | problem\nYou can check: No\n# Short notes\nLasts: Notes stay\nMiddle: Less to miss\nYou can check: Yes' };
const PLAN = { say: 'Keep short notes, and update them.',
  items: '# Bigger memory\nSo: Helps, not enough\n# Short notes\nSo: Update as you go | decided' };

// Cards are painted on a canvas, so this is a measured position on the 1280 x 720 stage. The script checks that the edit arrived.
const NOTES_CARD = [980, 330];

// ---------- The browser ----------
const web = createServer((_, res) => { res.setHeader('Content-Type', 'text/html; charset=utf-8'); res.end(readFileSync(join(HERE, 'stage.html'))); }).listen(0, '127.0.0.1');
await new Promise((r) => web.once('listening', r));
const browser = await chromium.launch({ channel: 'chrome', args: ['--force-device-scale-factor=1.5', '--hide-scrollbars'] });
const list = [];
const marks = [];
try {
  const page = await (await browser.newContext({ viewport: { width: 1280, height: 720 }, deviceScaleFactor: 1.5, colorScheme: 'light' })).newPage();
  page.on('pageerror', (e) => console.error('page error:', e.message));
  const stage = (name, ...args) => page.evaluate(([n, a]) => { window.stage[n](...a); }, [name, args]);
  const board = page.frameLocator('#demo iframe');
  const open = async (name) => { await stage('board', name, `http://127.0.0.1:${port}/b/${name}`); await page.frameLocator(`#${name} iframe`).locator('canvas').first().waitFor(); };
  let mx = 1100, my = 640;
  const move = async (x, y, ms = 700) => {
    const [x0, y0] = [mx, my], t0 = Date.now();
    for (let p = 0; p < 1;) {
      p = Math.min(1, (Date.now() - t0) / ms);
      const e = p * p * (3 - 2 * p);
      [mx, my] = [x0 + (x - x0) * e, y0 + (y - y0) * e];
      await page.mouse.move(mx, my); await stage('mouse', mx, my); await sleep(12);
    }
  };
  const mark = (name) => { marks.push([name, Date.now()]); };

  // One exchange: the person speaks, the drawing takes its real time, then the short reply comes.
  const turn = async (words, change, reply, { talk = 1700, hold = 3000 } = {}) => {
    await stage('say', words, talk);
    await sleep(talk);
    await stage('wait');
    await sleep(DRAWING);
    await draw('demo', change);
    await sleep(700);
    await stage('reply', reply);
    await sleep(hold);
  };

  await page.goto(`http://127.0.0.1:${web.address().port}/`);
  await draw('intro', FIRST);
  await Promise.all([open('intro'), open('demo')]);
  await sleep(1500);

  const cdp = await page.context().newCDPSession(page);
  cdp.on('Page.screencastFrame', ({ data, metadata, sessionId }) => {
    const file = join(frames, `${String(list.length).padStart(5, '0')}.jpg`);
    writeFileSync(file, Buffer.from(data, 'base64'));
    list.push([file, metadata.timestamp]);
    cdp.send('Page.screencastFrameAck', { sessionId }).catch(() => {});
  });

  // 1. The problem
  await stage('on', 'h1'); await stage('on', 'long'); await stage('roll', 9500);
  await sleep(600);
  await cdp.send('Page.startScreencast', { format: 'jpeg', quality: 96, maxWidth: 1920, maxHeight: 1080 });
  mark('problem');
  await sleep(4200);
  mark('answer');
  await stage('on', 'h1', false); await stage('on', 'h2'); await stage('on', 'intro'); await stage('on', 'short');
  await sleep(4600);

  // 2. The picture grows
  for (const id of ['h2', 'long', 'intro', 'short']) await stage('on', id, false);
  await sleep(350);
  await stage('on', 'demo'); await stage('on', 'talk');
  mark('grow');
  await turn('Why does an AI agent forget what I said an hour ago?', FIRST, 'Its memory has a fixed size, so old parts get shortened.', { hold: 2400 });
  mark('grow 2');
  await turn('But sometimes it misses things that should still fit.', SECOND, 'Yes. In a long talk, the middle is easy to overlook.');

  // 3. A new kind of question, a new kind of picture
  mark('new kind');
  await turn('So what helps: a bigger memory, or short notes?', HELP, 'A bigger memory lasts longer. Short notes are easier to check.', { hold: 1200 });
  await stage('note', 'New question, new kind of picture. The first one stays below.');
  await sleep(900);
  const frame = await page.locator('#demo iframe').boundingBox();
  await move(frame.x + 560, frame.y + 440, 500);
  for (let i = 0; i < 26; i++) { await page.mouse.wheel(0, 24); await sleep(30); }
  await sleep(1700);
  for (let i = 0; i < 26; i++) { await page.mouse.wheel(0, -24); await sleep(22); }
  await sleep(300);

  // 4. The person corrects a card
  mark('correct');
  await stage('note', 'You can correct a card. The agent builds on it.');
  const cell = NOTES_CARD;
  await move(cell[0], cell[1], 800);
  await page.mouse.dblclick(cell[0], cell[1]);
  await sleep(500);
  await page.keyboard.press('Meta+a');
  await page.keyboard.type('Only if updated', { delay: 75 });
  await sleep(300);
  await page.keyboard.press('Escape');
  await sleep(200);
  await move(1200, 520, 400);
  await page.mouse.click(1200, 520);   // an empty place, so the card is no longer selected
  await stage('mouse', null, null);
  await sleep(1300);
  if (process.env.SHOT) await page.screenshot({ path: process.env.SHOT });
  const now = (await (await fetch(`http://127.0.0.1:${port}/api/demo`)).json()).steps.at(-1);
  if (now.who !== 'you' || !Object.values(now.board.cards).some((c) => c.text === 'Only if updated')) throw new Error('The correction missed its card. Measure NOTES_CARD again.');
  await turn('So what do I do in a long talk?', PLAN, 'Keep short notes, and update them as you go.', { talk: 900, hold: 3200 });

  // 5. Replay
  mark('replay');
  await stage('note', 'Lost the thread? Drag the slider to see how you got here.');
  await sleep(600);
  // The slider gets shorter when a message shows beside it, so measure it before each move.
  const slide = async (p, ms) => { const b = await board.locator('#replay').boundingBox(); await move(b.x + 8 + (b.width - 16) * p, b.y + b.height / 2, ms); };
  await slide(1, 700);
  await page.mouse.down();
  const stops = await board.locator('#replay').evaluate((e) => +e.max);
  for (let i = stops - 1; i >= 0; i--) { await slide(i / stops, 250); await slide(i / stops, 60); await sleep(240); }
  await sleep(600);
  for (let i = 1; i <= stops; i++) { await slide(i / stops, 250); await slide(i / stops, 60); await sleep(490); }
  await page.mouse.up();
  await sleep(900);

  mark('end');
  await stage('mouse', null, null);
  await stage('on', 'end');
  await sleep(5500);
  mark('stop');
  await cdp.send('Page.stopScreencast');
  await sleep(300);
} finally {
  await browser.close(); web.close(); server.kill();
}

// ---------- The files ----------
const ffmpeg = (...args) => execFileSync('ffmpeg', ['-hide_banner', '-loglevel', 'error', '-y', ...args], { stdio: 'inherit' });
// The browser sends a frame only when something changes, so each frame lasts until the next one.
const lines = list.map(([file, t], i) => `file '${file}'\nduration ${Math.max(0.001, (list[i + 1]?.[1] ?? marks.at(-1)[1] / 1000) - t).toFixed(4)}`);
writeFileSync(join(work, 'frames.txt'), lines.join('\n') + `\nfile '${list.at(-1)[0]}'\n`);
const mp4 = join(HERE, 'same-page.mp4');
ffmpeg('-f', 'concat', '-safe', '0', '-i', join(work, 'frames.txt'), '-vf', 'fps=30,scale=1920:1080:flags=lanczos:out_color_matrix=bt709:out_range=tv,format=yuv420p',
  '-c:v', 'libx264', '-preset', 'slow', '-crf', '20', '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-t', String(marks.at(-1)[1] / 1000 - list[0][1]), '-map_metadata', '-1', '-movflags', '+faststart', mp4);
// GitHub does not play a repository's MP4, in a README or on its file page. A GIF plays in the README.
ffmpeg('-i', mp4, '-vf', 'fps=8,scale=960:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=128:stats_mode=full[p];[b][p]paletteuse=dither=none:diff_mode=rectangle', join(HERE, 'same-page.gif'));
for (const [name, t] of marks) console.log(((t / 1000) - list[0][1]).toFixed(1).padStart(6), name);
console.log(`${list.length} frames`);
if (process.env.KEEP) console.log(work); else rmSync(work, { recursive: true });
