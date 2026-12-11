# gal-maker

一个 Codex Skill：使用 AI 助手从零制作视觉小说 / galgame（[WebGAL](https://github.com/OpenWebGAL/WebGAL) 网页版）。

做好的游戏可以一键打成投稿包，传到 **[墨水屏视觉小说](https://gal.qingxiancode.top)** 网站，在阅星瞳 X4 墨水屏阅读器上玩，也可以用 8 位分享码私下发给朋友。

A Codex skill for making visual novels with WebGAL: outline → script → AI art (character sheets, sprites, CGs, backgrounds via any OpenAI-compatible image API) → story linting & branch simulation → headless smoke test → one-command submission package for the e-ink reader site.

## 能做什么

- **新建项目**：自动下载 WebGAL 4.6.7 引擎，生成项目骨架、示例剧本、设计文档模板
- **出图**：调用任意 OpenAI 兼容的图像接口（`/images/generations`、`/images/edits`）
  - 设定图 → 定稿后作为参考图生成立绘和 CG，保持角色外观一致
  - 立绘透明底、alpha 修正、按真实身高缩放并让脚底对齐，生成核对图
  - 背景、CG、标题图批量生成，然后转成 WebP
  - 不进清单、临时出一张：试画风、试人设
- **剧本检查**：引用检查、WebGAL 易错符号检查、无意义选项检查；随机游玩 3000 局，统计结局分布和单周目时长；用「性格策略」验证每个结局都能达成
- **真实引擎冒烟测试**：用无头 Chrome 打开游戏，按策略路径从标题一路点到结局，检查 404、报错、脚本残留
- **发布到墨水屏**：检查墨水屏兼容性（缺图、重名、不支持的指令、长句、包大小），打成投稿 zip
- **工作流**：人设和大纲 → 设定图 → 剧本 → 基础立绘核对 → CG 和背景，每一步都等你确认后再继续

## 安装

需要 Codex、Python 3.9+、Node.js 18+。出图要一个 OpenAI 兼容的图像接口（`/images/generations`）；没有的话也能先用占位图把游戏做完，或者放自己画的图。

```bash
git clone https://github.com/qingxian2233/gal-maker ~/.codex/skills/gal-maker
cd ~/.codex/skills/gal-maker
cp .env.example .env          # 填 IMAGE_BASE_URL / IMAGE_API_KEY / IMAGE_MODEL
cd scripts && npm install     # puppeteer（占位图、立绘处理、WebP、冒烟测试会用到）
```

装好后，在 Codex 里说「做个 gal」「给这个场景出张 CG」「检查一下剧本」，或者输入 `/gal-maker`。

Linux 容器里无头 Chrome 起不来（报缺 libgbm、libxkbcommon 等）时，运行 `scripts/chrome_libs.sh`，不需要 root。

## 放到墨水屏上玩

1. 在项目里对 Codex 说「打个投稿包」，或者自己运行：
   ```bash
   python3 ~/.codex/skills/gal-maker/scripts/pack_submit.py
   ```
   会先检查（缺图、图片重名、墨水屏不支持的指令、太长的句子、设备包大小），再输出 `dist/<游戏名>-投稿.zip`。
2. 打开 <https://gal.qingxiancode.top>，用邮箱注册登录，点「投稿」上传这个 zip：
   - **公开**：审核通过后进公开游戏库，所有阅读器都能下载；
   - **私密**：拿到 8 位分享码，发给朋友，在阅读器上输入就能玩。
   - 以后改了剧情，选「更新已有作品」，玩家的存档能接着用。
3. 阅读器上打开「Galgame 引擎」→ 游戏库 → 云端游戏。

墨水屏是黑白屏，不放音乐和视频，单句别太长；完整限制和投稿规则见 [references/export-x4.md](references/export-x4.md)。

## 不用 Codex 也能单独用这些脚本

```bash
S=~/.codex/skills/gal-maker/scripts
python3 $S/new_project.py my-vn --title 我的故事
cd my-vn
node $S/make_placeholders.mjs                 # 先用占位图把游戏跑起来
python3 $S/check_story.py                     # 剧本检查 + 结局分布
python3 $S/gen_images.py --type sheet         # 出设定图
python3 $S/gen_images.py --type figure        # 出立绘
node $S/normalize_sprites.mjs && node $S/review_sprites.mjs
python3 $S/gen_images.py --type cg
python3 $S/gen_images.py --type bg
node $S/to_webp.mjs
python3 $S/pack_submit.py                     # 打投稿包（墨水屏）
python3 -m http.server 8080 -d webgal         # 浏览器打开 http://127.0.0.1:8080/
```

## 目录

```
SKILL.md              给 Codex 看的流程说明（技能入口）
references/           WebGAL 语法与坑、美术流水线、写作约定、测试、发布到墨水屏
scripts/              生图、检查、占位图、立绘处理、WebP、冒烟测试、新建项目、投稿打包
templates/            新项目用的 gal.json、image_manifest.json、示例剧本、DESIGN.md
.env.example          图像接口配置模板（复制成 .env，不要提交）
```

每个游戏项目里有：
- `gal.json`：人物表（身高、参考图、表情）、剧情检查配置、冒烟测试配置
- `image_manifest.json`：美术清单，可复用的提示词片段（bible）加上每张图的提示词和参考图

## 说明

- `.env` 里有密钥，已在 `.gitignore` 中排除，不要提交。
- WebGAL 引擎在新建项目时从官方 GitHub Releases 下载，遵循 MPL-2.0，本仓库不包含引擎文件。
- 「兼容性说明」记录了特定图像服务的行为；切换服务时，返回格式和透明背景支持可能不同。
