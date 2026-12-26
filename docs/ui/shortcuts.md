# 键位一览（单源台账）

这份文档是 Portio 所有键盘动作的**唯一清单**，每行都写明「对象 → 出处（文件:行号）→ 界面上有没有写出来」。
用途有两个：一是将来在「设置 · 关于」里做键位一览页时直接取这份数据，二是查「哪些键用户根本看不到」。

规矩：只从代码读，不凭记忆。改键位先改这里再改代码；`ui/main.js` 的全局 `keydown` 是唯一入口（7473 行起），
局部键（面板内）列在各自 modal 的 `addEventListener` 上。

## 全局（窗口级，任何时候都生效）

| 动作 | 键位 | 界面上的入口与选择器 | 出处 | 界面有没有写 |
| --- | --- | --- | --- | --- |
| 新建连接 | `Ctrl N` | `#btn-new`（title「新建连接（Ctrl+N）」） | main.js:7476 | 顶栏 tooltip + 会话面板脚注（index.html:659） |
| 会话面板 | `Ctrl P` | `#btn-sessions`（title 含「Ctrl+P」） | main.js:7481 | 顶栏 tooltip |
| 传输队列 | `Ctrl J` | `#d-queue`（title「传输队列（Ctrl+J）」） | main.js:7486 | 抽屉工具行 tooltip |
| 分屏 / 退分屏 | `Ctrl \` | `#btn-split`（title「分屏：两台会话并排（Ctrl+\）」） | main.js:7491 | 顶栏 tooltip |
| 设置 | `Ctrl ,` | `#menu-settings`（`.kbd`「Ctrl ,」） | main.js:7495 | 菜单行尾 |
| 查找 | `Ctrl F` | `#tml-find`（`.kbd`「Ctrl F」） | main.js:7499 | 终端 ⋯ 菜单行尾 |
| 命令历史 | `Ctrl R` / `Ctrl H` | `#tml-history`（`.kbd`「Ctrl R / H」）+ `#hist-title`（`.kbd`「Ctrl R / H」） | main.js:7504 | 菜单行尾与面板标题都写全 |
| 文件面板 | `Ctrl K` | `#btn-files`（title「文件面板 · Ctrl+K」） | main.js:7508 | 顶栏 tooltip |
| 命令栏 | `Ctrl Shift K` | `#btn-cmdbar`（title 含「Ctrl+Shift+K」） | main.js:7513 | 顶栏 tooltip |
| 撰写窗格 | `Ctrl Shift E` | `#tml-compose`（`.kbd`「Ctrl Shift E」） | main.js:7517 | 终端 ⋯ 菜单行尾 |
| 触发规则 | `Ctrl Shift R` | `#tml-rules`（`.kbd`「Ctrl Shift R」） | main.js:7521 | 菜单行尾 |
| 编辑路径 | `Ctrl L` | `#crumb-row`（title「点空白处或 Ctrl+L 直接输路径」） | main.js:7525 | 面包屑 tooltip |
| 单栏 ⇄ 并排双栏 | `Ctrl Shift D` | `#d-pane`（`.kbd`「Ctrl Shift D」）、设置行 `#s-fmpane` 下 `.fp-note` | main.js:7531 | 抽屉菜单行尾 + 设置行注释（Alpha6 收口补 4 补的） |

## 文件抽屉内（`#drawer` 打开时）

| 动作 | 键位 | 界面上的入口与选择器 | 出处 | 界面有没有写 |
| --- | --- | --- | --- | --- |
| 粘贴路径（本机/远端都走同一套规则） | `Ctrl V` | `#dmenu` 脚注 `.menu-note` | main.js:7536 | 抽屉「更多」脚注（收口补 8） |
| 全选当前栏（只选文件，跳过目录） | `Ctrl A` | `#dmenu` 脚注 `.menu-note` | main.js:7540 | 抽屉「更多」脚注（收口补 8） |
| 新建文件夹 | `Ctrl Shift N` | `#ft-mkdir`（title「新建文件夹（Ctrl+Shift+N）」） | main.js:7554 | 工具行 tooltip |
| 按文件名筛选（仅当前层） | `Ctrl Shift F` | `#ft-find`（title「按文件名筛选（Ctrl+Shift+F）」）、`#ff-close`（title「关闭筛选（Esc）」） | main.js（`#ft-find` 绑定） | 工具行 tooltip（键位页已贴满，未再增一行，见文末说明） |
| 改名 | `F2` | 右键菜单 / `#dmenu` 脚注 | main.js:7557 | 抽屉「更多」脚注（收口补 8） |
| 删除 | `Delete` | 右键菜单 / 列表头 / `#dmenu` 脚注 | main.js:7560 | 抽屉「更多」脚注（收口补 8） |
| 刷新 | `F5` | 列表头刷新钮 / `#dmenu` 脚注 | main.js:7563 | 抽屉「更多」脚注（收口补 8） |
| 右键菜单 | `ContextMenu` / `Shift F10` | 行本身 | main.js:7566 | 无需写出（系统惯例） |

