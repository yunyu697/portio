# 对稿账 · HIG 壳层（1.4.6 皮肤切换第一刀）

口径：**对象 → 选择器 → 稿值 → 机值**。稿值是 Apple macOS 27 kit 的节点读数（登记与出处见
`docs/ui/hig-skin.md`）或稿 `design/portio-hig.html` 里的同值注释；机值是**真安装版**（NSIS 包装出来的
`portio-app.exe`）跑起来后用 CDP 读 `getBoundingClientRect()` / `getComputedStyle()` 得到的数，不是从 CSS 猜的。

机值采集：2026-12-21，构建 `Portio_1.4.6-Alpha1_x64-setup.exe`（皮肤 `hig`，`ui/skins/ant.css` 已删）。
弹窗层那八行（宽度 416/420/460/520/560/620/720）是 2026-12-22 用 `Portio_1.4.7-Alpha2_x64-setup.exe` 的
真窗口读的 `getBoundingClientRect().width`，与 `hig.spec.json` 的 `modalW…modalMask` 逐档一致。

| 对象 | 选择器 | 稿值（出处） | 机值 | 判据 |
| --- | --- | --- | --- | --- |
| 顶栏 | `.bar` | 高 52（kit `Toolbar Style=Default`） | 高 **52**，内距 `0 12 0 20`，底 `--bg-layout` + 1px `--border-2` | 一致 |
| 窗口三钮 | `.lights` / `.bar .lights .icon-btn` | 68×14、间距 9、三颗 12 圆点（kit `Window Controls`） | 组宽 68、间距 9、每颗 **12×12 / r 50%**；顺序 红(关) 黄(最小化) 绿(最大化) | 一致 |
| 标签 | `.tab` | 高 28、r 100（kit `Button` 胶囊） | 高 **28**、`border-radius 100px`、内距 `0 12`、13px | 一致 |
| 选中标签 | `.tab.active` | 主色实底 + 白字（kit `Button` fill #0088ff） | `--primary` #0088ff 底、#fff 字、字重 500 | 一致 |
| 工作区标签组 | `.tabgroup` | 高 28、r 100、虚线边区分「组」 | 高 **28**、`100px`、虚线 `--border-2` | 一致 |
| 顶栏图标钮 | `.bar .icon-btn` | 36×36（kit `Toolbar > Button`） | **36×36**、r 6（窗口三钮另按上表 12 圆点） | 一致 |
| 顶栏文字钮 | `.bar .btn` | 高 28、内距 10、13px | 高 **28**、内距 `0 10`、13px、r 6 | 一致 |
| 门厅字段 | `.input-group` | 整条读作一个字段，高 36、r 6 | 高 **36**、r 6；`ssh` 前缀在本字段内、右侧分隔 1px | 一致（kit 无「门厅大字段」，取 `Text Field/Rounded 22` 的外形按 36 放大，已记偏离口径） |
| 门厅主钮 | `#btn-connect` | 高 28、r 100、`#0088ff`（kit `Button`） | 高 **28**、`border-radius 100px`、`rgb(0,136,255)` | 一致 |
| 最近连接行 | `.list li` | 视觉 24 + 命中 32（kit `List Item` 24；命中区记偏离） | 高 **32**（命中层吃满），高亮带 `::before` **24**（上下各 4）；`hig.spec.json` 注册 `listBand: 24` | 一致（命中 32 仍偏离 kit 的 24，登记在 `DEVIATIONS.md`） |
| 设置左栏项 | `.set-nav-item` | 22–28 行、r 5、选中走淡主色底、无左条 | 高 **28**、r 5、选中 `color(srgb .04 .52 1 / .26)` + 字色 `--text` 500 | 一致（左条已删） |
| 设置分组头 | `.set-nav-group` | 11/600、`--text-3` | 11px、600、`--text-3` | 一致 |
| 分段控件 | `.seg` / `.seg button` | 轨道 r 5、钮 22–26、钮圆角比轨道小一档（kit `Segmented Control`） | 轨道 r 5、钮 r **4**、轨道高 **32**、钮高 **28**（`ui/skins/hig.css` L693–701；本节 1.4.9-Alpha4 实测更正，旧记「钮 26」已废） | 一致 |
| 主题行 | `.setting-row.theme-row`（`#s-theme` / `#s-theme-q` / `#s-theme-now`） | 稿 `design/portio-shell.html` L487：标签 + `?` 徽标 + 状态位「现在：亮」+ 段器 32/28（同文件 L215–218） | 机 `ui/index.html` L483–486、`ui/skins/hig.css` L1099–1109、`ui/main.js` L6910–6916：`?` 16 圆徽（`--fill` 底 / `--text-3` 字 / 11px）、状态位 12px `--text-3`、段器 `margin-left:auto` 顶右缘 | 一致（稿 `design/render/hig-themerow.png`；机 `docs/shots/portio-light-themesys.png`。判据：`#s-theme` 右缘 == `#s-font` 右缘，e2e `themesys` 组量） |
| 弹窗 | `.modal` | r 10（kit `Sheet/True`） | `border-radius 10px` | 一致 |
| 菜单项 | `.menu button` | 行 24、r 5（kit `Menu > Item`） | 高 **24**、r 5、13px | 一致 |
| 终端卡 | `.term-holder` | r 10、四边 12 留白（kit `Sheet/True` 的卡形；终端画布本身 kit 未覆盖） | `margin 12`、`border-radius 10px`、卡内 `10 12`、1px `--border-2`；卡底随主题（明 `#fff` / 暗 `#161616`，比画布 `#1e1e1e` 再低一档） | 一致（画布配色按偏离登记） |
| 终端焦点 | `.view.active .term-holder` | 焦点环走卡外沿、3px、主色 14% 透明（kit 焦点环口径） | `box-shadow: 0 0 0 3px var(--primary-bg)` + 边框转 `--primary` | 一致（原为卡顶 2px 内条，已废） |
| 站点子页 | `.site-tabs` / `.site-tab` | 二选一用分段控件（轨道 32 / 钮 28、选中容器色 + 1px 阴影，kit `Segmented Control`） | 轨道 **32**（padding 2）、钮 **28**、r 5/4、选中 `--bg-container` + `0 1px 2px rgba(0,0,0,.06)` | 一致（原为下划线页签） |
| 比较表 | `.cmp-row` / `.cmp-tag` | 表格行 32，状态用文字色，不画侧条（kit 列表不挂色条） | 行 32、无 border-left、状态色走 `--primary-ink` / `--warning` / `--error` | 一致（机侧图 `portio-light-cmp.png` / `portio-dark-cmp.png`） |
| 行内动作 | `.cmp-act` / `.q-act` / `.q-capbtn` | 24 高、无框、悬停铺一层淡底（kit 行内次级动作） | 高 24、`border:0`、hover `--fill`；单条上限的当前档用淡主色底 | 一致（原为描边小方钮） |
| 抽屉页签 | `.p-tabs` | 二选一用分段控件（轨道 32 / 钮 28） | 轨道 32、钮 28、选中容器色 + 1px 阴影 | 一致（机侧图 `portio-light-drawertabs.png` / `portio-dark-drawertabs.png`） |
| 命令库左栏 | `.lib-group.on` | 侧栏选中 = 淡主色底 + 主色字（kit `Sidebar > Selected`） | `--primary-bg` 底、名字转 `--primary-ink` 500 | 一致（机侧图 `portio-light-cmds.png` / `portio-dark-cmds.png`） |
| 皮肤注册值 | `ui/skins/hig.spec.json` | 每个几何档位只登记一次，CSS 与 e2e 都从它取数 | `scripts/skin_spec_check.py` 复核 24 项（4 个令牌 + 20 个选择器）全部一致 | 一致（e2e 已无几何字面量） |

