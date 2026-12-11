#!/usr/bin/env python3
"""打投稿包：检查 WebGAL 工程能不能在墨水屏上玩，然后把 game 文件夹打成 zip，拿去投稿网站上传。

用法（在项目目录里）：
  python3 pack_submit.py [--project 目录] [--out 文件.zip] [--keep-media] [--check-only]

投稿网站（默认 https://gal.qingxiancode.top）收 WebGAL 工程 zip，服务器会自动转成阅读器「Galgame 引擎」的格式。
这里的检查只是提前发现问题，最终以网站转换后给的「导出报告」为准。

检查项：
  错误（必须修）：缺 config.txt / scene、引用的图片不存在、两张图去掉扩展名后重名（卡上文件名不分大小写）、
                  zip 超过网站上限、估算的设备包超过 8 MB
  提醒：不支持的指令（playVideo / getUserInput / setTextbox）、单句太长、图片格式不常见、没有标题图
  信息：墨水屏上会忽略的演出指令（bgm、动画、特效……）
"""
from __future__ import annotations

import argparse
import re
import sys
import zipfile
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from galproj import find_root, game_dir  # noqa: E402

SITE = "https://gal.qingxiancode.top"
MAX_UPLOAD_MB = 95          # 网站单次上传上限（Cloudflare 免费版 100 MB）
MAX_PACK = 8 * 1024 * 1024  # 设备下载上限，转换后的游戏包不能超过它
PER_IMAGE = 45 * 1024       # 实测：每张图转成横竖两份黑白位图并压缩后约 40–45 KB
LONG_LINE = 80              # 墨水屏一屏字少，单句超过这么多字建议拆开

# 与 inkgal 编译器（compiler/script.mjs）保持一致
IGNORED = {
    "miniAvatar", "bgm", "playEffect", "setAnimation", "setTransform", "pixiPerform", "pixiInit",
    "setFilter", "filmMode", "wait", "showVars", "unlockBgm", "setComplexAnimation",
    "applyStyle", "setTempAnimation", "comment", "vocal",
}
UNSUPPORTED = {"playVideo", "getUserInput", "setTextbox"}
SUPPORTED = {
    "say", "changeBg", "changeFigure", "setVar", "label", "jumpLabel", "changeScene",
    "callScene", "choose", "intro", "unlockCg", "end",
}
KNOWN = IGNORED | UNSUPPORTED | SUPPORTED
IMG_EXT = {".png", ".jpg", ".jpeg", ".webp"}
MEDIA_DIRS = {"bgm", "vocal", "video"}  # 墨水屏不播放，默认不打进投稿包
JUNK = {".DS_Store", "Thumbs.db", "desktop.ini"}


def strip_comment(line: str) -> str:
    # WebGAL：分号后面是注释
    i = line.find(";")
    return line if i < 0 else line[:i]


def safe_key(name: str) -> str:
    # 与 export-card.mjs 的 safeKey 一致：去扩展名、非法字符换成 _、纯数字加 n
    key = re.sub(r'[\\/:*?"<>|\t\n]', "_", Path(name).stem)
    key = re.sub(r"^\.+", "_", key)
    if re.fullmatch(r"\d+", key):
        key = "n" + key
    return key or "img"


