# Portio 界面核对报告

- 生成时间：2026-12-05 02:55
- 代码版本：`4735248 feat(skins): 双栏容器四套结构分开`（工作区三个既有未跟踪设计稿目录 + 本报告目录）
- 本次核对快照（只记录核对当时的值，不作为常驻声明）：标准 1.6.2，HEAD `45cbaf3`，`kits.py check` 结论「已是最新，落后 0 个提交」，核对于 2026-12-05 02:48。标准版本唯一来源是正文头部与 `kits.py check` 输出，本报告不再复制为规范口径。
- 规范定位方式：按 §15.6 只经本机入口 `~/.dpp/machine.json` 解析（`repoPath`、`kitsRoot`），实际路径由 `kits.py where` 打印，正文不写死任何盘符。
- 项目状态：**pending-baseline**
  - 理由一：§7.2 要求每个皮肤的数值可溯源到官方 design kit（kit 名 / 版本 / 地址 / 取值组件），Portio 四套皮肤零登记。
  - 理由二：§7.3 缓存根已配好，但四套 kit 一个文件都没有（`kits.py verify`：0 套已就绪 / 4 套待下载）。
- 量测口径：Edge headless，deviceScaleFactor=1，`--window-size=1440,900`（实测布局视口 1406×900），深/浅两主题，双栏（pinned）/单栏（collapsed）两态，`#panels-demo?measure=1` 读渲染值

## 1. 门禁结果（8 项全部退出码 0）

| 门禁 | 结果 |
| --- | --- |
| `check_panels.py` | PASS 1134 / FAIL 0 |
| `check_panels_spec.py` | OK（121 项） |
| `check_ui_scale.py` | OK（圆角档位与状态族齐备） |
| `check_design_tokens.py` | OK（无硬编码色值） |
| `check_changelog.py` | OK（149 个版本小节，1.2.4-RC8 置顶） |
| `check_versions.py` | OK（7 处一致）；1 条 NOTE：本次 cwd 非 git 仓库，旧 Release 资产未核 |
| `check_site.py` | OK（21 项设置 / 59 个档位） |
| `unittest discover -s scripts` | OK 638 tests（skipped=1，98.0s） |

期望值来源已核实为 `docs/design/panels-v4/SPEC-v6.md §3.1`，`ui/tokens.css` 只作实况被比对。但 SPEC 自身是「先量产品、再写回文档」，**只能证明没有回归，不构成设计对齐证据**。

## 2. 四皮肤实测矩阵（双栏，深色，1440×900）

| 皮肤 | 标题区高 | 页签高/圆角 | 工具条高 | 面板头高/动作宽/下边线 | 缝隙 | 左两角圆角 | 包边 | 内缩 | 分隔宽 | 会话栏右线 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| hig | 52 | 32 / 10 | 36 | 28 / 24 / 0 | 0 | 0,0 | 0 | 0 | 1 | 1 |
| fluent | 72 | 18 / 0 | 40 | 28 / 28 / 1 | 0 | 4,0 | 0 | 0 | 1 | 1 |
| m3 | 64 | 40 / 20 | 56 | 40 / 36 / 0 | 12 | 12,12 | 0 | 8 | 0 | 0 |
| ant | 48 | 40 / 0 | 40 | 40 / 24 / 1 | 8 | 0,0 | 1 | 0 | 4 | 1 |

## 3. 与 SPEC §3.1 的逐项比对

- **28 项，0 项不达标**（回归合同层面）

## 4. 亮/暗结构一致性

| 皮肤 | 双栏 | 单栏 |
| --- | --- | --- |
| hig | 无差异 | 无差异 |
| fluent | 无差异 | 无差异 |
| m3 | 无差异 | 无差异 |
| ant | 无差异 | 无差异 |

## 5. 四皮肤结构分叉判定（12 维结构量）

| 组合 | 不同项 | 维度 |
| --- | --- | --- |
| hig vs fluent | 7/12 | titleH, tabH, tabR, stageBarH, phIconW, phBorder, paneR |
| hig vs m3 | 10/12 | titleH, tabH, tabR, stageBarH, phH, phIconW, splitGap, paneR, paneInset, splitterW |
| hig vs ant | 9/12 | titleH, tabH, tabR, stageBarH, phH, phBorder, splitGap, paneEdge, splitterW |
| fluent vs m3 | 11/12 | titleH, tabH, tabR, stageBarH, phH, phIconW, phBorder, splitGap, paneR, paneInset, splitterW |
| fluent vs ant | 8/12 | titleH, tabH, phH, phIconW, splitGap, paneR, paneEdge, splitterW |
| m3 vs ant | 10/12 | titleH, tabR, stageBarH, phIconW, phBorder, splitGap, paneR, paneEdge, paneInset, splitterW |