### 稿侧帧（同一份稿，`?theme=dark` 换令牌）

| 帧 | 文件 | 规格 |
| --- | --- | --- |
| 明色 · 壳层 | `design/render/hig-shell.png` | 2360×1484（1180×742 @2x）、96,152 B |
| 暗色 · 壳层 | `design/render/hig-shell-dark.png` | 2360×1484（1180×742 @2x）、96,594 B |
| 明色 · 面板层 | `design/render/hig-panels.png` | 2480×4820（1240×2410 @2x，三帧叠排）、434,858 B |
| 暗色 · 面板层 | `design/render/hig-panels-dark.png` | 2480×4820（1240×2410 @2x，三帧叠排）、448,795 B |
| 明色 · 面板层第二批（会话 / 命令库） | `design/render/hig-panels2a.png` | 2480×3288（1240×1644 @2x，两帧叠排）、248,304 B |
| 明色 · 面板层第二批（队列 / 弹窗） | `design/render/hig-panels2b.png` | 2480×3288（1240×1644 @2x，两帧叠排）、241,754 B |
| 明色 · 设置 › 外观（主题行） | `design/render/hig-themerow.png` | 1238×610、43,073 B（`portio-shell.html` 帧 **F** 的设置抽屉 @2x；裁框 568,6521,1806,7131 登记在 `design/render/frames.json`，重出用 `python scripts/render_design.py --entry hig-themerow.png`，门禁 A55 按登记复现并核尺寸） |
| 暗色 · 面板层第二批（会话 / 命令库） | `design/render/hig-panels2a-dark.png` | 2480×3288、254,042 B |
| 暗色 · 面板层第二批（队列 / 弹窗） | `design/render/hig-panels2b-dark.png` | 2480×3288、258,509 B |
| 明色 · 弹窗层（补全连接 / 改名 / 新建文件夹） | `design/render/hig-modals1.png` | 2456×4884（1228×2442 @2x，三帧叠排）、376,176 B |
| 明色 · 弹窗层（同步 / 权限 / 编辑器） | `design/render/hig-modals2.png` | 2456×4884（1228×2442 @2x，三帧叠排）、403,874 B |
| 暗色 · 弹窗层（补全连接 / 改名 / 新建文件夹） | `design/render/hig-modals1-dark.png` | 2456×4884、380,046 B |
| 暗色 · 弹窗层（同步 / 权限 / 编辑器） | `design/render/hig-modals2-dark.png` | 2456×4884、418,033 B |
| 明色 · 弹窗层（掩码 / 同机满 40 对 / 别名满 40 条） | `design/render/hig-modals3.png` | 2456×2442（1228×2442 @2x，三帧叠排）、379,402 B |
| 暗色 · 弹窗层（掩码 / 同机满 40 对 / 别名满 40 条） | `design/render/hig-modals3-dark.png` | 2456×2442、392,345 B |
| 明色 · 弹窗层互动态（焦点 / 扫描中） | `design/render/hig-modals4.png` | 2456×1644（1228×1644 @2x，两帧叠排）、230,454 B |
| 暗色 · 弹窗层互动态（焦点 / 扫描中） | `design/render/hig-modals4-dark.png` | 2456×1644、236,933 B |
| 明色 · 弹窗层（删除确认） | `design/render/hig-modals5.png` | 2456×1692（1228×846 @2x，单帧）、80,362 B |
| 暗色 · 弹窗层（删除确认） | `design/render/hig-modals5-dark.png` | 2456×1692、82,081 B |

