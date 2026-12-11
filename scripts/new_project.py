#!/usr/bin/env python3
"""新建一个 WebGAL 视觉小说项目。

    new_project.py <目录> --title 游戏名 [--engine-zip WebGAL-x.y.z-web.zip]

做的事：
  1. 取 WebGAL 官方网页版引擎（--engine-zip → ~/.cache/gal-maker/ 缓存 → 从 GitHub 下载 4.6.7）
  2. 解到 <目录>/webgal/，清掉官方 demo 的剧本、图片、语音、音乐，只留引擎、模板、动画
  3. 写 config.txt、示例剧本（start.txt → end_sample.txt）、gal.json、image_manifest.json、docs/DESIGN.md
  4. 建 design/{ref,sheets,review}/ 和 .gitignore（.env 不进版本库）
之后先跑 make_placeholders.mjs 补占位图，项目就能在浏览器里打开。
"""
from __future__ import annotations

import argparse
import random
import re
import shutil
import string
import sys
import urllib.request
import zipfile
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent
TPL = SKILL / "templates"
CACHE = Path.home() / ".cache" / "gal-maker"
ENGINE_VERSION = "4.6.7"
ENGINE_URL = f"https://github.com/OpenWebGAL/WebGAL/releases/download/{ENGINE_VERSION}/WebGAL-{ENGINE_VERSION}-web.zip"


def engine_zip(explicit: str | None) -> Path:
    if explicit:
        return Path(explicit)
    cached = CACHE / f"WebGAL-{ENGINE_VERSION}-web.zip"
    if cached.exists():
        return cached
    CACHE.mkdir(parents=True, exist_ok=True)
    print(f"下载 WebGAL {ENGINE_VERSION}（约 50 MB）：{ENGINE_URL}")
    tmp = cached.with_suffix(".part")
    with urllib.request.urlopen(ENGINE_URL, timeout=600) as r, open(tmp, "wb") as f:
        shutil.copyfileobj(r, f)
    tmp.replace(cached)
    return cached


def main() -> int:
    ap = argparse.ArgumentParser(description="新建 WebGAL 视觉小说项目")
    ap.add_argument("dir")
    ap.add_argument("--title", required=True)
    ap.add_argument("--engine-zip")
    args = ap.parse_args()

    root = Path(args.dir).resolve()
    if root.exists() and any(root.iterdir()):
        print(f"目录不是空的：{root}", file=sys.stderr)
        return 2
    web = root / "webgal"
    web.mkdir(parents=True)

    with zipfile.ZipFile(engine_zip(args.engine_zip)) as z:
        names = z.namelist()
        # 有的发布包外面多套一层目录
        prefix = ""
        if "index.html" not in names:
            hit = [n for n in names if n.endswith("/index.html") and n.count("/") == 1]
            if not hit:
                print("压缩包里找不到 index.html，不像 WebGAL 网页版发布包", file=sys.stderr)
                return 2
            prefix = hit[0][: -len("index.html")]
        for n in names:
            if not n.startswith(prefix) or n.endswith("/"):
                continue
            rel = n[len(prefix):]
            parts = rel.replace("\\", "/").split("/")
            if (not rel or rel.startswith(("/", "\\")) or ".." in parts
                    or re.match(r"^[A-Za-z]:", rel)):
                raise ValueError(f"引擎压缩包包含不安全路径：{n}")
            dst = (web / Path(*parts)).resolve()
            if not dst.is_relative_to(web.resolve()):
                raise ValueError(f"引擎压缩包路径超出项目目录：{n}")
            dst.parent.mkdir(parents=True, exist_ok=True)
            with z.open(n) as src, open(dst, "wb") as out:
                shutil.copyfileobj(src, out)

    game = web / "game"
    for sub in ("scene", "background", "figure", "bgm", "vocal", "video"):
        d = game / sub
        if d.exists():
            shutil.rmtree(d)
        d.mkdir(parents=True)
    for f in ("flowchart.json",):
        (game / f).unlink(missing_ok=True)

    key = "".join(random.choice(string.ascii_lowercase + string.digits) for _ in range(10))
    (game / "config.txt").write_text(
        f"Game_name:{args.title};\nGame_key:{key};\nTitle_img:title.webp;\n"
        "Enable_Appreciation:true;\nEnable_Continue:true;\nEnable_flowchart:false;\nDefault_Language:zh_CN;\n",
        encoding="utf-8",
    )
    shutil.copy(TPL / "start.txt", game / "scene" / "start.txt")
    shutil.copy(TPL / "end_sample.txt", game / "scene" / "end_sample.txt")
    fill = lambda p: p.read_text(encoding="utf-8").replace("{TITLE}", args.title)  # noqa: E731
    (root / "gal.json").write_text(fill(TPL / "gal.json"), encoding="utf-8")
    shutil.copy(TPL / "image_manifest.json", root / "image_manifest.json")
    (root / "docs").mkdir()
    (root / "docs" / "DESIGN.md").write_text(fill(TPL / "DESIGN.md"), encoding="utf-8")
    for d in ("design/ref", "design/sheets", "design/review"):
        (root / d).mkdir(parents=True)
    (root / ".gitignore").write_text(".env\ndesign/sprites_raw/\ndesign/.gen_log.json\nnode_modules/\n", encoding="utf-8")

    print(f"已建好：{root}")
    print("  webgal/            引擎 + game/（剧本在 game/scene/）")
    print("  gal.json           人物表、剧情检查配置")
    print("  image_manifest.json 美术清单")
    print("  docs/DESIGN.md     设计文档模板")
    print("下一步：node <技能>/scripts/make_placeholders.mjs 补占位图；python3 -m http.server 8080 -d webgal 预览")
    return 0


if __name__ == "__main__":
    sys.exit(main())
