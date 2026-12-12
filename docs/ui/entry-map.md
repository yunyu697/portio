# 入口表（entry map）

基线 `1.4.0-Alpha2`（HEAD `06b8c9b`）· 2026-12-11 · 状态：**目标口径**，实施后逐行勾掉。

这张表是**唯一事实**：功能只有一个入口，快捷键只算捷径，不算入口。改界面前先改表；e2e 按这张表断言
（解析 `| E数字 |` 开头的表格行）。与 `docs/ui/feature-audit-a2.md` 的 29 项功能一一对应。

## 1. 四个入口位（不再增第五个）

| 对象 | 入口位 | 承载 |
|---|---|---|
| 连接 | 门厅 `#gate` + 顶栏 `#btn-new` + 会话面板 `#palette` | 连接、最近、新建 / 编辑、导入、标签 / 分屏、端口转发 |
| 终端 | 每会话命令栏条右端 `.cmdbar-more` | 查找、历史、撰写、规则、日志（命令库走条内 `+`） |
| 文件 | 抽屉 `#drawer`：头 `#crumb-row`、列表头 `#file-tools`、脚 `#drawer-foot` | 浏览、上传 / 下载、另存、队列、比较、同步、掩码、建夹 / 改名 / 删除 / 权限 / 编辑、书签 |
| 程序 | 顶栏「更多」`#menu`（3 项） | 设置、已知主机、关于 |

## 2. 五条规则

1. **一个动作一个入口。** 同一动作出现第二处就删旧的那处，不保留「顺手副本」；面板内不再放与顶栏重复的按钮。
2. **对象内动作不下沉到全局菜单。** 文件动作留在抽屉，终端动作留在终端条，全局菜单只放「设置 / 管理数据」。
3. **菜单只放管理，不放操作。** 「更多」3 项全是管理类；「导入」是会话数据管理，进会话面板。
4. **状态与动作分开。** 队列角标留在抽屉头（它是状态）；比较 / 同步 / 掩码 / 建夹进列表头工具行（它们是动作）。
5. **一屏一颗主色钮。** 抽屉脚、模态脚、设置组各自最多一颗 `btn-primary`。

## 3. 入口表（29 行）

> 步数口径：从「已连上一台机器」起，含打开抽屉 / 菜单；一步 = 一次点击 / 按键 / 提交，一段连续输入算一步。

