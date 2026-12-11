# 美术流水线：设定图 → 立绘 → 核对 → CG / 背景 → WebP

所有出图都走 `scripts/gen_images.py`（OpenAI 兼容接口，只用 Python 标准库）。

## 接口配置（.env）

| 键 | 说明 |
|---|---|
| `IMAGE_BASE_URL` | 以 `/v1` 结尾的网关地址 |
| `IMAGE_API_KEY` | 密钥 |
| `IMAGE_MODEL` | 模型名 |
| `IMAGE_SIZE_BG` / `_CG` / `_FIGURE` / `_SHEET` | 覆盖默认尺寸（默认横图 1536x1024，立绘 1024x1536） |
| `IMAGE_QUALITY` | 可选 |
| `IMAGE_FIGURE_TRANSPARENT=1` | 立绘请求透明背景 |
| `IMAGE_CONCURRENCY` / `IMAGE_TIMEOUT` | 并发数 / 单次超时（秒） |
| `IMAGE_EXTRA_JSON` | 合并进请求体的额外字段 |

读取顺序：技能目录 `.env`（默认网关，从 `.env.example` 复制后填写）→ 项目根目录 `.env` 覆盖 → 进程环境变量 `IMAGE_*` 覆盖。
**不要把密钥写进项目文件、剧本或聊天回复；项目 `.gitignore` 已排除 `.env`。**

兼容性说明（以下行为取决于具体的图像服务和模型，切换服务后应重新验证）：
- `/images/edits` 可用，参考图方案稳定；返回的是 `url` 而不是 `b64_json`，脚本会自动下载。
- `background=transparent` 有效，但人物本体的 alpha 只有约 250，透出背景。脚本会自动把 alpha 补满（也可以对单张图运行 `--solidify 文件`）。
- 不支持的可选字段报 400 时，脚本会去掉这个字段再重试一次。

## image_manifest.json

```json
{
  "bible": { "STYLE": "...", "SPRITE": "...", "REFNOTE": "...", "SHEET": "...", "HEROINE": "外观描述（英文）", "HEROINE_WORK": "换装版" },
  "sizes": { "bg": "1536x1024", "cg": "1536x1024", "ui": "1536x1024", "figure": "1024x1536", "sheet": "1536x1024" },
  "items": [
    { "id": "heroine_smile", "type": "figure", "file": "figure/heroine_smile.png", "title": "女主角·笑",
      "prompt": "{STYLE}. {REFNOTE}. {SPRITE}. {HEROINE}. Expression: ...", "refs": ["design/ref/heroine_sheet.png"] }
  ]
}
```

- `type`：`sheet`（设定图，写到项目里的 `file`，一般是 `design/sheets/`）、`figure`（立绘 PNG）、`bg`、`cg`、`ui`（写进 `webgal/game/<file>`，建议用 `.webp` 后缀）。
- `refs`：有就走 `/images/edits` 并上传参考图（路径相对项目根），没有就走 `/images/generations`。
- `bible` 片段在 prompt 里写成 `{NAME}`，可以嵌套。**每个角色的外观片段名 = gal.json 里 cast 的 key 大写**（占位图靠这个识别 CG 里有谁）。
- `ai: false`：不走 AI（例如纯文字排版的 logo）。
- `size`：单条覆盖尺寸。

## 顺序（每一步都给用户看结果）

1. **设定图**：每个角色先出 2～3 版 `sheet`（纯文字），用户挑一版（或者用户自己给设定图）。定稿复制到 `design/ref/<key>_sheet.png`，在 `gal.json` 的 cast 里填 `ref`。
   后面的角色可以拿第一张定稿当参考图，只借画风和版式：prompt 写明 "Use the reference image ONLY for its art style … Draw a completely different girl — do NOT copy …"。
2. **基础表情立绘**：每人先出 1～2 张（`IMAGE_FIGURE_TRANSPARENT=1 gen_images.py --only ...`）。然后运行 `normalize_sprites.mjs`（按身高缩放、脚底对齐，原图备份在 `design/sprites_raw/`）和 `review_sprites.mjs`（生成核对图 `design/review/sprite_review.png`），**把核对图给用户看**。
3. 用户认可后补齐表情 → 再归一化、再核对。
4. **CG**：带人物的 CG 把出场角色的设定图都放进 `refs`。
   - 多人 CG 加一个 `{DUONOTE}` 片段，逐条写明谁独有哪个饰品（例如 "only A wears a choker; B has NO choker"），防止特征串到别人身上。
   - 时间跳跃（工作后、换季）的 CG 和立绘写成 `{KEY_WORK}` 这类变体片段，参考图用该角色已定稿的换装立绘。
5. **背景**：纯文字生成。同一场景的昼夜两张：先出白天，再把白天图放进夜景的 `refs`，保持透视和陈设一致。
6. **标题图**：prompt 里留出放标题的空白区域，并写明不要出现任何文字。
7. `to_webp.mjs`：背景、CG、标题图转 WebP（大约能缩到原来的十分之一），立绘保留 PNG。

## 生成后逐张检查（不要只看成功条数）

- 重画已归一化过的立绘后，先删 `design/sprites_raw/<id>.png` 再 `normalize_sprites.mjs --only <id>`（--only 填立绘 id），否则会拿旧原图重算。
- 剧情里角色外观有变化（例如撕掉创可贴）时，之后的 CG 要在提示词里写明「NO bandage」之类，参考设定图会把旧特征带回来。
- 参考图偶尔会漂移，比如眼镜丢了、画风变了、饰品换了位置。逐张打开看，不对就 `--only id --force` 重画，并在 prompt 里点名要保持的特征。
- CG 不要靠图里的**可读文字**叙事（AI 写字不稳），需要文字的信息交给旁白；prompt 里加 "no text, no letters"。
- 道具描述要具体到「是什么、不是什么」（例如 "an open cookie tin that contains NO cookies, only …"）。
- 立绘全身要完整：头顶（包括呆毛）到鞋。被裁切的重画。

## 临时出图

试画风、试人设、出宣传图、给用户看几个方向：

```bash
python3 gen_images.py --prompt "{STYLE}. ..." --out design/try/a.png [--ref design/ref/x.png] [--size 1024x1536] [--transparent]
```

在项目里运行时，`{STYLE}` 等片段会用项目的 bible 展开。

## 占位图

剧本可以先写、先测，美术后补：`make_placeholders.mjs` 按清单画占位图，并在 `webgal/game/.placeholders.json` 里记下每张的指纹。`gen_images.py` 默认只覆盖「缺失」和「仍是占位图」的条目，已生成的正式图要加 `--force` 才会重画。
