# WebGAL 4.6.x 剧本速查与坑

剧本在 `webgal/game/scene/*.txt`，入口 `start.txt`。一行一条语句，**行尾必须有半角 `;`**，`;` 后面是注释。

## 常用语句

| 写法 | 作用 |
|---|---|
| `:这是旁白。;` | 旁白（说话人为空） |
| `林晚星:你好。;` | 台词；下一行没写名字时沿用上一个说话人 |
| `changeBg:bg_gate.webp -next;` | 换背景；`-next` = 不等点击直接执行下一句 |
| `changeBg:none;` | 清背景 |
| `changeFigure:wanxing_smile.png -left -next;` | 立绘，位置 `-left` / 不写（中间）/ `-right` |
| `changeFigure:none -left -next;` | 清某个位置的立绘 |
| `choose:选项一:label_a\|选项二:act2.txt;` | 选项；目标是本文件的 label 或另一个场景文件 |
| `choose:(aff>=3)[focus>2]->特别选项:label_x\|普通:label_y;` | `(显示条件)[可点条件]->` |
| `label:label_a;` / `jumpLabel:label_a;` | 标签 / 跳转（只在本文件内） |
| `changeScene:act2.txt;` | 换场景（不回来） |
| `callScene:side.txt;` | 调用场景，执行完回到下一句 |
| `setVar:aff=0;` `setVar:aff=aff+1;` | 变量（本周目） |
| `setVar:epi_a=1 -global;` | 全局变量（跨周目、跨存档，用来解锁日后谈、通关标记） |
| `任意语句 -when=aff>=7&&anx<=3;` | 条件执行；没定义的变量按字符串比较，结果为 false |
| `intro:第一行\|第二行\|第三行;` | 黑底全屏文字 |
| `unlockCg:cg_x.webp -name=名字 -series=系列;` | 解锁鉴赏模式 CG |
| `bgm:theme.mp3;` / `bgm:none;` | 背景音乐（文件放 `game/bgm/`） |
| `{aff}` | 在文本里插入变量值 |
| `end;` | 结束，回到标题 |

`config.txt`：`Game_name` / `Game_key`（存档隔离，换游戏一定要改）/ `Title_img` / `Title_bgm` / `Game_Logo` / `Enable_Appreciation` 等。

## 必须避开的坑

1. **文本里禁用半角 `; : , | { }`**，也不要出现「空格+减号」（` -`）。它们会被当成语法，句子被截断，或者变成参数。一律用全角：`；：，｜｛｝`，破折号用 `——`。`check_story.py` 会报出来。
2. 时间写法 `6:40` 也会出事，写成 `6点40` 或 `6：40`。
3. 条件写在 `-when=` 里，`&&` / `||` 中间不要加空格（空格+减号的规则对条件也敏感）。
4. 每个选项分支里至少要有一个 `setVar` 或者场景切换，否则就是「无意义选项」（检查脚本会报错）。确实只是气氛选项时，也要加一个记录变量。
5. 图片名只写文件名，背景/CG 在 `game/background/`，立绘在 `game/figure/`。CG 也是用 `changeBg` 显示。
6. 多结局：结局场景统一叫 `end_*.txt`，检查脚本和冒烟测试都靠这个前缀识别。
7. 全局变量用前缀区分（如 `epi_`），写进 `gal.json` 的 `story.global_prefixes`，否则检查脚本会报「条件变量从未 setVar」。
8. 引擎「快进」不会跳过未读文本，测试只能连点文本框。
9. 网页版必须通过 http 打开（`python3 -m http.server 8080 -d webgal`），直接双击 `index.html` 读不到剧本。

## 场景组织建议

- 一幕一个文件（`act1.txt`），支线用 `callScene` 拉出来（`act1_side.txt`），结局 `end_xxx.txt`，日后谈 `epilogue_xxx.txt`。
- `start.txt` 只做初始化：所有变量 `setVar` 一遍（检查脚本据此认定「变量已初始化」），再 `changeScene` 进第一幕。日后谈入口放在这里，用 `-when=epi_x==1` 控制。
- 在 `start.txt` 顶部用注释列出全部变量的含义，和 `docs/DESIGN.md` 保持一致。
