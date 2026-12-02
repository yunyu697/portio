# Portio 界面自查与功能对账（PACES）

| 项 | 值 |
| --- | --- |
| 项目 | Portio |
| 版本 / commit | `1.2.4-RC4` / `057a845` |
| 构建产物 | `Portio_1.2.4-RC4_x64-setup.exe`（18.45 MB），已裸装到 `%LOCALAPPDATA%\Portio` |
| 运行环境 | MS-7B54 · Windows · WebView2 · 窗口 1180×690 · DPI 100% |
| 本轮范围 | **完整核对**（裸装首启 + 8 条/30 条会话 + 四皮肤 × 两主题 + 折叠/展开） |
| 采集方式 | 真机 CDP：DOM 度量 + 键盘事件；不依赖截图判读 |

## 1. 概览

- 页面/承载面：单窗口 5 个区域（标题栏、会话栏、终端区、文件面板、状态栏）+ 11 个弹层
- 台账：**未关闭 18 条**（open 12 / deferred 6），本轮新发现 **9 条**，本轮已修 **0 条**（按要求只出账）
- PACES 覆盖率：关键路径 62%（13/21）、状态 55%（11/20）、环境 100%（4 皮肤 × 2 主题只覆盖对比度与静态面，弹层只验 HIG 深色）、判据 7 类、证据 100%（每条附实测值或代码位置）

## 2. 与参照物的差异清单

参照物：`docs/design/panels-v4/SPEC-v6.md`（§6.1–§6.4 + 令牌表）+ 上一轮真机截图。

| 区块 | 参照物要求 | 实测 | 结论 |
| --- | --- | --- | --- |
| 折叠态缩略格底块 | §6.4：四皮肤 6/5/8/6 %，hover 13% | alpha 0.06 / 0.05 / 0.08 / 0.06，pill 40×28/40×32 | 一致 |
| 折叠态格内容 | §6.4 + P-17：只放字形 | 四皮肤子元素恰为 `["tile-glyph"]`，无横向溢出 | 一致 |
| 展开态轨收窄 | §6.3：`.rail` 宽 0，只收宽度不淡出 | 四皮肤 `rail.w=0`、`opacity=1` | 一致 |
| 标题文字线 | §6.3：= `pad-x + inset-row` | 18/22/22/22 = 12+6 / 16+6 | 一致 |
| 头部 + 的双态 | §6.2：折叠 40 方块 ↔ 展开整行，同一节点 | 40×40 ↔ 216/248/248/184 宽 | 一致 |
| 窄窗固定入口 | SPEC 未定义（台账 N6 挂账） | ≤1120 时 `btn-sess-pin` `hidden=true`、宽 0，无替代入口 | **无参照、仍挂账** |
| 连接状态展示 | SPEC 未定义 | 标题栏「未连接」+ 状态栏「未连接」+ 会话圆点无 `data-tone` | 三处两套口径，缺一处 |

本轮未对比的区块：弹层在 Fluent/M3/Ant 下的视觉一致（只验 HIG 深色），终端与文件面板的真实会话态（无凭据）。

## 3. 功能—入口—展示 对账表

