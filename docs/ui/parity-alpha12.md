# 1.4.0-Alpha2 对稿取证：四个入口面板

口径按 DPP §7.7 / §7.8：每行写「对象 → 稿侧选择器·行号 → 机侧选择器·行号 → 值」，
两侧数值逐项同一，不写「看起来一样」。稿侧 = `design/portio-shell.html`
（F 帧：转发 + 目录比较；H 帧：同步；I 帧：掩码；J 帧：新建文件夹），
机侧 = `ui/skins/ant.css`。行号即出处，值一律从声明读，不凭截图估。

## 一、表格语法（同步的计划清单 / 比较表）

| 对象 | 稿（行号） | 机（行号） | 值 |
|---|---|---|---|
| 表头 | `.cmp-head` 144；`.sy-plan-head` 218 | `.cmp-head` 1373；`.sy-plan-head` 1237 | 高 32；内距 0 12；只有下边框 1px `--border-2`；**不铺底色**（`background` 为空 → 透明） |
| 表头文字 | `.cmp-head` 144；`.sy-plan-head` 218 | 同左 | 字号 12；`--text-4`；数字等宽（`font-variant-numeric: tabular-nums`） |
| 行 | `.cmp-row` 146；`.sy-item` 221 | `.cmp-row` 1380；`.sy-item` 1249 | 高 32；内距 0 12；**方角**（无 `border-radius`）；行间**不画线**（无 `border-top`） |
| 行 hover | `.cmp-row:hover` 152；`.sy-item:hover` 222 | `.cmp-row:hover` 1385；`.sy-item:hover` 1254 | 只换底 `--fill`，不动边框 |
| 行方向色 | `.cmp-row.st-local-only` 147 / `.st-remote-only` 148 | `st-local-only` 1412 / `st-remote-only` 1414 | 只给左缘 2px：本机→`--primary`，远端→`--warning` |
| 清单容器 | `.sy-plan` 217（只有 `margin-top:12`） | `.sy-plan` 1236 | **不套描边、不套圆角、不铺 `--bg-container`**（原来三样都有） |
| 列表内距 | `.sy-list` 220；`.cmp-list` 142 | `.sy-list` 1247；`.cmp-list` 1379 | `padding: 0 0 8px`（横向 0，靠行内距 12 对表头） |

## 二、列表里的小件（徽标 / 行内按钮）

| 对象 | 稿（行号） | 机（行号） | 值 |
|---|---|---|---|
| 计划徽标 | `.sy-badge` 223 | `.sy-badge` 1256 | 最小宽 44；高 20；内距 0 6；圆角 `--r-sm` 4；字号 12；行高 20；底 `--fill`、字 `--text-2` |
| 徽标强调 | `.sy-badge.new` 225 | `.sy-item.new .sy-badge` 1261 | 新增 / 新建 → 底 `--primary-bg`、字 `--primary-ink`；冲突 → error 12% 底 |
| 行内动作钮 | `.cmp-act` 157 | `.cmp-act` 1399 | 高 24（行 32 − 上下各 4）；内距 0 8；字号 12；边框 1px `--border-2` |
| 操作列 | `.cmp-act-h` 145 | `.cmp-act-h` 1397 | 表头与行都靠右（`text-align:right` / `justify-self:end`） |

## 三、表单语法（同步的两条路径 / 比较的两条路径 / 掩码的两条掩码）

