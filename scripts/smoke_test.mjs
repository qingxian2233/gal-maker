// 真实引擎冒烟测试：在无头 Chrome 里打开本地运行的 WebGAL，按 check_story.py 导出的选项路径点到结局。
// 检查：资源 404 / 控制台报错、台词里漏出的 -when / {变量} 等脚本残留、是否到达预期结局。
//
// 前置：
//   python3 check_story.py --export-paths=/tmp/paths.json      （gal.json 里要有 story.policies）
//   python3 -m http.server 8765 -d webgal                        （另开一个终端，在项目根目录）
// 运行：
//   node smoke_test.mjs --route=<结局 key> [--paths=/tmp/paths.json] [--url=http://127.0.0.1:8765/] [--shots=/tmp/shots]
// gal.json 可选的 smoke 段：
//   start_button    标题画面「开始」按钮文字，默认「开始游戏」
//   ending_markers  { "结局 key": "结局画面会出现的文字" }，看到就算到达
//   prefer_choices  出现这些文字的选项时优先选（如「进入日后谈」）
import fs from 'node:fs';
import path from 'node:path';
import { project, launch, arg } from './lib.mjs';

const P = project();
const SM = P.gal.smoke || {};
const URL_ = arg('url', 'http://127.0.0.1:8765/');
const ROUTE = arg('route');
const PATHS = JSON.parse(fs.readFileSync(arg('paths', '/tmp/paths.json'), 'utf8'));
const SHOTS = arg('shots', '/tmp/shots');
const plan = PATHS[ROUTE];
if (!plan) { console.error(`paths.json 里没有路线 ${ROUTE}，可选：${Object.keys(PATHS).join(', ')}`); process.exit(2); }
fs.mkdirSync(SHOTS, { recursive: true });

const START = SM.start_button || '开始游戏';
const MARKERS = SM.ending_markers || {};
const PREFER = SM.prefer_choices || [];
const VW = Number(process.env.SMOKE_W || 1280), VH = Number(process.env.SMOKE_H || 720);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const IGNORE = /live2d|webgalsync|favicon/;

const browser = await launch(['--autoplay-policy=no-user-gesture-required']);
const page = await browser.newPage();
// 无头环境多半是软件渲染，2560x1440 的舞台每帧都很贵：把 requestAnimationFrame 降到约 5 fps。
// 引擎动画按时间推进，不影响剧情逻辑。注意不要加 --disable-gpu，引擎会起不来。
const RAF_MS = Number(process.env.SMOKE_RAF_MS ?? 200);
if (RAF_MS > 0) {
  await page.evaluateOnNewDocument((ms) => {
    const raf = window.requestAnimationFrame.bind(window);
    window.requestAnimationFrame = (cb) => setTimeout(() => raf(cb), ms);
  }, RAF_MS);
}
// 记下出现过的所有文字（连点时结局句可能一闪而过，轮询 innerText 会漏掉）
await page.evaluateOnNewDocument(() => {
  window.__seenText = '';
  let last = '', pending = false;
  const snap = () => { pending = false; const t = document.body ? document.body.innerText : ''; if (t && t !== last) { last = t; window.__seenText = (window.__seenText + '\n' + t).slice(-300000); } };
  new MutationObserver(() => { if (!pending) { pending = true; setTimeout(snap, 30); } })
    .observe(document, { childList: true, subtree: true, characterData: true });
});
await page.setViewport({ width: VW, height: VH });
const problems = [];
page.on('console', (m) => { if (m.type() === 'error' && !IGNORE.test(m.text()) && !/Failed to load resource/.test(m.text())) problems.push(`console: ${m.text().slice(0, 200)}`); });
page.on('pageerror', (e) => problems.push(`pageerror: ${e.message.slice(0, 200)}`));
page.on('response', (r) => { if (r.status() >= 400 && !IGNORE.test(r.url())) problems.push(`${r.status()} ${r.url()}`); });

