// 占位图生成器：按图像清单给每张图画一张占位（剧本能先跑起来，美术后补）。
// --------------------------------------------------------------
// 背景 / CG / UI：按 id、标题里的「夜/黄昏/清晨」等字眼挑配色，写上标题和 id。
// 立绘：按 gal.json cast 的身高和 color 画一个剪影，写上名字和表情，透明底。
// 每张占位图的 sha256 记进 webgal/game/.placeholders.json，gen_images.py 据此判断「哪些还能被 AI 图覆盖」。
//
// 用法：
//   node make_placeholders.mjs [--project 目录]   # 只补齐缺失的
//   node make_placeholders.mjs --all              # 占位图全部重画（不碰已生成的正式图）
//   node make_placeholders.mjs --only=title,bg_gate
import fs from 'node:fs';
import path from 'node:path';
import { project, launch, sha, sizeOf, castOf } from './lib.mjs';

const P = project();
const { game, manifest, cast } = P;
const index = P.placeholders;
const ALL = process.argv.includes('--all');
const ONLY = (process.argv.find((a) => a.startsWith('--only=')) || '').slice(7).split(',').filter(Boolean);
const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]);

const SKY = {
  night: ['#141b2d', '#2b3553', '#f3c97a'],
  dawn: ['#f6d3c2', '#c9d8e6', '#ffffff'],
  day: ['#cfe3ef', '#f4efe4', '#e7b75f'],
  dusk: ['#f2b88b', '#6d6a8f', '#ffe6b0'],
  indoor: ['#efe6d8', '#d8c7ae', '#a0826d'],
};
function moodOf(item) {
  const s = `${item.id} ${item.title || ''}`.toLowerCase();
  if (/night|夜|深夜|晚上|雨夜/.test(s)) return 'night';
  if (/dusk|evening|黄昏|傍晚|夕/.test(s)) return 'dusk';
  if (/dawn|morning|清晨|早|晨/.test(s)) return 'dawn';
  if (/room|dorm|indoor|室|屋|房|馆|厅|教室/.test(s)) return 'indoor';
  return 'day';
}
function wrap(text, n) { const out = []; for (let i = 0; i < text.length; i += n) out.push(text.slice(i, i + n)); return out; }

