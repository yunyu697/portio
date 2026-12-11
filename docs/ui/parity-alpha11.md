# 1.4.0-Alpha1 对稿取证：抽屉头与「更多」

口径按 DPP §7.7 / §7.8：每行写「对象 → 稿侧选择器·行号 → 机侧选择器·行号 → 值」，
两侧数值逐项同一，不写「看起来一样」。稿侧 = `design/portio-shell.html`（G 帧：文件抽屉 + 更多菜单；B/C 帧顶栏命令栏按下态），
机侧 = `ui/skins/ant.css` + `ui/main.js`。行号即出处，值一律从声明读，不凭截图估。

| 对象 | 稿（行号） | 机（行号） | 值 |
|---|---|---|---|
| 抽屉宽 | `.file-drawer` 162 | `.drawer` 413 | 宽 360；右缘贴齐窗口；左边框 1px `--border-2` |
| 抽屉头 | `.crumb-row` 164 | `.crumb-row` 421 | 高 32；内距 0 4 0 8；gap 4；下边框 1px `--border-2` |
| 头里的图标钮 | `.crumb-row .icon-btn` 165 | `.crumb-row .icon-btn` 430 | 24×24（三个：队列 / 更多 / 关闭） |
| 队列入口命中区 | `.crumb-row .q-entry` 166 | `.crumb-row .q-entry` 433 | 32×32；`margin 0 -4px` 把占位还回 24 |
| 队列角标 | `.q-badge` 167 | `.q-badge` 1159 | 14×14；`top/right -1`；圆角 7；字号 10；底 `--primary`、白字；≥100 显示 `99+` |
| 远端/本机分段 | `.seg` 169 | `.seg` 436 | 高 24；内距 2；段钮 20 高、内距 0 8、字号 12 |
| 路径 | `.crumb` 172 | `.crumb` 444 | `flex 1`；`min-width 48`；字号 12 等宽；`--text-3`；溢出省略 |
| 菜单容器 | `.menu` 174 | `.menu` 558 | 最小宽 208；内距 4；圆角 `--r-lg` 8；`--shadow-2`；`z-index 55` |
| 菜单定位（抽屉） | 帧 G 内联 `top:34; right:8` | `.menu.menu-drawer` 579 + `placeUnder()` `main.js` 5632 | 右缘贴按钮矩形右缘，越界夹到窗口内 8px |
| 菜单行 | `.menu button` 176 | `.menu button` 566 | 高 `--h` 32；内距 0 10；字号 14；圆角 `--r-sm` 4；hover `--fill` |
| 行尾快捷键 | `.menu .kbd` 179 | `.menu .kbd` 575 | 字号 12；`--text-4`；等宽 |
| 「已收藏」星标 | `.menu button.on .mark` 181 | `.menu button.on .mark::before` 583 | 只在 `on` 行点亮 `★`；`.mark::before` 默认空；行本身不做伪选中 |
| 命令栏按钮（顶栏） | `.bar-btn` + `.pressed` 183 | `#btn-cmdbar` `index.html` 24 + `paintCmdbarBtn()` `main.js` 393 | `btn btn-text`；有会话才显示；`aria-pressed` 跟 `readUi().cmdbar` |
| 命令栏按下态 | `.bar-btn.pressed` 183 | `.bar .btn[aria-pressed="true"]` 170 | 底 `--primary-bg`、字 `--primary-ink`（与 `.icon-btn.on` 同一套词，不新增配色） |

## 表达位归属（这一版的一条硬规则）

- 「命令栏在哪」只有一个 P0 位：顶栏 `#btn-cmdbar`。顶栏「⋯」菜单里原 `data-act="cmdbar"` 那条与 `menu` 分发里的分支同时删除，
  所以 e2e 断言查的是「菜单里没有 cmdbar 且文案为『命令栏』」而不是「菜单里那条还能点」。
- 「动作去哪」有三档，不混用：留在排上（队列 / 更多 / 关闭）、进菜单（书签与最近目录 / 同步 / 比较 / 掩码 / 新建文件夹）、
  进顶栏（命令栏）。队列留在排上的理由写在 `.crumb-row` 上方注释：角标是状态，不是动作。

## 未收敛（下一版）

1. 菜单里「同步 / 比较 / 掩码 / 新建文件夹」四项落到原有面板或输入框，只改入口位置，面板内部没重排。
2. 队列角标没有独立状态条，仍挂在抽屉头钮上。
3. 抽屉宽度仍是固定 360（`max-width 92vw` 只兜窄窗），没有按内容或窗口比例自适应。
