// 立绘核对图：把已生成的立绘排成一张，铺 CG 之前检查身高 / 发色 / 服装 / 画风有没有漂。
//   - 每个人一行：gal.json cast[].exprs 里的表情组（同一人内统一高度）
//   - 最下面：每人第一个表情的立绘，按 cast[].cm 等比缩放、脚底对齐，带身高刻度
//   - 列出不是透明底的立绘
// 用法：node review_sprites.mjs [--project 目录] [--out 输出路径，默认 design/review/sprite_review.png]
import fs from 'node:fs';
import path from 'node:path';
import { project, launch, arg } from './lib.mjs';

const P = project();
const fig = path.join(P.game, 'figure');
const outArg = arg('out');
const out = typeof outArg === 'string' ? path.resolve(outArg) : path.join(P.root, 'design', 'review', 'sprite_review.png');
fs.mkdirSync(path.dirname(out), { recursive: true });

// cast 没写 exprs 时，按文件名 <key>_<表情>.png 自动收集
const CAST = P.cast.map((c) => {
  let exprs = c.exprs;
  if (!exprs?.length && fs.existsSync(fig)) {
    exprs = fs.readdirSync(fig).filter((f) => f.startsWith(c.key + '_') && f.endsWith('.png')).map((f) => f.slice(c.key.length + 1, -4)).sort();
  }
  return { key: c.key, name: c.name || c.key, cm: c.cm || 160, exprs: exprs || [] };
});
if (!CAST.length) { console.error('gal.json 里没有 cast'); process.exit(2); }
const files = {};
for (const c of CAST) for (const e of c.exprs) {
  const f = path.join(fig, `${c.key}_${e}.png`);
  if (fs.existsSync(f)) files[`${c.key}_${e}`] = 'data:image/png;base64,' + fs.readFileSync(f).toString('base64');
}

const ROW = 380, LINE = 560;
const H = ROW * CAST.length + LINE + 120;
const browser = await launch();
const page = await browser.newPage();
await page.setViewport({ width: 2000, height: Math.min(H, 4000) });
await page.setContent('<html><body style="margin:0;background:#fff"></body></html>');
const result = await page.evaluate(async (CAST, files, ROW, LINE, H) => {
  const load = (src) => new Promise((ok) => { const i = new Image(); i.onload = () => ok(i); i.src = src; });
  const crop = (img) => {
    const c = document.createElement('canvas'); c.width = img.width; c.height = img.height;
    const g = c.getContext('2d'); g.drawImage(img, 0, 0);
    const d = g.getImageData(0, 0, c.width, c.height).data;
    let x0 = c.width, y0 = c.height, x1 = -1, y1 = -1;
    for (let y = 0; y < c.height; y++) for (let x = 0; x < c.width; x++) {
      if (d[(y * c.width + x) * 4 + 3] > 40) { if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y; }
    }
    if (x1 < 0) return { img, x: 0, y: 0, w: img.width, h: img.height, opaque: true };
    return { img, x: x0, y: y0, w: x1 - x0 + 1, h: y1 - y0 + 1, opaque: (x1 - x0 + 1) === img.width && (y1 - y0 + 1) === img.height };
  };
  const W = 2000;
  const cv = document.createElement('canvas'); cv.width = W; cv.height = H;
  const g = cv.getContext('2d');
  g.fillStyle = '#fbfaf7'; g.fillRect(0, 0, W, H);
  const font = (px) => `${px}px "Noto Serif CJK SC","Noto Sans CJK SC","Noto Sans SC",sans-serif`;
  const notes = [];
  let y = 20;
  const crops = {};
  for (const c of CAST) {
    g.fillStyle = '#333'; g.font = font(28); g.fillText(`${c.name}（${c.cm}cm）表情组`, 20, y + 30);
    let x = 20;
    for (const e of c.exprs) {
      const src = files[`${c.key}_${e}`];
      if (!src) { notes.push(`${c.key}_${e} 还没有图`); continue; }
      const k = crop(await load(src)); crops[`${c.key}_${e}`] = k;
      if (k.opaque) notes.push(`${c.key}_${e} 不是透明底`);
      const s = (ROW - 70) / k.h, w = k.w * s;
      g.drawImage(k.img, k.x, k.y, k.w, k.h, x, y + 50, w, ROW - 70);
      g.fillStyle = '#888'; g.font = font(20); g.fillText(e, x, y + ROW - 4);
      x += w + 30;
    }
    y += ROW;
  }
  const maxCm = Math.max(...CAST.map((c) => c.cm)) + 10;
  const base = y + LINE, px = (LINE - 80) / maxCm;
  g.fillStyle = '#333'; g.font = font(28);
  g.fillText(`身高对比（按 ${CAST.map((c) => c.cm).join(' / ')} cm 缩放，脚底对齐）`, 20, y + 40);
  g.strokeStyle = '#ddd'; g.fillStyle = '#999'; g.font = font(18);
  for (let cm = 0; cm <= maxCm; cm += 10) {
    const yy = base - cm * px; g.beginPath(); g.moveTo(80, yy); g.lineTo(W - 40, yy); g.stroke(); g.fillText(`${cm}`, 30, yy + 6);
  }
  let x = 200;
  const ratio = {};
  for (const c of CAST) {
    const k = crops[`${c.key}_${c.exprs[0]}`]; if (!k) continue;
    const hh = c.cm * px, s = hh / k.h;
    g.drawImage(k.img, k.x, k.y, k.w, k.h, x, base - hh, k.w * s, hh);
    g.fillStyle = '#333'; g.font = font(26); g.fillText(`${c.name} ${c.cm}`, x, base + 34);
    x += k.w * s + Math.max(80, 900 / CAST.length);
    ratio[c.key] = +(k.h / k.img.height).toFixed(3);
  }
  return { png: cv.toDataURL('image/png'), notes, ratio };
}, CAST, files, ROW, LINE, H);
fs.writeFileSync(out, Buffer.from(result.png.split(',')[1], 'base64'));
await browser.close();
console.log(`核对图 → ${path.relative(process.cwd(), out)}`);
console.log('人物高度占画布比例（第一个表情）：', result.ratio);
for (const n of result.notes) console.log('  ·', n);