第二批四帧出自 `design/portio-panels2-hig.html`（会话面板 / 命令库 / 队列侧栏 / 确认弹窗，各 1180×742），
四帧叠一张 @2x 会到 6480 px 高、超过看图上限，所以用 `?part=1|2` 拆成两张图，明暗各两张。
还没进注册表的行高（`.lib-group` 30、`.lib-cmd` 38、`.q-row` 40）在稿里标 `[代码]` 并带行号，只当现状、不当判据。

弹窗层十帧出自 `design/portio-modals-hig.html`（十二屏各 1180×742：补全连接 `.modal` 416 / 改名与新建文件夹
`.modal-name` 420 / 同步 `.modal-sync` 620 / 权限 `.modal-perm` 460 / 编辑器 `.modal-editor` 720 /
掩码 `.modal-mask` 560 / 同机满 40 对与别名满 40 条 `.modal` 416 / 删除确认 `.modal` 416；另两屏互动态：焦点态
`.modal` 416、扫描中 `.modal-sync` 620），
用 `?part=1|2|3|4|5` 拆图（第四张是两屏互动态、第五张是删除确认单帧）、`?theme=dark` 换令牌。骨架一律头 57（kit header 56 + 1px 线）、
脚 53（52 + 1px 线）、体 `16 24` 且只有体滚动；DOM 结构照 `ui/index.html` 现行节点（`#ask` / `#namebox` / `#syncbox` /
`#perm` / `#edit` / `#mask` / `#twinpick` / `#aliaspick` / `#confirm`）摆，宽度取 `hig.spec.json` 的 `modalW…modalMask` 注册值
（2026-12-22 起入注册表，`skin_spec_check.py` 逐档核，稿里不再标「暂无注册值」）。

