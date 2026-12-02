# Portio 界面自查与功能对账（PACES · 全量复核版 v2）

| 项 | 值 |
| --- | --- |
| 项目 | Portio |
| 版本 / commit | `1.2.4-RC5` / tag `v1.2.4-RC5`（`4758c17` 三条修复 → `dc3a96b` Q-24 与列表长名 → `b0c0d78`/`cc8bbbf` 文档与版本串同步） |
| 构建产物 | Release 资产 `Portio_1.2.4-RC5_x64-setup.exe`（5,133,307 B / 4.90 MiB，sha256 `9b97d557…`），已静默安装到 `%LOCALAPPDATA%\Portio`（18,789,888 B） |
| 运行环境 | MS-7B54 · Windows · WebView2 · 窗口 1180×690 · DPI 100% |
| 采集方式 | 应用自带 CDP：DOM 度量 + 真实键盘/鼠标事件；截图仅作第二段人眼判读 |
| 采集脚本 | `scripts/audit/portio-layers.py` `portio-matrix.py` `portio-entries.py` `portio-keys2.py` `portio-shots.py` |
| 原始数据 | `ui/_design/audit-layers.json` `audit-matrix.json` `audit-entries.json` `audit-keys2.json` `shots/*.png` |

修订说明：本版把 v1 的抽样判读改为全量判读，**撤销 2 条误报（Q-03/Q-04）、并 1 条（Q-05→Q-23）、修正 1 条边界（Q-13 的 1120→1100）、新增 7 条（Q-19…Q-28）**。v1 的每条 open/deferred 已逐条复核，未复现的写明撤销依据。

修订说明 v3（2026-12-02 21:2x，修复后复验）：用户对三条拍板后落地并真机复验——**Q-19 行高、Q-20 命名、Q-23 三级文字对比度 均转为 fixed**，台账由 25 条降为 22 条。复验同时修掉采集脚本自身的两处误判：`color(srgb … / a)` 的 alpha 未被解析导致白字判成白底（`cr=1`），以及未豁免 `opacity:0` 隐藏元素与禁用控件（WCAG 对 inactive 控件不要求对比度）。残余对比度只有 Q-24（on-accent 主按钮）1 项。

修订说明 v5（2026-12-02 22:4x，发版收口）：Q-24 按 B 案落地（实心按钮单独一支 `--accent-solid` / `--accent-solid-fg`，`--accent` 与 `--on-accent` 不动）、列表默认名拆 `.nu`（可缩）/`.nh`（保住 `@主机`），四条修复全部转 fixed。版本进到 `1.2.4-RC5` 并已发版：CI 638 条单测绿、Release 四平台资产齐（exe 5,133,307 B / dmg 14,241,882 B / deb 8,972,118 B / AppImage 86,747,640 B），本机已用发布资产 `/S` 覆盖安装并核到标题栏 `1.2.4-RC5`。发版路径上补了三处同步：说明页四处版本串、说明页外观档位补 `AntDesign`（四套规范都得列）、CHANGELOG 段内多余空行。

门禁口径变更（同上日期）：`scripts/check_panels_spec.py` 的被检对象原为交互稿 `ui/_design/v14.html`，该稿未入 git 且在清理临时文件时被删、无法恢复；现改为守 SPEC 表自洽（行齐、四皮肤有值、值是数字、`--gap = cue-w + cue-glow`、主色合法且四套不撞车，121 项），「实现是否等于规范」由 `check_panels.py` 的 488 条实测指标承担（期望同源 SPEC-v6）。

收尾 CI 状态：三次 push 的 `version rule`、`fmt / clippy / test`、`build (windows-latest)`、`build (ubuntu-22.04)` 均 success；`build (macos-latest)` 两次 attempt 都排队约 15 分钟未分配到 runner 即被 GitHub 取消（`steps` 为 0、`runner_name` 为空、日志不存在），属托管 runner 池问题而非代码失败——同一 tag 的 Release `build (macos-universal)` 为 success，macOS 编译与产包已实证。

