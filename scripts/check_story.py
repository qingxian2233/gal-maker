#!/usr/bin/env python3
"""
gal-maker 剧本检查 + 分支模拟器（WebGAL 4.6.x 剧本）
====================================================

一、静态检查（lint）
  - 引用的背景/立绘/CG 是否在图像清单里、磁盘上是否存在
  - jumpLabel / choose 的目标标签或场景文件是否存在
  - 文本里是否混入会被 WebGAL 误解析的半角符号（: | { } 以及「空格+减号」）
  - 每个选项是否「有意义」：目标分支内必须改变变量或切换场景
  - 条件里用到的变量是否被初始化过

二、分支模拟
  - 按 WebGAL 的规则执行 setVar / -when / choose / jumpLabel / callScene / changeScene
  - 均匀随机选择跑若干次完整游玩（蒙特卡洛）：结局分布、本周目字数、估算时长
  - 按 gal.json 里的「性格策略」各跑一遍，确认每个结局都能被有意达成

项目配置（gal.json 的 story 段，全部可选）：
  start           入口场景，默认 start.txt
  ending_prefix   结局场景文件名前缀，默认 end_（进入这种场景就算到达结局）
  endings         需要可达的结局文件列表；不写就取 scene/ 里所有 end_*.txt
  global_prefixes 用 -global 存的变量前缀（条件里用到它们不报「从未 setVar」）
  core_vars       策略打分看的变量
  policies        { "策略名": { "变量": 权重, ... } }，每次选使这些变量加权变化最大的选项
  bonus_scenes    只在结局后追加的场景（如日后谈），单独统计字数
  chars_per_min   阅读速度，默认 300

  avoid_prefix    策略不走进这种前缀的结局（如 end_dead_，死亡结局多的作品用）
  true_ending     多周目模拟的目标结局（依赖全局变量解锁的真结局用）

用法：check_story.py [--project DIR] [--strict] [--samples=3000] [--no-exhaustive] [--export-paths=/tmp/paths.json]
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from galproj import find_root, game_dir, load_gal, load_manifest, manifest_path  # noqa: E402


def _arg(name):
    for i, a in enumerate(sys.argv):
        if a.startswith(f"--{name}="):
            return a.split("=", 1)[1]
        if a == f"--{name}" and i + 1 < len(sys.argv):
            return sys.argv[i + 1]
    return None


ROOT = find_root(_arg("project"))
GAME = game_dir(ROOT)
SCENE = GAME / "scene"
HAS_MANIFEST = manifest_path(ROOT).exists()
MANIFEST = load_manifest(ROOT)
MANIFEST_FILES = {it["file"] for it in MANIFEST["items"]}
STORY = load_gal(ROOT).get("story", {})
START = STORY.get("start", "start.txt")
END_PREFIX = STORY.get("ending_prefix", "end_")
GLOBAL_PREFIXES = tuple(STORY.get("global_prefixes", []))

COMMANDS = {
    "changeBg", "changeFigure", "bgm", "playVideo", "pixiPerform", "pixiInit", "intro", "miniAvatar",
    "changeScene", "choose", "end", "setComplexAnimation", "label", "jumpLabel", "chooseLabel", "setVar",
    "callScene", "showVars", "unlockCg", "unlockBgm", "filmMode", "setTextbox", "setAnimation",
    "playEffect", "setTempAnimation", "setTransform", "setTransition", "getUserInput", "applyStyle", "wait",
}
KNOWN_ARGS = {
    "next", "when", "left", "right", "id", "global", "local", "name", "series", "delayTime", "hold",
    "fontSize", "animation", "backgroundColor", "fontColor", "notend", "concat", "volume", "enter",
    "exit", "transform", "duration", "target", "continue", "defaultChoose", "speaker", "clear",
}
CHARS_PER_MIN = STORY.get("chars_per_min", 300)  # 视觉小说常见阅读速度（含点击、看图的停顿）

errors: list[str] = []
warnings: list[str] = []


# ---------------------------------------------------------------- parsing
class Stmt:
    __slots__ = ("cmd", "speaker", "content", "args", "line", "file", "chars", "when")

    def __init__(self, cmd, speaker, content, args, line, file):
        self.cmd, self.speaker, self.content, self.args, self.line, self.file = cmd, speaker, content, args, line, file
        self.when = str(args["when"]) if "when" in args else None
        if cmd == "say":
            self.chars = len(re.sub(r"\s", "", content))
        elif cmd == "intro":
            self.chars = len(re.sub(r"[\s|]", "", content))
        else:
            self.chars = 0


def strip_comment(raw: str) -> str:
    out, i = [], 0
    while i < len(raw):
        c = raw[i]
        if c == "\\" and i + 1 < len(raw):
            out.append(raw[i : i + 2])
            i += 2
            continue
        if c == ";":
            break
        out.append(c)
        i += 1
    return "".join(out).strip()


def parse_file(name: str) -> list[Stmt]:
    stmts = []
    for no, raw in enumerate((SCENE / name).read_text(encoding="utf-8").splitlines(), 1):
        line = strip_comment(raw)
        if not line:
            continue
        parts = line.split(" -")
        head, args = parts[0], {}
        for a in parts[1:]:
            if "=" in a:
                k, v = a.split("=", 1)
                args[k.strip()] = v.strip()
            else:
                args[a.strip()] = True
        if ":" in head:
            pre, content = head.split(":", 1)
        else:
            pre, content = "", head
        if pre in COMMANDS:
            cmd, speaker = pre, None
        elif pre.strip() == "end" and content == "":
            cmd, speaker = "end", None
        else:
            cmd, speaker = "say", pre
        if head.strip() == "end":
            cmd, speaker, content = "end", None, ""
        stmts.append(Stmt(cmd, speaker, content.strip(), args, no, name))
    return stmts


SCENES = {p.name: parse_file(p.name) for p in sorted(SCENE.glob("*.txt"))}
LABELS = {f: {s.content: i for i, s in enumerate(ss) if s.cmd == "label"} for f, ss in SCENES.items()}


def parse_choose(content: str):
    opts = []
    for raw in content.split("|"):
        show = enable = None
        m = re.match(r"^\s*(\((.*?)\))?(\[(.*?)\])?\s*->(.*)$", raw)
        body = raw
        if m and (m.group(1) or m.group(3)):
            show, enable, body = m.group(2), m.group(4), m.group(5)
        text, _, target = body.rpartition(":")
        opts.append({"show": show, "enable": enable, "text": text.strip(), "target": target.strip()})
    return opts


# ---------------------------------------------------------------- expressions (mirror WebGAL ep())
TOKEN_RE = re.compile(r"(>=|<=|==|!=|&&|\|\||[+\-*/()><!])")


def eval_expr(expr: str, env: dict):
    out = []
    for tok in TOKEN_RE.split(expr):
        t = tok.strip()
        if not t:
            continue
        if t == "&&":
            out.append(" and ")
        elif t == "||":
            out.append(" or ")
        elif t == "!":
            out.append(" not ")
        elif re.search(r"[a-zA-Z]", t):
            if t in ("true", "false"):
                out.append("True" if t == "true" else "False")
            else:
                out.append(repr(env[t]) if t in env else repr(t))
        else:
            out.append(t)
    try:
        return eval("".join(out), {"__builtins__": {}}, {})
    except TypeError:
        return False  # 字符串和数字比较：在 JS 里是 false


def eval_setvar_value(expr: str, env: dict):
    expr = expr.strip()
    if re.search(r"[+\-*/()]", expr):
        return eval_expr(expr, env)
    if expr in ("true", "false"):
        return expr == "true"
    try:
        return int(expr) if re.fullmatch(r"-?\d+", expr) else float(expr)
    except ValueError:
        return env.get(expr, expr)


# ---------------------------------------------------------------- lint
def text_hazards(s: Stmt, text: str, where: str):
    for ch in (":", "|", "{", "}"):
        if ch in text:
            warnings.append(f"{s.file}:{s.line} {where}里含半角「{ch}」，可能被 WebGAL 误解析：{text[:30]}")


def lint():
    set_vars = set()
    for f, ss in SCENES.items():
        for s in ss:
            if s.cmd == "setVar":
                set_vars.add(s.content.split("=", 1)[0].strip())

    for f, ss in SCENES.items():
        # 死代码：无条件 jumpLabel / changeScene / end 之后、下一个 label 之前的语句永远执行不到
        for idx, s in enumerate(ss[:-1]):
            if s.cmd in ("jumpLabel", "changeScene", "end") and "when" not in s.args:
                nxt = ss[idx + 1]
                if nxt.cmd != "label":
                    errors.append(f"{f}:{nxt.line} 这一句执行不到（上一句 {s.cmd} 无条件跳走了，中间缺 label）")
    for f, ss in SCENES.items():
        for idx, s in enumerate(ss):
            for k in s.args:
                if k not in KNOWN_ARGS and not k.endswith((".mp3", ".ogg", ".wav")):
                    warnings.append(f"{f}:{s.line} 未知参数 -{k}（文本里是不是有「空格+减号」？）")
            if "when" in s.args:
                for tok in TOKEN_RE.split(str(s.args["when"])):
                    t = tok.strip()
                    if re.match(r"^[a-zA-Z_]\w*$", t) and t not in ("true", "false") and t not in set_vars and not (GLOBAL_PREFIXES and t.startswith(GLOBAL_PREFIXES)):
                        errors.append(f"{f}:{s.line} 条件变量 {t} 从未被 setVar")
            if s.cmd in ("changeBg", "unlockCg") and s.content not in ("", "none"):
                rel = f"background/{s.content}"
                if HAS_MANIFEST and rel not in MANIFEST_FILES:
                    errors.append(f"{f}:{s.line} {rel} 不在图像清单里")
                elif not (GAME / rel).exists():
                    warnings.append(f"{f}:{s.line} {rel} 尚未生成（先运行 make_placeholders.mjs 或 gen_images.py）")
            if s.cmd == "changeFigure" and s.content not in ("", "none"):
                rel = f"figure/{s.content}"
                if HAS_MANIFEST and rel not in MANIFEST_FILES:
                    errors.append(f"{f}:{s.line} {rel} 不在图像清单里")
                elif not (GAME / rel).exists():
                    warnings.append(f"{f}:{s.line} {rel} 尚未生成")
            if s.cmd in ("changeScene", "callScene") and not (SCENE / s.content).exists():
                errors.append(f"{f}:{s.line} 场景 {s.content} 不存在")
            if s.cmd == "jumpLabel" and s.content not in LABELS[f]:
                errors.append(f"{f}:{s.line} 标签 {s.content} 不存在")
            if s.cmd == "say":
                text_hazards(s, s.content, "台词")
            if s.cmd == "intro":
                text_hazards(s, s.content.replace("|", ""), "intro")
            if s.cmd == "choose":
                for o in parse_choose(s.content):
                    text_hazards(s, o["text"], "选项")
                    tgt = o["target"]
                    if tgt.endswith(".txt"):
                        if not (SCENE / tgt).exists():
                            errors.append(f"{f}:{s.line} 选项目标场景 {tgt} 不存在")
                        continue
                    if tgt not in LABELS[f]:
                        errors.append(f"{f}:{s.line} 选项目标标签 {tgt} 不存在")
                        continue
                    # 「有意义」检查：分支块内必须有 setVar / 场景切换 / 结束
                    j = LABELS[f][tgt] + 1
                    meaningful = False
                    while j < len(ss) and ss[j].cmd not in ("label",):
                        if ss[j].cmd in ("setVar", "changeScene", "callScene", "end"):
                            meaningful = True
                            break
                        if ss[j].cmd == "jumpLabel" and "when" not in ss[j].args:
                            break
                        j += 1
                    if not meaningful and not tgt.endswith("_title"):
                        errors.append(f"{f}:{s.line} 选项「{o['text']}」→{tgt} 没有改变任何变量或场景（无意义选项）")


# ---------------------------------------------------------------- simulator
CORE = tuple(STORY.get("core_vars", []))


def chars_of(s: Stmt) -> int:
    return s.chars


def freeze(d: dict):
    return tuple(sorted(d.items()))


def step_to_choice(file, idx, stack, env, genv):
    """执行到下一个选择点或结局。返回 (kind, payload, chars, file, idx, stack, env, genv, endings_seen)"""
    env, genv, stack = dict(env), dict(genv), list(stack)
    chars, seen = 0, []
    if idx == 0 and (file.startswith(END_PREFIX) or file in STORY.get("bonus_scenes", [])):
        seen.append(file)
    guard = 0
    while True:
        guard += 1
        if guard > 100000:
            raise RuntimeError("疑似死循环")
        ss = SCENES[file]
        if idx >= len(ss):
            if stack:
                file, idx = stack.pop()
                continue
            return ("end", None, chars, file, idx, tuple(stack), env, genv, seen)
        s = ss[idx]
        c = s.cmd
        if s.when is not None or c in ("setVar", "choose"):
            allenv = {**genv, **env}
            if s.when is not None and not eval_expr(s.when, allenv):
                idx += 1
                continue
        chars += s.chars
        if c == "setVar":
            k, v = s.content.split("=", 1)
            val = eval_setvar_value(v, allenv)
            if s.args.get("global"):
                genv[k.strip()] = val
            else:
                env[k.strip()] = val
            idx += 1
        elif c == "jumpLabel":
            idx = LABELS[file][s.content]
        elif c == "changeScene":
            file, idx = s.content, 0
            if file.startswith(END_PREFIX) or file in STORY.get("bonus_scenes", []):
                seen.append(file)
        elif c == "callScene":
            stack.append((file, idx + 1))
            file, idx = s.content, 0
        elif c == "choose":
            opts = [o for o in parse_choose(s.content) if not o["show"] or eval_expr(o["show"], allenv)]
            return ("choice", (file, idx, opts), chars, file, idx, tuple(stack), env, genv, seen)
        elif c == "end":
            return ("end", None, chars, file, idx, tuple(stack), env, genv, seen)
        else:
            idx += 1


def take(file, idx, opt):
    tgt = opt["target"]
    if tgt.endswith(".txt"):
        return tgt, 0
    return file, LABELS[file][tgt]


def ending_name(seen):
    ends = [x for x in seen if x.startswith(END_PREFIX)]
    return ends[-1] if ends else "(none)"


def monte_carlo(n: int, seed: int = 20261205):
    """均匀随机选择 n 次完整游玩，统计结局分布与本周目阅读量。"""
    import random
    rng = random.Random(seed)
    stats: dict = {}
    for _ in range(n):
        file, idx, stack, env, genv = START, 0, (), {}, {}
        total, seen_all = 0, []
        while True:
            kind, payload, chars, file, idx, stack, env, genv, seen = step_to_choice(file, idx, stack, env, genv)
            total += chars
            seen_all += seen
            if kind == "end" or any(x.startswith(END_PREFIX) for x in seen_all):
                break
            f, i, opts = payload
            file, idx = take(f, i, rng.choice(opts))
        name = ending_name(seen_all)
        st = stats.setdefault(name, [0, 0, 10**9, 0])
        st[0] += 1
        st[1] += total
        st[2] = min(st[2], total)
        st[3] = max(st[3], total)
    return stats


def run_policy(score_fn, genv=None):
    file, idx, stack, env, genv = START, 0, (), {}, dict(genv or {})
    total, seen_all, path = 0, [], []
    while True:
        kind, payload, chars, file, idx, stack, env, genv, seen = step_to_choice(file, idx, stack, env, genv)
        total += chars
        seen_all += seen
        if kind == "end" or any(x.startswith(END_PREFIX) for x in seen_all):
            if kind == "choice" and any(x.startswith(END_PREFIX) for x in seen_all):
                pass
            return ending_name(seen_all), env, total, path
        f, i, opts = payload
        best = max(opts, key=lambda o: _scored(score_fn, f, i, o, stack, env, genv))
        path.append(best["text"])
        file, idx = take(f, i, best)


AVOID = STORY.get("avoid_prefix")


def _scored(score_fn, f, i, o, stack, env, genv):
    """策略打分；会直接走进 avoid_prefix 结局（如死亡结局）的选项给极低分。"""
    if AVOID:
        nf, ni = take(f, i, o)
        if nf.startswith(AVOID):
            return -1e9
        seen = step_to_choice(nf, ni, stack, env, genv)[8]
        if any(x.startswith(AVOID) for x in seen):
            return -1e9
    return score_fn(preview(f, i, o, stack, env, genv))


def preview(f, i, o, stack, env, genv):
    """预估一个选项的直接变量变化（执行到下一个选择点为止）。"""
    nf, ni = take(f, i, o)
    _, _, _, _, _, _, env2, _, _ = step_to_choice(nf, ni, stack, env, genv)
    return {k: env2.get(k, 0) - env.get(k, 0) for k in CORE}


def global_vars_in_conditions():
    names = set()
    for ss in SCENES.values():
        for st in ss:
            exprs = [st.when] if st.when else []
            if st.cmd == "choose":
                exprs += [o["show"] for o in parse_choose(st.content) if o["show"]]
            for e in exprs:
                for tok in TOKEN_RE.split(e):
                    t = tok.strip()
                    if GLOBAL_PREFIXES and t.startswith(GLOBAL_PREFIXES):
                        names.add(t)
    return names


def exhaustive(genv0: dict, limit: int = 300000, need=None):
    """穷举所有选项组合（按状态去重），返回可达结局集合；need 全部找到或超过 limit 个状态就停。"""
    reached, seen_states = set(), set()
    todo = [(START, 0, (), {}, dict(genv0))]
    while todo:
        file, idx, stack, env, genv = todo.pop()
        kind, payload, _, file, idx, stack, env, genv, seen = step_to_choice(file, idx, stack, env, genv)
        ends = [x for x in seen if x.startswith(END_PREFIX)]
        if ends:
            reached.add(ends[-1])
            if need and need <= reached:
                break
            continue
        if kind == "end":
            reached.add("(none)")
            continue
        key = (file, idx, stack, freeze(env), freeze(genv))
        if key in seen_states:
            continue
        seen_states.add(key)
        if len(seen_states) > limit:
            print(f"  （状态数超过 {limit}，提前停止）")
            break
        f, i, opts = payload
        for o in opts:
            nf, ni = take(f, i, o)
            todo.append((nf, ni, stack, env, genv))
    return reached, len(seen_states)


def ngplus(players: int = 300, max_runs: int = 80, seed: int = 7):
    """多周目玩家：全局变量跨局保留；优先选「带全局条件」的选项（似曾相识 / 按章重开里最靠后的一项），
    不再选已经死过的那个结局入口，其余随机。统计第几周目第一次看到 true_ending。"""
    import random
    target = STORY.get("true_ending")
    if not target:
        return None
    rng = random.Random(seed)
    runs_needed, first_end = [], {}
    for _ in range(players):
        genv, dead_seen = {}, set()
        for run in range(1, max_runs + 1):
            file, idx, stack, env = START, 0, (), {}
            got = None
            while True:
                kind, payload, _, file, idx, stack, env, genv, seen = step_to_choice(file, idx, stack, env, genv)
                ends = [x for x in seen if x.startswith(END_PREFIX)]
                if ends or kind == "end":
                    got = ends[-1] if ends else "(none)"
                    break
                f, i, opts = payload
                mem = [o for o in opts if o["show"] and GLOBAL_PREFIXES and any(p in o["show"] for p in GLOBAL_PREFIXES)]
                fresh = [o for o in opts if o["target"] not in dead_seen]
                if mem:
                    o = mem[-1]
                else:
                    o = rng.choice(fresh or opts)
                file, idx = take(f, i, o)
            if run == 1:
                first_end[got] = first_end.get(got, 0) + 1
            dead_seen.add(got)
            if got == target:
                runs_needed.append(run)
                break
    return runs_needed, first_end, players


def _policy(weights: dict):
    return lambda d: sum(w * d.get(k, 0) for k, w in weights.items())


POLICIES = {name: _policy(w) for name, w in STORY.get("policies", {}).items()}


def main():
    strict = "--strict" in sys.argv
    lint()
    total_chars = sum(chars_of(s) for ss in SCENES.values() for s in ss)
    print(f"场景文件 {len(SCENES)} 个，台词/旁白合计 {total_chars} 字")
    for e in errors:
        print("  [错误]", e)
    for w in warnings[:40]:
        print("  [提醒]", w)
    if len(warnings) > 40:
        print(f"  ……另有 {len(warnings) - 40} 条提醒")

    n = 3000
    for arg in sys.argv:
        if arg.startswith("--samples="):
            n = int(arg.split("=", 1)[1])
    print(f"\n== 均匀随机选择 {n} 次完整游玩的结局分布 ==")
    res = monte_carlo(n)
    for name, (cnt, tot, mn, mx) in sorted(res.items(), key=lambda x: -x[1][0]):
        avg = tot / cnt
        print(f"  {name:<16} {cnt/n*100:6.2f}%   本周目阅读 {mn}–{mx} 字（平均 {avg:.0f} 字 ≈ {avg/CHARS_PER_MIN:.0f} 分钟）")

    exported = {}
    reached = set(res)
    if POLICIES:
        print("\n== 策略验证 ==")
        for label, fn in POLICIES.items():
            end, env, chars, path = run_policy(fn)
            reached.add(end)
            key = end[len(END_PREFIX):] if end.startswith(END_PREFIX) else end
            key = key.rsplit(".", 1)[0]
            exported.setdefault(key, {"expect": end, "policy": label, "path": path})
            core = " ".join(f"{k}={env.get(k)}" for k in CORE)
            print(f"  {label}\n    → {end}  [{core}]  {chars} 字 ≈ {chars/CHARS_PER_MIN:.0f} 分钟")
    else:
        print("\n（gal.json 没有 story.policies，跳过策略验证）")

    if "--no-exhaustive" not in sys.argv:
        print("\n== 穷举可达性 ==")
        gl = global_vars_in_conditions()
        need_all = set(STORY.get("endings") or [f for f in SCENES if f.startswith(END_PREFIX)])
        r0, n0 = exhaustive({}, need=need_all)
        print(f"  第一周目（没有任何全局变量）：{len(r0)} 个结局可达，{n0} 个状态")
        reached |= r0
        if gl and not need_all <= reached:
            r1, n1 = exhaustive({k: 1 for k in gl}, need=need_all - r0)
            print(f"  全局变量全开（{len(gl)} 个）：{len(r1)} 个结局可达，{n1} 个状态")
            only = sorted((r1 - r0) & need_all)
            if only:
                print(f"  只有多周目才能到达：{', '.join(only)}")
            reached |= r1
    ng = ngplus()
    if ng:
        need, first, players = ng
        print(f"\n== 多周目模拟（{players} 名玩家，全局变量跨局保留，优先选似曾相识）==")
        if need:
            need.sort()
            print(f"  {len(need)}/{players} 人看到 {STORY['true_ending']}；所需周目 中位数 {need[len(need)//2]}，平均 {sum(need)/len(need):.1f}，最少 {need[0]}，最多 {need[-1]}")
        else:
            print(f"  没有人看到 {STORY['true_ending']}")

    for arg in sys.argv:
        if arg.startswith("--export-paths="):
            Path(arg.split("=", 1)[1]).write_text(json.dumps(exported, ensure_ascii=False, indent=1), encoding="utf-8")
            print(f"\n已导出各结局的选项路径 → {arg.split('=', 1)[1]}（供 smoke_test.mjs 使用）：{', '.join(exported) or '无'}")

    bonus = [f for f in STORY.get("bonus_scenes", []) if f in SCENES]
    if bonus:
        epi = sum(chars_of(s) for f in bonus for s in SCENES[f]) // len(bonus)
        print(f"\n追加场景（{', '.join(bonus)}）平均 {epi} 字 ≈ {epi/CHARS_PER_MIN:.0f} 分钟")
    need = set(STORY.get("endings") or [f for f in SCENES if f.startswith(END_PREFIX)])
    if need - reached and "--no-exhaustive" in sys.argv:
        print(f"\n（跳过了穷举，随机抽样没碰到：{sorted(need - reached)}；去掉 --no-exhaustive 再确认）")
    elif need - reached:
        errors.append(f"以下结局不可达：{sorted(need - reached)}")
        print("  [错误]", errors[-1])
    return 1 if errors or (strict and warnings) else 0


if __name__ == "__main__":
    sys.exit(main())