面板层三帧出自 `design/portio-panels-hig.html`（文件抽屉 / 设置 / 比较目录，各 1180×742），
token 与壳层稿逐条同值，多出来的是面板规则；每条规则后面都标了出处（`[kit]` 节点名 / `[注册]` spec 值 / `[偏离]` 登记项）。

暗色不是另画一版：`design/portio-hig.html` 里加了一段 `html[data-theme="dark"]` 令牌覆盖，取值逐条对上
`ui/skins/hig.css` 的 `:root[data-theme="dark"]`——`--text` 92/62/26%、`--border-2` 9%、`--fill` 7%、
`--border` 16%、`--primary #0a84ff`、`--bg-layout #1e1e1e`、`--bg-container #252525`、`--bg-spot` 6%、
`--term-bg #161616`、`--shadow` 45%。明色帧重出后与原图逐字节一致（哈希相同），说明这次只加了暗色、没动明色。

### 图证对应（本版构建）

| 本版改动 | 机侧图 | 状态 |
| --- | --- | --- |
| 行内动作去框（队列暂停 / 继续 / 单条上限 / 跟随） | `portio-light-qresume.png` / `portio-dark-qresume.png` | 有图 |
| 比较表去侧色条 | `portio-light-cmp.png` / `portio-dark-cmp.png` | 有图（场景 `cmp` 已写回 `shots.py`，八种状态各一行） |
| 抽屉「会话 / 转发」改分段 | `portio-light-drawertabs.png` / `portio-dark-drawertabs.png` | 有图（场景 `drawertabs`，停在「转发」页看得出选中态） |
| 命令库左栏选中改淡主色 | `portio-light-cmds.png` / `portio-dark-cmds.png` | 有图（场景 `cmds`，演示库只活在内存、一个字节不落盘） |
| 弹窗层六屏进帧（补全连接 / 改名 / 新建文件夹 / 同步 / 权限 / 编辑器） | `portio-light-modal{ask,name,new,sync,perm,edit}.png` / 同各 `-dark` | 有图（场景 `modal*`：字段、计划列表都是摆出来的形态，不连真机；同步那屏用 `paintSyPlan` 摆计划，跟真扫描同一套渲染） |
| 弹窗层另三屏进帧（掩码 / 同机满 40 对 / 别名满 40 条） | `portio-{light,dark}-{mask,twinpick,aliaspick}.png` | 有图（掩码那屏把值塞进 `msk` 再走 `openMask`，摘要与「按哪台记」由 `mkSum` 自己算；两个「挑谁退场」用 `twinOffPickOpen` / `aliasPickOpen` 真建候选行，`localStorage` 与 `aliasMap` 拍完还原） |
| 弹窗层互动态（焦点 / 扫描中） | `portio-{light,dark}-{modalaskfocus,modalsyncscan}.png` | 有图（焦点那场走 `shot(keep_focus=True)`，不再 blur，`.field input:focus` 的主色边框 + 2px 淡主色外圈就是码里的值；扫描中那场真调 `sySetBusy(true)` 锁住方向与路径、摘要写「扫描中…」，收尾 `sySetBusy(false)` 解锁；两条都有 e2e 断言兜底：聚焦后读 computedStyle 的 `border-color`/`box-shadow`，`sySetBusy(true)` 后读四处 `disabled`） |
| 弹窗层删除确认 | `portio-light-confirm.png` / `portio-dark-confirm.png` | 有图（场景 `confirm` 走真的 `askConfirm`：标题、正文、默认那句「不进回收站」都由码写，只给空回调，拍完 `closeConfirm` 收回；主钮 `.btn-danger-strong` 实底 danger、白字、圆角仍 6，不跟主色胶囊） |