结构形态另核：标题区 Fluent 两行（`grid-template-rows: 40px 32px`、`.cmd-row: flex`），其余单行 `contents`；`.sb-div` 仅 Ant 为 `block`；会话行高 34 / 32 / 40 / 40，会话栏宽 240 / 280 / 280 / 216。

## 6. 窄窗回归（四皮肤 × 1440/1280/1120/1024）

| 皮肤 | 布局宽 | 页签左-右 | 窗口控制左缘 | 余量 | 结论 |
| --- | --- | --- | --- | --- | --- |
| hig | 1406 | 679–727 | 1264 | 537 | 不重叠 |
| hig | 1246 | 599–647 | 1104 | 457 | 不重叠 |
| hig | 1086 | 519–567 | 944 | 377 | 不重叠 |
| hig | 990 | 471–519 | 848 | 329 | 不重叠 |
| fluent | 1406 | 103–155 | 1280 | 1125 | 不重叠 |
| fluent | 1246 | 103–155 | 1120 | 965 | 不重叠 |
| fluent | 1086 | 103–155 | 960 | 805 | 不重叠 |
| fluent | 990 | 103–155 | 864 | 709 | 不重叠 |
| m3 | 1406 | 103–163 | 1264 | 1101 | 不重叠 |
| m3 | 1246 | 103–163 | 1104 | 941 | 不重叠 |
| m3 | 1086 | 103–163 | 944 | 781 | 不重叠 |
| m3 | 990 | 103–163 | 848 | 685 | 不重叠 |
| ant | 1406 | 106–166 | 1264 | 1098 | 不重叠 |
| ant | 1246 | 106–166 | 1104 | 938 | 不重叠 |
| ant | 1086 | 106–166 | 944 | 778 | 不重叠 |
| ant | 990 | 106–166 | 848 | 682 | 不重叠 |

990–1406 布局宽内页签均未与窗口控制重叠；HIG 页签绝对居中。

## 7. §7.2 kit 溯源（否决项）

| 皮肤 | 清单项 | 期望 kit | 清单状态 | 本机缓存 | 合同登记 |
| --- | --- | --- | --- | --- | --- |
| hig | `hig-macos / Apple Design Resources — macOS UI Kit` | 已登记 macOS 27 | `fetched` | **就绪 109.8 MB** | 无 |
| fluent | `fluent2 / Fluent 2 Design Toolkit` | 未登记 | `fetched`（他机） | 缺失 | 无 |
| m3 | `m3 / Material 3 Design Kit` | 未登记 | `fetched`（他机） | 缺失 | 无 |
| ant | `ant / Ant Design 官方设计资源` | 未登记 | `fetched`（他机） | 缺失 | 无 |

HIG 这套已在本机落地并登记（`kits.py add`）：`D:\DesignKits\hig\apple-design-resources-macos.sketch`，115,181,873 B，sha256 `f5aa2f4f…354d`，与清单登记值逐字节一致。取包走的是 §7.3 的 Sketch Cloud 匿名通道（shortId `57153a31-…-dbfd6525f052`），13.2 s 下完，不需要 Sketch 账号。

内容核验（不是只看大小）：Sketch zip 包，157 个内部条目、38 个页面、5,048 个图层；关键页齐备——`Titlebars and Toolbars`（400 图层）、`Segmented Controls`（341）、`Sidebars`（224）、`Windows`（64）、`Search Fields`（80）。这四页正好覆盖 Portio 已分叉的标题区、工具条分档、双栏容器与会话栏。

`kits.py verify` 现在：**[ok] hig-macos / [MISSING] fluent2 / m3 / ant**，本机就绪 **1/4**。

按 §7.2 仍记 `pending-baseline`，但缺口已经收窄成两件具体的事：① 另三套 kit 本机未缓存；② 即便 HIG 已就绪，Portio 的合同还没写「取值组件名」——kit 到位只解决「值从哪来」，没解决「Portio 哪个值取自哪个组件」。后者要按上面四个页面逐个节点取值，才能填进合同。

