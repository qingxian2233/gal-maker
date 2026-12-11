// 把清单里「目标后缀是 .webp、但磁盘上还是 PNG（或只有同名 .png）」的背景 / CG / 标题图转成 WebP。
// 立绘不处理（保留 PNG 透明通道）。
//
// 用法：
//   node to_webp.mjs [--project 目录]          # 转换并删除被替换的 PNG
//   node to_webp.mjs --keep                    # 转换但保留旧 PNG
//   WEBP_QUALITY=0.9 node to_webp.mjs
//
// 用无头 Chrome 的 canvas 编码（不依赖 cwebp / Pillow）。转完会再解码一次核对尺寸，不一致就不删原图。
import fs from 'node:fs';
import path from 'node:path';
import { project, launch, sha } from './lib.mjs';

const P = project();
const { game, manifest, phPath } = P;
const ph = P.placeholders;
const KEEP = process.argv.includes('--keep');
const Q = Number(process.env.WEBP_QUALITY || 0.88);
const isWebp = (b) => b.length > 12 && b.slice(0, 4).toString() === 'RIFF' && b.slice(8, 12).toString() === 'WEBP';

const jobs = [];
for (const it of manifest.items) {
  if (it.type === 'figure' || it.type === 'sheet' || !it.file.endsWith('.webp')) continue;
  const dst = path.join(game, it.file);
  const pngTwin = dst.replace(/\.webp$/, '.png');
  let src = null;
  if (fs.existsSync(dst) && !isWebp(fs.readFileSync(dst))) src = dst;      // 生成脚本按 .webp 名写进来的 PNG
  else if (!fs.existsSync(dst) && fs.existsSync(pngTwin)) src = pngTwin;   // 旧的 .png
  if (src) jobs.push({ it, src, dst, pngTwin });
  else if (fs.existsSync(dst) && fs.existsSync(pngTwin) && !KEEP) { fs.unlinkSync(pngTwin); console.log(`[${it.id}] 清理遗留 PNG`); }
}
if (!jobs.length) { console.log('没有需要转换的图片'); process.exit(0); }

const browser = await launch();
const page = await browser.newPage();
await page.setContent('<html><body></body></html>');
let before = 0, after = 0;
for (const j of jobs) {
  const raw = fs.readFileSync(j.src);
  const res = await page.evaluate(async (src, q) => {
    const img = await new Promise((ok, no) => { const i = new Image(); i.onload = () => ok(i); i.onerror = no; i.src = src; });
    const c = document.createElement('canvas'); c.width = img.width; c.height = img.height;
    c.getContext('2d').drawImage(img, 0, 0);
    const url = c.toDataURL('image/webp', q);
    const back = await new Promise((ok) => { const i = new Image(); i.onload = () => ok([i.width, i.height]); i.src = url; });
    return { url, w: img.width, h: img.height, back };
  }, 'data:image/png;base64,' + raw.toString('base64'), Q);
  const buf = Buffer.from(res.url.split(',')[1], 'base64');
  if (!isWebp(buf) || res.back[0] !== res.w || res.back[1] !== res.h) {
    console.log(`[${j.it.id}] 转换校验失败，保留原图`);
    continue;
  }
  const wasPlaceholder = ph[j.it.file.replace(/\.webp$/, '.png')] === sha(raw) || ph[j.it.file] === sha(raw);
  fs.writeFileSync(j.dst, buf);
  delete ph[j.it.file.replace(/\.webp$/, '.png')];
  if (wasPlaceholder) ph[j.it.file] = sha(buf); else delete ph[j.it.file];
  if (j.src !== j.dst && !KEEP) fs.unlinkSync(j.src);
  before += raw.length; after += buf.length;
  console.log(`[${j.it.id}] ${res.w}x${res.h}  ${(raw.length / 1024).toFixed(0)} KB → ${(buf.length / 1024).toFixed(0)} KB`);
}
await browser.close();
fs.writeFileSync(phPath, JSON.stringify(ph, null, 2));
console.log(`合计 ${(before / 1048576).toFixed(1)} MB → ${(after / 1048576).toFixed(1)} MB（质量 ${Q}）`);