三个场景都是造数据摆形态（比较行、演示命令库），拍完在 `close_scene` 里把弹窗与函数还原——
它们说明「组件长什么样」，不代表「我真比过一棵树 / 真的加过这些命令」。

## 未对齐（第三刀排队，不写「已完成」）

1. **命中层已落地**：`.list li` 行盒仍 32（命中区不变），高亮带改由 `::before` 铺 24，
   垂直内缩 `calc((100% - 24px) / 2)` 按行高自适应（紧凑 28 → 2、宽松 38 → 7）。
   文件面板选中/拖出源同步改带子着色；主机名录（44 双行只读）显式关掉。带子值与内缩值都由 `skin_spec_check.py` 盯着。
2. **面板行**：已进档——`.p-item` / `.q-row` 32、`.chip` 26、`.cmdbar` 40、`.site-tab` 改分段 28（轨道 32），
   注册值见 `ui/skins/hig.spec.json`。面板内部间距（2026-12-21 补）：块级间距已全部归 4px 刻度
   （`.list-head` 24、`.field`/`.set-note`/`.set-nav-group`/`.site-tabs` 16、`.brandline` 20、`.gate .muted` 24…），
   18 项由 `skin_spec_check.py` 的 `spacingScale` 看住；行内光学内距（按钮 14/18、字段 11、徽标 5、灯组 9）
   登记在 `docs/DEVIATIONS.md`，不进那道门禁。分区方式仍是「分区线 + 分组带名」，不分卡片。
   会话面板的「会话 / 转发」不再被 flex 列拉满（`align-self: flex-start`，注册 `segTabsAlign`）。
3. **表格行**：kit 20 vs 项目 28，已登记 `docs/DEVIATIONS.md`（2026-12-21 行），比较表 / 核对记录 / 队列共用 28。
4. **暗色映射**：壳层、面板层第一批与第二批都有稿侧暗色帧（`hig-shell-dark.png` / `hig-panels-dark.png` /
   `hig-panels2a-dark.png` / `hig-panels2b-dark.png`），暗色这一层不再只有令牌推导。
   面板层帧覆盖文件抽屉、设置、比较目录（第一批）与会话面板、命令库、队列侧栏、确认弹窗（第二批）；抽屉的远端/本机段、
   选中带 24、设置左栏分组导航与分区带、比较表五列与状态字色、会话面板分段与行尾浮层、命令库左组栏选中、
   队列行的 2px 进度条与四色状态、弹窗的头 57 / 脚 53 都在帧里。
   仍未进帧的是确认弹窗的其它变体（补全连接信息 / 改名 / 新建文件夹 / 同步 / 权限 / 编辑器）——它们的暗色按令牌推导，
   这一部分本表不算「已对稿」。
   （2026-12-22 补：这六屏已进帧，见上表 `hig-modals1/2` 与 `-dark` 四行；对象 → 稿值一栏逐屏对到
   `#ask` 416 / `#namebox` 420 / `#syncbox` 620 / `#perm` 460 / `#edit` 720，暗色帧同源出图，不再只是令牌推导。
   同一天补了机侧原图：`shots.py` 新增 `modalask` / `modalname` / `modalnew` / `modalsync` / `modalperm` / `modaledit`
   六场，明暗共 12 张（`docs/shots/portio-{light,dark}-modal*.png`），六屏因此从「有稿」变成「成对」。
   另一批三屏（掩码 `.modal-mask` 560 / 同机满 40 对 `.modal` 416 / 别名满 40 条 `.modal` 416）同日补进 `?part=3`
   稿帧与机侧原图，弹窗层九屏至此全部成对；掩码帧按「没连会话」的真实状态摆（`mask-who` 空、
   `mask-scope` 走通用那条那句），机侧读到的正是同一句。）