| ID | 功能 | 对象 | 唯一入口（目标） | 选择器（目标） | 快捷键 / 捷径 | 现状 | 目标 | 要删的旧入口 |
|---|---|---|---|---|---|---|---|---|
| E01 | 门厅连接 | 连接 | 门厅输入行 + 「连接」 | `#go` / `#btn-connect` | 回车 | 4 | 4 | — |
| E02 | 新建 / 编辑连接 | 连接 | 顶栏 `+` | `#btn-new` | `Ctrl+N` | 8 | 6 | 门厅 `#btn-new-inline`、更多 `data-act="new"`、会话面板 `#p-new` |
| E03 | 最近连接（编辑 / 删除） | 连接 | 门厅最近列表 | `#recent` | — | 1 | 1 | — |
| E04 | 会话面板（搜索 / 切换） | 连接 | 顶栏「会话」 | `#btn-sessions` → `#palette` | `Ctrl+P` | 2 | 2 | 更多 `data-act="sessions"` |
| E05 | 标签 / 分屏 | 连接 | 顶栏分屏钮（连接后常显） | `#btn-split` | `Ctrl+\` | 1 | 1 | — |
| E06 | 端口转发 | 连接 | 会话面板「转发」页 | `#p-fwd` | — | 6 | 5 | 更多无入口（已是单点） |
| E07 | 已知主机 | 程序 | 更多 → 已知主机 | `#menu-hosts` | — | 2 | 2 | — |
| E08 | 导入（ssh / Xshell / WinSCP） | 连接 | 会话面板脚「导入」 | `#p-import` → `#p-import-menu` | — | 3 | 2 | 更多 `import-ssh/xshell/winscp` 三项 |
| E09 | 终端内查找 | 终端 | 终端条 ⋯ → 查找 | `.cmdbar-more` → `#tml-find` | `Ctrl+F` | 2 | 1 | 无菜单入口（只有快捷键） |
| E10 | 命令历史 | 终端 | 终端条 ⋯ → 历史 | `.cmdbar-more` → `#tml-history` | `Ctrl+R` / `Ctrl+H` | 2 | 2 | 更多 `data-act="history"` |
| E11 | 书签与最近目录 | 文件 | 抽屉菜单 → 书签 | `#dmenu` → `#d-fav` | — | 3 | 2 | 更多 `data-act="bookmarks"` |
| E12 | 命令库 / 命令栏 | 终端 | 命令栏右端 `+` | `.chip-add` → `#quick` | `Ctrl+Shift+K`（开条） | 8 | 4 | 更多 `data-act="cmdlib"`；命令栏空态改为指向 `+` |
| E13 | 撰写窗格 | 终端 | 终端条 ⋯ → 撰写 | `.cmdbar-more` → `#tml-compose` | `Ctrl+Shift+E` | 3 | 3 | 更多 `data-act="compose"` |
| E14 | 触发规则 | 终端 | 终端条 ⋯ → 规则 | `.cmdbar-more` → `#tml-rules` | `Ctrl+Shift+R` | 4 | 4 | 更多 `data-act="rules"` |
| E15 | 会话日志 | 终端 | 终端条 ⋯ → 会话日志 | `.cmdbar-more` → `#tml-log` | — | 2 | 1 | 更多 `data-act="sessionlog"` |
| E16 | 终端配色 `.xcs` | 程序 | 设置 · 终端 | `#setpane-term` | — | 3 | 3 | — |
| E17 | 抽屉浏览（远端 ⇄ 本机） | 文件 | 顶栏「文件」（连接后常显） | `#btn-files` → `#drawer` | `Ctrl+K` | 1 | 1 | — |
| E18 | 下载 | 文件 | 抽屉脚主操作（远端已选） | `#d-main` | 拖出到资源管理器 | 3 | 2 | `#d-down` 独立主钮 |
| E19 | 上传 | 文件 | 抽屉脚主操作（本机已选） | `#d-main` | 拖入窗口（常显投放区 `#drop`） | 4 | 4（按钮）/ 1（拖） | `#d-up` 独立主钮、模式隐显 |
| E20 | 另存到指定位置 | 文件 | 行 ⋯ → 另存… | `#ctxmenu` → `ctx-save` | — | 4 | 3 | 抽屉脚 `#d-save` |
| E21 | 传输队列 | 文件 | 抽屉头队列钮 → 侧栏 | `#d-queue` → `#queue` | `Ctrl+J` | 2 | 2 | 更多菜单无入口 |
| E22 | 断点续传 | 程序 | 设置 · 传输 | `#setpane-move` | — | 3 | 3 | — |
| E23 | 目录比较 | 文件 | 列表头「比较」 | `#ft-compare` → `#cmp` | — | 3 | 1 | 抽屉菜单 `#d-compare`、更多 `data-act="?"`（无） |
| E24 | 同步 | 文件 | 列表头「同步」 | `#ft-sync` → `#syncbox` | — | 5 | 2 | 抽屉菜单 `#d-sync`、更多 `data-act="sync"` |
| E25 | 掩码 | 文件 | 列表头过滤 chip | `#ft-mask` → `#mask` | — | 5 | 2 | 抽屉菜单 `#d-mask`、脚部 `#mask-chip` |
| E26 | 权限 / 改名 / 删除 / 建夹 / 编辑 | 文件 | 行 ⋯ / 列表头 `+` | `#ctxmenu`、`#ft-mkdir` | `F2` / `Del` / `Ctrl+Shift+N` | 3 | 3 | 抽屉菜单 `#d-mkdir`（保留快捷键） |
| E27 | 设置（外观 / 终端 / 传输 / 站点·别名 / 站点·同机 / 更新 / 关于） | 程序 | 更多 → 设置 | `#menu-settings` → `#settings` | `Ctrl+,` | 2 | 2 | 更多 `data-act="settings"` 保留为唯一项；`关于` 组内跳转 |
| E28 | 更新 | 程序 | 设置 · 更新 | `#setpane-upd` | — | 3 | 3 | 「关于」组 `#ab-check` 改为链到更新组 |
| E29 | 关于 / 设置迁移 | 程序 | 更多 → 关于 | `#menu-about` → `#setpane-about` | — | 2 | 1 | 更多 `data-act="hosts"` 之外的重复入口（无） |

**行数核对**：E01–E08 连接 8 项、E09–E16 终端 8 项、E17–E26 文件 10 项、E27–E29 程序 3 项 = 29。

## 4. 删除清单（按代码位置）

| 位置 | 删什么 |
|---|---|
| `ui/index.html:270-286` | 更多菜单 14 → 3：删 `sessions / history / bookmarks / sessionlog / cmdlib / compose / rules / new / sync` 九条与分隔线后三条导入；保留 `settings`，新增 `hosts`、`about` |
| `ui/index.html:257-263` | 抽屉菜单删 `d-sync / d-compare / d-mask / d-mkdir`，只留 `d-fav` |
| `ui/index.html:247-253` | 抽屉脚删 `#d-save`；`#d-down` / `#d-up` 合并为 `#d-main`；`#mask-chip` 上移列表头 |
| `ui/index.html:68` | 门厅 `#btn-new-inline` 删除（顶栏 `+` 已覆盖） |
| `ui/index.html:631` | 会话面板 `#p-new` 删除，脚部改「Ctrl+N 新建」文字 + `#p-import` |
| `ui/main.js` 菜单分发 | 删 `sessions / history / bookmarks / sessionlog / cmdlib / compose / rules / new / import-*` 分支；`settings` 与 `hosts` 保留；新增 `about` 分支（打开设置并跳 `setSec=about`） |
| `ui/main.js` `paintSel` / `setMode` | 三钮互斥改单钮：`#d-main` 文案与动作按「模式 + 选中数」切换；`#d-save` 从脚部移除 |