function sceneSvg(item, w, h) {
  const [c1, c2, c3] = SKY[moodOf(item)];
  const dark = moodOf(item) === 'night';
  const fg = dark ? '#f5efe6' : '#3a3440';
  const who = cast.filter((c) => (item.prompt || '').includes(`{${c.key.toUpperCase()}`) || (item.refs || []).some((r) => c.ref && r === c.ref));
  const props = [`<rect x="0" y="${h * 0.68}" width="${w}" height="${h * 0.32}" fill="${c2}" opacity="0.55"/>`];
  for (let i = 0; i < 7; i++) {
    const x = (w / 7) * i + 30, hh = h * (0.18 + ((i * 37) % 11) / 60);
    props.push(`<rect x="${x}" y="${h * 0.68 - hh}" width="${w / 9}" height="${hh}" fill="${c2}" opacity="${0.18 + (i % 3) * 0.08}" rx="6"/>`);
  }
  for (let i = 0; i < 26; i++) props.push(`<circle cx="${(i * 157) % w}" cy="${(i * 89) % (h * 0.6)}" r="${2 + (i % 4)}" fill="${c3}" opacity="${dark ? 0.55 : 0.25}"/>`);
  const chips = who.map((c, i) => {
    const cx = w / 2 + (i - (who.length - 1) / 2) * 180;
    return `<g transform="translate(${cx},${h * 0.8})"><circle r="34" fill="${c.color || '#ccc'}" stroke="${c.accent || '#999'}" stroke-width="6"/>
      <text y="80" text-anchor="middle" font-size="30" fill="${fg}">${esc(c.name || c.key)}</text></g>`;
  }).join('');
  const title = (item.title || item.id).replace(/^CG\s*/, '');
  const lines = wrap(title, 14);
  const center = lines.map((t, i) => `<text x="${w / 2}" y="${h * 0.42 + i * 78}" text-anchor="middle" font-size="64" fill="${fg}">${esc(t)}</text>`).join('') +
    (item.type === 'cg' ? `<text x="${w / 2}" y="${h * 0.3}" text-anchor="middle" font-size="36" fill="${fg}" opacity="0.6" letter-spacing="12">EVENT CG</text>` : '');
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}">
    <defs><linearGradient id="g" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${c1}"/><stop offset="1" stop-color="${c2}"/></linearGradient></defs>
    <rect width="${w}" height="${h}" fill="url(#g)"/>${props.join('')}
    ${item.type === 'cg' ? `<rect x="28" y="28" width="${w - 56}" height="${h - 56}" fill="none" stroke="${fg}" stroke-opacity="0.35" stroke-width="4" rx="18"/>` : ''}
    ${center}${chips}
    <text x="${w - 40}" y="${h - 40}" text-anchor="end" font-size="26" fill="${fg}" opacity="0.55">占位图 · ${esc(item.id)}</text>
  </svg>`;
}

function figureSvg(item, w, h) {
  const c = castOf(cast, item.id) || { key: item.id.split('_')[0], name: item.id.split('_')[0], cm: 160 };
  const expr = item.id.slice(c.key.length + 1) || 'normal';
  const maxCm = Math.max(160, ...cast.map((x) => x.cm || 0));
  const total = h * 0.96 * ((c.cm || 160) / maxCm);
  const top = h * 0.99 - total;
  const headR = total * 0.085, cx = w / 2, cy = top + headR * 1.1;
  const body = c.color || '#b9b3c9', accent = c.accent || '#7a7390';
  const sh = cy + headR * 1.15, bw = total * 0.16, foot = top + total;
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}">
    <path d="M${cx - bw * 0.8} ${sh} Q${cx} ${sh - 20} ${cx + bw * 0.8} ${sh} L${cx + bw} ${top + total * 0.62} L${cx - bw} ${top + total * 0.62} z" fill="${body}"/>
    <rect x="${cx - bw * 0.45}" y="${top + total * 0.6}" width="${bw * 0.3}" height="${foot - top - total * 0.6}" fill="${body}" opacity="0.8"/>
    <rect x="${cx + bw * 0.15}" y="${top + total * 0.6}" width="${bw * 0.3}" height="${foot - top - total * 0.6}" fill="${body}" opacity="0.8"/>
    <circle cx="${cx}" cy="${cy}" r="${headR}" fill="#f6e3d6" stroke="${accent}" stroke-width="8"/>
    <g transform="translate(${cx},${h - 16})"><rect x="-170" y="-46" width="340" height="40" rx="20" fill="#000" fill-opacity="0.35"/>
    <text y="-17" text-anchor="middle" font-size="24" fill="#fff">${esc(c.name || c.key)} · ${esc(expr)} · 占位立绘</text></g>
  </svg>`;
}

const items = manifest.items.filter((it) => it.type !== 'sheet' && (!ONLY.length || ONLY.includes(it.id)));
const browser = await launch(['--font-render-hinting=none']);
const page = await browser.newPage();
let made = 0, skipped = 0;
for (const item of items) {
  const out = path.join(game, item.file);
  const exists = fs.existsSync(out);
  const isPlaceholder = exists && index[item.file] === sha(fs.readFileSync(out));
  if (exists && !isPlaceholder) { skipped++; continue; }            // 正式图不覆盖
  if (exists && !ALL && !ONLY.length) { skipped++; continue; }      // 已有占位图
  const [w, h] = sizeOf(manifest, item);
  const svg = item.type === 'figure' ? figureSvg(item, w, h) : sceneSvg(item, w, h);
  await page.setViewport({ width: w, height: h, deviceScaleFactor: 1 });
  await page.setContent(`<html><head><style>html,body{margin:0;background:transparent}
    svg{display:block;font-family:"Noto Serif CJK SC","Noto Sans CJK SC","Noto Sans SC","Source Han Serif SC","PingFang SC","Microsoft YaHei",serif}</style></head>
    <body>${svg}</body></html>`);
  const buf = await page.screenshot({ type: item.file.endsWith('.webp') ? 'webp' : 'png', omitBackground: item.type === 'figure', clip: { x: 0, y: 0, width: w, height: h } });
  fs.mkdirSync(path.dirname(out), { recursive: true });
  fs.writeFileSync(out, buf);
  index[item.file] = sha(buf);
  made++;
}
await browser.close();
fs.writeFileSync(P.phPath, JSON.stringify(index, null, 2));
console.log(`占位图：新画 ${made} 张，跳过 ${skipped} 张。索引写入 ${path.relative(P.root, P.phPath)}`);
