# 壳层对稿记录（1.3.0-Alpha9）

这一轮没有 Figma 定稿，按 DPP §1 项目状态记 `pending-adopt`：稿侧基准是仓库里的
`design/portio-shell.html`（亮/暗四帧、每帧 1180×690）。下面这张表就是「对象 → 稿选择器（行号）→
机选择器（行号）→ 值」，数值全部从两份文件里读出来，没有一个是估的。

- 稿文件 sha256：`BE3A08F41508F87B17936A1EE589AE4EB9091274448AF5B612A036D9534C222F`
- 稿侧渲染（2x）：`design/render/draft-2x.png`
- 机侧渲染（2x）：`docs/shots/portio-light-cmdbar.png`、`docs/shots/portio-dark-cmdbar.png`（e2e 出图）

| 对象 | 稿选择器 · 行 | 机选择器 · 行 | 值 |
| --- | --- | --- | --- |
| 顶栏 | `.bar` · 38 | `.bar` · 102 | 高 32、`align-items:center`、gap 4 |
| 标签页 | `.tab` · 45 | `.tab` · 116 | 高 26、圆角 6、padding 0 10 |
| 标签选中 | `.tab.active` · 48 | `.tab.active` · 134 | 底色 `--fill` + 文字 `--text`，无下划线 |
| 顶栏文字动作 | `.bar-btn` · 53 | `.bar .btn` · 162 | 高 24、字号 12.5、圆角 4 |
| 命令栏 | `.cmdbar` · 61 | `.cmdbar` · 1037 | 高 40（e2e 既有断言值） |
| 芯片 | `.chip` · 63 | `.chip` · 1051 | 高 26、圆角 6、1px 描边；hover 只改描边与文字色 |
| 芯片加号 | `.chip.add` · 73 | `.chip-add` · 1066 | 26×26、虚线描边 |
| pane 焦点 | `.pane.focus::before` · 79 | `.view.active:not(.pane-b) .term-holder` · 403 | 顶部 2px 主色内条 |
| 终端内距 | `.term` · 80 | `.term-holder` · 404 | 8 × 10 |
| 面板头 | `.p-head` · 105 | `.p-head` · 904 | 高 40、底部 1px 分隔、标题 14/600 |
| 面板行 | `.p-list li` · 112 | `.p-item` · 934 | 高 36 |
| 面板底栏 | `.p-foot` · 116 | `.p-foot` · 967 | 高 44、动作靠右 |
| 抽屉动作钮 | —（稿不含抽屉） | `.crumb-row .icon-btn` · 426 | 24×24，保证 360 宽不溢出 |
| 队列入口 | —（稿不含抽屉） | `.crumb-row .q-entry` · 429 | 32×32 命中区 + 负外边距 -4，占位仍 24（DPP §7.4 SP5） |
| UA 默认外观 | — | `button` 基础层 · 94 | `margin/padding/border/background` 全清（DPP §7.6） |

## 已知未收敛（下一版继续）

1. 业务面板内部：传输队列行、转发表、目录比较表、设置各组的内距与行高仍是旧值。
2. 抽屉动作仍是七个并列图标钮，只是收小到不溢出；真正的收敛应把「同步 / 比较 / 掩码 / 新建文件夹」
   收进一个「更多」，让路径拿回宽度。
3. 命令栏入口仍只在「更多」菜单；上顶栏前要先去掉菜单那一条，避免重复表达。
