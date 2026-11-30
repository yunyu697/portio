# Portio 面板 v3 · 实现映射（mapping）

> 目的：把设计稿里的每个令牌钉到产品代码的具体位置，避免"照图重画一遍再走样"。
> 左列是 `tokens.json` 里的键，中列是 `tokens.gen.css` 生成的 CSS 变量，右列是产品里要改的地方。

## 1. 令牌 → CSS 变量

| tokens.json | 生成变量 | 用途 |
| --- | --- | --- |
| `common.hotzone` | `--p-hotzone` | 折叠态贴边热区宽度（8） |
| `common.hoverDelayMs` | `--p-hover-delay` | 进入热区到展开的延迟（120ms） |
| `common.hideDelayMs` | `--p-hide-delay` | 离开到收起的延迟（200ms） |
| `common.handle` | `--p-handle` | 面板边缘拖拽抓手宽（9） |
| `common.filesWidth / filesMin / filesMax` | `--p-files-w / --p-files-min / --p-files-max` | 文件面板宽 340，可拖 300–480 |
| `common.sessionsWidth` | `--p-sessions-w` | 会话面板宽 264 |
| `common.narrowBreakpoint / filesPinBreakpoint` | `--p-narrow-bp / --p-files-pin-bp` | 1100 强制 rail；900 起禁用文件 pin |
| `common.focusRingWidth` | `--p-ring-w` | 焦点环 2px |
| `geometry.rail / railTile` | `--p-rail / --p-rail-tile` | rail 宽与图标块（56/38、48/36、80/56） |
| `geometry.panelRadius / cardRadius` | `--p-panel-r / --p-card-r` | 面板圆角与列表卡片圆角 |
| `geometry.headerRow` | `--p-head-h` | 面板标题行高，也是 tabs 行高（44/40/48） |
| `geometry.pinSize` | `--p-pin` | pin 命中区（28/28/32） |
| `geometry.gutter` | `--p-gutter` | 栏间距：终端卡片外边距、组件间距 |
| `geometry.iconSize` | `--p-icon` | rail 图标与列表图标（18/16/24） |
| `geometry.panelPadding` | `--p-pad` | 面板内边距（12/12/16） |
| `motion.openMs / closeMs / easing` | `--p-open / --p-close / --p-ease` | 展开/收起时长与缓动 |
| `stateLayer.hover / press / selected` | `--p-hover-a / --p-press-a / --p-sel-a` | 状态层不透明度 |
| `elevation.panel / pin` | `--p-shadow / --p-shadow-pin` | 浮层投影、pin 按钮投影 |
| `type.panelTitle / panelBody / railLabel` | `--p-title-fs / --p-body-fs / --p-rail-fs` | 字号 |
| `themes.*` | `--bg / --rail / --surface / --surface-2 / --surface-3 / --line / --line-strong / --text / --text-2 / --text-3 / --term-bg / --overlay` | 中性表面（沿用现有变量名） |

## 2. 要改的产品文件

### `ui/tokens.css`

- 新增 `html[data-skin="m3"]` 段（几何/字体/控件形态）与 `html[data-skin="m3"][data-theme="dark|light"]`
  （中性表面 + 投影），和现有 `hig` / `fluent` 段并列。
- 现有 `hig` / `fluent` 段的几何值按本稿 `tokens.json` 对齐（rail 56/48、圆角 14/8、行高 44/40、gutter 12/8）。
- **组件只引 `--r-*` / `--ctl-*` / `--ui` 与新增 `--p-*`，禁止按 skin 写裸值**（沿用文件顶部既有注释的纪律）。

### `ui/index.html`

| 现状 | 改成 |
| --- | --- |
| `body .main.collapsed` → 56px 图标 rail（`--gw-56`）+ `.sess-row::before{content:attr(data-short)}` | 折叠态只留 **rail**（`--p-rail`），一行连接图标；面板 `.sessions` 用 `data-open` / `data-pinned` 两个属性控制（见 §3） |
| `.split.files-folded` → `grid-template-columns:minmax(0,1fr) 0 48px` + `.pane-dock` 48px 竖排条 | 删掉 `.pane-dock`；`.split` 只当定位框，内层 `.panes` 栅格 `minmax(0,1fr) var(--files-dock,0px)` |
| `#btn-files-dock`（常驻折叠钮） | 删除常驻按钮，改为 8px 热区 + pin；折叠态不出现任何可见折叠条 |
| 面板标题行 | 会话面板：`会话` + 计数 + pin；文件面板：`文件` + 面包屑 + 刷新 + pin |
| rail 图标 | 由 `data-short` 两字母改为按连接类型给 SVG 图标 |

### `ui/app.js`

- 状态：`panels = { sess: {open:bool,pinned:bool}, files:{open:bool,pinned:bool} }`，
  持久化 `localStorage['p3.panels'] = {sess:bool,files:bool}`（只存 pinned，open 是瞬时态）。
- 悬停：热区 `pointerenter` → `setTimeout(hoverDelay)` 展开；`pointerleave` 的收起计时可被再进入取消。
- pin：`togglePin()` 写 `aria-pressed` + `localStorage`；取消 pin 时立即收起（不等 hideDelay）。
- 窗口：`ResizeObserver` 监听宽度，<1100 强制会话折叠并隐藏会话 pin；<900 隐藏文件 pin；
  已 pin 的自动降级为折叠，回宽不自动恢复。
- 键盘：`Ctrl+Shift+S / Ctrl+Shift+P` 切 pin，`Ctrl+B / Ctrl+J` 切面板，`Esc` 收起并回焦终端。
- 快捷键文案只写进 `title` 与快捷键提示层，不做常驻按钮标签。

### §3 属性契约（实现与设计稿一致的关键）

```
<main class="shell" data-sess-open data-sess-pinned>
  <div class="panes" data-files-open data-files-pinned>   <!-- 内层栅格 -->
```

- `data-*-pinned="true"` → 面板 `position:static` 占列，栅格对应列 = 面板宽。
- `data-*-open="true"` 且未 pinned → 面板 `position:absolute` 浮层，栅格列保持 0。
- 两者都假 → `transform: translateX(±(宽 + gutter))` + `opacity:0` + `pointer-events:none`。

## 3. 与现有实现的差异清单（照这个改，别照图重画）

1. 会话 rail 宽 56 保留（HIG），但**不再承载"会话列表"语义**：点图标 = 切会话，悬停 = 出面板。
2. 文件面板不再有 48px 折叠条；`--gw-48` / `.pane-dock` 相关样式与 JS 一并删除。
3. 终端卡片改为四周留 `gutter` 的独立卡片（原先贴边），这是"折叠后没边距"的直接修复点。
4. pin 按钮进面板标题行右侧，不进标题栏；标题栏右上保持更新/关于。
5. rail 顶部"新建连接"保持在第一行（既有约定），不进标题栏。

## 4. 怎么验

```powershell
cd docs\design\panels-v3
python build_tokens.py     # tokens.json → tokens.gen.css
python audit.py            # 11 组断言 + 出图到 shots/
```

产品落地后，同一套断言改指向 `ui/index.html`（同视口渲染实测），
`termBefore == termAfterOpen`、`pinned 后终端宽 == 折叠宽 − 面板宽` 两条必须继续成立。
