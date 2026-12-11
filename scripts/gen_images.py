#!/usr/bin/env python3
"""
gal-maker 生图脚本（OpenAI 兼容图像接口，只用 Python 标准库）
==============================================================

两种用法：

一、按项目清单批量生成（image_manifest.json）
  - 有 refs 的条目（立绘、带人物的 CG、以设定图为参考的变体）：
        POST {IMAGE_BASE_URL}/images/edits  (multipart，把参考图一起上传，保证角色外观一致)
  - 没有 refs 的条目（背景、静物 CG、第一版设定图）：
        POST {IMAGE_BASE_URL}/images/generations
  - type = bg / cg / ui / figure 写进 webgal/game/<file>；type = sheet（设定图）写进项目里的 <file>
  默认只生成「缺失」或「还是占位图」的条目；已生成的要 --force。

    gen_images.py --list
    gen_images.py --type sheet                      # 先出设定图给用户挑
    gen_images.py --type figure                     # 立绘（建议先核对立绘再铺 CG）
    gen_images.py --only cg_first_meet --force      # 重画一张
    gen_images.py --dry-run --only bg_gate          # 只看请求体

二、临时出一张图（不进清单，试画风、试人设、出宣传图）
    gen_images.py --prompt "..." --out design/try/a.png [--ref 参考图.png ...] [--size 1024x1536] [--transparent]
  --prompt 里也可以写 {STYLE} 这类片段，会用项目清单的 bible 展开。

配置：IMAGE_BASE_URL / IMAGE_API_KEY / IMAGE_MODEL 等。
  先读技能目录的 .env（默认网关），再读项目根目录的 .env 覆盖，进程环境变量 IMAGE_* 最后覆盖。
"""
from __future__ import annotations

import argparse
import base64
import concurrent.futures as cf
import hashlib
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

from galproj import find_root, game_dir, load_env, load_manifest, manifest_path  # noqa: E402

ROOT: Path = Path.cwd()
GAME: Path = Path.cwd()
PLACEHOLDER_INDEX: Path = Path.cwd()
GEN_LOG: Path = Path.cwd()
_LOG_LOCK = threading.Lock()


def setup(root: Path) -> None:
    global ROOT, GAME, PLACEHOLDER_INDEX, GEN_LOG
    ROOT = root
    GAME = game_dir(root)
    PLACEHOLDER_INDEX = GAME / ".placeholders.json"
    GEN_LOG = root / "design" / ".gen_log.json"


def env_bool(env: dict[str, str], key: str, default: bool) -> bool:
    v = env.get(key, "").strip().lower()
    if not v:
        return default
    return v in ("1", "true", "yes", "on")


def out_path(item: dict) -> Path:
    """设定图（sheet）写在项目里（design/sheets/...），其余写进 webgal/game/。"""
    return (ROOT if item["type"] == "sheet" else GAME) / item["file"]


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def status_of(item: dict, placeholders: dict[str, str]) -> str:
    p = out_path(item)
    if not p.exists():
        return "missing"
    if placeholders.get(item["file"]) == sha256(p):
        return "placeholder"
    return "generated"


# ---------------------------------------------------------------- http
class ApiError(Exception):
    def __init__(self, status: int, body: str):
        super().__init__(f"HTTP {status}: {body[:500]}")
        self.status = status
        self.body = body


def _mime(data: bytes) -> str:
    return {"png": "image/png", "jpeg": "image/jpeg", "webp": "image/webp"}.get(sniff(data), "application/octet-stream")


def post_multipart(url: str, key: str, body: dict, images: list[Path], timeout: float) -> dict:
    """/images/edits：把定稿设定图作为参考图上传（多张时用 image[] 字段）。"""
    boundary = "----galmaker" + uuid.uuid4().hex
    parts: list[bytes] = []
    for k, v in body.items():
        parts.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode())
    field = "image" if len(images) == 1 else "image[]"
    for img in images:
        parts.append(
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"{field}\"; filename=\"{img.name}\"\r\n"
            f"Content-Type: {_mime(img.read_bytes())}\r\n\r\n".encode() + img.read_bytes() + b"\r\n"
        )
    parts.append(f"--{boundary}--\r\n".encode())
    req = urllib.request.Request(
        url, data=b"".join(parts), method="POST",
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}",
                 "Authorization": f"Bearer {key}", "User-Agent": "gal-maker/1.0"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise ApiError(e.code, e.read().decode("utf-8", "replace")) from None