5. **第二批帧顺手抓到的两处代码口径问题 —— 1.4.7-Alpha1 已落，帧与实现现已同值**：
   - `.p-tabs button.on` 的选中态是「面板底色 + 一层 .06 阴影」，而面板底色就是 surface，两态差一层几乎看不见的
     阴影，明暗都看不出边界 → 已补 `box-shadow: 0 0 0 1px var(--border)`，e2e 读 computedStyle 断言这圈描边。
   - `.q-row` 旧值 32（`hig.css` L1553）装不下两行字：名 14×1.25 + 副 12×1.25 + gap 1 + padding-bottom 4 = 37.5，
     注释自己写的 36 也不够 → 已注册 `qRow = 40`、`.q-main` 副行下留 4→6，e2e 断言行高 = 40 且内容不溢出。
   - 队列脚注五行说明文 → 侧栏脚收成 36 字一句，细则进设置「传输」页新增的「队列与限速」段。
  机侧同值证据（只认两张原图，不拼板）：稿 `hig-panels2b.png` 的队列侧栏帧 ↔ `docs/shots/portio-light-qresume.png`
  （行 40、脚注一句）；稿 `hig-panels2a.png` 的会话面板帧 ↔ `docs/shots/portio-light-palette.png`（分段选中带 1px 描边）；
  新增「队列与限速」段没有独立场景时补了 `portio-light-qlimit.png` / `portio-dark-qlimit.png`（设置 · 传输中段）。

## 分屏比例（1.4.8-Alpha1）

对稿先认对象，再取数——三处对象各自由哪一行定死：

| 对象 | 选择器 | 出处 | 稿值 | 机值 |
| --- | --- | --- | --- | --- |
| 把手宽度 | `#pane-grip` / `.grip` | 稿 `design/portio-shell.html` L80、机 `hig.css` `.pane-grip` | `flex:0 0 9px` | 9（`skin_spec_check` 项 `paneGrip`） |
| 比例线 | `.grip::after` / `.pane-grip::after` | 稿 L81、机 `hig.css` `::after` | 1px `var(--border-2)`、`inset:12px auto 12px 4px` | 同值（线不在右栏的 `border-left` 上） |
| 两栏比例 | `.pane.ratio-a` / `.view.pane-a` | 稿 L82、机 `hig.css` `.views.split{--pane-a}` | 62%（`calc(62% - 4.5px)`，减的正是 9/2） | `62.00%`（CDP 读 `grid`），`a=727 / b=444` |

- 夹取与默认档不在稿里（稿只画终态）：25–75 / 均分 50 / 左宽 60 / 右宽 40 由 `hig.spec.json` 的 `paneMin 25`
  与 `main.js` 的 `SPLIT_DEFS` 定，e2e 按 `SK.get()` 读这两个值断言，**不在这里抄死数字**。
- 成对证据（只认两张原图）：稿 `docs/shots/hig-splitpane-light.png` ↔ 机 `docs/shots/portio-light-splitpane.png`；
  暗色同理 `hig-splitpane-dark.png` ↔ `portio-dark-splitpane.png`，四张同 2360×1380。

## 工作区减重（1.4.8-Alpha2）