// 标题菜单是模板化的 emotion 样式，没有稳定类名：按「可见文字 + 命中测试」找按钮
const FIND_TITLE_BTN = (label) => {
  const els = [...document.querySelectorAll('div,span')].filter((e) => (e.innerText || '').trim() === label);
  for (const e of els) {
    const r = e.getBoundingClientRect();
    if (r.width <= 0 || r.height <= 0) continue;
    const hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
    if (hit && (e.contains(hit) || hit.contains(e))) return e;
  }
  return null;
};
// 选项容器同样没有稳定类名：按样式特征（flex、z-index 13）定位
const CHOOSE_ITEMS = () => {
  const box = [...document.querySelectorAll('div')].find((e) => {
    const cs = getComputedStyle(e);
    return cs.zIndex === '13' && cs.display === 'flex' && e.getBoundingClientRect().width > 0;
  });
  if (!box) return [];
  return [...box.querySelectorAll('div')].filter((e) => e.children.length === 0 && (e.innerText || '').trim() && e.getBoundingClientRect().width > 0);
};
const visibleChooses = () => page.evaluate(`(${CHOOSE_ITEMS.toString()})().map((e) => e.innerText.trim())`);
const clickChoice = (label) => page.evaluate(`(() => { const el = (${CHOOSE_ITEMS.toString()})().find((e) => e.innerText.trim() === ${JSON.stringify(label)}); el && el.click(); })()`);
const titleVisible = () => page.evaluate(`(${FIND_TITLE_BTN.toString()})(${JSON.stringify(START)}) !== null`);
// 点文本框区域推进（选项按钮在画面中部，避开它们）。引擎的「快进」不跳未读文本，只能连点。
const advance = () => page.mouse.click(VW * 0.3, VH * 0.82);

async function startFromTitle() {
  for (let i = 0; i < 60; i++) {
    const ok = await page.evaluate(`(() => { const b = (${FIND_TITLE_BTN.toString()})(${JSON.stringify(START)}); if (b) { b.click(); return true; } return false; })()`);
    if (ok) return;
    if (i % 5 === 0) await page.mouse.click(VW / 2, VH / 2); // 「PRESS THE SCREEN」
    await sleep(500);
  }
  throw new Error(`没能进入标题画面（找不到「${START}」按钮）`);
}

await page.goto(URL_, { waitUntil: 'networkidle0' });
await sleep(1500);
await page.screenshot({ path: path.join(SHOTS, `${ROUTE}-00-title.png`) });
await startFromTitle();
await sleep(800);

let ci = 0, polls = 0, shotN = 1, clicks = 0, reached = false;
const t0 = Date.now();
const LIMIT = Number(process.env.SMOKE_MINUTES || 60) * 60 * 1000;
while (Date.now() - t0 < LIMIT) {
  for (let k = 0; k < 8; k++) { await advance(); clicks++; await sleep(45); }
  polls++;
  const chooses = await visibleChooses();

  if (polls % 6 === 0 || chooses.length) {
    const body = await page.evaluate(() => document.body.innerText);
    const marker = MARKERS[ROUTE];
    const seen = marker && !reached ? await page.evaluate(() => window.__seenText || '') : '';
    if (marker && (body.includes(marker) || seen.includes(marker)) && !reached) {
      reached = true;
      await page.screenshot({ path: path.join(SHOTS, `${ROUTE}-end.png`) });
    }
    const leak = body.match(/.{0,20}( -when=| -next|\{[a-z_]+\}|changeFigure:|setVar:).{0,20}/);
    if (leak) problems.push(`脚本残留：${leak[0]}`);
  }

  if (chooses.length) {
    let pick = chooses.find((t) => PREFER.some((p) => t.includes(p)));
    if (!pick) {
      const want = plan.path[ci] || '';
      const hit = chooses.find((t) => t.startsWith(want.slice(0, 10)));
      pick = hit || chooses[0];
      if (!hit) problems.push(`第 ${ci + 1} 个选择没找到「${want}」，选了「${pick}」`);
      ci++;
    }
    if (shotN < 4) await page.screenshot({ path: path.join(SHOTS, `${ROUTE}-0${shotN++}-choice.png`) });
    await clickChoice(pick);
    await sleep(500);
    continue;
  }

  if (polls % 6 === 0 && ci > 0 && await titleVisible()) break; // 回到标题 = 一周目结束
  if (process.env.SMOKE_DEBUG && polls % 25 === 0) {
    console.log(`[${Math.round((Date.now() - t0) / 1000)}s] 点击 ${clicks}，选择 ${ci}/${plan.path.length}`);
    await page.screenshot({ path: path.join(SHOTS, `${ROUTE}-debug.png`) });
  }
}

await page.screenshot({ path: path.join(SHOTS, `${ROUTE}-zz-last.png`) });
await browser.close();
console.log(`路线 ${ROUTE}：用时 ${Math.round((Date.now() - t0) / 1000)} 秒，点击 ${clicks} 次，选择 ${ci}/${plan.path.length} 次`);
if (MARKERS[ROUTE]) console.log(reached ? `到达结局标记「${MARKERS[ROUTE]}」` : `没看到结局标记「${MARKERS[ROUTE]}」`);
else console.log(`gal.json 没有 smoke.ending_markers.${ROUTE}，只检查选项路径是否走完（期望 ${plan.expect}）`);
if (ci < plan.path.length) problems.push(`只走了 ${ci}/${plan.path.length} 个选择`);
if (MARKERS[ROUTE] && !reached) problems.push('没有到达预期结局');
for (const p of problems) console.log('  ·', p);
process.exit(problems.length ? 1 : 0);
