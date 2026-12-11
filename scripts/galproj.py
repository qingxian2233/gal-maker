"""gal-maker 共用：找项目根目录、读 gal.json / 图像清单 / .env。

项目根目录的认定（按顺序）：
  1. 命令行 --project DIR
  2. 环境变量 GAL_PROJECT
  3. 从当前目录往上找，第一个含 gal.json 或 webgal/game/ 的目录
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent


def find_root(explicit: str | None = None) -> Path:
    if explicit:
        return Path(explicit).resolve()
    if os.environ.get("GAL_PROJECT"):
        return Path(os.environ["GAL_PROJECT"]).resolve()
    here = Path.cwd().resolve()
    for d in [here, *here.parents]:
        if (d / "gal.json").exists() or (d / "webgal" / "game").is_dir():
            return d
    sys.exit("找不到项目：请在项目目录里运行，或加 --project 目录（项目里要有 gal.json 或 webgal/game/）")


def game_dir(root: Path) -> Path:
    return root / "webgal" / "game"


def manifest_path(root: Path) -> Path:
    # 新项目放在根目录；《软糖与草稿纸》那种老布局放在 tools/
    for p in (root / "image_manifest.json", root / "tools" / "image_manifest.json"):
        if p.exists():
            return p
    return root / "image_manifest.json"


def load_gal(root: Path) -> dict:
    p = root / "gal.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def load_manifest(root: Path) -> dict:
    p = manifest_path(root)
    if not p.exists():
        return {"bible": {}, "sizes": {}, "items": []}
    data = json.loads(p.read_text(encoding="utf-8"))
    bible = data.get("bible", {})

    def expand(text: str) -> str:
        for _ in range(3):  # 片段里还可以再引用片段
            text = re.sub(r"\{([A-Z][A-Z0-9_]*)\}", lambda m: bible.get(m.group(1), m.group(0)), text)
        return text

    data["expand"] = expand
    for it in data.get("items", []):
        it["full_prompt"] = expand(it.get("prompt", ""))
    return data


def _read_env_file(path: Path) -> dict[str, str]:
    env: dict[str, str] = {}
    if path.exists():
        for raw in path.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            v = v.strip()
            if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
                v = v[1:-1]
            env[k.strip()] = v
    return env


def load_env(root: Path) -> tuple[dict[str, str], list[str]]:
    """技能目录的 .env 是默认值，项目 .env 覆盖它，进程环境变量 IMAGE_* 再覆盖。返回 (env, 用到的文件)。"""
    env: dict[str, str] = {}
    used = []
    for p in (SKILL_DIR / ".env", root / ".env"):
        got = _read_env_file(p)
        if got:
            used.append(str(p))
        env.update({k: v for k, v in got.items() if v != ""})
    for k, v in os.environ.items():
        if k.startswith("IMAGE_") and v:
            env[k] = v
    return env, used
