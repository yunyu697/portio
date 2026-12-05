# HIG kit 解剖记录（macOS 官方资源）

来源：`apple-design-resources-macos.sketch`（由 `kits.py verify` 落盘，本文件只记读数，不写路径/版本）。
抽取脚本：`design/kit-anatomy/extract_hig.py`（读 document.json + pages/*.json；`--page 关键词` 出图层树）。
读法：画板坐标即 pt，与产品 1:1；同一档位的颜色是「黑色 + 不透明度」。

## 1. 窗口骨架

| 部位 | 读数 | 所在页/图层 |
| --- | --- | --- |
| 标题带 | 32 高 | `Titlebars and Toolbars/Windows/Expanded Toolbar without Title` 的 `Titleband` |
| 工具栏 | 44 高（位于标题带之下） | 同上，`Toolbar` 组 840×44 @ y=32 |
| 侧栏宽 | 256 | `Sidebars/*/Examples/*`，画板 256 宽 |
| 侧栏 Section 缩进 | 左右各 14，内容宽 228 | 同页 `Section` frame x=14 w=228 |
| Content Area 与 Over-Glass | 两族尺寸同构，颜色阶梯共用 | 同页说明卡 |

## 2. 侧栏节奏

| 档位 | Section Header | Items 每行 | 首个 Items 的 y |
| --- | --- | --- | --- |
| Medium（产品采用） | 18 | 32 | 18（紧接 Header，无间隙） |
| Large | 20 | 40 | 20 |

Section 之间无额外间距：Header 本身承担分组留白。

## 3. 控件

| 控件 | 读数 | 依据 |
| --- | --- | --- |
| 段控单元（XL） | 32×28 | `Segmented Control Buttons/Active/XL` |
| 按钮组单元（XL） | 28×28 | `Button Group Buttons/Active/XL` |
| 搜索框（XL） | 159×36；放大镜 x=10 w=16；文字 x=32 | `XL/Search/Inactive/Placeholder` |
| 侧栏内搜索框（产品） | 28 高（工具栏 36 在侧栏里过高，按行高 32 收一档） | 同上 + 侧栏 Items 32 |

## 4. 颜色

Fills 阶梯（Light / Dark 均为黑色透明梯，档位名相同）：

| 档 | 值 | 用途 |
| --- | --- | --- |
| Primary | `#000000` 85% | 主文本、主图标 |
| Secondary | 50% | 次文本、未选中控件 |
| Tertiary | 25% | 分组标题、占位符 |
| Quaternary | 10% | 选中填充、悬停填充 |
| Quinary | 5% | 控件底、段控槽 |
| Seximal | 3% | 极淡分区 |

- 强调色：Light `#0088ff`、Dark `#0091ff`；焦点环 `#0088ff` 25% 外扩 3.5、15% 内描 1。
- 字形专用：Light Neutral-1 `#000000` 70%、Neutral-4 22%；Dark Neutral-1 `#ffffff` 70%、Neutral-4 22%。
- 产品把 85/50/25/10/5/3 直接映射成 `--hig-l1..l6`，不再另造一套灰。

## 5. 已落地到产品（HIG 皮肤）

- 皮肤文件：`ui/skin-hig.css`（独立一份，其它三套不读）。
- 标题带 32 + 工具栏 44；页签从工具栏左缘起排（缩进 14），控件高 28、圆角 6。
- 侧栏 256：Section Header 18、行 32、缩进 14；选中用 10% 填充，不用彩色条。
- 内容区工具条 44：标题 + 段控 + 动作；面板头 28；状态栏 26。
- 门禁：`check_panels.py` 1152/0，页签摆位断言改为「贴工具栏左缘 + 14」「垂直居中于工具栏层」。

## 6. 本轮按 kit 重排的两处结构（2026-12-05）

- 窗口按钮移到左上，画成 12 直径的红黄绿三点（红走 `--danger`、黄走 `--warn`、绿走 `--accent`），不再用 Windows 的 `— □ ✕` 字形；品牌紧跟三点之后，标题带仍是 32。
- 去掉底部状态栏：HIG 下 `--shell-status: 0`，连接状态并进工具栏右侧，终端尺寸留在面板头，内容一直铺到窗口底边——macOS 终端类应用没有常驻状态条。
- 工具栏页签保持「贴左缘 + 14、高 28、圆角 6、垂直居中于 44 层」，门禁 1152/0。
