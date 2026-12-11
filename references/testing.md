# 检查与测试

## 1. 剧本检查（每次改剧本后必跑，约几秒）

```bash
python3 <技能>/scripts/check_story.py [--strict] [--samples=3000] [--export-paths=/tmp/paths.json]
```

- 静态检查：图片 / 场景 / 标签引用，半角符号，无意义选项，未初始化的变量。
- 3000 局随机游玩：结局分布，单周目字数，游玩时长。
- 穷举可达性：按状态去重遍历所有选项组合（第一周目一次、全局变量全开一次），找全结局就停；`--no-exhaustive` 跳过。
- 多周目模拟（`story.true_ending`）：全局变量跨局保留，玩家优先选带全局条件的选项（似曾相识、按章重开），不重复同一个死法，统计第几周目看到真结局。
- `story.avoid_prefix`（如 `end_dead_`）：策略不会选直接走进这类结局的选项。死亡结局多的作品必填，否则策略会一头撞死。
- 选项直接指向 `end_*.txt` 也算到达结局（以前只认 changeScene）。
- 死代码检查：无条件 `jumpLabel` / `changeScene` / `end` 后面、下一个 `label` 之前的语句会报错。往已有剧本里插段落时最容易犯：插在 `label:x;` 上面就进了上一个分支的跳转之后。
- 篇幅要求（如「至少 2 小时」）看的是**最短路线**，不是策略路线或平均值。按字数估算插入段落时普遍会高估 2～3 倍，每插一批就实测一次。
- 按 `gal.json` 的 `story.policies` 跑策略，确认每个结局都可达；`--export-paths` 导出各结局的选项路径，供冒烟测试使用。
- 返回码非 0 = 有错误。

## 2. 真实引擎冒烟测试（可选，较慢）

```bash
python3 <技能>/scripts/check_story.py --export-paths=/tmp/paths.json
python3 -m http.server 8765 -d webgal          # 在项目根目录，后台运行
node <技能>/scripts/smoke_test.mjs --route=<结局 key> --paths=/tmp/paths.json --shots=/tmp/shots
```

- 结局 key = 结局文件名去掉 `end_` 和 `.txt`（例如 `end_yining.txt` → `yining`）。
- 在 `gal.json` 的 `smoke.ending_markers` 里写结局画面一定会出现的文字（比如 `intro` 里的结局名），这样才能确认真的到达结局；`smoke.prefer_choices` 写遇到时优先点的选项（如「进入日后谈」）。
- 截图在 `--shots` 目录，要打开看。
- 长篇一条路线约 20 分钟。`SMOKE_MINUTES` 是总时限，`SMOKE_DEBUG=1` 会定期打印进度。

## 3. 无头 Chrome 环境

- 依赖：在技能的 `scripts/` 目录运行一次 `npm install`（puppeteer）。Chrome 在 `~/.cache/puppeteer/`，没有就运行 `npx puppeteer browsers install chrome-headless-shell`。
- 容器里缺系统库（报 libgbm / libxkbcommon 找不到）时，运行 `scripts/chrome_libs.sh`。它会把库解到 `/tmp/chrome-libs/root`，脚本启动 Chrome 时自动加进 `LD_LIBRARY_PATH`。
- 软件渲染下 2560x1440 的舞台非常慢：冒烟测试默认把 `requestAnimationFrame` 节流到 200 ms（`SMOKE_RAF_MS` 可调）。**不要加 `--disable-gpu`，加了引擎起不来。**
- 标题按钮和选项框是模板编译出来的 emotion 类名，没有稳定的类名。脚本按「可见文字 + 命中测试」找标题按钮，按「z-index 13 + flex」找选项容器。改了 UI 模板后，这两处可能要跟着调整。
- 控制台里 `lib/live2d*.js` 的 404 是官方网页版本身没带 Live2D 运行库，可以忽略。

## 4. Shell 小坑

- `pkill -f 某模式` 会匹配到自己所在的 bash 命令行，把当前 shell 一起杀掉（exit 144）。停后台服务用 `pgrep -af 'http.server 8765' | grep -v pgrep | awk '{print $1}' | xargs -r kill`，或者在**单独一条命令**里用 `pkill -f '[h]ttp.server 8765'`，同一条命令里不能再出现这个端口的原文。
- 同理，用 `pgrep -f` 判断「服务是不是已经在跑」也会命中命令自己而误判为在跑；改用 `curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1:8765/` 检查端口，服务器用单独一条后台命令启动。