| 功能 | 入口 | 可见条件 | 载体 | 结论 |
| --- | --- | --- | --- | --- |
| 新建连接 | `#btn-new-rail-icon`（折叠 40 方块 / 展开整行） | 恒在 | `connect-modal` | 入口对，**关闭与焦点有问题**（Q-01/02/05） |
| 快速连接 | `#quick-input` + `#btn-quick`（16×30） | 展开态 | 复用 connect-modal | 入口对，按钮过窄（Q-10） |
| 导入会话 | `#btn-import` → 菜单 3 项（SSH / Xshell / WinSCP） | 展开态 | `.menu` 215×98 | 对 |
| 会话搜索 | `#sess-search` | 展开态 | 列表过滤 | 对 |
| 会话行 | `.sess-row`（div + role=button + tabIndex 0） | 有会话 | 行内 dot / 名称 / key 徽标 | 行可达；**dot 状态空**（Q-08） |
| 会话分组 | `.sess-group` + caret | 有分组 | 折叠组 | 对 |
| 会话总数 | `#session-count` | — | 实测 `display:none`，文本「8」 | **存在但用户看不到**（Q-07） |
| 折叠/展开 | `#btn-sess-pin` 28×28（展开态）；折叠态靠整轨 hover 220ms 浮出 | — | `applyFold` | 窄窗无入口（Q-13） |
| 终端命令条 | `#btn-cmdbar`、`#btn-history`、`#btn-forward` 等 | 有终端 | `/` 行 | 对 |
| 命令历史 | `#btn-history` | 有终端 | `hist-card` 640×94，空态文案完整 | 对（自动化连测时渲染进程断连，见未覆盖） |
| 高亮/触发规则 | `#btn-rules` | 有终端 | `rule-modal`（520×425，有 role） | 对 |
| 端口转发 | `#btn-forward` | **需已连接会话** | `forward-modal` | 空会话下点不开（合理），未验内部（Blocked） |
| 文件面板工具条 | 跳目录 / 同步 / 书签 / 刷新 / 固定 | 有文件面板 | 5 个 24-28px 按钮 | 入口对，全部 < 24 高（Q-10） |
| 目录选择 | `#remote-browse`、`#local-browse` 22×22 | 恒在 | 原生对话框 + `dirpick-modal` | 入口对，过小；调起原生窗口（不算缺陷） |
| 远端列表 | `#remote-list`（div，可交互） | 恒在 | 列表 | **哑控件**：无 aria-label/title（Q-14） |
| 设置 | **两处**：`#btn-settings-top` 26×24（标题栏）+ `#btn-settings` 22×22（状态栏） | 恒在 | `settings-modal` 720×600，4 分类 | **重复入口**（Q-09），尺寸不达标 |
| 快捷键面板 | 仅 Ctrl+/（`#btn-keys` 恒隐藏） | 键盘 | `keys-modal` 无 role | 入口单一且隐藏，无鼠标路径（Q-04） |
| 软件更新 | 设置 → 系统 → 检查更新 / 启动自动检查 | 设置内 | `update-modal` | 打开后焦点不进层、Esc 无效（Q-03） |
| 窗口控制 | `#btn-min/max/close` 42×51 | 恒在 | 标题栏 | 对 |
| 顶栏三颗 | `#btn-theme`、`#btn-density`、`#btn-keys` | **永不显示**（`util-hidden`） | — | 死入口残留（Q-17） |

## 4. 问题清单