def post_json(url: str, key: str, body: dict, timeout: float) -> dict:
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {key}",
            "User-Agent": "gal-maker/1.0",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise ApiError(e.code, e.read().decode("utf-8", "replace")) from None


def fetch_bytes(url: str, timeout: float) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "gal-maker/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def sniff(data: bytes) -> str:
    if data.startswith(b"\x89PNG"):
        return "png"
    if data[:3] == b"\xff\xd8\xff":
        return "jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return "unknown"


# ---------------------------------------------------------------- image post-processing (optional, Pillow)
def to_png_and_key(data: bytes, key_white: bool) -> tuple[bytes, str]:
    """返回 (png_bytes, note)。没有 Pillow 时原样返回。"""
    try:
        from PIL import Image  # type: ignore
    except ImportError:
        return data, "未安装 Pillow，按原始字节写入"
    import io

    im = Image.open(io.BytesIO(data)).convert("RGBA")
    note = "转为 PNG"
    if key_white:
        # 从四条边做洪泛填充，把与边缘连通的近白色像素设为透明（不会挖掉衣服内部的白色）
        w, h = im.size
        px = im.load()
        seen = bytearray(w * h)
        stack = [(x, 0) for x in range(w)] + [(x, h - 1) for x in range(w)]
        stack += [(0, y) for y in range(h)] + [(w - 1, y) for y in range(h)]
        thr = 238
        while stack:
            x, y = stack.pop()
            i = y * w + x
            if seen[i]:
                continue
            seen[i] = 1
            r, g, b, a = px[x, y]
            if r >= thr and g >= thr and b >= thr:
                px[x, y] = (r, g, b, 0)
                if x > 0:
                    stack.append((x - 1, y))
                if x < w - 1:
                    stack.append((x + 1, y))
                if y > 0:
                    stack.append((x, y - 1))
                if y < h - 1:
                    stack.append((x, y + 1))
        note += " + 白底抠除"
    out = io.BytesIO()
    im.save(out, "PNG", optimize=True)
    return out.getvalue(), note


# ---------------------------------------------------------------- alpha 修正（纯标准库）
def solidify_alpha(data: bytes, threshold: int = 192) -> tuple[bytes, bool]:
    """有些模型给透明立绘时，人物本体的 alpha 只有 ~250，会让背景隐约透出来。
    把 alpha >= threshold 的像素改成完全不透明；只处理 8 位 RGBA、非隔行的 PNG，其他格式原样返回。"""
    import struct
    import zlib
    if not data.startswith(b"\x89PNG"):
        return data, False
    pos, idat, w, h = 8, b"", 0, 0
    while pos < len(data):
        ln, = struct.unpack(">I", data[pos:pos + 4])
        typ, body = data[pos + 4:pos + 8], data[pos + 8:pos + 8 + ln]
        pos += 12 + ln
        if typ == b"IHDR":
            w, h, bd, ct, _, _, il = struct.unpack(">IIBBBBB", body)
            if (bd, ct, il) != (8, 6, 0):
                return data, False
        elif typ == b"IDAT":
            idat += body
    raw = zlib.decompress(idat)
    stride, bpp = w * 4, 4
    out = bytearray()
    prev = bytearray(stride)
    i = 0
    for _ in range(h):
        f = raw[i]
        i += 1
        line = bytearray(raw[i:i + stride])
        i += stride
        if f == 1:
            for x in range(bpp, stride):
                line[x] = (line[x] + line[x - bpp]) & 255
        elif f == 2:
            for x in range(stride):
                line[x] = (line[x] + prev[x]) & 255
        elif f == 3:
            for x in range(stride):
                a = line[x - bpp] if x >= bpp else 0
                line[x] = (line[x] + ((a + prev[x]) >> 1)) & 255
        elif f == 4:
            for x in range(stride):
                a = line[x - bpp] if x >= bpp else 0
                b = prev[x]
                c = prev[x - bpp] if x >= bpp else 0
                pp = a + b - c
                pa, pb, pc = abs(pp - a), abs(pp - b), abs(pp - c)
                line[x] = (line[x] + (a if pa <= pb and pa <= pc else (b if pb <= pc else c))) & 255
        prev = line                      # 下一行的滤波要用「未修改」的这一行
        fixed = bytearray(line)
        fixed[3::4] = bytes(255 if v >= threshold else v for v in line[3::4])
        out += b"\x00" + fixed
    def chunk(t: bytes, b: bytes) -> bytes:
        return struct.pack(">I", len(b)) + t + b + struct.pack(">I", zlib.crc32(t + b) & 0xFFFFFFFF)
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(bytes(out), 6)) + chunk(b"IEND", b"")
    return png, True