按 `docs/ui/plan-ui-weight.md` B 档。同一屏只看这三个对象就够了：

| 对象 | 选择器 | 出处 | 稿值 | 机值 |
| --- | --- | --- | --- | --- |
| 顶栏一条 | `.bar` | 稿 `design/portio-shell.html` L39、机 `hig.css` L117 + `--bar-h` L63 | 44（不画下边线） | 44（`bar` 注册值） |
| 终端那层没有盒子 | `.term-holder` | 稿 `.term` 内衬 L86、机 `hig.css` `.term-holder` | 内衬 6/10，无 margin / 无边 / 无圆角 | `border 0`、`margin 0`、`padding 6px 10px`（`termPadY/termPadX/termBorder`） |
| 命令栏是浮条 | `.cmdbar` | 稿 L62、机 `hig.css` `.cmdbar` | `position:absolute`、36、只用阴影 | 同值；展开前后 `.term-holder` 高度不变 |

推得的两条读数（不是抄的，是算的）：第一行字 y = 44 + 6 = **50**（此前 52+12+10+1 = 75）；
文件面板 `--drawer-w` **320**（双栏 640），挤压态 `#views` 让出的正是这个值。

成对证据：稿 `docs/shots/hig-workspace-{light,dark}.png` ↔ 机 `docs/shots/portio-{light,dark}-workspace.png`。

## Windows 标题栏三钮（1.4.8-Alpha3 / 1.4.8-Alpha4）

同一屏只看这八个对象。平台在首帧前由 `ui/index.html` 里一行脚本判成 `:root[data-os]`，
macOS 支（左上角三圆点）与 Windows 支（右上角三细线钮）共用同一份 DOM，靠 CSS 分支与 `order` 摆位。

| 对象 | 选择器 | 出处 | 稿值 | 机值 |
| --- | --- | --- | --- | --- |
| 三钮整组 | `:root[data-os="windows"] .lights` / 稿 `.win` | 机 `hig.css` 窗口三钮段（`order:10`、顶栏右内距归 0）、稿 L61 | 贴窗口右上角，右边缘与窗口边齐平 | `lights.right = clientWidth = 1180`；`xs = 1042 / 1088 / 1134` |
| 命中区 | `#btn-min` `#btn-max` `#btn-close` | 机 `hig.css` `--win-btn` / `--win-btn-h`、注册 `winBtn 46 / winBtnH 44` | 46×44 | 46×44 ×3（A53 实测） |
| 常态底色 | `.lights #btn-*` | 机 `hig.css`；alpha4 要求「与标题栏同色」 | 透明（继承标题栏底色） | `rgba(0, 0, 0, 0)` ×3，取色与 `.bar` 同值（浅 `#ececec` / 深 `#1e1e1e`） |
| 常态字形 | `.lights .icon-btn` → `svg` | 机 `hig.css`；alpha4 由 `--text` 降为 `--text-2` | `--text-2`（与顶栏其它图标同级） | `--text-2` 算后色 ×3 一致 |
| 字形 | `.lights .i-win`（`svg`） | 机 `index.html` 三枚 SVG、`hig.css` `--win-icon` | 10×10、1px 细线、常显、`crispEdges` | `10px / 10px / 1px`；`shape-rendering: crispedges`；macOS 圆点 `display:none` |
| 顺序与换字形 | `order` + `#btn-max .i-restore` | 机 `hig.css`；状态来自 Rust `window_state` → `:root[data-win]` | 左起 最小化 → 最大化 → 关闭；最大化时换成两枚叠角方块 | x 递增；`.i-restore` 的 `display:block` 规则在表（`restoreRule=True`） |
| 最小化/最大化悬停 | `#btn-min:hover` `#btn-max:hover` | 机 `hig.css`、稿 `.win .icon-btn:hover` | 铺 `--fill`、字形提回 `--text`（Windows 正常行为） | 规则在表；A53 只断常态底色，不动悬停 |
| 关闭钮悬停 | `#btn-close:hover` | 机 `hig.css`、稿 `.win .win-close:hover` | 整块 `#c42b1c`、字形转白 | 规则值 `rgb(196, 43, 28)` |