## 8. 设计基准漂移（设计稿 vs 产品）

| 皮肤 | 设计稿 `--row` | 设计稿 `--ctl` | 设计稿 `--r-card` | 产品现状 |
| --- | --- | --- | --- | --- |
| hig | 30px | 28px | 12px | `--row` 统一 28px；`--ctl` 28/32/34/32 |
| fluent | 32px | 32px | 8px | `--row` 统一 28px；`--ctl` 28/32/34/32 |
| m3 | 36px | 40px | - | `--row` 统一 28px；`--ctl` 28/32/34/32 |
| ant | 36px | 32px | 8px | `--row` 统一 28px；`--ctl` 28/32/34/32 |

`design/README.md` 写明「只保留 Apple HIG 与 Fluent 2 两套可拍原型；`m3.html`、`ant.html` 留作历史对照，不再作为候选」，文件时间 2026-11-29，早于四刀结构分叉。**仓库内设计稿不是当前四皮肤的定稿基准。**

## 9. 项目登记

已入表。标准仓库 `tools/parity/status.mjs` 的 `PROJECTS` 增了 `portio` 条目（`root` 留空、由本机 `~/.dpp/projects.json` 提供；`kits` 登记四套待溯源），随规范一起发布，本机 JSON 填 `portio → Portio 仓库根`。

`node tools/parity/status.mjs` 实测该行：

```
PENDING  Portio  pending-baseline  cfg=n  contract=n  report=y  dev=n  kits=0/4
```

`report=y` 指本报告；`cfg` / `contract` / `dev` 三项缺，即合同四件套与偏离记录还没建；`kits=0/4` 是本机缓存为空。四套 kit 就绪后这一行才可能从 `PENDING` 变 `PASS`。

## 10. 未覆盖项

1. 真机 WebView2、200% 缩放（全部为 headless Edge 100%）。
2. 五套配色轴（仅核深/浅两主题）。
3. M3 文件卡内抽屉分区形态。
4. 会话栏结构（无 `--sess*` 令牌，仅有行高与宽度差）。
5. `e2e/design-audit.mjs` 不存在（合同与偏离记录已于 2026-12-05 补齐，见 §13）。

## 11. 结论

- **回归层面通过**：8 门禁退出码 0，SPEC 合同项 0 不达标，亮暗结构零差异，四套两两分叉 7–11/12 维。
- **设计对齐层面未通过**：状态 `pending-baseline`。缺 kit 溯源（否决项）、缺合同与审计适配器、设计稿范围与在研四皮肤脱钩。项目登记已补齐（`PENDING` 行可见，`report=y`）。
- **本轮真正的结论**：结构分叉是真的，但「按四套官方规范做的」这句话目前没有任何 kit 证据。四套 kit 一到位就能补证；kit 没到位之前，任何"已对齐"表述都是冒用规范名。

## 12. 本报告版本更正记录

| 时间 | 改动 | 原因 |
| --- | --- | --- |
| 2026-12-05 02:20 | 首版，按本机旧副本 v1.1.0 判定 `pending-adopt` | 用了 11-29 的过期副本 |
| 2026-12-05 02:35 | 改用主干 v1.4.1 重写，改判 `pending-baseline` | §7.2 kit 溯源为否决项；当时缓存根不存在 |
| 2026-12-05 02:55 | 按 1.6.2 更新：缓存根改为按机器解析并经 `kits.py where` 核对；补 §9 登记机制说明；不再写死盘符与版本号 | 标准新增 machine.json / projects.json / check 三条机制，原表述已失效 |
| 2026-12-05 03:10 | §9 改为已入表；结论同步 | 标准仓库增 `portio` 条目并推送（规范 1.6.5），本机 `projects.json` 填路径，状态表出现 `PENDING` 行 |

## 13. HIG 竖切：kit 值 → 合同 → 实测（2026-12-05）

只做一件事：把 HIG kit 里四个页面的值写进合同，再让产品自己量一遍，看差在哪。另三套 kit 本机未缓存，本轮不动。

落盘：`design/kit-registry.md`（kit 四要素 + 每条值的页面/图层名）、`design/design-contract.json`（7 个维度的 kit 值与容差）、`design/parity.config.json`、`design/DEVIATIONS.md`（D-01…D-07）、`scripts/check_kit_baseline.py`。