# ---------------------------------------------------------------- core
DEFAULT_SIZES = {"bg": "1536x1024", "cg": "1536x1024", "ui": "1536x1024", "figure": "1024x1536", "sheet": "1536x1024"}


def out_is_webp(item: dict) -> bool:
    return item["file"].endswith(".webp")


def build_body(item: dict, data: dict, env: dict[str, str]) -> dict:
    t = item["type"]
    size_env = {
        "bg": "IMAGE_SIZE_BG",
        "cg": "IMAGE_SIZE_CG",
        "ui": "IMAGE_SIZE_BG",
        "figure": "IMAGE_SIZE_FIGURE",
        "sheet": "IMAGE_SIZE_SHEET",
    }.get(t, "IMAGE_SIZE_BG")
    default_size = DEFAULT_SIZES.get(t, "1536x1024")
    body = {
        "model": env["IMAGE_MODEL"],
        "prompt": item["full_prompt"],
        "n": 1,
        "size": item.get("size") or env.get(size_env) or data.get("sizes", {}).get(t) or default_size,
        "response_format": "b64_json",
    }
    if env.get("IMAGE_QUALITY"):
        body["quality"] = env["IMAGE_QUALITY"]
    if item.get("transparent") or (t == "figure" and env_bool(env, "IMAGE_FIGURE_TRANSPARENT", False)):
        body["background"] = "transparent"
    extra = env.get("IMAGE_EXTRA_JSON", "").strip()
    if extra:
        body.update(json.loads(extra))
    return body


def _append_log(item: dict, env: dict, body: dict, d0: dict) -> None:
    log = {}
    if GEN_LOG.exists():
        log = json.loads(GEN_LOG.read_text(encoding="utf-8"))
    log[item["id"]] = {
        "file": item["file"],
        "model": env["IMAGE_MODEL"],
        "size": body.get("size"),
        "prompt_sha1": hashlib.sha1(item["full_prompt"].encode()).hexdigest(),
        "time": time.strftime("%Y-%m-%d %H:%M:%S"),
        "revised_prompt": d0.get("revised_prompt"),
    }
    GEN_LOG.parent.mkdir(parents=True, exist_ok=True)
    GEN_LOG.write_text(json.dumps(log, ensure_ascii=False, indent=2), encoding="utf-8")



# 某些网关/模型不认识的可选字段：遇到 400 且报错里点名时，去掉后重试一次
DROPPABLE = ("background", "quality", "response_format")