## 5. 新增控件规格

| 控件 | 位置 | 规格 |
|---|---|---|
| `#file-tools` | 抽屉 `#crumb-row` 与 `#files` 之间 | 高 32；内距 0 8；gap 4；下边框 1px `--border-2`；左三钮 24×24（比较 / 同步 / 新建），右侧 `#ft-mask` chip 高 24（文案「过滤 · 隐藏 N」），N=0 时只说「过滤」 |
| `.cmdbar-more` | 命令栏条右端、`.chip-add` 左侧 | 24×24；`margin-left:auto`；菜单 `#tml` 5 项（历史 / 撰写 / 规则 / 日志 / 查找），行高 32、内距 8，与顶栏菜单同档 |
| `#p-import` | 会话面板脚、`#p-new` 原位置 | `btn btn-sm btn-text`「导入」；点开 `#p-import-menu` 三项 |
| `#menu-hosts` / `#menu-about` | 顶栏菜单 | 与 `#menu-settings` 同形；`about` 打开设置并落「关于」组 |
| `#set-nav` 组标签 | 设置左栏 | 组标签高 24、字号 12、`--text-3`；四组「界面 / 终端与传输 / 站点 / 应用」；组内项仍 32 高 |
| `#site-tabs` | 设置 · 站点 | 两个 32 高页签「别名 / 同机」；`#site-pane-alias` / `#site-pane-twin` 互斥显示 |
| `#drop` 常显提示 | 抽屉内 | 拖入悬停时显示「松手即上传到当前目录」；抽屉空态固定一行「也可以把文件拖进来」 |

## 6. e2e 断言口径

1. **解析**：按 `| E` 开头的行取 ID、功能、选择器；表里新增 / 删除行即门禁变更，必须同步用例。
2. **连接前**：顶栏可见动作 = `+` / 会话 / 更多 / 窗口三钮；文件、断开、分屏、命令栏仍 hidden。
3. **连接后**：顶栏可见 = `+` / 会话 / 分屏 / 命令栏 / 文件 / 断开 / 更多 / 窗口三钮；`#btn-files` 有 `title` 且含 `Ctrl+K`。
4. **更多菜单**：`#menu` 内 `role=menuitem` 恰 3 项，id 为 `menu-settings / menu-hosts / menu-about`。
5. **终端条**：`.cmdbar-more` 打开 `#tml`，5 项；`#tml-history` 打开 `#history`。
6. **抽屉列表头**：`#file-tools` 高 32，含 `#ft-compare / #ft-sync / #ft-mkdir / #ft-mask`；比较 / 同步 / 掩码各 1 步可达。
7. **抽屉脚**：只有一颗 `btn-primary`（`#d-main`）；远端选中文案「下载」，本机选中「上传」，远端未选「上传」并置灰说明。
8. **队列**：`#queue` 是侧栏（`aside` 语义），`Ctrl+J` 与角标仍生效。
9. **设置**：`#set-nav` 有 3 个组标签 + 6 项；站点组两个子页。

## 7. 实施顺序

| # | 任务 | 文件 | 依赖 |
|---|---|---|---|
| 1 | 本表落盘并进进度页 | `docs/ui/entry-map.md`、`docs/progress.md` | — |
| 2 | 顶栏菜单 14 → 3 + 分发分支 | `ui/index.html`、`ui/main.js` | 1 |
| 3 | 抽屉列表头工具行 + 掩码 chip 上移 + 脚部单主钮 | 同上 + `ui/skins/ant.css` | 2 |
| 4 | 终端条 `.cmdbar-more` 与 5 项菜单 | 同上 | 3 |
| 5 | 会话面板：删 `#p-new`、加 `#p-import` | 同上 | 4 |
| 6 | 队列改侧栏（id 不变） | 同上 | 5 |
| 7 | 设置左栏四组 + 站点两子页 | 同上 | 6 |
| 8 | e2e 入口可见性组 + 截图 + 完整 RC | `scripts/alpha3_e2e.py`、`docs/shots/` | 7 |

## 8. 不变量（不许改名，改名即破坏既有 e2e）

`#btn-new`、`#btn-sessions`、`#btn-split`、`#btn-more`、`#tabs`、`#gate`、`#go`、`#btn-connect`、`#recent`、
`#drawer`、`#crumb-row`、`#files`、`#d-queue`、`#dmenu`、`#d-fav`、`#d-close`、`#queue`、`#history`、`#favs`、
`#quick`、`#rules`、`#settings`、`#set-nav`、`#setnav-look|term|move|site|upd|about`、`#setpane-*`、`#hosts`、
`#cmp`、`#syncbox`、`#mask`、`#perm`、`#edit`、`#confirm`、`#namebox`、`#palette`、`#p-q`、`#p-list`。

新增 id 只用于新控件（上表 §5 已列全）。