| ID | 级别 | 状态 | 问题 | PACES | 证据 | 根因 / 修复方向 |
| --- | --- | --- | --- | --- | --- | --- |
| Q-01 | P1 | open | 新建连接弹层 Esc 关不掉、点遮罩也关不掉 | P=新建连接 happy；S=`connect-modal`；E=打开后误触；C=HIG 深色；A=Esc/遮罩可关 | 实测 `escStillOpen=True`；`app.js:4822` 只有 `btn-cancel` 一个关闭路径 | 补 `document` 级 Esc 与遮罩点击（现在只 auth 下拉用了全局 Esc） |
| Q-02 | P1 | open | 新建连接弹层无焦点陷阱，Tab 4 步后跑到背景 | 同上；A=焦点不逃出弹层 | `connect_tabs` 第 5 步 `inModal=False`，落在 `Portio…未连接…✕` 容器 | 加 inert/焦点循环；与 Q-04 一起做 |
| Q-03 | P2 | open | 更新弹层打开后焦点不进层、Esc 无效 | P=检查更新；S=`update-modal`；E=下载中按 Esc；A=焦点进层 | 实测 `inLayer=False`、`escStillOpen=True` | 打开时 focus 首个按钮；补 Esc 到弹层自身 |
| Q-04 | P2 | open | 10 个弹层里 6 个无 `role=dialog`/`aria-modal`（connect/group/chmod/sync/forward/keys） | C=全皮肤；A=读屏可识别弹层 | 实测属性表：仅 rule/settings/update/dirpick 有 | 统一加 role + aria-modal + aria-labelledby |
| Q-05 | P2 | open | 新建连接首焦点落在「密码」而非「主机」 | P=新建连接；A=焦点符合填写顺序 | `connect_first = f-password` | `openConnect()` 的 focus 目标改为 `f-host` 或首个空必填 |
| Q-06 | P2 | open | 主界面 Tab 首站是文件面板「刷新远端列表」，无 skip link | A=后续 Tab 顺序合理 | `main` 序列第 1 项 = 刷新远端列表 (1099,101)；12 步未到侧栏 | 在 body 首插 skip link；或调整 DOM 顺序 |
| Q-07 | P1 | open | 会话总数对用户不可见 | S=会话栏标题；A=数量可读 | `#session-count` `display:none`，文本仍为「8」 | 要么显示（配合组计数），要么删掉节点，别留不可见数据 |
| Q-08 | P1 | open | 连接状态三处不一致 | A=同一状态只有一种说法 | 标题栏「未连接」、状态栏「未连接」、`.sess-row .dot` 无 `data-tone`（`[data-tone]` 计数 0） | `.dot` 恒灰；把连接态写进 `data-tone`，或去掉圆点 |
| Q-09 | P2 | open | 设置有两个平级入口（标题栏 26×24 + 状态栏 22×22） | S=两处；A=同一功能单一入口 | 入口矩阵：`btn-settings-top` [994,14,26,24]、`btn-settings` [993,667,22,22] | 留状态栏那颗（或顶栏），另一个删 |
| Q-10 | P2 | open | 触摸目标偏小：pin 28、设置 22、目录 22、跳目录 24、面包屑高 13 | C=HIG 44 / M3 48；A=≥24 | 8-18 个元素实测 < 24 | 桌面指针场景可放 P3；若按平板/触摸用则必须放大 |
| Q-11 | P2 | open | HIG 浅色状态栏对比度 2.77 < 3.0 | C=hig-light；A=次要文字 ≥3 | 实测 fg `rgb(117,117,126)` on `rgb(243,243,243)` = 2.77（其余 7 组合均达标，最低 3.32） | `--text-3` 在浅色下压一档 |
| Q-12 | P2 | open | 会话空态只说「还没有会话」，没给下一步 | E=空；A=空态含原因 + 做法 | `.sess-main` 文本 = 「会话 导入会话 还没有会话」 | 补一句「点上方 + 新建，或从 Xshell/WinSCP 导入」 |
| Q-13 | P1 | open | ≤1120 窄窗无固定展开入口 | C=980/800；A=任何宽度都能展开 | `narrowPin {hidden:true, vis:none, w:0}`；折叠后只剩整轨 hover | 窄窗给一个常驻图标按钮（与 pin 同位置） |
| Q-14 | P2 | open | `#remote-list` 哑控件 | A=可交互元素有名字 | `mute = ['div.fp-list#remote-list']` | 加 `aria-label="远端目录列表"` |
| Q-15 | P3 | open | Fluent 折叠轨溢 4px；Fluent/Ant 展开 `stage` 溢 2px | C=fluent/ant；A=横向无溢出 | `rail d=4`、`stage d=2`（阈值 >2 报） | 待定位：轨内 pill 40 + 两侧 4 = 48，溢出疑来自 rail 的内边距或滚动条 |
| Q-16 | P3 | open | v5 死代码 `.main.collapsed .sess-row{width:38px}` + `data-short` | — | 代码仍在，无命中场景 | 删 |
| Q-17 | P3 | open | 顶栏三颗死入口 `btn-theme`/`btn-density`/`btn-keys` 仍在 DOM | — | `hiddenAtRuntime` 含三者 | 删节点与其样式 |
| Q-18 | P3 | deferred | 折叠态缩略格 hover 被 220ms 自动浮出覆盖，底块高亮几乎不可见 | S=rail；E=悬停一格；A=反馈可见 | v6.5 实测：hover 触发后 `openSidebarPeek()` 展开整栏 | 等用户拍板：格子 hover 只高亮 / 保持现状 |

旧账复核（全部仍在）：N6 = Q-13、N7 = Q-16、N8 = Q-08、A5 = Q-07、A6 = Q-17。

## 5. 本轮未覆盖

- **Not-tested**：真实 SSH 连接后的终端、SFTP 列表、chmod/sync/forward 弹层内部；拖放上传下载；右键菜单；`Ctrl+/` 快捷键面板；更新器的下载/校验/安装整链
- **Not-tested**：弹层在 Fluent/M3/Ant 下的视觉（只验 HIG 深色）；浅色主题下全部弹层
- **Blocked**：`openForward()` 在无会话时不可用，无法进入内部状态
- **Blocked**：命令历史面板在连续自动化操作下会让渲染进程断连（`WinError 10053`），未能完成内部验收，仅确认空态文案存在
- 未做：四皮肤下的真实窗口缩放（只在 HIG 用了 CDP 视口模拟 980/800）