稿侧这一版同时修了一处旧偏差：稿的 `.cmdbar` 原来 `inset: 0 0 auto 0` 钉在帧顶，
把整条标题栏盖住了（渲染出来只看得到命令栏条），现在跟机侧一样落在 `top: 44`。
alpha4 又删掉稿里一条遗留的 `.win .icon-btn { width:30px; height:28px }` 覆盖——它把稿侧三钮压成 30×28，
与机侧 46×44 对不上。

成对证据（只认两张原图）：稿 `docs/shots/hig-workspace-{light,dark}.png` ↔
机 `docs/shots/portio-{light,dark}-workspace.png`，四张同 2360×1380；分屏另见 `hig-splitpane-*` ↔ `portio-*-splitpane.png`。

## 更新条（1.4.9-Alpha2）

「有新版可用 / 正在下载 / 已就绪」不再是红色错误条的一条临时提示，而是标题栏下面的一条常驻条：
面板底色、一条下边线、主色淡层图标，进度贴在下沿。同一屏只看这六个对象。

| 对象 | 选择器 | 出处 | 稿值 | 机值 |
| --- | --- | --- | --- | --- |
| 整条外形 | `.updbar` | 稿 `design/portio-shell.html` L40、机 `hig.css` L457 + 注册 `updbar 44` | 高 44、内距 `0 8 3 12`、面板底色 + 1px 下边线 | 同值（`min-height:44`，A 组实测 44） |
| 图标块 | `.updbar-ico` / 稿 `.ico` | 稿 L42、机 `hig.css` L471 | 22×22、圆角 5、`--primary-bg` 底 + `--primary-ink` 字形、glyph 14 | 同值（`icoW` 22、底面取到 `--primary-bg`） |
| 两行字 | `.updbar-row` / `-title` / `-meta` | 稿 L47–50、机 `hig.css` L485–491 | 标题 13、副行 12 用 `--text-2`、数字 tabular | 同值 |
| 进度条 | `.updbar-track` | 稿 L51、机 `hig.css` L496 + 注册 `updbarTrack 3` | 贴下沿通栏 3px、无圆角、填充 `--primary` | 同值（`trackH` 3、下载态 `fill` 58%） |
| 按钮 | `.updbar-acts .btn` / 稿 `.b1` `.b2` | 稿 L54–55、机 `hig.css` L516 | 22 高、圆角 5、主钮 `--primary` 白字、次钮无底 `--text-2` | 同值（主钮 `actH` 22、`actR` 5px） |
| 失败态 | `.updbar.err` | 稿无此态（只画正常三态）、机 `hig.css` L493 | 整条转 `--error`、主钮文案「重试」 | 见 e2e「更新条（失败）」 |

两条读数是算的，不是抄的：进度条压到 `bottom:0` 之后，文字行的可用高 = 44 − 3 = **41**，
所以标题行不再需要 `padding:7px 0`，`--alert-h` 量的仍是整条 **44**。

成对证据：稿 `docs/shots/hig-updbar.png`（帧 B 加这条，2360×1380）↔ 机 `docs/shots/portio-light-updbar_dl.png`。
另外两张机侧只给状态（`updbar` / `updbar_ready`），稿侧只画了下载态这一帧——三态的差别是文案与进度条，
不是布局，故不另开帧。

## 复现方式

- 机值：装 `Portio_1.4.8-Alpha4_x64-setup.exe` 后跑 `python scripts/shots.py` 出图；几何读数用 CDP
  `Runtime.evaluate` 读 `getBoundingClientRect()`（探针脚本不入仓库，口径见本表每行的选择器）。
- 稿值：`design/portio-hig.html` 每条规则的注释写了 kit 节点名；kit 读数表见 `docs/ui/hig-skin.md` §2。