## 面板内（打开某个面板后局部生效）

| 动作 | 键位 | 面板 | 出处 |
| --- | --- | --- | --- |
| 关闭 查找 / 掩码 / 比较 / 权限 / 编辑器 | `Esc` | 各 modal | main.js:6814 / 6846 / 6847 / 6939 / 6988 |
| 查找：下一个 / 上一个 | `Enter` / `Shift Enter` | `#find` | main.js:6813 |
| 掩码 / 权限：应用 | `Enter` | `#mask` / `#perm` | main.js:6832 / 6938 |
| 编辑器：保存 | `Ctrl S` | `#editor`（页脚 `#edit-hint` 有写） | main.js:6987 |
| 会话面板：上下选、Enter 打开 | `↑` `↓` `Enter` `Esc` | `#palette` | main.js:7041-7044 |
| 命令历史：上下选、Enter 发送 | `↑` `↓` `Enter` `Esc` | `#history` | main.js:7054-7057 |
| 撰写窗格：发送 / 关 | `Ctrl Enter` / `Esc` | `#compose` | main.js:1847-1848 |
| 命令栏输入：发送 | `Enter` | `#cmdrun` | main.js:7170 |

## 不对称清单（键存在但界面上找不到）——下一版要做的事

1. ~~`Ctrl Shift R`（触发规则）：行尾没 `.kbd`~~ —— **已补**（收口补 7）。
2. ~~`Ctrl H`（命令历史同义键）：菜单只写 `Ctrl R`~~ —— **已补**，菜单与面板标题都写 `Ctrl R / H`（收口补 7）。
3. ~~文件抽屉 `Ctrl V` / `Ctrl A`：两个都是高频动作，任何一处都没写~~ —— **已补**（收口补 8）：抽屉「更多」末尾加一行脚注。
4. ~~`F2` / `Delete` / `F5`：只在右键菜单里能猜到，键位从未写出来~~ —— **已补**（收口补 8），与 3 同一行脚注。

**已落地**：设置左栏新增「键位」一页（`#setnav-keys` → `#setpane-keys`），把下面三张表按「全局 / 文件抽屉里 / 面板里」
两列密排列出来，共 27 条；e2e 断言项数、分组题头与几处键位文本。

**1.5.4 增补**：新增 `Ctrl Shift B`（把当前这台会话加入 / 退出同步键入）。键位页已按可用高度排满，这一条不再加行，
出处放在两处可见位置：标签右键菜单里那一项的右端直接写 `Ctrl Shift B`，顶栏「同步 N 台」按钮的 tooltip 同样带这个键。
行为判据见 `docs/design-spec.md` §16 第 3、4 条。
**1.5.3 增补**：文件抽屉新增 `Ctrl Shift F`（按文件名筛选，仅当前层）。该页当前版式已按可用高度排满
（27 条的排布是删两行才装下的），再增一行会引出滚动，因此这一条只写进 `#ft-find` 的 tooltip 与 `#ff-close` 的 Esc 提示；
键位页条数维持 27，e2e 断言不变。

**结论**：全局 13 个键、抽屉 8 个动作里的 7 个（`Ctrl V` / `Ctrl A` / `F2` / `Delete` / `F5` / `Ctrl Shift N` / `Ctrl Shift F`）、面板里的键都有可见出处。抽屉那几个键盘动作太密，行尾写不下，统一收进「更多」菜单底部一行 12px 脚注（`.menu-note`，只读不可点，e2e 断言五个键序与字号）；影响面只到「看得见」，没动任何快捷键行为。