| 对象 | 稿（行号） | 机（行号） | 值 |
|---|---|---|---|
| 字段 | `.field` 209 | `.field` 519 | `display:block`；`margin-bottom:14`；面板内可被 `.cmp-paths .field{margin:0}` / `.mask-grid .field{margin:0}` 归零 |
| 字段标签 | `.field .label` 210 | `.field .label` 520 | 字号 14；`margin-bottom:4`；`--text-2` |
| 输入框 | `.field input` 211 | `.field input` 521 | 高 `--h` 32；内距 0 10；边框 1px `--border`；圆角 `--r` 6；字号 14；等宽（同步两条路径与比较远端显式加 `--mono`） |
| 勾选 | `.check` 213 / `.check input` 214 | `.check` 529 / `.check input` 530 | 文案 14 `--text-2`；框 14×14；`accent-color:--primary` |
| 两列并排 | `.sy-paths` 215；`.mask-grid` 215 | `.sy-paths` 766（`grid2`）；`.mask-grid` 1443 | `grid-template-columns:1fr 1fr`；gap `0 12`；**同一行两列、等宽** |
| 比较的两条路径 | 帧 F 内联 | `.cmp-paths` 1364 | `display:flex`；`align-items:flex-end`；gap 8；`margin-bottom:12`；两侧 `.field` 各 `flex:1`，中间夹「选…」按钮 |
| 比较的选项条 | 帧 F 内联 | `.cmp-bar` 1368 | `display:flex`；gap 12；`margin-bottom:12`；`seg` + 只看差异 + 重新比较 |

## 四、弹窗骨架（一个头、一个脚）

| 对象 | 稿（行号） | 机（行号） | 值 |
|---|---|---|---|
| 容器 | `.modal` 195 | `.modal` 505 | 默认宽 416；圆角 `--r-lg` 8；`--shadow-2`；字色 `--text` |
| 四种定宽 | `.modal-sync/.cmp/.mask/.name` 197 | `1232 / 1363 / 1436 / 1357` | 同步 620；比较 720；掩码 560；新建文件夹 420（原来吃默认 416） |
| 头部 | `.modal-head` 198 | `.modal-head` 511 | `display:flex`；`align-items:center`；gap 8；内距 `14 20 4` |
| 标题 | `.modal-head h2` 199 | `.modal-head h2` 512 | 字号 15；行高 1.5；字重 600；`flex:none` |
| 说明 | `.modal-head .p-count` 200 | `.modal-head .p-count` 516 | 字号 12；`--text-3`；`flex:1 1 auto`；溢出省略号、不换行（`min-width:0`） |
| 关闭钮 | `.modal-head .icon-btn` 201 | `.modal-head .icon-btn` 514 | 24×24；`margin-left:auto`；三处面板同一个位置 |
| 正文 | `.modal-body` 202 | `.modal-body` 517 | 内距 `6 20 0` |
| 正文段 | `.modal-body > p` 203 | `.modal-body > p` 518 | `margin:0 0 14px` |
| 脚 | `.modal-foot` 207 | `.modal-foot` 531 | `justify-content:flex-end`；gap 8；内距 `14 20 16` |
| 脚里的说明 | 帧 H/I/J 内联 | `.foot-hint` 1151 | `flex:1`、字号 12、`--text-4`，把按钮推到右端 |

## 五、四个面板各一条（这一版删掉的重复表达位）

| 面板 | 删掉 | 保留 | 依据 |
|---|---|---|---|
| 同步 `#syncbox` | 脚部「关闭」（`#sy-close`）、正文里的说明段 `.sy-who` | 头部说明 `#sy-who`（移到头里）+ 头部关闭 `#sy-x` | 一个动作一个表达位 |
| 掩码 `#mask` | 脚部「关闭」（`#mask-close2`） | 头部关闭 `#mask-close`、脚「两侧都清空 / 应用」 | 同上 |
| 新建文件夹 `#namebox` | 脚部「取消」（`#name-cancel`） | 头部关闭 `#name-x`、脚「创建」 | 同上 |
| 比较 `#cmp` | 无（本来只有头关闭） | 头关闭 `#cmp-close`；脚不存在，说明放正文末 `.cmp-foot` | 面板没有会改状态的动作，就不给脚 |

## 未收敛（下一版）

1. 同步面板的守护上传从「第二张卡」变成了分区线，但它下面那段说明仍是 12px 两行，宽度靠 `modal-body` 内距撑，没做行宽上限。
2. 比较表的状态色只在亮色下验过；`prefers-color-scheme: dark` 的两档（`#d89614` / `#ff7875`）这一版没进稿侧帧。
3. 新建文件夹只有一个字段，420 定宽显得空；要不要按内容自适应，留到设置左栏分组那一版一起定。
