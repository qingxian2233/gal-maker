// 立绘身高归一化
// --------------------------------------------------------------
// 生成出来的立绘，人物几乎都撑满画布高度；直接放进游戏里，所有人会一样高。
// 这里按 alpha 裁出人物，再按 gal.json 里 cast[].cm 的真实身高缩放、脚底对齐，放回同尺寸的透明画布。
// 最高的人 = 基准高度。原图备份到 design/sprites_raw/，每次都从原图重新算，可以反复运行。
// 立绘文件名要以人物 key 开头：<key>_<表情>.png（例如 wanxing_smile.png）。
// 用法：node normalize_sprites.mjs [--project 目录] [--only id1,id2]
import fs from 'node:fs';
import path from 'node:path';
import { project, launch, sha, castOf, arg } from './lib.mjs';

const P = project();
const figDir = path.join(P.game, 'figure');
const rawDir = path.join(P.root, 'design', 'sprites_raw');
fs.mkdirSync(rawDir, { recursive: true });
const withCm = P.cast.filter((c) => c.cm);
if (!withCm.length) { console.error('gal.json 的 cast 里没有写身高（cm），无法归一化'); process.exit(2); }
const REF_CM = Math.max(...withCm.map((c) => c.cm));
const TOP_MARGIN = 0.03;    // 最高的人头顶离画布上沿 3%
const BOTTOM_MARGIN = 0.01; // 脚底离画布下沿 1%

const onlyArg = arg('only');
const only = typeof onlyArg === 'string' ? onlyArg.split(',').filter(Boolean) : [];
const todo = [];
for (const f of fs.existsSync(figDir) ? fs.readdirSync(figDir).filter((f) => f.endsWith('.png')).sort() : []) {
  const id = f.replace(/\.png$/, '');
  const who = castOf(withCm, id);
  if (!who || (only.length && !only.includes(id))) continue;
  const cur = fs.readFileSync(path.join(figDir, f));
  if (P.placeholders[`figure/${f}`] === sha(cur)) continue; // 占位图不处理
  const rawPath = path.join(rawDir, f);
  // 当前文件不是上次归一化的产物 → 视为新生成的原图，更新备份
  const stampPath = rawPath + '.normalized.sha256';
  const lastOut = fs.existsSync(stampPath) ? fs.readFileSync(stampPath, 'utf8').trim() : '';
  if (sha(cur) !== lastOut) fs.writeFileSync(rawPath, cur);
  todo.push({ id, cm: who.cm, file: f, rawPath, stampPath });
}
if (!todo.length) { console.log('没有需要归一化的立绘'); process.exit(0); }

const browser = await launch();
const page = await browser.newPage();
await page.setContent('<html><body></body></html>');
for (const t of todo) {
  const src = 'data:image/png;base64,' + fs.readFileSync(t.rawPath).toString('base64');
  const res = await page.evaluate(async (src, cm, REF_CM, TOP, BOTTOM) => {
    const img = await new Promise((ok) => { const i = new Image(); i.onload = () => ok(i); i.src = src; });
    const W = img.width, H = img.height;
    const c = document.createElement('canvas'); c.width = W; c.height = H;
    const g = c.getContext('2d'); g.drawImage(img, 0, 0);
    const d = g.getImageData(0, 0, W, H).data;
    let x0 = W, y0 = H, x1 = -1, y1 = -1;
    for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
      if (d[(y * W + x) * 4 + 3] > 40) { if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y; }
    }
    if (x1 < 0 || (x1 - x0 + 1 === W && y1 - y0 + 1 === H)) return { error: '不是透明底，跳过（先用 gen_images.py --key-white 或透明背景重画）' };
    const bw = x1 - x0 + 1, bh = y1 - y0 + 1;
    const usable = H * (1 - TOP - BOTTOM);
    const targetH = usable * (cm / REF_CM);
    let s = targetH / bh;
    if (bw * s > W * 0.98) s = (W * 0.98) / bw; // 太宽就以宽为准
    const ow = bw * s, oh = bh * s;
    const o = document.createElement('canvas'); o.width = W; o.height = H;
    const og = o.getContext('2d');
    og.imageSmoothingQuality = 'high';
    og.drawImage(img, x0, y0, bw, bh, (W - ow) / 2, H * (1 - BOTTOM) - oh, ow, oh);
    return { png: o.toDataURL('image/png'), ratio: +(oh / H).toFixed(3) };
  }, src, t.cm, REF_CM, TOP_MARGIN, BOTTOM_MARGIN);
  if (res.error) { console.log(`[${t.id}] ${res.error}`); continue; }
  const buf = Buffer.from(res.png.split(',')[1], 'base64');
  fs.writeFileSync(path.join(figDir, t.file), buf);
  fs.writeFileSync(t.stampPath, sha(buf));
  console.log(`[${t.id}] ${t.cm}cm → 人物占画布高度 ${res.ratio}`);
}
await browser.close();