def generate_one(item: dict, data: dict, env: dict[str, str], args) -> tuple[str, str]:
    refs = [ROOT / r for r in item.get("refs", [])] if not args.no_refs else []
    missing = [str(r) for r in refs if not r.exists()]
    if missing:
        return item["id"], f"失败：参考图不存在：{', '.join(missing)}"
    url = env["IMAGE_BASE_URL"].rstrip("/") + ("/images/edits" if refs else "/images/generations")
    timeout = float(env.get("IMAGE_TIMEOUT") or 300)
    body = build_body(item, data, env)
    dropped: list[str] = []

    for attempt in range(1, args.retries + 2):
        try:
            if refs:
                resp = post_multipart(url, env["IMAGE_API_KEY"], body, refs, timeout)
            else:
                resp = post_json(url, env["IMAGE_API_KEY"], body, timeout)
            break
        except ApiError as e:
            low = e.body.lower()
            hit = [k for k in DROPPABLE if k in body and k in low]
            if e.status == 400 and hit:
                for k in hit:
                    body.pop(k, None)
                    dropped.append(k)
                continue
            if e.status in (429, 500, 502, 503, 504) and attempt <= args.retries:
                time.sleep(min(60, 5 * attempt))
                continue
            return item["id"], f"失败：{e}"
        except Exception as e:  # 网络错误
            if attempt <= args.retries:
                time.sleep(min(60, 5 * attempt))
                continue
            return item["id"], f"失败：{e}"
    else:
        return item["id"], "失败：重试次数用尽"

    try:
        d0 = resp["data"][0]
    except (KeyError, IndexError, TypeError):
        return item["id"], f"失败：响应格式不认识：{str(resp)[:300]}"

    if d0.get("b64_json"):
        raw = base64.b64decode(d0["b64_json"])
    elif d0.get("url"):
        # 有些网关忽略 response_format，只给 url。兜底下载，但提醒一下。
        raw = fetch_bytes(d0["url"], timeout)
        dropped.append("(网关未返回 b64_json，已改为下载 url)")
    else:
        return item["id"], f"失败：响应里既没有 b64_json 也没有 url：{str(d0)[:200]}"

    fmt = sniff(raw)
    key_white = item["type"] == "figure" and args.key_white and "background" not in body
    note = ""
    if (fmt != "png" and not out_is_webp(item)) or key_white:
        raw, note = to_png_and_key(raw, key_white)
        if sniff(raw) != "png":
            note += f"（注意：数据是 {fmt}，文件名仍是 .png；浏览器会按内容识别，一般可正常显示）"

    if out_is_webp(item) and sniff(raw) != "webp":
        note += "（目标是 .webp：生成完运行 to_webp.mjs 转码）"
    if item["type"] == "figure" or item.get("transparent"):
        raw, fixed = solidify_alpha(raw)
        if fixed:
            note += "（已把人物本体的 alpha 补满）"

    out = out_path(item)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(out.suffix + ".part")
    tmp.write_bytes(raw)
    tmp.replace(out)

    with _LOG_LOCK:
        _append_log(item, env, body, d0)

    msg = f"完成 → {out.relative_to(ROOT) if out.is_relative_to(ROOT) else out} ({len(raw)//1024} KB)"
    if dropped:
        msg += f"  已省略字段：{', '.join(dropped)}"
    if note:
        msg += f"  {note}"
    return item["id"], msg