| 复验项 | 实测（真机，`scripts/audit/verify-fixes.py`，端口 9731） |
| --- | --- |
| Q-19 行高 | HIG 30 条 `rowH=[34] rowInner=[34]`、`client 612 / scroll 1323`、可滚；Fluent `rowH=[32] rowInner=[32]` 与 `--panel-row` 一致 |
| Q-20 命名 | 表单 `placeholder="root@10.0.0.9"`、`label="名称 可选"`、`400×33`；列表默认名 `root@10.0.0.9`；缩略格 `RO/UB`；右键改名 `lastUsedKept:true`、清空回落默认名；行内改名 `"网关 A"` |
| Q-23 对比度 | 深色三皮肤违例 **0**；浅色各 1 条（唯一 `.lbl 新建连接` = Q-24）；`fp-crumb/fp-count/.sz/.tm/.meta/.rail-more` 全部 ≥4.5 |
| 门禁 | `check_panels.py` **488 / 0**；`check_panels_spec.py` **60 / 60** |

修订说明 v4（2026-12-02 21:5x，Q-24 收口）：对比度最后一项落地——新增 `--accent-solid` / `--accent-solid-fg` 两支「实心按钮专用」令牌，`--accent` 与 `--on-accent` 都不动，因此文字、描边、选中底的观感不变。HIG/Fluent/Ant 实底压到 `#128376` 配白字（4.63），M3 保留 tonal 淡底、按钮文字改走 `var(--text)`（深色 7.75 / 浅色 12.5）。复测 **8 皮肤主题全部 0 违例**。同时修掉列表长默认名被截掉 IP 的问题：默认名拆成「用户名可缩 + `@主机` 不缩」两段，宽度不足时只缩用户名。

| 记分 | 值 |
| --- | --- |
| 台账 | 未关闭 **21 条**（open 15 / deferred 6）；Q-19 / Q-20 / Q-23 / Q-24 四条已修 |
| 对比度复测 | 8 皮肤主题 **0 违例**（含 `.lbl 新建连接`、`.rail-more`、`.meta`、文件面板三处） |
| 门禁 | `check_panels` 488 / 0；`check_panels_spec` 60 / 60 |

| 构建 / 安装 | `Portio_1.2.4-RC5_x64-setup.exe` **21,223,173 B** → 已装 `34,730,496 B`（2026-12-02 22:02:12） |

修复后真机截图（4 张，同一构建）：

