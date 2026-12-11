---
name: gal-maker
description: 从零做一部视觉小说 / galgame（WebGAL 网页版）：人设和大纲、写剧本、调用图像模型出设定图 / 立绘 / CG / 背景、剧本检查与分支模拟、真实引擎冒烟测试，打投稿包发布到阅星瞳 X4 墨水屏（投稿网站自动转换，可公开或用分享码私密分享）。当用户说「做个 gal / 视觉小说 / VN / 文字冒险」「写剧本 / 加一条线 / 改结局」「出立绘 / 画 CG / 生成背景 / 调生图模型 / 出张图」「检查剧本 / 看结局分布」「投稿 / 发到墨水屏 / 打包上传」，或者在处理已有的 WebGAL 项目时使用。
---

# gal-maker：做视觉小说的整套流程

技能目录记作 `$S` = `~/.codex/skills/gal-maker`。脚本都在 `$S/scripts/`，可以在项目目录里直接运行（会往上查找 `gal.json`），也可以加 `--project 目录`。

| 要做的事 | 命令 |
|---|---|
| 新建项目 | `python3 $S/scripts/new_project.py <目录> --title 游戏名` |
| 出图（按清单） | `python3 $S/scripts/gen_images.py [--type sheet\|figure\|cg\|bg\|ui] [--only id,id] [--force] [--list] [--dry-run]` |
| 出图（临时一张） | `python3 $S/scripts/gen_images.py --prompt "..." --out 路径 [--ref 图] [--size WxH] [--transparent]` |
| 占位图 | `node $S/scripts/make_placeholders.mjs [--all] [--only=id]` |
| 立绘按身高对齐 | `node $S/scripts/normalize_sprites.mjs [--only id]` |
| 立绘核对图 | `node $S/scripts/review_sprites.mjs` → `design/review/sprite_review.png` |
| 剧本检查 + 分支模拟 | `python3 $S/scripts/check_story.py [--export-paths=/tmp/paths.json]` |
| 真实引擎冒烟测试 | `node $S/scripts/smoke_test.mjs --route=<结局key>`（见 references/testing.md） |
| 背景 / CG 转 WebP | `node $S/scripts/to_webp.mjs` |
| 打投稿包（墨水屏） | `python3 $S/scripts/pack_submit.py [--check-only]` → `dist/<游戏名>-投稿.zip` |
| 本地预览 | `python3 -m http.server 8080 -d webgal` |

第一次在一台机器上跑 Node 脚本时，先在 `$S/scripts` 里运行 `npm install`。无头 Chrome 缺系统库时运行 `$S/scripts/chrome_libs.sh`。

## 图像模型

`gen_images.py` 调用 OpenAI 兼容的 `/images/generations`；带参考图时调用 `/images/edits`。
网关配在 `$S/.env`（第一次用时从 `$S/.env.example` 复制一份填好），项目里的 `.env` 可以覆盖。缺配置时脚本会提示，这时请用户填写，不要自己编。**不要在回复、剧本、提交里输出密钥。**
每次出图后都要**打开图片看**（用 Read 读 PNG），再给用户看，不能只报「成功 N 张」。出图有成本：批量之前先 `--dry-run` 或先出一两张试画风。

## 流程（每个 ★ 都要停下来等用户确认）

1. **聊需求**：题材、基调、视角、篇幅（万字 / 分钟）、几个可攻略角色、几个结局、画风，发布在网页还是墨水屏（要上墨水屏的话，先读 `references/export-x4.md` 第二节的限制；要公开投稿的话，题材按第一节的投稿规则把关）。用户只给了一句话时，先提 2～3 个方向让用户挑。
2. **新建项目**：`new_project.py`。目录结构：
   ```
   <项目>/gal.json              人物表（key/名字/身高/参考图/表情）+ 剧情检查配置 + 冒烟测试配置
   <项目>/image_manifest.json   美术清单（bible 片段 + 每张图的提示词、参考图）
   <项目>/docs/DESIGN.md        设计文档
   <项目>/design/{ref,sheets,review}/
   <项目>/webgal/game/{scene,background,figure,bgm}/   引擎 + 游戏内容
   ```
   已有的 WebGAL 项目（包括清单放在 `tools/image_manifest.json` 的老布局）也能直接用这些脚本；没有 `gal.json` 时补一个（参照 `$S/templates/gal.json`）。
3. **★ 人设 + 大纲**：写进 `docs/DESIGN.md`，包括人物表（含每人「有什么 / 绝不会有什么」）、变量表、每幕要点、结局条件、伏笔表。
4. **★ 设定图**：每人出 2～3 版 `sheet` 让用户挑，定稿放进 `design/ref/<key>_sheet.png`，在 `gal.json` 的 cast 里填好 `ref`、`cm`、`exprs`。用户自带设定图时直接用。
5. **写剧本**：一幕一个文件，`start.txt` 只做初始化。语法和禁用符号见 `references/webgal-script.md`。新图先登记进清单，再跑 `make_placeholders.mjs`。每写完一幕都跑 `check_story.py`，做到 0 错误。
6. **★ 剧本审阅**：报告字数、单周目时长、结局分布、策略验证结果。
7. **★ 基础立绘**：每人先出常态表情，然后归一化、生成核对图给用户看。确认后再补齐表情。
8. **★ CG 和背景**：分批出，每批给用户看。流程细节和提示词套路见 `references/art-pipeline.md`。
9. **收尾**：`to_webp.mjs` 压缩图片 → `check_story.py` → 冒烟测试至少跑一条真结局路线 → 截图抽查。
10. **发布到墨水屏（可选）**：`pack_submit.py` 检查并打包，用户自己去 https://gal.qingxiancode.top 注册、投稿（新发布 / 更新、公开 / 私密分享码）。细节见 `references/export-x4.md`。

用户只要求其中一段（比如「给这个场景出张 CG」「检查一下剧本」）时，直接做那一段，不用走完整流程。

## 必须遵守

- 剧本文本里**不用半角 `; : , | { }`，也不出现「空格+减号」**，全部用全角。`check_story.py` 报出来的必须修掉。
- 每个选项都要改变变量或切换场景。
- 结局文件统一叫 `end_*.txt`；跨周目变量用 `-global`，前缀写进 `gal.json` 的 `story.global_prefixes`。
- 只改「缺失」和「仍是占位图」的美术。用户认可过的正式图，必须用户点名才 `--force` 重画。
- 写作约定（留白、不做对称意象、伏笔不堆满、CG 不靠字迹、角色道具语言不串）见 `references/writing.md`。动笔前读一遍。
- 要上墨水屏的作品：剧情不能依赖音效、视频、动画和颜色；单句不超过 80 字；不用 `getUserInput`；全作图片控制在 170 张以内。
- 改完说「完成」之前：剧本改动要跑 `check_story.py`，美术改动要逐张看过图片。没测过的明确说没测。

## 参考文件

- `references/webgal-script.md`：WebGAL 4.6.x 语法速查和坑
- `references/art-pipeline.md`：清单格式、出图顺序、网关实测行为、多人 CG 防串、昼夜一致
- `references/writing.md`：写作与审稿约定（通用部分 + 项目作者的个人偏好，后者别套给别人）
- `references/testing.md`：检查脚本、冒烟测试、无头 Chrome 环境、shell 小坑
- `references/export-x4.md`：发布到阅星瞳 X4：投稿网站、投稿规则、墨水屏限制；本地有 inkgal 时的拷卡 / 自建服务器 / 独立应用
- `templates/`：新项目用的 gal.json、image_manifest.json、示例剧本、DESIGN.md
