// gal-maker Node 脚本共用：找项目、读 gal.json / 图像清单、启动无头 Chrome。
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';

export const sha = (b) => crypto.createHash('sha256').update(b).digest('hex');

export function arg(name, dflt) {
  const a = process.argv.find((x) => x === `--${name}` || x.startsWith(`--${name}=`));
  if (!a) return dflt;
  if (a.includes('=')) return a.split('=').slice(1).join('=');
  const i = process.argv.indexOf(a);
  const v = process.argv[i + 1];
  return v && !v.startsWith('--') ? v : true;
}

// 项目根目录：--project / GAL_PROJECT / 从当前目录往上找 gal.json 或 webgal/game
export function findRoot() {
  const explicit = arg('project') || process.env.GAL_PROJECT;
  if (explicit && explicit !== true) return path.resolve(explicit);
  let d = process.cwd();
  for (;;) {
    if (fs.existsSync(path.join(d, 'gal.json')) || fs.existsSync(path.join(d, 'webgal', 'game'))) return d;
    const up = path.dirname(d);
    if (up === d) break;
    d = up;
  }
  console.error('找不到项目：请在项目目录里运行，或加 --project 目录');
  process.exit(2);
}

export function project() {
  const root = findRoot();
  const game = path.join(root, 'webgal', 'game');
  const galPath = path.join(root, 'gal.json');
  const gal = fs.existsSync(galPath) ? JSON.parse(fs.readFileSync(galPath, 'utf8')) : {};
  const mpaths = [path.join(root, 'image_manifest.json'), path.join(root, 'tools', 'image_manifest.json')];
  const mpath = mpaths.find((p) => fs.existsSync(p)) || mpaths[0];
  const manifest = fs.existsSync(mpath) ? JSON.parse(fs.readFileSync(mpath, 'utf8')) : { bible: {}, sizes: {}, items: [] };
  const phPath = path.join(game, '.placeholders.json');
  const placeholders = fs.existsSync(phPath) ? JSON.parse(fs.readFileSync(phPath, 'utf8')) : {};
  const cast = gal.cast || [];
  return { root, game, gal, cast, manifest, manifestPath: mpath, phPath, placeholders };
}

export const DEFAULT_SIZES = { bg: '1536x1024', cg: '1536x1024', ui: '1536x1024', figure: '1024x1536', sheet: '1536x1024' };
export const sizeOf = (manifest, item) => (item.size || manifest.sizes?.[item.type] || DEFAULT_SIZES[item.type] || '1536x1024').split('x').map(Number);

// 立绘 id 的人物：取 cast 里 key 最长的前缀匹配（wanxing_normal → wanxing）
export function castOf(cast, id) {
  let best = null;
  for (const c of cast) if ((id === c.key || id.startsWith(c.key + '_')) && (!best || c.key.length > best.key.length)) best = c;
  return best;
}

// 无头 Chrome：容器里缺系统库时，把 apt-get download 解出来的目录加进 LD_LIBRARY_PATH
export async function launch(extraArgs = []) {
  let puppeteer;
  try {
    puppeteer = (await import('puppeteer')).default;
  } catch {
    console.error('缺少 puppeteer：先在技能的 scripts 目录运行 npm install（见 references/testing.md）');
    process.exit(2);
  }
  const libs = (process.env.CHROME_LIBS || '/tmp/chrome-libs/root')
    .split(':')
    .flatMap((r) => [path.join(r, 'lib/x86_64-linux-gnu'), path.join(r, 'usr/lib/x86_64-linux-gnu'), path.join(r, 'lib'), path.join(r, 'usr/lib')])
    .filter((p) => fs.existsSync(p));
  const env = { ...process.env };
  if (libs.length) env.LD_LIBRARY_PATH = [...libs, env.LD_LIBRARY_PATH].filter(Boolean).join(':');
  return puppeteer.launch({ headless: 'shell', args: ['--no-sandbox', ...extraArgs], env });
}

export const dataUrl = (file) => 'data:image/png;base64,' + fs.readFileSync(file).toString('base64');