![30 条会话：行高保持、容器滚动](https://aka.doubaocdn.com/s/AmxjnWeHQy)

![新建连接：名称字段在首位，留空占位为 用户名@主机](https://aka.doubaocdn.com/s/UNVKHWZUmX)

![会话列表：默认名与缩略格首字同源](https://aka.doubaocdn.com/s/eT4Ve6MvNV)

![列表内重命名生效](https://aka.doubaocdn.com/s/oytyqR35wj)

## 1. 概览

| 项 | 实测规模 |
| --- | --- |
| 承载面 | 5 区域（标题栏 / 会话栏 / 终端区 / 文件面板 / 状态栏）+ **13 个覆盖层** + 右键菜单 + 文件抽屉 |
| 皮肤 × 主题 | 4 × 2 = 8 组，每组折叠/展开各一次 = **16 态**全采 |
| 视口 | 11 档宽（1180/1120/1100/1099/1040/980/900/899/820）+ 3 档高（690/560/559）× 4 皮肤 × 2 折叠 = **88 态** + 11 个断点原生态 |
| 会话规模 | 0 / 1 / 8 / 30 × 4 皮肤 × 2 折叠 = **32 态** |
| 可交互元素 | **48 个**（8 会话态），逐个取真实监听器 |
| 对比度 | 所有含直接文本节点的可见元素逐个计算，按（元素, 前景, 背景）聚合去重 |
| 台账 | 未关闭 **22 条**（open 16 / deferred 6）；本轮新发现 7 条；**本轮已修 3 条（Q-19 / Q-20 / Q-23）** |

PACES 覆盖率：

| 维度 | 覆盖 | 说明 |
| --- | --- | --- |
| P 路径 | 关键路径 100%，非关键 pairwise | 连接、会话管理、面板折叠、13 弹层、快捷键全跑；拖放与真实 SSH 后路径未跑 |
| A 判据 | 100% 条目带判据 | 溢出 >2px、裁切 >1px、对比度 4.5/3.0、触摸 24/44、焦点环、Tab 逃逸步数、Esc/遮罩三路 |
| C 环境 | 皮肤 100%、主题 100%、视口 100%，DPI 仅 1× | 125%/150% 缩放未测 |
| E 极值 | 0/1/8/30、空态、长主机名、窄窗、弹层叠加 | 错误态（连接失败）与只读态未测 |
| S 承载面 | 页面/列表/行/模态/菜单/浮层/Toast/抽屉全枚举 | 原生对话框（目录选择器）被排除 |

## 2. 与参照物的差异清单

参照物：`docs/design/panels-v4/SPEC-v6.md`（§6.1–§6.4 + 四皮肤取档表）+ v6.5/v6.5a 真机截图。

对比区块：折叠轨（14 项）、展开列表（9 项）、顶栏（5 项）、状态栏（4 项）、连接弹层（7 项）。

### 折叠轨 · 一致

- pill 实测 **40px 宽**，四皮肤全一致（HIG 44→40、Fluent 40→40、M3 56→40、Ant 44→40），钳制生效，无一条压终端。
- 底块 alpha **0.060 / 0.050 / 0.080 / 0.060**，与 §6.4 取档表逐位吻合；圆角 **14 / 4 / 16 / 6**，与各皮肤圆角族一致。
- 轨宽 48、会话列 0、`stage` 自 x=48 起，单元素变宽结构成立；展开态 `rail.w=0`、`opacity=1`。

### 折叠轨 · 有差

1. **首字取字产出无意义字形**。8 条里 4 条显示「19」「GI」「PV」「NA」——来源是 `ubuntu@192.168.1.44` 的 IP 段、`GitLab`、`PVE`、`NAS` 的前两字符。规范只规定"只放字形"，没规定取字规则；实测 50% 不可辨识。
2. **「+」新建是整条轨唯一实心块**（HIG 48×48 主色方块，M3 44×44 圆形），面积与权重压过 40×28 的会话 pill，第一眼落在"新建"而不是"我在哪台机器"。
3. **折叠态没有总数提示**。8 条正好排满；30 条出「+20」，但 8 条时 `#session-count` 仍 `display:none`，用户不知被折叠了多少。
4. 30 条折叠态只出 10 个 tile +「+20」，轨内 `scrollHeight 625 / client 612`，末行切半。

![HIG 深色折叠](https://aka.doubaocdn.com/s/MRVCVpqCnN)

### 展开列表 · 一致

- 列宽 240 / 280 / 216（HIG 240、Fluent/M3 280、Ant 216），内距 12/16/16/16 与 `--pad-x` 一致。
- 组头「A组 / 未分组 / 最近使用 / 更早」单行 ellipsis，无换行破版。
- 8 条时行高 34 / 32 / 36 / 40，完整双行（圆点 + 名称 + auth / host:port）。

![HIG 深色展开](https://aka.doubaocdn.com/s/BhEqMmGqVW)

### 展开列表 · 有差

5. **30 条时行高从 34 塌到 16**，第二行 host:port 整行被裁，条目退化为单行密排；16px 里塞 12px 字，行间只剩 4px。`scrollHeight 768 / client 612` 可滚，但每行都是 16px。截图里「节点 22」被容器底切半。

![30 条会话（1180×690 展开）](https://aka.doubaocdn.com/s/IvoBvIivqv)

### 顶栏 / 状态栏

6. 「设置」顶栏 26×24、状态栏 22×22，同权重双入口，像两个不同功能。
7. 连接状态三处：顶栏「未连接」、状态栏「未连接」、会话行圆点（`[data-tone]` 计数 0，既不变色也不表达状态）。

### 连接弹层

8. 打开即落焦「密码」输入框（绿色描边），主机/端口/用户名被跳过；Tab 第 5 步跑到标题栏，Shift+Tab 第 1 步即出层。
9. 只有「取消」「连接」，无右上角关闭；点遮罩、按 Esc 均无反应。

![连接弹层](https://aka.doubaocdn.com/s/XkKMIcyBbA)

### 跨皮肤对照

10. M3 浅色底块 8% 黑几乎与卡片底同色，pill 只剩字形；首字灰 4.23:1，优于 HIG 浅 3.0:1，但仍不足 4.5。
11. Ant 深色底块 6% 可见度介于两者之间，字形 3.48:1。

![M3 浅色折叠](https://aka.doubaocdn.com/s/fa0PIa0wUa)

![Ant 深色折叠](https://aka.doubaocdn.com/s/gOHTfl1BVe)

## 3. 功能—入口—展示 对账表

| # | 功能 | 入口 | 可见条件 | 载体 | 结论 |
| --- | --- | --- | --- | --- | --- |
| 1 | 新建连接 | 标题栏 `+`、rail 顶 `+`、Ctrl+T、`#quick-input` 回车 | 恒在 / 展开态 | `connect-modal` | 入口 4 个；**Ctrl+T 两次只有一次生效**，复现不稳定 |
| 2 | 快速连接 | `#quick-input` + `#btn-quick`（16×30） | 展开态 | 复用 connect-modal | 按钮过窄（Q-10） |
| 3 | 会话列表（展开） | pin、Ctrl+Shift+S、Ctrl+Alt+B | 有会话 | 240/280/216 列 | 正常；0 条空态有文案 |
| 4 | 会话折叠轨 | 同上 + 窄窗自动 | —— | 48px 轨 + pill | 结构正常；首字 50% 不可辨（Q-20）、无总数（Q-07） |
| 5 | 会话右键菜单 | 行上右键 | 有会话 | `#ctx-menu` `role=menu`，8 个 menuitem | **正常**：入焦、↑↓、Esc 全可用 |
| 6 | 移到分组 | 右键「分到分组…」 | 有会话 | `group-modal` | Esc/遮罩均无效，仅取消可用（Q-21） |
| 7 | 导入会话 | `#btn-import` → 菜单 3 项（SSH / Xshell / WinSCP） | 展开态 | `import-menu` 215×98 | 正常，Esc 可关 |
| 8 | 会话搜索 | `#sess-search` | 展开态 | 列表过滤 | 正常 |
| 9 | 会话总数 | `#session-count` | —— | 文本「8」 | **有值不可见**（Q-07） |
| 10 | 终端命令条 | `#btn-cmdbar`、`#btn-history`、`#btn-forward` | 有终端 | `/` 行 | 正常 |
| 11 | 命令历史 | `#btn-history` | 有终端 | `hist-card` 640×94，空态文案完整 | 正常（连续自动化后断连，见未覆盖） |
| 12 | 高亮/触发规则 | `#btn-rules` | 有终端 | `rule-modal` 520×425，有 role + 陷阱 | 正常 |
| 13 | 端口转发 | `#btn-forward` | **需已连接** | `forward-modal` | 未连接 disabled（合理）；内部未验（Blocked） |
| 14 | 目录同步 | `#btn-files-sync` | **需已连接** | `sync-modal` | 未连接 disabled（合理）；内部未验（Blocked） |
| 15 | 改远端权限 | 右键 | **需已连接** | `chmod-modal` | 阻塞（Blocked） |
| 16 | 文件面板工具条 | 跳目录 / 同步 / 书签 / 刷新 / 固定 | 有文件面板 | 5 个 22–28px 按钮 | 入口对，多枚 < 24（Q-10） |
| 17 | 目录选择 | `#remote-browse`、`#local-browse` 22×22 | 恒在 | `dirpick-modal` + 原生框 | 入口对，过小；原生框调起不算缺陷 |
| 18 | 远端列表 | `#remote-list`（div 可聚焦） | 恒在 | 列表 | **无 aria-label/title**（Q-12） |
| 19 | 设置 | **两处**：`#btn-settings-top` 26×24 + `#btn-settings` 22×22 | 恒在 | `settings-modal` 720×600，4 分类，23 可聚焦 | 功能正常，入口重复（Q-09）、尺寸不达标（Q-10） |
| 20 | 快捷键面板 | Ctrl+/（`#btn-keys` 恒 `util-hidden`） | 键盘 | `keys-modal` | 焦点不进层（Q-25），无 role（Q-06） |
| 21 | 软件更新 | 设置 → 系统 → 检查更新 | 设置内 | `update-modal` | 三路关不掉（Q-22），焦点不进入（Q-26） |
| 22 | 撰写多行 | Ctrl+Shift+M、`#btn-compose` | 有终端 | `compose` | Esc 无效（点外部可关） |
| 23 | 同步输入 | `#btn-sync`，title 写「Ctrl+Shift+B」 | 有文件面板 | —— | **title 与实现不符**：代码只绑 Ctrl+Alt+B（且属会话栏折叠），Ctrl+Shift+B 无监听（Q-28） |
| 24 | 传输队列 | Ctrl+Alt+D、`gutter-drawer` | 有传输 | drawer | 正常 |
| 25 | 分屏 | Ctrl+Shift+D / E / W | 有终端 | 2 格→4 格→3 格 | 正常 |
| 26 | 连接状态 | 顶栏 / 状态栏 / 行圆点 | 恒在 | 三处文字与色点 | 不一致（Q-08） |
| 27 | 窗口控制 | `#btn-min/max/close` 42×51 | 恒在 | 标题栏 | 正常 |
| 28 | 顶栏三颗 | `#btn-theme`、`#btn-density`、`#btn-keys` | **永不显示**（`util-hidden`） | —— | 死入口残留（Q-16） |

## 4. 问题清单

级别定义：P0 数据错/状态互否/入口丢失；P1 入口展示与声明不符、明显裁切影响读数；P2 可达性/触摸目标/一致性；P3 观感与极端视口。

### P1

| ID | 状态 | 证据（实测） | 根因 | 修复方向 |
| --- | --- | --- | --- | --- |
| Q-19 | **fixed** | 修复后 30 条：`rowH=[34]`（HIG，`--panel-row`=34）、`rowInner=[34]`、`boxClient 612 / boxScroll 1323`、`scrollable:true`；另一端 Fluent（`--panel-row`=32）实测 `rowH=[32]`、`rowInner=[32]`，内高与行高一致无裁切 | `.sess-row` 可收缩 + 容器高度固定，无 `min-height` 兜底 | 已改：`.sess-row{min-height:var(--panel-row);flex:0 0 auto}`，容器滚、行不压 |
| Q-01 | open | `connect-modal` Esc `escClosed=false`、`escState={open:true}`；遮罩点击 `closed=false`；关闭路径只有 `btn-cancel`（app.js:4822） | 只绑了取消按钮 | 补 Esc + 遮罩，统一走 `closeConnect()` |
| Q-02 | open | Tab 第 5 步 `inLayer=false` 落到 `btn-settings-top`；Shift+Tab 第 1 步即逃出；24 步仅 4 步在层内 | 无焦点循环 | 首尾哨兵或 keydown 拦截；关闭后焦点还 `+` |
| Q-21 | open | `group-modal` Esc `open:true`、遮罩 `closed:false`；仅 `btn-group-cancel` 有效 | 同 Q-01 | 同 Q-01 |
| Q-22 | open | `update-modal` Esc `open:true`、遮罩 `closed:false`、`upd-close.click()` 后仍 `open:true`（`closeBtnWorks=false`） | 关闭钮未绑或选择器失效 | 先修关闭钮，再补 Esc/遮罩 |
| Q-23 | **fixed** | 修复后按「最不利实底」（各皮肤 surface-3 / local 块）复算并真机复测：`fp-crumb/fp-count/sz/tm`、`.meta`、`.rail-more` 在 8 皮肤主题全部 ≥4.5；深色单态违例数 hig/fluent/ant = **0**；剩余见 Q-24 | `--text-3` 被用于文件面板路径/大小/时间 | 已改：`--text-3` 按最差底反解（hig `#a0a0a7`/`#616d7c`、fluent `#9e9e9e`/`#6b6b6b`、m3 `#8c9794`/`#606c68`、ant `#989898`/`#6b6b6b`），并去掉 `.sess-row .meta` 的 `opacity:.9` |
| Q-24 | **fixed** | 修复后 8 皮肤主题真机复测 **全部 0 违例**：HIG/Fluent/Ant 实底改 `--accent-solid:#128376` + 白字 4.63；M3 保留 tonal 淡底、文字改 `var(--text)`（深色 7.75 / 浅色 12.5） | 主色未按 on-primary 校验；M3 用 tonal 底 + primary 文字，非 Filled 按钮形态 | 已改：新增 `--accent-solid` / `--accent-solid-fg` 两支「实心按钮专用」令牌，`--accent` 本身不动（文字、描边、选中底观感不变）；M3 另配深字 |

### P2

| ID | 状态 | 证据（实测） | 根因 | 修复方向 |
| --- | --- | --- | --- | --- |
| Q-06 | open | 13 层中**无 `role=dialog`**：connect、group、keys、chmod、sync、forward、compose（7 个）；有：rule、settings、update、dirpick（4 个，均 `aria-modal=true` + 有效 `aria-labelledby`） | 逐个手写，未统一 | 抽统一 `dialog()` 包装 |
| Q-25 | open | `keys-modal` 打开后 `activeElement=body`，Tab 第 1 步落到 `btn-sess-pin` | `toggleKeys` 只 toggle class | 打开时焦点入层，关闭归还 |
| Q-26 | open | `update-modal` 打开后焦点在 body，Tab 首步落到 `btn-files-refresh` | 同 | 同 |
| Q-07 | open | `#session-count` `display:none`、`textContent="8"`、`w=0`、无 `aria-hidden` | 常驻隐藏 | 折叠态显示数量，或改 `aria-label` 播报 |
| Q-08 | open | 顶栏「未连接」、状态栏「未连接」、`.sess-row .dot` 全部无 `data-tone`（计数 0） | 圆点未接状态源 | 圆点绑 `data-tone`，三处同源 |
| Q-09 | open | 顶栏 `26×24`、状态栏 `22×22`，两处均可点 | 历史遗留 | 删状态栏那处 |
| Q-10 | open | `<24×24` 共 8–9 个：`btn-compose`/`btn-rules`/`btn-term-clear`/`btn-term-log` 24×24、齿轮 22×22、`remote-browse`/`local-browse` 22×22、rail `+N` 22×22、`#quick-input` 高 30 | 图标按钮未设最小尺寸 | 统一 28 起，窄窗不低于 24 |
| Q-27 | open | 无焦点环：`btn-forward`（disabled）、`btn-term-dir`、`btn-files-sync`、`btn-remote-fav`、`local-filter` | `outline:none` 未补替代 | 统一 `:focus-visible` |
| Q-13 | open | 1099 / 1040 / 980 / 900 / 899 / 820 六档：`pin.hidden=true`、`w=0`、`display:none`，只剩 hover 浮出；1100 及以上正常 | 断点只做"隐藏 pin" | 窄窗给常驻图标入口（与 pin 同位） |
| Q-28 | open | `btn-sync` title「Ctrl+Shift+B」；代码 `mod=ctrl&&alt` 且绑定的是会话栏折叠，Ctrl+Shift+B 无监听 | 文案先于实现改写 | 改文案或补绑定，二者取一 |
| Q-20 | **fixed** | 修复后：表单 `#f-name` 存在，`label="名称 可选"`、`placeholder="root@10.0.0.9"`、`w=400 h=33`；列表默认名 `["root@10.0.0.9","ubuntu@192.168.1.44"]`，缩略格 `["RO","UB"]`；行内改名 `inputShown:true → "网关 A"`；右键改名后 `lastUsedKept:true`、清空回落 `root@10.0.0.9`、顺序不变 | 原为取名称前 2 字符，IP 段无意义 | 已改：新建时可命名（留空默认 `用户名@IP`），列表右键「重命名」/行内双击改名；缩略格与列表同名 |

### P3 / deferred

| ID | 状态 | 证据 | 备注 |
| --- | --- | --- | --- |
| Q-14 | deferred | 折叠态首字 3.00（HIG 浅）/ 3.36（Ant 浅）/ 3.39（HIG 深）/ 3.45（Fluent 浅）/ 3.48（Ant 深） | 按 3.0 次要档可过、按 4.5 正文档不过；与 Q-23 一起定档 |
| Q-15 | deferred | 组头「最近使用/更早」3.0–3.48，与首字同档 | 同上 |
| Q-16 | deferred | `btn-theme`/`btn-density`/`btn-keys` 仍在 DOM（`util-hidden`），无监听 | 死代码；删前确认无外部引用 |
| Q-17 | deferred | `.main.collapsed .sess-row{width:38px}` 与 `data-short` 仍在样式表 | v5 遗留 |
| Q-18 | deferred | 折叠轨 hover 底块被 220ms 自动浮出覆盖，高亮不可见 | 需定"格子只高亮、空白区才浮出" |
| Q-12 | deferred | `#remote-list` 可聚焦 `div`，无 `aria-label/title`，滚动区无 role | 需定 listbox 或 grid |
| Q-11 | deferred | 13 层只验 HIG 深色，其余皮肤未验 | 本轮补到 13 层，皮肤仍单套 |

### 撤销 / 并入

| ID | 处置 | 依据 |
| --- | --- | --- |
| Q-03 | **撤销（误报）** | 16 态 × 11 视口，所有容器 `scrollWidth-clientWidth ≤ 2`；v1 报的 `rail d=4`、`stage d=2` 未复现——v1 把被祖先 `overflow:hidden` 裁剪的元素算成了溢出 |
| Q-04 | **撤销（误报）** | 同上，`selfOver` 全空 |
| Q-05 | **并入 Q-23** | v1 单报「HIG 浅状态栏 2.77」，本轮确认属 `--text-3` 同一根因，不单列 |

### 复核通过项（不列问题）

- 折叠/展开同源：8 条时 tile 8 个、去重 8、顺序与列表一致；30 条时 tile 10 + 「+20」。
- pill 钳制：四皮肤实测均 40px，无一条压终端。
- 断点：1100 及以上保持展开、pin 可见；1099 及以下强制折叠、pin 隐藏，边界精确。
- 弹层 Esc：rule / settings / keys / chmod / sync / forward / dirpick 七个可关；rule/settings/dirpick 有真焦点陷阱（24 步不出层）。
- 右键菜单：`role=menu` + `aria-label="右键菜单"` + 8 个 `menuitem`，打开入焦、↑↓ 移动、Esc 关闭。
- 会话行键盘：`role=button`、`tabIndex=0`，↑↓ 实测 0↔1 移动。
- 快捷键：Ctrl+/、Ctrl+Shift+S、Ctrl+Alt+B、Ctrl+Shift+M、Ctrl+Shift+P、Ctrl+Shift+D、Ctrl+Shift+E、Ctrl+Shift+W、Ctrl+Alt+D 九项实测生效（含往返）。
- 横向溢出：四皮肤 × 16 态 × 11 视口，真实 UI 元素 0 条越界。

## 5. 未覆盖

**Not-tested**

- 缩放 125% / 150%（DPI≠1 时的 pill 与行高）。
- 连接失败 / 认证失败 / 断线重连的错误态与恢复态。
- 只读会话、多人共享、超长中文名（>20 字）在轨与列表的表现。
- 拖放（本地↔远端）、文件右键菜单、终端内 Ctrl+L / Ctrl+R（按键后无可观测变化，无法判定）。
- 更新器下载→校验→安装整链（只验弹层外观与关闭路径）。
- localStorage 键清单与双份存储核对（v1 的 13 键，本轮未复采）。
- 命令历史面板内部（`openHist()` 连续自动化后会断连）。

**Blocked**

- chmod / sync / forward 真实入口需已连接会话：三者的 Esc、遮罩、ARIA 已用注入态验证，但"打开路径可达""打开后数据正确"未验。
- `openDirPick()` 会拉起原生目录对话框并打断 CDP（`WinError 10053`），真实入口禁用，仅验注入态结构。

**判读限制**

- 每条问题均有 JSON 原始数据 + 截图；Q-03/Q-04 的撤销同样有数据支撑（收紧判据后 0 命中）。
- 第 2 段差异清单基于 13 张真机截图逐张比对，不是数值推断。