`python scripts/check_kit_baseline.py` 实测（skin=hig、dark、state=pinned、1440×900、dsf1）：

```
维度          kit   实测    差   处置
标题区高        76    52   -24  PENDING  D-01 待批
页签高         28    32    +4  PENDING  D-02 待批
内容区工具条高    44    36    -8  PENDING  D-03 待批
会话栏宽        256   240   -16  PENDING  D-04 待批
会话行高         32    34    +2  OK       —
面板头高       None    28     —  SKIP     D-05 无对应组件
窗口圆角       None  None     —  SKIP     D-06 kit 无读数
通过 1 / 跳过 2 / 待批 4 / 失败 0，退出码 2（等人签字，不是程序错）
```

反向自测：把 `tabHeight` 的偏离编号清空再跑，退出码转 1 并打印「实测 32 vs kit 28 且未登记偏离」，说明门禁不是恒绿。

结论：

- HIG 七个维度里只有一个（会话行高）落在 kit 容差内，其余四项是真差，一项是 kit 没有对应组件，一项 kit 给不出数值。这些差不是取错值，是 Portio 当年为了「标题 + 页签合成一条」「工具条按内容压缩」做的结构选择，现在必须逐条签字才算数。
- 页签 32 不在分段控件 16/20/24/28/36 任何一档，是这四项里最该改的一项：改 28 只动 `--tab-h`，不牵结构。
- 会话栏 240 vs 256 差 16，改则牵动折行与最长主机名，先用真实最长样例验证再动。

### 13.1 批准后落地的两项（2026-12-05）

| 维度 | kit | 改前 | 改后 | 门禁 |
| --- | --- | --- | --- | --- |
| 页签高 | 28（Segmented Controls 4 Lg） | 32 | 28 | 差 0，OK |
| 会话栏宽 | 256（Sidebars Examples） | 240 | 256 | 差 0，OK |

`check_kit_baseline.py` 现为 通过 3 / 跳过 2 / 待批 2 / 失败 0，退出码 2（只剩 D-01 标题区、D-03 工具条等裁决）。全门禁：`check_panels` 1134/0、`check_panels_spec` 121/121、`check_ui_scale` / `check_design_tokens` / `check_versions` / `check_site` 退出码 0、`unittest` 638（skipped=1）。

一处必须记住的口径：偏离一旦改入产品，`design-contract.json` 里该维度的 `deviation` 必须置空。否则门禁读到「已批准」会把未来的回归判成合法偏离——这是把签字变成护身符。

### 13.2 收掉最后三项「容差内 / 自定值」（2026-12-05）

用户口径：不接受 2px 容差判合格，也不接受「我们主动压缩所以保留偏离」。以下三项全部落到 kit 数值，产品代码同步改：

| 维度 | kit 依据 | 改前 | 改后 | 结构改动 |
| --- | --- | --- | --- | --- |
| 标题区高 | `Windows/Expanded Toolbar without Title`：`Toolbar` 组 840×44 位于 y=32 → 32 + 44 = 76 | 52 | 76 | 标题区改两行网格；新增 `--windowbar-h`（HIG 44 / 其余 0）；页签绝对居中改为落在第二行 |
| 内容区工具条高 | 同页 `Toolbar` 组 840×44 | 36 | 44 | 无（只换令牌） |
| 会话行高 | `Sidebars/Medium` 行内 20×32 | 34 | 32 | 无（只换令牌） |

`check_kit_baseline.py` 7 项：通过 5 / 跳过 2 / 待批 0 / 失败 0，退出码 0——能取到值的维度全部零差，跳过的仍是 kit 无读数的那两项（窗口圆角、面板头）。全门禁：`check_panels` 1152/0（HIG 六个状态各加三条层数断言）、`check_panels_spec` 121/121、其余四门禁退出码 0、`unittest` 638（skipped=1）。

D-01 / D-03 转「批准（已改产品）」，合同里两处 `deviation` 同时置空。仍然挂着的是 D-05（面板头 28，kit 无对应组件）、D-06（窗口圆角，kit 路径点烘焙无读数）——这两项不是「差多少」，是「kit 里没有可比的数」，要用户单独签字才算闭环。