def main() -> int:
    ap = argparse.ArgumentParser(description="按清单或临时提示词调用图像接口")
    ap.add_argument("--project", help="项目目录（默认从当前目录往上找 gal.json）")
    ap.add_argument("--only", help="逗号分隔的资源 id")
    ap.add_argument("--type", choices=["bg", "cg", "figure", "ui", "sheet"], help="只处理某一类")
    ap.add_argument("--force", action="store_true", help="覆盖已经生成过的图（默认只替换占位图/缺失图）")
    ap.add_argument("--dry-run", action="store_true", help="只打印请求体，不调用接口")
    ap.add_argument("--list", action="store_true", help="列出清单和每张图的状态")
    ap.add_argument("--retries", type=int, default=2)
    ap.add_argument("--solidify", metavar="FILE", help="只对一张已有的透明 PNG 做 alpha 补满，然后退出")
    ap.add_argument("--no-refs", action="store_true", help="忽略参考图，全部走纯文字生成")
    ap.add_argument("--key-white", action="store_true",
                    help="立绘白底抠透明（需要 Pillow；接口不支持 background=transparent 时用）")
    # 临时出图
    ap.add_argument("--prompt", help="临时出一张图：提示词（可用 {STYLE} 等清单片段）")
    ap.add_argument("--out", help="临时出图的输出路径（相对当前目录）")
    ap.add_argument("--ref", action="append", default=[], help="临时出图的参考图，可重复")
    ap.add_argument("--size", help="临时出图尺寸，例如 1024x1536")
    ap.add_argument("--transparent", action="store_true", help="临时出图请求透明背景")
    args = ap.parse_args()

    if args.solidify:
        p = Path(args.solidify)
        fixed_png, ok = solidify_alpha(p.read_bytes())
        if ok:
            p.write_bytes(fixed_png)
        print("已补满 alpha" if ok else "不是 8 位 RGBA PNG，未改动")
        return 0

    adhoc = bool(args.prompt)
    if adhoc:
        if not args.out:
            print("--prompt 需要配 --out 输出路径", file=sys.stderr)
            return 2
        # 临时出图不强制在项目里：找不到项目就以当前目录为根
        try:
            root = find_root(args.project)
        except SystemExit:
            root = Path.cwd().resolve()
    else:
        root = find_root(args.project)
    setup(root)
    data = load_manifest(root)

    if adhoc:
        out = Path(args.out).resolve()
        item = {
            "id": out.stem, "type": "sheet", "file": str(out), "title": "临时出图",
            "prompt": args.prompt, "full_prompt": data["expand"](args.prompt) if "expand" in data else args.prompt,
            "refs": [str(Path(r).resolve()) for r in args.ref],
        }
        if args.size:
            item["size"] = args.size
        if args.transparent:
            item["transparent"] = True
        items = [item]
        todo = items
    else:
        if not manifest_path(root).exists():
            print(f"项目里没有图像清单：{manifest_path(root)}", file=sys.stderr)
            return 2
        placeholders = {}
        if PLACEHOLDER_INDEX.exists():
            placeholders = json.loads(PLACEHOLDER_INDEX.read_text(encoding="utf-8"))
        items = data["items"]
        if args.only:
            want = {s.strip() for s in args.only.split(",") if s.strip()}
            unknown = want - {it["id"] for it in items}
            if unknown:
                print(f"未知 id：{', '.join(sorted(unknown))}", file=sys.stderr)
                return 2
            items = [it for it in items if it["id"] in want]
        if args.type:
            items = [it for it in items if it["type"] == args.type]
        if args.list:
            for it in items:
                print(f"{status_of(it, placeholders):<12} {it['type']:<7} {it['id']:<24} {it.get('title', '')}")
            return 0
        items = [it for it in items if it.get("ai", True)]
        todo = [it for it in items if args.force or status_of(it, placeholders) != "generated"]
        if not todo:
            print("没有需要生成的图片（已生成的图默认跳过，用 --force 覆盖）。")
            return 0

    env, used = load_env(root)
    if not args.dry_run:
        missing = [k for k in ("IMAGE_BASE_URL", "IMAGE_API_KEY", "IMAGE_MODEL") if not env.get(k)]
        if missing:
            print(f"缺少配置：{', '.join(missing)}。填在项目 .env 或技能目录的 .env 里。", file=sys.stderr)
            return 2
    else:
        env.setdefault("IMAGE_MODEL", "<IMAGE_MODEL>")

    if args.dry_run:
        base = (env.get("IMAGE_BASE_URL") or "<IMAGE_BASE_URL>").rstrip("/")
        for it in todo:
            refs = it.get("refs") if not args.no_refs else []
            print(f"POST {base}{'/images/edits' if refs else '/images/generations'}")
            if refs:
                print(f"  参考图：{', '.join(refs)}")
            print(json.dumps(build_body(it, data, env), ensure_ascii=False, indent=2))
            print(f"  → {out_path(it)}\n")
        return 0

    workers = max(1, int(env.get("IMAGE_CONCURRENCY") or 1))
    print(f"共 {len(todo)} 张，并发 {workers}，模型 {env['IMAGE_MODEL']}（配置：{' + '.join(used) or '环境变量'}）")
    failed = 0
    with cf.ThreadPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(generate_one, it, data, env, args): it for it in todo}
        for f in cf.as_completed(futs):
            iid, msg = f.result()
            if msg.startswith("失败"):
                failed += 1
            print(f"[{iid}] {msg}", flush=True)
    print(f"结束：成功 {len(todo) - failed}，失败 {failed}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