def main() -> int:
    ap = argparse.ArgumentParser(description="检查并打包投稿用的 WebGAL 工程 zip")
    ap.add_argument("--project")
    ap.add_argument("--out", help="输出 zip，默认 <项目>/dist/<游戏名>-投稿.zip")
    ap.add_argument("--keep-media", action="store_true", help="把 bgm/ vocal/ video/ 也打进去（墨水屏用不到，默认不打）")
    ap.add_argument("--check-only", action="store_true", help="只检查，不打包")
    a = ap.parse_args()

    root = find_root(a.project)
    game = game_dir(root)
    if not game.is_dir() and (root / "config.txt").exists():
        game = root  # 直接给的就是 game 文件夹
    errors: list[str] = []
    warns: list[str] = []

    cfg: dict[str, str] = {}
    if not (game / "config.txt").exists() or not (game / "scene").is_dir():
        print(f"错误：{game} 里要有 config.txt 和 scene/ 文件夹（WebGAL 的 game 目录）")
        return 1
    for raw in (game / "config.txt").read_text(encoding="utf-8", errors="replace").splitlines():
        line = strip_comment(raw).strip()
        if ":" in line:
            k, v = line.split(":", 1)
            cfg[k.strip()] = v.strip()
    name = cfg.get("Game_name") or root.name

    # ---- 扫剧本 ----
    used: dict[str, set[str]] = {"background": set(), "figure": set()}
    ignored: Counter = Counter()
    unsupported: Counter = Counter()
    unknown: Counter = Counter()
    long_lines: list[str] = []
    script_bytes = 0
    for f in sorted((game / "scene").rglob("*.txt")):
        rel = f.relative_to(game / "scene").as_posix()
        text = f.read_text(encoding="utf-8", errors="replace")
        script_bytes += len(text.encode("utf-8"))
        for n, raw in enumerate(text.splitlines(), 1):
            line = strip_comment(raw).strip()
            if not line:
                continue
            m = re.match(r"^([A-Za-z_]\w*)\s*:(.*)$", line)
            cmd, body = (m.group(1), m.group(2)) if m else (None, line)
            if cmd and cmd not in KNOWN:
                cmd = None  # 「角色名:台词」里的角色名恰好是英文
            if cmd is None or cmd == "say":
                speech = body if cmd else (line.split(":", 1)[1] if ":" in line else line)
                speech = re.sub(r"\s-\w+(=\S*)?", "", speech).strip()
                if len(speech) > LONG_LINE:
                    long_lines.append(f"{rel}:{n}（{len(speech)} 字）")
                continue
            if cmd in IGNORED:
                ignored[cmd] += 1
            elif cmd in UNSUPPORTED:
                unsupported[cmd] += 1
                warns.append(f"{rel}:{n} {cmd} 在墨水屏上不支持，会被跳过，剧情不能依赖它")
            content = re.split(r"\s-\w", body, maxsplit=1)[0].strip()
            if cmd in ("changeBg", "unlockCg") and content and content != "none":
                used["background"].add(content)
            elif cmd == "changeFigure" and content and content != "none":
                used["figure"].add(content)
    title_img = cfg.get("Title_img")
    if title_img:
        used["background"].add(title_img)
    else:
        warns.append("config.txt 没有 Title_img：阅读器的标题页只显示文字")

    # ---- 图片 ----
    for kind, files in used.items():
        keys: dict[str, str] = {}
        for rel in sorted(files):
            p = game / kind / rel
            if not p.exists():
                errors.append(f"{kind}/{rel} 被剧本引用，但文件不存在")
                continue
            if p.suffix.lower() not in IMG_EXT:
                warns.append(f"{kind}/{rel} 格式少见，建议用 PNG / JPG / WebP")
            k = safe_key(rel).lower()
            if k in keys and keys[k] != rel:
                errors.append(f"{kind}/{rel} 和 {kind}/{keys[k]} 去掉扩展名后重名（卡上文件名不分大小写），改个名字")
            keys[k] = rel
    n_img = len(used["background"]) + len(used["figure"])
    est = n_img * PER_IMAGE + script_bytes * 0.4
    if est > MAX_PACK:
        errors.append(f"估算设备包约 {est / 1048576:.1f} MB（{n_img} 张图），超过 8 MB 上限：减少图片，或把差分很小的 CG 合并")
    elif est > MAX_PACK * 0.75:
        warns.append(f"估算设备包约 {est / 1048576:.1f} MB，接近 8 MB 上限")

    # ---- 报告 ----
    print(f"《{name}》  剧本 {script_bytes // 1024} KB，引用图片 {n_img} 张（背景/CG {len(used['background'])}，立绘 {len(used['figure'])}），估算设备包 {est / 1048576:.1f} MB")
    if long_lines:
        warns.append(f"{len(long_lines)} 句台词超过 {LONG_LINE} 字，墨水屏上要翻好几屏，建议拆开：" + "、".join(long_lines[:8]) + (" …" if len(long_lines) > 8 else ""))
    for e in errors:
        print("  错误：" + e)
    for w in warns:
        print("  提醒：" + w)
    if ignored:
        print("  信息：墨水屏上会忽略的演出指令（不影响剧情就没关系）：" + "，".join(f"{k}×{v}" for k, v in ignored.most_common()))
    if errors:
        print("有错误，先修好再打包。")
        return 1
    if a.check_only:
        print("检查通过（--check-only，没有打包）。")
        return 0

    # ---- 打包：zip 里是 game/ 文件夹 ----
    safe_name = re.sub(r'[\\/:*?"<>|]', "_", name)
    out = Path(a.out) if a.out else root / "dist" / f"{safe_name}-投稿.zip"
    out.parent.mkdir(parents=True, exist_ok=True)
    skipped = 0
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for p in sorted(game.rglob("*")):
            if not p.is_file():
                continue
            parts = p.relative_to(game).parts
            if p.name in JUNK or any(x.startswith(".") for x in parts):
                continue
            if not a.keep_media and parts[0] in MEDIA_DIRS:
                skipped += 1
                continue
            z.write(p, "game/" + "/".join(parts))
    mb = out.stat().st_size / 1048576
    print(f"已打包：{out}（{mb:.1f} MB" + (f"，跳过 {skipped} 个音频/视频文件" if skipped else "") + "）")
    if mb > MAX_UPLOAD_MB:
        print(f"错误：超过网站上传上限 {MAX_UPLOAD_MB} MB。先运行 to_webp.mjs 压缩背景和 CG，再打包。")
        return 1
    print(f"下一步：打开 {SITE} → 登录 → 投稿，上传这个 zip。投稿后看网站给的「导出报告」。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
