# HIG 皮肤：取值表与落地计划

状态：**稿侧已出（`design/portio-hig.html` → `design/render/hig-shell.png`），未进代码**。
本文件只记取值出处与冲突裁决，实施流水不进这里。

## 1. 现状（代码事实）

- `ui/index.html` 只引一套皮肤：`skins/ant.css`，`body[data-skin="ant"]`。
- 令牌是 Ant 的：`--primary #1677ff`、`--r-sm/r/r-lg = 4/6/8`、`--h-sm/h/h-lg = 24/32/40`、正文 12/14。
- 全仓没有 `parity.config.json`，也没有任何地方声明过用哪套规范 —— 也就是说现在这套叫 `custom`，
  只是长得像 Ant。要叫 HIG，必须按 DPP §7.2 从官方 kit 取值并登记。

## 2. kit 登记（§7.2 强制四项）

| 项 | 值 |
| --- | --- |
| kit 名称 | Apple Design Resources · macOS 27（Community） |
| kit 版本/发布日期 | macOS 27（2026 版，本机缓存文件名 `macos-27-community.fig`） |
| 获取地址 | Apple `design/resources` → macOS Sketch 分享（`docs` 侧以 `kits.py where` 解析本机缓存） |
| 本机就绪 | `kits.py verify` → 6/8（`hig-macos` 为 `[ok]`，84.9 MB） |

取值方法：`tools/parity/fig/fig.mjs` 解 `canvas.fig`（nodeChanges 19,045，SYMBOL 3,433 / INSTANCE 7,730），
按节点名取组件状态值；本文每个数字后面的括号就是节点名。

## 3. 取值表（壳层）

| 用途 | kit 节点 | 值 | 备注 |
| --- | --- | --- | --- |
| 顶栏高度 | `Toolbar Style=Default` | **52** | 空态与紧凑态同为 52 |
| 顶栏工具钮 | `Toolbar > Button` | **36×36** | 图标 16 |
| 窗口控制 | `Toolbar > Window Controls` | **68×14**，间距 9 | 三颗 12 圆点 |
| 标签胶囊 | `Button`（capsule） | 高 **28**、r **100**、主色实底 | 主色见下行 |
| 主色 | `Button` fill | **#0088ff** | macOS 27 强调色 |
| 正文 | `List Item > Label` | **13/16** SF Pro Regular | 字色 #000000/85% |
| 副标 / 分组头 | `Tab Bar Item > Label` | **11/14** | 字色 #000000/55% |
| 占位符 | `Text Field > Placeholder` | 13/16，#000000/25% | |
| 分隔线 | `List Item > Separator` | **1px，#000000/10%** | |
| 段控分隔 | `Segmented Control > Divider` | 1×14，**#e5e5e5** | |
| 行底色（悬停/选中前） | `Table Rows > BG` | **#000000/5%**，r=8 | |
| 列表行高 | `List Item` | **24**，标签 13/16 | 可点热区见 §4 |
| 侧栏宽 | `Sidebar` | **200**（稿用 220，含内距） | 半透明浅底 |
| 输入框 | `Text Field/Rounded/Enabled` | 高 **22**、r **5**、白底 | |
| 搜索框 | `Search Field > Style=Sharp` | 高 **22**、图标 16 | 占位 25% |
| 段控（中等） | `Segmented Control/2/Medium` | 高 **36**，按钮 22 | |
| 弹窗 / 卡容器 | `Sheet/True` | r **10**、白底 | 侧栏分隔 #000000/18% |

**kit 未覆盖**：终端面（深底 + 等宽）、状态栏、文件双栏的树行 —— 这三块按 §8 记偏离（原因「kit 未覆盖」），
深底与等宽取应用自有值，不冒充 HIG。

## 4. 与 DPP 的两处冲突（先裁再实现）

1. **行高 24 vs 可点行 ≥32（§7.1 原则一 / §7.4 SP5）**
   kit 的列表行是 24。裁决：**视觉行 24，热区 32**（上下各 4px 透明命中层），Tab 顺序与整行可点不变。
   这样既不改 kit 密度，也不破 DPP 的命中下限。
2. **表格行 20 vs 表格行 32（项目口径备忘）**
   kit 的表格行 20 是 macOS 原生密度；Portio 的传输队列/比较表一屏要看十几行。
   裁决：**表格行 28**（取 kit 20 与项目 32 之间，登记本轮偏离，写进 `DEVIATIONS.md`），
   表头 28、行内左右 8。若你要原生密度，说一声，我改回 20 并同步 e2e。

## 5. 落地计划（三刀，每刀都能单独发版）

| 刀 | 范围 | 产物 | 门禁 |
| --- | --- | --- | --- |
| 1 | 拆层：结构进 `ui/base.css`，数值进 `ui/skins/hig.css`；`ant.css` 下线 | 两文件 + 皮肤开关改成 `hig` | `check_design_tokens` / `check_ui_scale` / `check_panels` 重跑 |
| 2 | 壳层落地：顶栏 / 标签 / 会话栏 / 终端卡头 / 状态栏 / 门禁首屏 | 稿侧两张（明暗）+ 机侧截图两张 | 对稿账 `docs/ui/parity-hig.md` 逐条「对象→选择器→稿值→机值」 |
| 3 | 面板与设置：四个入口面板 + 设置四页 + 命令库/队列 | 同上 | e2e 几何断言改成「按皮肤注册值」读，不再写死 36/32 |

**门禁影响先说清**：现有 e2e 490 条里有一批几何断言写死了 Ant 的数值（行高 36、表头 32、抽屉分段 32 等）。
第 1 刀拆层时这些断言必须先改成「从皮肤注册值读」，否则换皮肤当天会红一片，红的还不是 bug。

## 6. 待你拍的

- `ant.css` 是**删掉**（Portio 只留 HIG 一套皮肤）还是**留着当可选皮肤**（设置里切）？我建议删：
  两套皮肤意味着每个组件都要两份数值、门禁跑两遍，而这个产品没有第二个用户群需要 Ant 长相。
- 第 1 刀「拆层」会动 `ui/index.html` 的大段样式（约 2,000 行里的大部分数值声明），
  这一刀不做完不会让界面变好看，只让后面的皮肤能干净落地。要不要接受「先拆层、再换脸」这个顺序？
