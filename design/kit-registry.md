# Portio 的 kit 溯源登记（§7.2 四项）

> 本文件只登记「值从哪来」，不复制规范条款。规范正文只有一份，见 `~/.dpp/machine.json` 的 `repoPath`。

## 1. 套件

| 皮肤 | 清单 id | 名称 | 版本 | 获取地址 | 本机缓存 |
| --- | --- | --- | --- | --- | --- |
| HIG | `hig-macos` | Apple Design Resources — macOS UI Kit | macOS 27（Sketch 2026.3.1） | https://developer.apple.com/design/resources/（Sketch Cloud 分享） | 就绪 |
| Fluent 2 | `fluent2` | Fluent 2 Design Toolkit | 清单已登记 | https://fluent2.microsoft.design/ | 本机缺 |
| M3 | `m3` | Material 3 Design Kit | 清单已登记 | https://m3.material.io/ | 本机缺 |
| Ant Design | `ant` | Ant Design 官方设计资源 | 清单已登记 | https://ant.design/docs/resources | 本机缺 |

HIG 文件：`<kitsRoot>/hig/apple-design-resources-macos.sketch`，115,181,873 B，
sha256 `f5aa2f4f319eae66b5eab0bbc0faacb10ce16656457cff528f9810d57ff1354d`。
包内 38 个页面、5,048 个图层。页面名带 SF Symbols 私有字形前缀，检索一律按后缀匹配。

## 2. 已取到的值（每条都能落到页面 + 图层名 + 尺寸）

| 维度 | 值 | 页面 | 图层（原样） |
| --- | --- | --- | --- |
| 侧栏宽 | 256 | Sidebars | `Sidebars/Dark/Examples/Active/Medium` → 256×816 |
| 侧栏行高（Medium 档） | 32 | Sidebars | `Sidebars/Dark/<sym>/Medium/L1+/Leading/Image` → 20×32 |
| 侧栏行高（Large 档） | 40 | Sidebars | `Sidebars/Dark/<sym>/Large/L1+/Leading/Image` → 24×40 |
| 侧栏行高（Small 档） | 24 | Sidebars | `Sidebars/Dark/<sym>/Small/L1+/Leading/Image` → 16×24 |
| 窗口工具栏高 | 44 | Windows | `Windows/Dark/Expanded Toolbar without Title/Inactive` → 子组 `Toolbar` 840×44（y=32） |
| 窗口标题带宽 | 32 | Windows | 同上，`Toolbar.y = 32` 即标题带占 0–32 |
| 工具窗口「标题+工具栏」合一 | 56 | Windows | `Windows/Light/Utility Panel/Active` → `symbolInstance Titlebar and Toolbar` 280×56 |
| 分段控件档位 | 16 / 20 / 24 / 28 / 36 | Segmented Controls | `…/Buttons/Content Area/Inactive, 1 Mn…5 XL/On, 1 - Idle`，宽 23 / 26 / 30 / 34 / 38 |

## 3. 取不到的值

| 维度 | 情况 |
| --- | --- |
| 窗口圆角 | kit 里圆角以路径点烘焙，`fixedRadius` / `cornerRadius` 均为 0 次出现，取不到可读数值。Portio 走 DWM 系统圆角，此项不做数值比对（见 `DEVIATIONS.md` D-06）。 |
| 面板头（`.panehead`） | kit 没有同名组件；最接近的是侧栏分区头，但结构与 Portio 的「面板头 + 动作」不同构，不硬套（D-05）。 |

## 4. 复现

```bash
python tools/parity/kits.py where          # 缓存根在哪、依据是什么
python tools/parity/kits.py verify         # [ok] hig-macos / [MISSING] 其余三套
python scripts/check_kit_baseline.py       # 本仓库：实测 vs 本文件 §2 的值
```
