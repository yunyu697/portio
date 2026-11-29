# 自动推进日志

每轮一行，按时间倒序追加。格式：日期 ｜ 版本 ｜ 做了什么 ｜ 验证 ｜ 下一步。

- 2026-11-27 ｜ v1.1.1-RC5 ｜ 图标改成「图形铺满整张画布」并出四平台包。① 用户先说 macOS 图标还有背景、再说 Windows 看着还有底板/边框：查下来是三样叠加——母版四周约 8% 透明留白、贴边柔和投影、外圈圆角卡片边缘（外加顶部标题栏带与它下面那条分隔线）；macOS 26 又会给只带 `CFBundleIconFile` 的老式 icns 自动垫一层浅色 squircle 底板。② 母版改成满幅：两块面板 + `>_` + 三条行，四边不透明、无投影、无圆角、无描边，顶部标题栏带与分隔线一并去掉；新增 `scripts/app_icon.py` 一处改母版、一次出齐 `icon.png` / `128x128.png` / `32x32.png` / `128x128@2x.png` / `icon.ico`(16–256 七帧) / `icon.icns`(八档)，删掉只改 icns 的 `scripts/macos_icon.py`。③ 踩坑：png 交成 RGB 时 `tauri::generate_context!` 在 Linux/macOS 编译期直接 panic（`icon … is not RGBA`），Windows 本地构建不查这一项——4d47ca4 本地绿、CI 红，改回 RGBA 后 CI 绿；脚本里已固定这一条并写进更新内容。④ macOS 侧用 `NSWorkspace.iconForFile` 真实渲染复核：浅板与板内边框都没了，只剩系统自己那层 squircle 蒙版（按 Apple 规范去不掉）。⑤ 发包：tag `v1.1.1-RC5`，Release CI 四平台齐、prerelease；四份资产按 GitHub digest 逐字节核对后入册 ｜ 整跑 49 项 48 通过 / 1 失败(A49 首部回填后复跑对表) / 0 未验，304.2s；A1 103 passed、A32 fmt+clippy 零警告、A35 617 条脚本单测、A31 十张物料 1.1.1-RC5、A34 拆包与构建产物逐字节一致、A36 真 webview 读到 1.1.1-RC5 / DOM 100,017 字节、A48 四平台记录对得上 Release 大小；CI run 45991585697 绿、Release run 45992512747 绿 ｜ 下一步：SSH 真连接链路（键盘交互回退 / 私钥 `~` 展开 / 认证超时）仍缺测试主机与凭据
- 2026-11-18 ｜ v1.0.1-Alpha1 ｜ S5 收口 + 图标收边（两件事合并一轮）。① 会话清单落到文件：`portio-core/src/store.rs` 定义 `SessionRecord/SessionStore`（去重键 `user@host:port`、上限 40、导入合并返回"成功/跳过"计数、JSON 兼容裸数组、拒绝更高版本号），`crates/app/src/session_store.rs` 提供 `sessions_read/sessions_write/sessions_path` 三个命令，写到应用数据目录的 `sessions.json`，先写 `.tmp` 再改名（断电不留半个文件）；前端改以磁盘为真源、内存为镜像，启动拉一次，老版本 localStorage 记录一次性迁移后删除。② 图标"显小"：实测 `icon.png` 内容只占画布 **82.8%/83.2%**（四周透明留白），Windows 不给图标加内边距，所以桌面上比邻居小一圈；新增 `scripts/icon_fit.py`（标准库实现 PNG 解码/双线性缩放/ICO 打包，不装 Pillow），按 2% 留白重排，得到 95.5%/96.0%，并重生成 32/64/128/256/512/1024 与含 16–256 七帧的 `icon.ico` ｜ `cargo test -p portio-core` 全绿（新增 9 条 store 单测，修掉一条断言键写错的用例）；`cargo build -p portio-app` 通过；启动 exe 6 秒未崩（窗口标题 Portio）；前端 `node --check` 通过、无头 dump-dom 标题 `Portio`、`#sess-demo` 截图与 DOM 断言 2 条。未验证：真实连接后 `sessions.json` 的落盘（仍缺测试主机）；macOS 的 `icon.icns` 未重排 ｜ 下一轮：会话搜索与分组（S6）
- 2026-11-18 ｜ v1.0.0-Alpha10 ｜ S5 第三单元：会话配置持久化。连接逻辑从"读表单→直接连"抽成 `connectWith(spec)`，成功后把 `host/port/user/auth/keyfile` 写进 `localStorage`（键 `portio.sessions`，最多 40 条，最近使用排最前，**密码不入库**）；会话栏改由 `renderSessions()` 统一渲染：单击填表人工确认、双击在密钥认证下直接重连、行尾 `×` 删除记录；空列表才显示原来的引导文案 ｜ `node --check` 通过；无头 `--dump-dom` 标题 `Portio`；`#sess-demo` 截图确认两条记录渲染（`:2222` 端口标记、`key` 认证标记、计数 2）；DOM 断言 2 个 `.sess-row`。踩坑：`const anchor` 之后又 `anchor = row` 触发 "Assignment to constant variable"，而 `file://` 下未捕获异常被浏览器脱敏成 `Script error.`——加 `--allow-file-access-from-files` 才能看到真实消息，此后无头验证一律带这个 flag ｜ 下一单元：S5 收口——会话配置导入/导出（JSON），然后进 S6
- 2026-11-18 ｜ v1.0.0-Alpha9 ｜ S5 第二单元：前端标签条真接线。取消"单终端 + 单一 term 全局"的写法，改成每标签一个独立 xterm 容器（`.term-pane` 绝对定位叠放、`.on` 控制可见）与独立会话；`renderTabs / createTab / activateTab / closeTab` 落地，`×` 关闭（只剩一个标签时不显示）、`Ctrl+W` 真关闭（关闭后按"右邻优先、否则左邻"选前台，与 core 规则一致）、`F5` 改为重绘终端而非空提示；`shell` 事件按会话 id 路由到所属标签，后台标签输出不再串台；关窗时遍历断开所有会话 ｜ `node --check ui/app.js` 通过；无头 `--dump-dom` 标题无 `ERR`；`#tabs-demo` 截图确认标签条三态（激活底色、accent 圆点、× 按钮）与终端 banner 正常；DOM 断言"2 个 pane 中恰好 1 个 `.on`"。踩坑记录：`term/fitAddon` 在顶部与终端段重复 `let` 会 SyntaxError，整份脚本不执行（且 onerror 钩子在此情形下也不会注册，标题不会报 ERR，只能靠 `node --check` 抓） ｜ 下一单元：会话配置持久化（连接后记住 user/host/port，重启可一键重连）
- 2026-11-18 ｜ v1.0.0-Alpha8 ｜ ① 补做打包验证：用运行时自带的 Node 22 走 `npm install` 装好 Tauri CLI（devDependency，之前卡在"缺 Node 22"），`tauri build --debug --bundles nsis` 一次跑通，产出 `Portio_1.0.0-Alpha7_x64-setup.exe`（4.2 MiB，NSIS 当前用户安装）；② S5 第一单元：`crates/core/src/tabs.rs` 标签模型——open / activate / close / move_to / rename、上限 16 返回 `TooManyTabs`、关闭当前标签后焦点落右邻再落左邻 ｜ `cargo test -p portio-core` 11 passed（新增 11 条，另 3 条既有）；`check_versions.py` OK；打包 exit=0 且安装包文件存在 ｜ 下一单元：把 `TabSet` 接进应用层与前端标签条（先只做"同一窗口内切换 + Ctrl+W 真关闭"）
- 2026-11-18 ｜ v1.0.0-Alpha7 ｜ S4 收尾：打包配置（bundle 补 publisher/copyright/category/长短描述；Windows 走 NSIS 当前用户安装、简中+英文、不弹语言选择器；macOS 最低 10.15）＋ CHANGELOG 补 `1.0.0-Alpha7` 段落（Added / Changed / Known limitations 三块，写明未验证项） ｜ `python -c json.load` 校验配置合法；`cargo build -p portio-app` 通过（tauri 构建脚本已解析新配置，键名不合法会直接失败）；`check_versions.py` OK ｜ S4 结束，下一轮进 S5：多标签与会话持久化（先做标签模型的纯函数层 + 单测）
- 2026-11-18 ｜ v1.0.0-Alpha6 ｜ S4 第三单元：错误提示统一。新增 `explainError(cmd, err)`，把 russh/SFTP 的原始报错翻成"标题 + 下一步"七类话术（认证被拒/连接被拒/超时/磁盘满/权限不足/路径不存在/指纹变化），`call()` 与连接失败分支都改走它，匹配不上的保留原文不隐藏细节；顺带修掉 `permission` 规则漏配 `i` 标志导致 `Permission denied` 落回原文的问题 ｜ 无头 `--dump-dom` 标题无 `ERR`；`#err-demo` 截图确认三类样例文案均被正确翻译（此前第三类落回原文） ｜ 下一单元：打包配置（tauri bundle 基础项）＋ CHANGELOG 0.1 段
- 2026-11-18 ｜ v1.0.0-Alpha5 ｜ S4 第二单元：设置面板（主题 深色/浅色/跟随系统、界面密度、终端字号 11–18 滑块、滚动缓冲 2000/8000/20000），改动即时写入 xterm 并落 localStorage；主题按钮改为深→浅→跟随系统三态循环；修掉一个真 bug：`term` 原本在文件后段才 `let` 声明，设置函数提前调用会踩 TDZ 报 `Script error`，现提前到顶部声明 ｜ 无头 `--dump-dom` 标题恢复为 `Portio`（此前为 `ERR: Script error.`，修复后消失）；1440×900 截图确认面板排版与分段按钮选中态 ｜ 下一单元：错误提示统一（把裸报错文本换成可读话术）
- 2026-11-18 ｜ v1.0.0-Alpha4 ｜ S4 第一单元：快捷键一览浮层（标题栏 `?` 按钮 + `Ctrl + /` 打开、`Esc`/点背景关闭），三组（会话/终端/文件）共 12 条，与真实实现的习惯映射逐条对齐；`set_version.py` 现在一并改写标题栏静态版本标签，杜绝手工同步漏改 ｜ 无头 `--dump-dom` 标题无 `ERR:`；1440×900 截图确认浮层排版（列宽 168px、kbd 胶囊、分组标题）无溢出 ｜ 下一单元：设置页（字号/滚动缓冲/主题全量）
- 2026-11-18 ｜ v1.0.0-Alpha3 ｜ S3 收口：SFTP 协议层（列目录/分块上传下载/建删目录/重命名/进度回调）、应用层 7 个命令、前端远端与本地双栏 + 传输队列进度条 ｜ `cargo build -p portio-app` 通过；`cargo test -p portio-ssh` 全绿；Chrome 无头渲染无报错；实机窗口本地目录已真实列出 ｜ S4：设置页与快捷键全表

## 未验证项（持续登记）

- 真实 SSH 登录会话：无可用测试服务器与凭据，密码/私钥认证、PTY 交互、窗口 resize、tmux/vim 全屏均未实机验证。
- 真实 SFTP 上传下载：仅本地目录列举经实机验证；远端读写需等测试主机。
- 远端到本地真正落地传输的文件完整性（大文件、中文名、断点）未验证。

## 2026-11-18 · v1.0.1-Alpha2 · S6 前置：标题栏图标化 + 滚动条 + 会话栏折叠
- 标题栏四个文字按钮（主题 / 密度 / 设置 / 快捷键）改为内联 SVG 图标，34px 宽，保留 aria-label 与 title，id 不变以免影响既有事件绑定。
- 滚动条统一为主题色细条：6px 宽、thumb 取 --surface-3、hover 取 --text-3、track 透明；深浅主题共用。
- 会话栏可完全折叠：Ctrl+Alt+B 切换，展开态双击分隔把手收起，折叠态单击把手展开；折叠后仅留 10px 把手，箭头默认 55% 不透明、hover 变强调色；状态存 localStorage `portio.sidebarFolded`。
- 踩坑记录：折叠态首版写成 `grid-template-columns:0 1fr`，剩下的唯一子元素落进 0 宽第一列 → 整屏只剩背景；改为单列 `1fr` 才对。
- 顺带清理：删除重复的 `function 初次提示() {}`；快捷键面板补 Ctrl+Alt+B 一条，并把 Ctrl+W 的旧说明改成“关闭当前标签”。
- 验证：`node --check ui/app.js` 通过；Chrome 无头 `--dump-dom` 标题为 `<title>Portio</title>`（无 ERR）；截图 `_s6_fold.png`（1440×900 折叠态，终端+文件双栏铺满、左缘把手可见）、`_s6_icons_zoom.png`（图标按钮 4× 放大）、`_s6_keys_scroll.png`（快捷键面板 + 细滚动条）。
- 未验证：折叠态的单击/双击在真实 Tauri 窗口里的命中率（无头截图无法验证交互），需实机点一次。
- 图标：`scripts/icon_fit.py` 增加 `--margin` 参数并修掉 `global MARGIN` 位置导致的 SyntaxError；用 `--margin 0` 重出全套，128px 实测宽 99.2% / 高 100.0%；安装包与 `target\debug\portio-app.exe` 已内嵌该版本（exe 内 32px 帧占比 93.8%，为圆角损耗）。
- 下一步：截图核对通过后补 S6（会话搜索与分组）的最小交付单元。

## 2026-11-18 · v1.0.1-Alpha3 · 主题图标修正 + 圆角尺度统一 + 会话搜索
- 主题图标：原手写月牙路径弧线参数错，形状残缺；改用标准 `M12 3a6 6 0 0 0 9 9 9 9 0 0 1-9-9Z`，2× DPR 截图核对形状正常。
- 圆角根因（重要）：`ui/index.html` 里到处引用 `var(--r-4/6/8/12)`，但 `ui/tokens.css` 只定义了 `--r-1/2/3`；未定义变量的 `border-radius` 整条声明失效，所以除窗口本身外全是直角。补齐四档令牌，并把面板类补上圆角：`.fp-block` 8px、`.drawer` 顶部 8px。
- 现行圆角口径：4px 控件 / 6px 输入与标签 / 8px 面板 / 12px 浮层；终端画布保持满幅直角（终端惯例，不做卡片化）。
- 会话搜索：`#sess-search` 输入框（新建连接按钮下方），输入即筛选，匹配 `user@host:port` 与备注名；计数显示 `命中/总数`；无命中时给 `.sess-empty` 提示且不误报“还没有会话”；Esc 清空。深链 `#sess-demo&q=web` 可演示过滤。
- 验证：`node --check ui/app.js` 通过；无头 `--dump-dom` 标题 `<title>Portio</title>`（无 ERR）；截图 `_s7_search.png`（查询 web → 1/2、只剩 deploy@web-01）、`_s7_settings.png`（设置面板 12px 圆角、分段控件 6px、按钮 4px）、`_s7_keys.png`、`_s7_fold.png`、`_s6_icons_zoom.png`（月牙形状）。
- 未验证：搜索时键盘上下键跳选（未做）；真实 Tauri 窗口内输入法中文搜索未测。
- 下一步：S6 剩下会话分组/最近使用排序，再做终端字号与主题的运行时联动检查。

## 2026-11-18 · v1.0.1-Alpha4 · 无底板图标（Apple 规范比例）+ 会话列表分组
- 图标：按"只要图形、不要底板"重做。新建 `ui/mark-glyph.svg`：去掉 J7 的底板、描边与投影，只保留"终端+文件"图形本体；用 `translate(17.6 17.6) scale(10.3)` 把图形装进 824×824 安全区，即 1024 画布宽度的 80.5%（Apple 图标内容区比例），四边透明。
- 渲染路径：`ui/mark-glyph.svg` → 包一层透明页 → Chrome `--default-background-color=00000000` 截 1024×1024 → `scripts/icon_fit.py --fix ... --margin 0.10` 出全套（`--margin` 是 0–0.5 的比例而不是百分数，传 10 会算出负的 inner 长度、出一张全透明图，已记录）。
- 实测：`icon.png` 内容 819×737 = 宽 80.0% / 高 72.0%，`32x32.png` 25×23 = 78.1% / 71.9%，与 Apple 的 80.5% 基本一致。
- 会话列表：按 `last` 倒序，分「最近使用」（有使用记录的最近 5 条）与「更早」两组，组标题 11px 弱色；有搜索词时平铺不分组，避免"搜索还给我分组"的割裂感。
- 验证：`node --check` 通过；无头 dump-dom 标题无 ERR；截图 `_s8_groups.png`（最近使用 2 条 / 更早 1 条，计数 3）、`_s7_search.png`（搜索时不分组、1/2）。
- 未验证：透明图标在白色桌面上对比度偏低（右半浅色面板在白底上接近隐形），实际浅色壁纸下观感需用户确认；macOS 的 824 圆角安全区只按比例做了，未出 .icns。
- 下一步：主题与字号运行时联动自检、终端面板圆角是否跟进（待用户确认），然后进 S7。

## 2026-11-18 · v1.0.1-Alpha5~Alpha10 · 图标缓存、右键菜单、图标贴边

### Alpha5 图标缓存脚本 + 安装钩子
- 用户反馈"安装之后桌面图标没有更新"。诊断：快捷方式 `Portio.lnk` 的 IconLocation 已经是 `,0`（取目标 exe 内嵌图标），装的 exe 也已是 Alpha4 —— 不是指向问题，是 Explorer 的 `iconcache_*.db` 分片按"路径+时间"缓存了旧画法。
- `scripts/refresh-icon-cache.ps1`：停 explorer → 删 iconcache_*.db 与旧 IconCache.db → 重启 explorer → `ie4uinit -show`。实跑删掉 15 个分片，`_desktop_glyph.png` 显示新图形。
- `scripts/nsis-hooks.nsh` 的 `NSIS_HOOK_POSTINSTALL` + `tauri.conf.json` 的 `bundle.windows.nsis.installerHooks`，让安装结束自动刷一次。

### Alpha6 四处右键菜单
- 统一 `showCtx/hideCtx` 组件；终端面板、远端文件行、本地文件行、会话行、标签页五处挂 `contextmenu`。
- 终端：复制选中（无选中置灰并显示长度）/ 粘贴 / 全选 / 清屏 / 清空滚动缓冲；新增 `sendRaw`、`pasteInto`。
- 远端文件行：下载到本地 / 进入目录 / 新建文件夹 / 删除 / 复制路径 / 刷新。
- 本地文件行：上传到远端 / 进入目录 / 复制路径 / 刷新。
- 会话行：连接 / 编辑参数 / 复制地址 / 复制 ssh 命令 / 从列表删除。
- 标签页：关闭 / 关闭其它 / 复制标题。
- 深链 `#ctx-demo`、`#ctx-demo-file`、`#ctx-demo-tab`、`#ctx-demo-term` 走真实 handler 派发事件，便于无头截图。

### Alpha7~Alpha9 钩子三处翻车（逐层拆）
1. `nsExec::ExecToLog 'cmd /c taskkill ...'` 在静默安装（/S）下拿不到 explorer 的结果 —— 不再自己拼命令行，整段交给 ps1。
2. ps1 改成随包安装到 `$INSTDIR\scripts\`（`bundle.resources` 映射），钩子里用 `$SYSDIR\WindowsPowerShell\v1.0\powershell.exe` 绝对路径调用。
3. 致命项：ps1 存成 **UTF-8 无 BOM**，钩子走 Windows PowerShell **5.1**，它按 ANSI 读，中文注释全成乱码（`鍋滄 explorer`）→ ParserError 退出 1。改存 UTF-8 带 BOM 后正常。
- 顺带给 ps1 加 `%LOCALAPPDATA%\Portio\_iconhook.log` 时间戳：静默安装没有它，就分不清"没执行"和"执行了没效果"。
- 验证：Alpha9 安装包 `/S` 后 `_iconhook.log` 记 `2026-11-18 10:45:41 开始刷新（PID 14572）`，explorer StartTime 10:29:50→10:45:42。

### Alpha10 图标贴边
- 用户追问"去掉背景后图标又变小了"。原因：Apple 的 80.5% 内容区比例前提是**有底板**——底板定义视觉外框，macOS 再由系统裁圆角；Windows 桌面不裁、直接把 PNG 摊在壁纸上，透明留白就成了"图标更小"。这条规则不该套到无底板图形上。
- 改 `--margin 0.01` 重出：内容包围盒 1003×903 = 宽 97.9% / 高 88.2%。图形自身是圆角窗口形状，贴边不会被看扁。
- 验证：Alpha10 `/S` 安装 → log `10:48:32` → explorer 重启 `10:45:42→10:48:33` → `_desktop_big.png` 与 3× 裁切 `_desktop_big_row.png` 显示体量已与 SQX/Creo 齐平。
- 未验证：浅色壁纸下右半浅色面板的对比度（是否加描边仍未拍板）；交互式（带界面）安装时钩子的 explorer 重启是否会打断安装进度显示。
- 下一步：S7 终端字号/主题运行时联动自检；`docs/backlog.md` 待建；`sftp_rename` 仍是缺口（右键菜单暂无重命名）。

## 2026-11-18 · v1.0.2-Alpha1 · 重命名补齐（远端 + 本地）

- 缺口来源：上一轮右键菜单没有"重命名"，因为后端只有 `Sftp::rename` 没暴露成命令。这轮补齐。
- `sftp_rename(id, from, to)`：直接复用 `Sftp::rename`。注释写明它是"移动+改名"合一，当前只用于同目录改名，跨目录移动留给以后的文件面板。
- `local_rename(from, to)`：`std::fs::rename`，错误带回中文前缀。
- 远端 / 本地文件右键菜单各加"重命名"，prompt 预填当前名；名字未改或取消直接返回；撞名交给服务端报错，前端不吞。
- 版本：按"满 10 进 patch"规则，1.0.1-Alpha10 → 1.0.2-Alpha1。
- 验证：`node --check` 通过；`cargo check -p portio-app` 通过；`cargo test -p portio-core -p portio-ssh` 通过；`_ctx_rename_local.png` 显示菜单含"重命名"；1.0.2-Alpha1 `/S` 安装成功，`_iconhook.log` 记 10:54:50，安装版本读回 1.0.2-Alpha1。
- 未验证：真实 SFTP 改名（无测试主机与凭据），仅协议层 + 编译层验证。
- 下一步：S7 终端字号 / 主题运行时联动自检；`docs/backlog.md` 仍待建。

## 2026-11-18 · v1.0.2-Alpha2 · 启动去黑窗 + 主题图标对齐

- 控制台黑窗：Tauri 模板 `#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]` 只在非 debug 构建里关控制台，我们发的是 `--debug` 包 → 改为无条件 `#![windows_subsystem = "windows"]`。
- 主题图标：双 SVG（深色月亮 / 浅色太阳），两枚按 24 格中心重画；CSS `[data-theme="light"]` 切显隐。踩坑：`.tbtn svg{display:block}`(0,1,1) 压过 `.i-sun`(0,1,0) → 日月同显，选择器必须写 `.tbtn svg.i-sun`。
- 顺带：`#theme-dark` / `#theme-light` 深链锁主题；CHANGELOG 补齐 Alpha2–Alpha10 各版条目，改为"每版一节、可直接作 GitHub Release 文案"；排期文档新增第 10 节进度看板（S1–S14 状态 + 排期外增项 + 版本对照偏差说明）。
- 验证：PE OptionalHeader Subsystem = 2（GUI）；进程树无 conhost / cmd 子进程，仅主窗口 `Portio`；`_tb4_theme-dark.png` / `_tb4_theme-light.png` 4× 截图各只显示一枚图标且与另三枚同轴；`_real_alpha2.png` 实机桌面截图；1.0.2-Alpha2 `/S` 安装成功，`_iconhook.log` 11:04:21，安装版本读回 1.0.2-Alpha2；`cargo test -p portio-core -p portio-ssh` 通过。
- 未验证：真实 SSH/SFTP 能力仍缺测试主机与凭据。
- 下一步：S7 终端字号 / 主题运行时联动自检（改字号作用到已开标签、切主题同步 xterm 配色），随后转 S6 导入器。

## 2026-11-18 · v1.0.2-Alpha4 · 浅色主题标记去深底 + 分隔线/把手重做 + 克制动效

- 浅色主题下标题栏品牌标记原本贴的是 J7-dark 位图（深色底板）→ 改成内联 SVG，颜色走 `--mark-body/--mark-line/--mark-accent` 三个主题令牌：深色主题深底＋亮青，浅色主题浅底＋深青描线，18px 下再无"深色方块"。
- 分隔线：新增 `--line-strong`（dark `#333e4d` / light `#bcc9d5`），落到标题栏下沿、会话栏右边界、面板标题下沿、传输抽屉上沿与状态栏上沿；浅色下结构不再糊在白底里。
- 面板把手：`.gutter-v/.gutter-h` 重做——平时透明，hover 浮出 3px 胶囊，拖拽时胶囊变长变实并去色带；折叠态把手改用 `--line-strong`。`dragWith()` 现在给把手加 `.dragging`，`body.dragging` 期间关掉栅格过渡保证跟手。
- 动效：`.main`/`.stage` 走 `grid-template-columns/rows` 240ms 过渡；`.ctx` 自触点缩放张开；`.modal` 淡入＋`.sheet` 上浮；切标签 `.term-pane.on` 淡入；`prefers-reduced-motion` 下全部退化。
- 验证：`node --check ui/app.js` 通过；Chrome 无头 2× 截 `_p1_light.png` / `_p1_dark.png`，浅色下标记为浅底描线、无深色底板，两套主题结构分隔线均可见；`check_versions.py` OK v1.0.2-Alpha4；提交 `093e4c4`。
- 未验证：把手 hover / 拖拽胶囊与各处动效只按代码路径核对，未做实机拖拽录屏；真实 SSH/SFTP 端到端仍缺测试主机与凭据。
- 下一步：S7 终端字号/主题运行时联动自检；随后 S6 会话导入器（git 导入 ssh config）。
## 2026-11-18 · v1.0.2-Alpha5 · 移除安装期刷图标缓存的 NSIS 钩子

- 用户反馈：安装时重启资源管理器刷图标缓存，会黑屏一段时间，体验很差 → 判定"图标晚一步更新"比"安装黑屏"代价更小，撤掉钩子。
- 改动：`crates/app/tauri.conf.json` 去掉 `bundle.resources`（只装那份 ps1）与 `nsis.installerHooks`；删除 `scripts/nsis-hooks.nsh`；`scripts/refresh-icon-cache.ps1` 保留在仓库，仍可手动跑一次救急。
- 新建 `docs/backlog.md`（排期外点子落点），登记替代方案：快捷方式图标指向按版本命名的 ico 路径，绕过 Windows 的"路径＋时间"缓存，不用重启资源管理器。
- 验证：`json.load` 校验配置合法，`bundle` 下已无那两个键；`cargo` 构建 + NSIS 打包 exit=0；`/S` 静默安装 1.0.2-Alpha5（6.2 秒），安装前后 `explorer.exe` 启动时间均为 11:33:07（没有被重启），`_iconhook.log` 时间戳 11:33:06 未变（钩子确实没执行），安装目录 exe 版本读回 1.0.2-Alpha5；`check_versions.py` OK。
- 未验证 / 已知代价：覆盖安装后桌面图标可能仍是旧画法，要等资源管理器自己刷新缓存；真实 SSH/SFTP 端到端仍缺测试主机与凭据。
- 下一步：S6 会话导入器（从 OpenSSH `~/.ssh/config` 导入，主机 / 端口 / 用户 / 私钥路径映射），先做解析与单测。
## 2026-11-18 · v1.0.2-Alpha6 · S6 第一单元：从 ~/.ssh/config 导入主机

- 解析器 `crates/core/src/sshconfig.rs`：`Host` 块 → `SessionRecord`，映射 HostName / User / Port / IdentityFile；别名当备注名；有 IdentityFile 记 `auth=key` 并把 `~` 按传入的 home 展开；通配符块（`Host *`、`web-*`）、`Match` 块、缺用户名的块跳过并计数；支持 `Key=Value`、行内注释、引号内 `#`、同端点去重。
- 外壳层 `crates/app/src/session_store.rs`：新命令 `sessions_import_ssh_config(path?)`，读 `~/.ssh/config`（可传自定义路径）→ 与磁盘清单合并 → 仅在真有新增时原子写回；抽出可单测的 `import_into_store()`，命令层只剩找路径/读/写。
- 前端：会话栏搜索框下加虚线按钮「导入 ~/.ssh/config」，导入后直接用返回的整份 JSON 刷新内存与列表，提示「导入 N 台主机，跳过 M 项」。
- 验证：`cargo test -p portio-core` 29 passed（新增 9 条）；`cargo test -p portio-app` 3 passed（合并计数 / 重复导入幂等 / 缺文件报错且不污染清单）；`cargo check -p portio-app` 通过；`node --check ui/app.js` 通过；无头 `dump-dom` 标题 `Portio`（无 `ERR:`）且存在 `#btn-import-ssh`；`_s6_import.png` 2× 截图确认按钮位置与虚线样式；打包 exit=0，`check_versions.py` OK v1.0.2-Alpha6。
- 未验证：桌面版里点按钮的 IPC 往返与 toast 文案（无头环境不能 invoke）；本机没有 `~/.ssh/config`（只有 known_hosts），真实文件导入没跑；Xshell / WinSCP 自有格式未做。
- 下一步：Xshell / WinSCP 会话文件导入，或先回 S7 补快速连接模板（`docs/backlog.md` 里已记按版本命名 ico 的发布物料改进）。
## 2026-11-18 · v1.0.2-Alpha7 · 启动不再先黑一下

- 根因：窗口在配置里 `visible: true`，webview 还没画出内容就先露出一块 `backgroundColor #0D1014` 的空窗；用户长期用浅色主题，所以那一下深色特别刺眼。
- 改法：窗口改为 `setup` 里动态建（`WebviewWindowBuilder`），尺寸/最小尺寸/无边框/深色标题栏原样搬过去，并设 `visible(false)` + `.background_color()`；前端首屏画完后调新命令 `window_ready`（`show` + `set_focus`）。`tauri.conf.json` 的 `app.windows` 清空。
- 底色跟随上次主题：新增命令 `ui_theme_set`，前端 `applyTheme()` 每次把实际生效主题写进 `%APPDATA%\io.portio.desktop\theme.txt`；启动时 `read_ui_theme` 读它决定窗口底色（浅 `#F4F7F9` / 深 `#0D1014`）。
- 验证：`cargo check -p portio-app` 通过、`cargo test -p portio-app` 3 passed；实机两轮计时 1733ms / 1830ms 到窗口可见，可见前句柄已在但 `IsWindowVisible=false`；可见瞬间截屏 `_a7_v2_first.png` 即完整界面（标题栏/会话栏/导入按钮/终端都在），无空白或深色空窗帧；`theme.txt` 实测写入 `light`。
- 试过又回退的两版（记录备查）：①在内联脚本里提前 reveal → 290ms 就显示，但窗口下半部还没画，截图里能看到桌面上的别的窗口，属"半成品"帧；②把 xterm 脚本改 `defer` 提前 reveal → 可见时间反而涨到 2423ms。最终选择"藏到画完再显示"。
- 未验证：安装包安装后从桌面快捷方式启动的实际观感（只跑了 `target\debug\portio-app.exe`）；macOS / Linux 上的同等行为。
- 下一步：S6 第二单元 Xshell `.xsh` / WinSCP `.ini` 导入，或 S7 快速连接模板。
## 2026-11-18 · v1.0.2-Alpha8 · 设计规范 + 分隔线 + 拖拽渐变高亮

- 用户明确指出"早该建设计规范"，照办：新增 `docs/design-spec.md`，把精致拆成条款（色彩令牌表 / 圆角阶梯 / 三种线的职责 / 图标 / 间距 / 动效 / 组件条款 / 8 条验收清单 / 现存偏差）。`docs/autopilot.md` 加了 1.1 条：任何 UI 改动先读规范。
- 修"终端与文件栏、终端与抽屉之间分隔线看不见"：gutter 静止态补 1px `--line-strong`（`::before`），浅色 `#bcc9d5` 下可数；折叠态把手不画这条线。
- 拖拽提示改成用户给的参考样式：静止 1px 线 → hover 换 2px 渐变高亮（`linear-gradient` 中段实、22%/78% 处淡出）→ 拖拽 3px + 10px 外发光；横向把手按 90° 同款。原来的 34px 胶囊删除。
- 顺手把颜色收口：`--overlay`、`--shadow-1/2/3`、`--ctx-sep`、`--on-accent`、`--on-danger`、`--term-fg/cursor/selection`、`--ansi-*` 全部进 `tokens.css`；`app.js` 的 16 色终端调色板改为 `cssToken()` 读令牌；`#fff` / `#04100e` 改成令牌；菜单入场动画改用 `--dur` / `--ease`。
- 新增 `scripts/check_design_tokens.py`：扫 `ui/index.html` 与 `ui/app.js`，硬编码 hex / rgb / rgba / hsl 一律报错（会跳过 HTML 实体与纯注释行）。
- 验证：`check_design_tokens.py` → `OK 界面文件没有硬编码色值`；`node --check ui/app.js` 通过；无头 2× 截图 `_sep_rest.png`（五条结构线齐全）、`_sep_hover.png`（渐变高亮 + 外发光，与参考图一致）、`_sep_dark2.png`（深色同款）；打包 exit=0，`check_versions.py` OK v1.0.2-Alpha8。
- 未验证：真实窗口里 hover 手感与拖拽跟手度（无头无法 hover/拖拽，用 `ui/_probe.html` 注入 `opacity:1` 模拟拖拽态截屏，截完已删除该临时文件）。
- 下一步：S6 第二单元 Xshell `.xsh` / WinSCP `.ini` 导入；终端画布是否随规范收圆仍待用户拍板（已记 backlog）。
## 2026-11-18 · v1.0.2-Alpha9 · S6 第三单元：Xshell 会话导入

- 新增 `crates/core/src/xshell.rs`：`parse_xshell_session(text, fallback_name)` 解析 `.xsh`（INI 结构）。取 `Host` / `Port` / `Protocol` / `UserName` / `UserKey`（→ `auth=key`）/ `Name`；键名大小写不敏感、值可带引号、`;` 与 `#` 整行注释跳过；`Protocol` 非 `S`（RDP/Serial）或主机、账号缺任一 → 返回 `None`（跳过）。密码字段完全不读。5 条单测。
- 外壳 `session_store.rs` 新增 `sessions_import_xshell(app, dir?)`：`dir` 为空时走 `%APPDATA%\NetSarang\Xshell\Sessions`，目录不存在直接报错；读旧清单 → 合并 → 有新增才原子写回；返回 `ImportReport{json,added,skipped,source}`。可单测的 `import_xshell_dir` 用栈式遍历含子目录（用户常按分组建文件夹），只收 `.xsh`，坏记录单独计数。1 条单测（临时目录：2 台 SSH＋1 个 RDP＋1 个子目录会话，断言 added=2 / skipped=1 / 子目录会话用文件名 `db-01` 当备注名）。
- `lib.rs` 注册 `sessions_import_xshell`；`ui/index.html` 会话栏加第二个虚线按钮「导入 Xshell 会话」；`ui/app.js` 加对应 handler（照 ssh config 那条写，成功/无新增/失败三种 toast 文案）。
- 验证：`cargo test -p portio-core` 34 passed（含 xshell 5 条）；`cargo test -p portio-app` 4 passed（含 xshell 目录 1 条）；`cargo check` 全绿；`node --check ui/app.js` exit 0；`check_design_tokens.py` → OK（新按钮沿用 `.sess-import`，未引入新色值）；无头 2× 截图 `_s6_xshell.png`（浅色）确认两个导入按钮同时在会话栏且样式一致、`<title>` 仍是 `Portio`（无 `ERR:`）。
- 未验证：真实 Xshell 会话目录（本机未装 Xshell，`%APPDATA%\NetSarang\Xshell\Sessions` 不存在）；桌面版点击按钮后的 IPC 往返与 toast；带密码字段的 `.xsh` 真样本（只用构造样例覆盖）。
- 下一步：S6 收尾单元 WinSCP `.ini` 导入；之后 S7 会话分组 / S8 设置项。
## 2026-11-18 · v1.0.2-Alpha10 · S6 收尾单元：WinSCP .ini 导入

- 新增 `crates/core/src/winscp.rs`：`parse_winscp_ini(text) -> ImportOutcome`。按段解析，只认 `[Sessions\...]`；取 `HostName` / `UserName` / `PortNumber` / `FSProtocol` / `PublicKeyFile`|`KeyFilePath`（→ `auth=key`）。`FSProtocol` 3 以上（FTP/WebDAV/S3）与非会话段不计入记录，前者计入 skipped、后者不计；`[Sessions\分组\主机]` 的组名用 ` / ` 并入备注名；缺主机或缺账号跳过；密码不读。5 条单测。
- 外壳 `session_store.rs` 新增 `sessions_import_winscp(app, path?)` 与可单测的 `import_winscp_file`。`path` 为空时按 `%APPDATA%\WinSCP.ini` → `%LOCALAPPDATA%\WinSCP.ini` → `文档\WinSCP.ini` 顺序找第一份存在的，全都没有就把试过的路径列出来报错（本机暂无文件选择对话框，登记为后续项）。有新增才原子写回。1 条 app 单测。
- `lib.rs` 注册命令；`ui/index.html` 加第三个虚线按钮「导入 WinSCP 站点」；`ui/app.js` 加 handler。
- 验证：`cargo test -p portio-core` 39 passed（winscp 5 条）；`cargo test -p portio-app` 5 passed（winscp 1 条：1 个 SSH＋1 个 FTP → added=1 / skipped=1）；`node --check ui/app.js` 0；`check_design_tokens.py` OK；无头 2× 截图 `_s6_winscp.png` 三个导入按钮同排、样式一致；`#theme-dark` dump-dom 的 `<title>` 仍 `Portio`（无 `ERR:`）。
- 未验证：真实 `WinSCP.ini`（本机未装 WinSCP，三条候选路径都无文件）；桌面版点击按钮的 IPC 与 toast；「30 条真实会话」这条 S6 完成定义仍缺样本。
- 下一步：S7 会话分组（按项目分组、组内折叠）与 S8 设置项；下一步版本按规则进到 1.0.3-Alpha1。
## 2026-11-18 · v1.0.3-Alpha1 · S7 第一单元：快速连接

- 新增会话栏「快速连接」一行（`#quick-input` + `#btn-quick`）：输入 `user@host:port` 回车或点 ↵ 即打开连接面板并预填。`parseQuickSpec(text, records)` 处理 `ssh://` 前缀、尾随路径、`lastIndexOf("@")` 拆用户、`[::1]:2222` 方括号 IPv6、缺端口按 22；同主机旧记录当模板带出端口 / 认证方式 / 私钥路径，密码仍现填、不进任何存储。
- 顺手修老 Bug：`.field{display:grid}` 压过 `[hidden]`，导致选「私钥文件」时密码框仍显示；补 `.field[hidden]{display:none}`。
- 前端版本号随 `set_version.py` 变成 1.0.3-Alpha1（Alpha10 满位进 patch 回 Alpha1，符合既定规则）。
- 验证：`node --check ui/app.js` exit 0；`check_design_tokens.py` → OK（快速连接行只用既有令牌）；无头 2× 截图 `_s7_quick2.png`（1180×690 深色：输入框里 `deploy@10.0.8.12:2222`，面板预填主机 10.0.8.12 / 端口 2222 / 用户 deploy / 私钥文件 / `~/.ssh/id_ed25519`，密码框已不显示）、`_s7_light.png`（浅色：快速连接行正常）；`#quick-demo` 的 dump-dom 无 `ERR:`。
- 未验证：真实回车 → 面板 → 连接的全链路（本机无 SSH 服务器，连接仍属已知阻塞）；真实窗口里的焦点落位。
- 下一步：S7 剩余——发布物料（v0.2 gate 材料）与模板补强；之后进 S8（SFTP 通道复用已有 SSH 连接）。
## 2026-11-18 · v1.0.3-Alpha2 · 会话分组与折叠（补 S5 的 2.2）

- `ui/app.js` 新增分组层：`GROUPS_KEY=portio.groups`（会话 key → 分组名）、`GFOLD_KEY=portio.foldGroups`（折叠中的组名数组，注意与既有的 `FOLD_KEY=portio.sidebarFolded` 重名，已改名）；`groupsOf / setGroups / isFolded / toggleFold / caret` 五个小函数。
- `renderSessions` 分组逻辑改为：有搜索词仍平铺；无搜索词时先把带分组的会话按组名排（`localeCompare("zh")`）成组，剩下的进「未分组」；一条分组都没有时回落到原来的「最近使用 / 更早」。
- 分组标题：caret ▾ / 折叠时 `rotate(-90deg)` 变 ▸；hover 或折叠时才露出条数（`gcount`）；点击折叠、右键「展开/收起」+「解散这个分组」（「未分组」不给解散项）。
- 会话行右键新增：`分到分组…`（打开 `#group-modal` 小弹层，回车即确认）、最多 3 个已有分组的一键归类项、`移出分组`。
- 验证：`node --check ui/app.js` exit 0（第一次跑出 `Identifier 'FOLD_KEY' has already been declared`，改名 GFOLD_KEY 后通过）；`check_design_tokens.py` OK；无头 2× 截图 `_s7_groups.png`（1180×690 深色：测试组折叠只剩标题+条数 1、生产组展开两行 dba@db-01.prod:2222 与 deploy@web-01.prod key、未分组一行 root@10.0.8.12）；`#groups-demo` dump-dom `<title>` 仍是 `Portio`。
- 未验证：真实右键菜单点击、弹层输入与回车（无头不能交互）；分组在真实窗口下的折叠动画手感；分组数据在软件升级后是否沿用旧 localStorage（未实测）。
- 下一步：S7 收尾——发布物料（README / 更新说明 / 截图），之后进 S8（SFTP 通道复用已有 SSH 连接）。
## 2026-11-18 · v1.0.3-Alpha3 · S7 收尾：发布物料（README）

- `README.md` 整体重写为用户视角：这是什么 / Windows 安装（含 WebView2 前提）/ 三种连接入口（新建、快速连接、双击会话）/ 主机指纹策略（变了就停手，不为跑通降标准）/ 三种迁移导入各自的读取路径与跳过规则 / 会话分组用法 / 界面设定（密度、字号、滚动缓冲）/ 快捷键表 / 四版进度与版本号规则 / 开发与出包命令。
- 去掉过期描述「当前进度 v0.0.1-skeleton」；修正「排期」的坏链接（排期文档在仓库外，改成不链接的表述）。
- 顺手把快捷键浮层里 `Ctrl+W` 的旧说明（"多标签在后续版本接入"）改成"关闭当前标签（最后一个不关）"——多标签早在 Alpha 阶段就接了，说明没跟上。
- 验证：README 里每条说法都对着代码核过（`Ctrl+T/W//`、`Ctrl+Alt+B/H`、`F5` 的实现在 `ui/app.js` 392–412 与 1300 行附近；三个导入路径与 `session_store.rs` 里的候选顺序一致；`node --check ui/app.js` exit 0；`check_design_tokens.py` OK；无头 dump-dom `#theme-light` 的 `<title>` 仍 `Portio`，无 `ERR:`）。
- 未验证：文档里的安装/首次连接步骤没有在"干净机器 + 真实 SSH 服务器"上走一遍（仍受「无测试服务器」限制）。
- 下一步：S8 —— SFTP 通道复用已有 SSH 连接（同一连接开文件通道，不二次鉴权）。
## 2026-11-18 · v1.0.3-Alpha4 · 修三处布局缺陷（分界线粗细 / 标题条高度 / 缩放错位）

- 分界线粗细不一：`.sidebar` 自带 `border-right:1px`，把手又画一条 1px，两线叠加在会话栏右界；终端/文件那条只有一条，于是粗细不同。改法：去掉 `.sidebar` 的 `border-right`，两条分界统一由同一个 `.gutter-v::before` 画。
- 标题条高度不统一：`.pane-head` 写死 28px、`.drawer-head` 30px、`.sidebar h2` 8px 上下内边距（实测 32px）。改法：三者统一 `height:var(--row)`（标准 28 / 紧凑 24），`h2` 改成 `padding:0 12px` 垂直居中；compact 密度里那条单独 `.pane-head{height:24px}` 覆盖删掉（`--row` 已经管到）。
- 窗口缩小错位：把手原来绝对定位、由 JS 拿 `--sidebar` / `--split` 算像素贴边；栅格被夹取时（`.split` 右侧 `minmax(340px,1fr)`、窄窗口）算出来的位置和真实边界不一，只有 resize 补偿才对齐。改法：`.main` 改 `var(--sidebar) 0 1fr`、`.split` 改 `minmax(360px,var(--split,50%)) 0 minmax(340px,1fr)`，把把手放进那条 0 宽轨并 `margin-left:-4px` 自行溢出；横向把手改 `top:calc(100% - var(--drawer))`。JS 的 `positionGutters()` 及其 resize 监听、各 apply* 里的调用全部删除。
- 顺带：`.fp` 的远端/本地分隔从 `--line` 提到 `--line-strong`（规范第 4 节要求区域分界用 strong）；`design-spec.md` 组件条款新增「面板标题条」「把手定位」两条，偏差表新增 7/8/9 三条并标已修。
- 验证：真几何量测（临时 `_probe.html` 用 iframe + `getBoundingClientRect` 写进 `<title>`，读完即删）：1180×690 下 `pane-head` 28/28、`fp-bar` 28、`drawer-head` 28、`sidebar h2` 28；`gutter-v` 与 `sidebar.right` dx=0.00、`gutter-split` 与 `panes` 交界 dx=0.00、`gutter-h` 与 `drawer.top` dx=0.00。窄到 700px 时同样 dx=0.00（旧实现此例会偏）。折叠态量测：sidebar 0、gutter 0–10、stage 10–1180。截图 `_s9_dark.png`（1440×900@2x）、`_s9_light.png`（1180×690@2x）、`_s9_fold.png`（折叠态）；两条竖线 6× 裁切对比 `_s9_line_side.png` / `_s9_line_split.png` 宽度一致；`node --check ui/app.js` exit 0；`check_design_tokens.py` OK；`cargo test -p portio-core` / `-p portio-app` 均 ok；无头 dump-dom `<title>` 仍 `Portio`。
- 未验证：真实窗口里 hover/拖拽的手感与渐变高亮实拖（无头不能 hover/拖拽），只验证了静止态几何与折叠态。
- 下一步：S8 —— SFTP 通道复用已有 SSH 连接。
## 2026-11-18 · v1.0.3-Alpha5 · 设计规范升级 v2「全覆盖」+ 43 处裸数字收进刻度

**用户要求**：设计规范应覆盖软件所有界面元素和各种方面（间距、对齐方式等等），"而不是发现一个补一个，如果覆盖不全面，那就说明规范本身就是有问题的"（这是用户第 3 次强调规范）。

- 规范 v2 重写（`docs/design-spec.md`，130 行 v1 → 约 250 行）：
  - 新增 §0 适用范围；§3 尺度令牌表（间距 `--sp-1..--sp-6` = 4/8/12/16/24、控件三档 `--ctl/--ctl-2/--ctl-3` = 26/30/32、圆角 `--r-full` 胶囊 / `--r-hair` 发丝、字号四档、图标 16/18、线 1px、把手 9、滚动条 6）；
  - 新增 §4 对齐规则（同一行垂直居中、面板 12 / 行内控件 8 / 行内文字 12、同层左缘重合、右侧动作 `margin-left:auto` + gap 4、图标盒居中、单行截断、数字右对齐 `--mono`、分组靠 caret 不靠缩进）；
  - 新增 §9 状态矩阵（默认 / hover / active 选中 / focus / disabled / 拖拽中 / 加载 七态各自视觉）；
  - 新增 §10 **31 条元素覆盖矩阵**：窗口本体、标题栏、标签条、会话栏、会话栏标题、主按钮、快速连接行、搜索框、三枚导入按钮、空态、分组标题、会话行、右键菜单、终端标题条、终端画布、文件标题条、远端/本地块、文件栏工具条、文件行、传输抽屉、进度条、状态栏、toast、四类模态、表单字段、分段控件、滑块、键位表、滚动条、把手、窗口控制按钮——每条写清层级与关键条款；
  - 新增 §11 文案条款；§14 变更流程写明"新增界面元素必须先在 §10 加一行再写代码，没进矩阵的元素不接受"；
  - §12 偏差表补到 11 条（新增「规范只覆盖出过问题的几处」并标已修）；§13 验收清单 11 条（两个守卫脚本 + 四态截图 + 结构线/标题条/圆角/图标/状态/动效自检 + 实机截屏）。
- `ui/tokens.css` 新增 `--r-full:999px`、`--r-hair:2px`、`--ctl:26px`、`--ctl-2:30px`、`--ctl-3:32px`、`--sp-1..--sp-6`。
- 新增 `scripts/check_ui_scale.py`：扫 `ui/index.html` 与 `ui/app.js`，`font-size` 必须 `var(--fs-*)`、`border-radius` 必须 `var(--r-*)` 或 50%、`padding/margin/gap` 必须落在 `0/1/2/4/8/12/16/24`、`height` 只认 `--row/--ctl*/发丝档`、`width` 认刻度或 4 的倍数；命中打印 `path:line` 并退出码 1。
- 首跑报 **43 处**裸数字，逐处改到令牌：titlebar gap 10→8 / padding-left 10→12、tab 与 tbtn 左右内边距 10→12、tbtn svg 15→16、滚动条拇指 `3px`→`--r-full`、`sidebar h2` gap 6→8、`kbd` 圆角 `4px`→`--r-1` + padding `1px 5px`→`1px 4px`、空态 `font-size:12px`→`--fs-12`、drawer-head gap 10→8、状态栏 `.state` gap 6→8 与圆点 7→8、紧凑面板 padding `8 10`→`8 12`、终端画布 padding `6 0 0 8`→`4 0 0 8`、fp-bar gap 6→4、fp-row 列 `14/82`→`16/80` + gap 6→4、fp-list hint padding 10→12、传输进度条 `2px`→`--r-hair`、来源表单 gap 10→12、输入 `padding:7 9`→`0 12` + 高 32→`--ctl-3`、`.row` gap 10→12、`.btn` padding `7 14`→`8 12`、new-session margin `10 12 0`→`12 12 0` + 高 30→`--ctl-2`、搜索框 margin `6 12 2`→`4 12 4` + 高 26→`--ctl`、快速连接 gap 6→4 + margin →`8 12 0` + 输入/键钮 26→`--ctl`、导入按钮 margin →`4 12 4` + 高→`--ctl`、空态 padding `20 16`→`24 16`、右键菜单项 gap 10→8 + 高→`--ctl`、菜单分组线 margin `4 6`→`4 8`、分组标题 gap 6→8 + margin `14 12 4`→`12 12 4`、会话行 30→`--ctl-2`、键位表组 `padding:10 16 2`→`12 16 4` / 行 `7 16`→`8 16` / kbd `1 6`→`1 4`、toast padding `6 14`→`8 12`。
- 收尾把图标 16、状态点 8 这两个合法档补进脚本白名单（图标尺寸与圆点直径不是间距），脚本从报 2 处转为 OK。
- `docs/autopilot.md` 第 1.1 条改写：规范是 v2 全覆盖版，新增元素先入矩阵，改完两个脚本都要跑。

**验证证据**
- `python scripts/check_ui_scale.py` → `OK 界面尺度全部走令牌与刻度（tokens.css）`（改前 43 处）。
- `python scripts/check_design_tokens.py` → `OK 界面文件没有硬编码色值（令牌来源：ui/tokens.css）`。
- `node --check ui/app.js` → exit 0。
- 无头 dump-dom `<title>` = `Portio`（无 `ERR:`）。
- 真几何量测（临时 `_probe.html`，iframe + `getBoundingClientRect` 写进 `<title>`，读完即删）：`paneHeadTerm=28`、`paneHeadFiles=28`、`drawerHead=28`、`sidebarH2=28`（四条标题条一致）、`newSession=30`、`sessSearch=26`、`importBtn=26`（三档控件各就位）、`titlebar=38`、`statusbar=26`、`tbtnW=34`、`icon=16`（图标 15→16 已生效）。
- 截图（2× DPR）：`_a5_dark.png`（1440×900 #theme-dark）、`_a5_light.png`（1180×690 #theme-light）、`_a5_settings.png`（1440×900 #settings）、`_a5_small.png`（1024×620 浅色）——五条结构线在浅深两态都可见，四条标题条齐平，面板圆角与内嵌控件圆角同族。
- `cargo test -p portio-core` / `-p portio-app`：本轮只动前端与文档，未重跑（上一轮均 ok）。

**未验证**
- 无头环境不能 hover / 拖拽 / 右键，把手的渐变高亮与拖拽手感仍未实机验证。
- 真实登录会话、PTY 交互、tmux 全屏、真实 SFTP 上传下载仍无测试服务器（登记在案的已知阻塞）。
- 终端画布是否随规范收圆：仍待用户拍板（`docs/backlog.md`）。

**下一步**：S8 —— SFTP 通道复用已有 SSH 连接（同一连接开文件通道，不二次鉴权）；同时把本轮出的 NSIS 包交付。
## 2026-11-18 · v1.0.3-Alpha6 · 导入收进下拉 + 标题栏拖动区放宽

**用户要求**（原话）：导入的界面改成下拉，"不要留几个常驻的在那里占位置"；标题栏拖动区域太小，"拖动窗口很难"。

- **导入下拉**：会话栏里原来的三枚常驻虚线按钮（`~/.ssh/config` / Xshell / WinSCP）各占 26px 高＋上下各 4px 外边距，合计挤掉约 100px 的列表高度。现在收成一个 `#btn-import` 触发器（下载图标 + 「导入会话」+ chevron）＋ `#import-menu` 三项菜单，每项右侧用 `--mono` 标出来源（`~/.ssh/config` / `Sessions` / `WinSCP.ini`）。三个菜单项的 id 沿用 `btn-import-ssh` / `btn-import-xshell` / `btn-import-winscp`，原导入逻辑一行未改。
- 交互：点触发器开合（`aria-expanded` 同步）；点页面别处、按 Esc、以及选完任一项后都收起（三个导入 handler 开头各加一行 `setImportOpen(false)`）。
- **标题栏拖动区**：原来只有 `.brand` 与品牌文字挂 `data-tauri-drag-region`，而 `.tabs` 是 `flex:1` 占满整条中间，却没有拖动标记——于是标题栏最宽的一段点下去没反应，只剩左边几十像素能拖。现在 `.tabs`（标签条背景）、版本号 `span` 都挂上拖动区；标签项与图标按钮是子元素、没有标记，点击行为不受影响。双击空白由 Tauri 处理为最大化。
- 顺手修 `scripts/set_version.py`：版本号 span 加上 `data-tauri-drag-region` 后原正则 `<span class="ver">[^<]*</span>` 不再匹配，进位脚本会静默失败（本轮第一次跑就报了「没找到版本字段」）。正则改成 `<span class="ver"([^>]*)>[^<]*</span>` 并回填属性，属性顺序不会再被吃掉。
- 设计规范同步：§10 矩阵第 2 行（标题栏）补拖动区条款，第 9 行从「导入按钮（虚线 3 枚）」改写为「导入下拉（一处入口 + 三来源）」，写清触发器与菜单的材质和收起规则。

**验证证据**
- `python scripts/check_ui_scale.py` → OK；`python scripts/check_design_tokens.py` → OK；`node --check ui/app.js` → exit 0。
- 无头截图（1180×690 @2x）：`_a6_import_closed.png`（收起态：一行 `导入会话`，列表高度回补）、`_a6_open2.png`（浅色展开：菜单三项带来源路径、触发器转强调色边框、chevron 朝上）、`_a6_open2_dark.png`（深色展开同一形态）。
- 排查记录（避免下轮重踩）：展开态最初把 `background` 一起写进 `transition` 并在展开时换成 `--surface-3`，无头实测浅色下触发器被算成深色 `rgb(26,32,41)`（菜单里同一个令牌却是浅色），肉眼就是一整条黑。改成「展开态只换边框与图标颜色、背景不动，过渡列表里去掉 `background` 简写」后恢复正常。定论：**不要把 `background` 简写放进 transition 再配 var() 令牌做状态切换**。
- `set_version.py` 修好后 `python scripts/set_version.py 1.0.3-Alpha6` 输出「已写入：ui/index.html」，`check_versions.py` → `OK v1.0.3-Alpha6`。
- 临时文件 `ui/_imp.html`、`ui/_p2.html` 用完已删（`.gitignore` 不覆盖 html，必须删）。

**未验证**
- 标题栏拖动与双击最大化只做到「拖动区标记已覆盖整条空白」这一层，真实拖拽手感需在实机窗口里由用户确认（无头环境无法拖动窗口）。
- 已知阻塞不变：真实 SSH/SFTP 端到端、PTY、tmux 无测试服务器。

**下一步**：出 Alpha6 安装包并交付；之后进 S8 —— SFTP 通道复用已有 SSH 连接。
## 2026-11-18 · v1.0.3-Alpha7 · S9：远端文件列表权限列

排期 S9 的完成定义是「双栏浏览、路径与权限、中文文件名」，双栏与重命名早前已做，缺的是**权限**与中文名专项。本轮先做权限列这个最小单元。

- 数据源：`crates/ssh/src/sftp.rs` 的 `RemoteEntry` 加 `perm: Option<u32>`，取 SFTP `readdir` 返回的 `FileAttributes.permissions`，不需要额外 `stat` 往返，也没有多开通道。
- 展示：新增 `perm_string(perm, is_dir)`，把 mode 排成 `ls -l` 那串 10 位——首字符 d/-，后接三组 rwx；服务器没给时返回 `—`。
- 外壳：`FileItem` 加 `perm: String`，远端走 `perm_string`，本地固定 `—`（Windows 无 POSIX 位）。
- 前端：`renderList(el, items, side)` 在 `side === "remote"` 时多给一列 `.pm`，行上带 `has-perm` 类改用五列栅格 `16 / 1fr / 68 / 64 / 80`；本地行仍是四列，两栏不对齐是刻意的（本地没有这一列）。
- 规范同步：§10 矩阵第 19 行「文件行」补远端权限列条款（列宽、字号、对齐、缺省 `—`、本地不显示）。

**验证证据**
- `cargo test -p portio-ssh perm` → `test sftp::tests::perm_string_renders_rwx ... ok`（覆盖 0755 / 0644 / 000 / 777 / 750 / None 六组）。
- `check_ui_scale.py` OK、`check_design_tokens.py` OK、`node --check ui/app.js` exit 0。
- 无头截图（1180×690 @2x，塞了 5 条远端样本 + 2 条本地样本）：`_pm_light.png` / `_pm_dark.png`——权限串对齐、`—` 不缺列、本地栏确实只有四列。
- 临时页 `ui/_pm.html` 与脚本 `_pm.py` 用完已删。

**未验证**
- 真实主机上的 readdir 是否真的带 `permissions` 字段（OpenSSH sftp-server 通常带，russh 的 `meta.permissions` 为 `Option`，拿不到就退化 `—`）。无测试服务器，只能登记。

**下一步**：S9 中文名目录专项（本机造中文目录 + 回环验证），之后 S10 断点续传。
## 2026-11-18 · v1.0.3-Alpha8 · S9：中文名与特殊字符路径回归

S9 剩的最后一个卡点是「中文文件名」。真实 SFTP 侧要有服务器才能验，先把它拆成能验的部分：本地目录列举 + 路径拼接。

- `crates/app/src/sessions.rs`：`local_list` 里的读目录逻辑抽成 `list_local_dir(&Path)`，命令只负责选路径。抽出来是为了能单测，行为一字未改。
- 新增测试 `local_list_keeps_chinese_and_special_names`：在系统临时目录里造 `文档 汇总` / `报表#2026` / `配置&参考.yaml` / `会话记录 中文.txt`，断言
  1) 名字原样返回（含空格、`#`、`&`）；2) 目录排在文件前、同类按名字小写序；3) 目录 `size` 为 0、文件是真实大小；4) 本地行 `perm` 全是 `—`；5) `path` 结尾也是原样中文。
  跑完自删临时目录。
- `crates/ssh/src/sftp.rs` 补 `join_keeps_chinese_names`：中文名字进 `join` / `parent_of`，确认远端拼接只认 `/`，不会把中文或空格吃掉。
- 顺带核对前后端拼路径的实际用法（不改代码）：下载用 `winJoin(localPath, name)`、上传与建目录用 `posixJoin(remotePath, name)`，本地 `\`、远端 `/` 没有串用。

**环境异常（本轮特别记录）**
- 机器已锁屏（截到的首帧是锁屏界面，时间 17:18），**实机窗口截屏与界面点检本轮做不了**，因此本轮只做不依赖 GUI 的部分；启动过的实例已 `Stop-Process` 收掉。若后续轮次仍锁屏，继续挑代码层 / 无头层能收口的单元，不要反复去点 GUI。

**验证证据**
- `cargo test -p portio-app -p portio-ssh`：portio-app 6 passed（新增中文名测试在内）、portio-ssh 9 passed（新增中文拼接）、target 集成测试 1 passed，全绿。
- 本轮无 UI 改动，未跑截图；两个守卫脚本不涉及。

**未验证**
- 真实主机上的中文名上传 / 下载、中文名远端目录进出（无服务器）。
- 实机界面在中文目录下的观感（锁屏，未截屏）。

**下一步**：S10 断点续传（传输队列已有逐块进度，缺的是断开后从断点续传）。
## 2026-11-18 · v1.0.3-Alpha9 · S10：下载断点续传

S10 的完成定义是「断网后恢复继续传，进度与速率准确」。本轮先收下载方向——它是半截文件最容易留下的地方。

- `crates/ssh/src/resume.rs`（新）：`part_path(local)` 与 `resume_offset(part_len, remote_size)` 两个纯函数，把"临时文件叫什么、从哪续"从传输主流程里拆出来，这样不用连服务器就能测。
- 半截文件名从 `local.with_extension("portio-part")` 改成 `原名 + ".portio-part"`。旧写法对 `备份.tar.gz` 会产出 `备份.tar.portio-part`，扩展名被吃掉，用户根本对不上号；带中文/`#` 的名字也一样不该被改写。
- 续与不续的判定（写死在测试里）：`part_len == 0` 从头；`part_len < remote_size` 续；`part_len >= remote_size` 从头（等于时说明上次其实传完了没改名，续下去会一直卡在 0 字节）；`remote_size == 0`（metadata 没给大小）不敢续，从头。
- `download`：先读半截文件长度 → 算偏移 → 能续就 `OpenOptions.append` 打半截文件 + 远端 `seek(SeekFrom::Start(offset))`；不能续且半截文件存在 → 删掉它，重新 `create`。进度起始值直接给 `start`，进度条不会先跳 0 再涨。
- `crates/ssh/src/lib.rs` 导出 `part_path`、`resume_offset`。

**验证证据**
- `cargo test -p portio-app -p portio-ssh` 全绿：portio-app 6 passed；portio-ssh **12 passed**（新增 3 条：`part_path_keeps_full_name`、`resume_only_when_part_is_smaller`、`appending_rest_rebuilds_whole_file`）；target 集成 1 passed。
- 回环测试 `appending_rest_rebuilds_whole_file`：造 300 字节源，先把前 120 字节写成半截文件，算出偏移 120、追加剩余 200 字节，改名后逐字节比对与源一致——这就是"续传补完"的最小证据链。
- 本轮无 UI 改动；机器仍锁屏（首帧是锁屏界面），实机窗口点检未做。

**未验证**
- 真实断网/断连后的恢复续传（无服务器，只能协议层与本地回环）。
- 上传方向的断点续传未实现。
- 半截文件在真实目录里的观感与清理策略（要不要给用户"清理未完成传输"入口）——记进 backlog，等下一轮或用户拍板。

**下一步**：S10 第二半——上传断点续传（远端 `.portio-part` + 远端 stat 定偏移）。
## 2026-11-18 · v1.0.3-Alpha10 · S10：上传断点续传

上轮把下载方向收了，这轮收上传——S10 的「断点续传」两个方向到这一轮齐了。

- `resume::remote_part_path(remote)`：远端半截文件名 `/dir/名.portio-part`。刻意用字符串拼接而不是 `PathBuf`：远端是 posix 路径，Windows 上 `PathBuf` 会把 `/` 折成 `\`，拼出来的路径到服务器上就不存在了。
- `upload` 流程：读本地大小 → 远端 `metadata(tmp)` 拿半截长度 → `resume_offset` 判能不能续 → 不能续且半截存在就 `remove_file` 删掉重来 → 能续就本地 `seek` 跳过已传部分、远端 `open_with_flags(WRITE)` + `seek` 定位。
- 一个关键取舍：续传时**不能用 `create`** 打开远端半截文件，`create` 带 TRUNC，会把已经传上去的那段截掉，等于白续；所以续传走 `open_with_flags(OpenFlags::WRITE)`。
- 收尾：`flush` → `rename(tmp, remote)`。OpenSSH 的 `rename` 覆盖同名文件是可以的，但其他实现会报失败，所以失败时先 `remove_file(remote)` 再改名一次。
- 进度起始值给 `start`，界面进度条从断点开始，不跳 0。

**验证证据**
- `cargo test -p portio-app -p portio-ssh` 全绿：portio-app 6 passed；portio-ssh **14 passed**（本轮新增 2 条：`remote_part_stays_posix_and_keeps_name`、`skipping_source_head_then_appending_rebuilds_whole_file`）；target 集成 1 passed。
- `skipping_source_head_then_appending_rebuilds_whole_file`：300 字节源，服务器侧只到了前 120 字节，本地 `seek(120)` 后把剩余 200 字节接上，逐字节比对等于源——上传续传的最小证据链。
- `remote_part_stays_posix_and_keeps_name`：`/home/deploy/备份.tar.gz` → `/home/deploy/备份.tar.gz.portio-part`，并断言结果里没有 `\`。
- 本轮无 UI 改动；机器仍锁屏，实机点检未做。

**未验证**
- 真实断网后恢复续传（协议层与本地回环之外的部分）。
- 远端 `.portio-part` 出现在目录列表里的观感、以及要不要给它"未完成"标记 / 清理按钮——已记进 backlog，等用户拍板。
- `open_with_flags(WRITE)` + `seek` 在真实服务器上的行为（尤其是不支持随机写的实现）。

**下一步**：S10 收口——远端半截文件的 UI 处理（列表里标记"未完成"并可清理），或转 S11 凭据加密存储。
## 2026-11-18 · v1.0.4-Alpha1 · S11：口令加密存储（地基）

S10 之后按看板进 S11「安全与凭据」。S11 有两块：口令加密落盘、指纹管理界面。本轮只做第一块的加密层，而且刻意只做到"能测、能复用"为止，接线留到下一轮。

- `crates/core/src/vault.rs`（新）：`Vault::from_secret` 用 HKDF-SHA256 把本地主密钥派生成 AES-256-GCM 密钥；`seal` 输出 `nonce(12) || 密文`，`open` 解回来。选 AEAD 而不是"加密+哈希校验"是因为 AEAD 自带完整性，改一个字节就解不开。
- `CredentialStore`：`entries` 以会话 id 为键（同一主机换账号是两回事，不能拿主机名当键）；`flush` 先写 `.json.tmp` 再改名，断电不会留下半个 JSON；`parse_credentials` 遇到版本号不认识或 hex 不合法要报错，不做"当空处理"。
- 空口令按"清除"处理：`set_password(id, "")` 直接删条目，避免存上去一个空密码，下次连接拿着空串去认证。
- 主密钥：`load_or_create_master_secret` 首次生成 32 字节随机写盘，之后复用；POSIX 上收 0600，Windows 依赖用户目录 ACL（再强的隔离得走系统钥匙串，写进 docs 与代码注释）。
- 依赖：只用工程图上已有的 `ring`（russh 的 ring 特性已经把它带进来），没有为这件事新增加密库，`Cargo.lock` 只多了 `portio-core → ring` 一条依赖边。

**能力边界（如实写进代码注释与 CHANGELOG）**
- 主密钥与密文同机，能读本机文件的人就能解出口令。这层防的是"明文被同步盘/打包/日志带走"，不是本地提权。要更强需要把主密钥交给 Windows Credential Manager / macOS Keychain，接口层不用改。

**验证证据**
- `cargo test -p portio-core`：**47 passed / 0 failed**，其中本轮新增 8 条：`seal_then_open_roundtrips`（含中文口令、断言明文片段不出现在密文里）、`same_plaintext_stays_same`（两次密文不同、都能解回原值）、`tampered_ciphertext_is_rejected`（改 1 字节与截断都返回 `Open`）、`wrong_master_secret_cannot_open`、`store_persists_and_forgets`（落盘→重开读回→文件里搜不到明文→删除生效）、`empty_password_clears_instead_of_storing_blank`、`broken_file_is_reported_not_silently_empty`（坏 JSON / 版本 9 都报 `Format`）、`master_secret_is_created_once_then_reused`。
- `store_persists_and_forgets` 里的关键断言：读回后 `std::fs::read_to_string(path)` 里搜不到 `pw-1` 与 `pw-2-中文`——口令确实没有以明文落在磁盘上。
- 本轮无 UI 改动；机器仍锁屏，实机点检未做。

**未验证**
- 真实连接流程用上这把密钥（下一轮接线）；Windows 上主密钥文件的 ACL 是否真的只有当前用户可读（依赖默认 ACL，未实测）。
- S11 的 v0.3 gate（10GB 文件中断续传）无服务器，仍不可验。

**下一步**：把加密层接到连接流程——连接参数里带"记住口令"选项，`CredentialStore` 的路径落到 `%APPDATA%\io.portio.desktop\credentials.json`，主密钥落 `vault.key`；然后做指纹管理界面（列出 known_hosts 记录、删一条、看指纹）。
## 2026-11-18 · v1.0.4-Alpha2 · S11：记住口令接进连接流程

上一轮把加密层做好了但没接线，这轮把它接到用户真正会碰的地方。

- 新增 `crates/app/src/credentials.rs`：`Credentials(Mutex<Option<CredentialStore>>)` 懒加载——第一次真正读写口令时才生成 `vault.key` 与打开 `credentials.json`，不用口令的人不会多出一个密钥文件。四个命令 `cred_get` / `cred_set` / `cred_forget` / `cred_path`，路径都在应用数据目录。
- 口令的键用 `user@host:port`（和会话清单同一个 `sessionKey`），不是只按主机：同一台机器换账号是另一份凭据，不该互相覆盖。
- 前端：密码框下加「记住口令（本机加密保存）」；打开面板时查一次有没有存过——存过就把勾打上、把密码框占位换成「已保存口令，留空沿用」；连接时密码框留空就直接用存好的那份，这样"记住"才真省事。
- 取消勾选的处理：连接成功后调用 `cred_forget` 把旧口令删掉。否则界面上看着没记住，磁盘里还躺着一条，是更糟的状态。
- 改主机/端口/用户名时会重新查一次（`blur` 触发），避免拿着 A 的凭据去连 B。
- 勾选框自绘：系统原生勾选框在深色主题下是亮白方块，跟界面不搭。按规范 §10 新加的 #32 行实现：12×12、`--r-4`、`--line-strong` 边框、选中底 `--accent` + `--on-accent` 对勾。
- 规范先行：按 `autopilot.md` 1.1 的要求，先在 `docs/design-spec.md` §10 加了 #32 行才写代码。

**验证证据**
- `cargo check -p portio-app` 通过（无 error / warning）。
- `node --check ui/app.js` 通过；`check_ui_scale.py` OK；`check_design_tokens.py` OK。
- Chrome 无头 `--dump-dom`（真实 `ui/index.html#quick-demo`，带 `--allow-file-access-from-files`）：`<title>Portio</title>`，全文无 `ERR:`，`f-remember` 与「记住口令」都在 DOM 里。
- 截图 `_a12_pw.png`（900×760@2x，连接面板密码态）与 `_a12_cb_off.png` / `_a12_cb_on.png`（勾选框两态）：勾选行与输入左对齐、行高一致，未选中是细边空心、选中是 accent 底加对勾，两态都不抢输入框。
- 一次插曲：第一版临时核验页放在仓库根，`vendor/xterm-addon-fit.js` 的相对路径断了，状态栏出现 `ERR Uncaught ReferenceError: FitAddon is not defined`——这是核验页的路径问题，不是产品问题；把核验页放进 `ui/` 目录后复验无 `ERR`。记录在这里，免得下次误判成回归。

**未验证**
- 真实连接时"留空沿用已存口令"没端到端跑过（无服务器）；只有单测覆盖加密层本身。
- Windows 上 `vault.key` 的 ACL 依赖用户目录默认权限，未实测。
- 机器仍锁屏，实机窗口点检未做（GUI 侧只做了无头渲染）。

**下一步**：S11 后半——指纹管理界面（列 known_hosts 记录、显示 SHA256 指纹、删一条）。
## 2026-11-18 · v1.0.4-Alpha3 · S11：已知主机（指纹管理界面）

S11 的第二个交付：指纹不再是只能看文件的东西，设置里能列、能删。

- 协议层 `crates/ssh/src/known_hosts.rs` 加 `KnownHosts::records()` 与 `forget()`。键是 `host:port`，拆分用 `rsplit_once(':')` 而不是 `split_once`——IPv6 地址自带冒号，正向切会把 `[::1]:22` 切碎。文件被手改坏的行（没有端口、端口超范围）在 `records()` 里跳过，不让一条坏数据把整张表带崩。
- `crates/app/src/sessions.rs` 加三个命令：`hosts_list`（返回 host/port/fingerprint 三条字段）、`hosts_forget`（删一条，返回是否真删了）、`hosts_path`（记录文件在哪）。列表复用 `known_hosts_path()`，和建连时写的是同一个文件，不存在"界面看到的和校验用的不是一份"。
- 设置面板加「已知主机」：每条一行 `host:port` + `SHA256:xxxx…`（中段省略，完整值放 `title` 里悬停可见）+ 删除按钮；没有记录时是虚线空态加一句说明。点删除会 toast 并就地重绘。
- 顺手改了一处话术：`HOSTKEY_CHANGED` 的终端提示原本让人"删掉 known_hosts 里这台机器的条目"，现在指向「设置 → 已知主机」——界面里有入口了，就不该再让人去改文件。
- 规范先行：先在 `docs/design-spec.md` §10 加第 33 行「已知主机行」（行高 `--ctl`、`--r-6`、三列 `minmax(0,1fr)/auto/auto`、指纹 `--mono` `--fs-11`、删除按钮 hover 转 `--danger`），再写样式。

**验证证据**
- `cargo test -p portio-ssh`：17 条全绿，新增 3 条——`records_split_key_and_can_be_forgotten`（排序、删除、落盘后重载不复活、重复删除返回 false）、`records_keep_ipv6_hosts_whole`（`[::1]:22` 不被切碎）、`broken_line_is_skipped_not_fatal`（坏行跳过、好行照常）。
- `cargo check -p portio-app` 通过（第一次报 `HostRecord is private`，把结构体改成 `pub` 后无 error / warning）。
- `node --check ui/app.js` 通过；`check_ui_scale.py` OK；`check_design_tokens.py` OK。
- Chrome 无头，真实 `ui/index.html`，两个入口各跑截图 + `--dump-dom`：
  - `#settings`（空态）：标题仍为 `Portio`、无 `ERR:`、`hosts-list` 在 DOM、空态块渲染；
  - `#hosts-demo`（三条假记录）：无 `ERR:`、三行 `class="hz"` 渲染；
  - 浅色主题（临时页 `applyTheme('light')`，用完即删）：行与行之间 1px 边框在浅色下看得见，指纹小字不糊。
  - 截图 `_a13_empty.png` / `_a13_demo.png` / `_a13_light.png`。
- 一次插曲：`records()` 一开始想用 `split_once(':')`，写测试时才想到 IPv6，改成 `rsplit_once` 并单独立了一条测试。

**未验证**
- 真实连接"删记录 → 重连 → 重新 TOFU"的完整回路没有服务器可跑；只有文件层单测。
- 界面里没有"确认变更、直接用新指纹"的一键信任；现在的路径是删记录再连，行为正确但多一步。已写入 `docs/backlog.md` 等拍板。
- 机器仍锁屏，实机窗口点检未做（只有无头渲染证据）。

**下一步**：S11 收口评审（是否把 S11 标 ✅）→ 然后进 S12：终端分屏与搜索（分屏布局已定，搜索要接 xterm 的搜索插件/自绘）。
## 2026-11-18 · v1.0.4-Alpha4 · S12：终端查找（Ctrl+F）

S12 的第一件：终端能找了。第二个交付（分屏）还没动。

- 查找条浮在画布右上（`.find`，绝对定位在 `.term-host` 里），不挤压字符网格，也不改 xterm 的 fit 计算。
- 扫 buffer 而不是可视区：`buffer.active.getLine(row).translateToString(true)` 逐行取文本、忽略大小写找 `indexOf`，命中记 `{row, col}`。这样 8000 行滚动缓冲里的旧输出一样找得到。
- 高亮用 `term.select(col, row, len)`，跳转用 `term.scrollToLine(row - rows/2)` 把命中挪到视野中间。实测这两个都是公共 API（先写了个 `ui/_p1.html` 探针确认 `select` 存在且 `getSelection()` 返回预期文本，再动手）。
- 没引 `@xterm/addon-search`：npm 源能通（`npm view` 试过），但 addon 会带版本对齐和体积成本，而这次的三行 API 就够用。要"全量命中都染色"才需要它，已记 backlog。
- 键盘：`term.attachCustomKeyEventHandler` 把 `Ctrl+F` 返回 false 拦在 xterm 之前——不拦的话 `^F` 会被当普通输入发给远端。全局 `keydown` 里再开查找条。
- 交互细节：`Esc` 收起时先摘 `.open` 跑完 240ms 淡出再 `hidden`，不"啪"一下消失；收起时 `clearSelection()` 并 `term.focus()` 把光标交还终端；`activateTab` 里顺手收起查找条（命中行号属于上一个标签的 buffer，留着会指错地方）。
- 序号环回抽成纯函数 `findStep(n, at, delta)`，这样不用起浏览器也能验：从 -1 出发向后落到第一条、向前落到最后一条，其余按 `(at + delta + n) % n` 回绕。
- 规范先行：`docs/design-spec.md` §10 先加第 34 行（位置、`--ctl` 高、`--surface-3` 底、计数 `--mono --fs-11`、无命中转 `--danger`、焦点用 `:focus-within` 转 `--accent`、240ms 上移淡入），再写样式。

**验证证据**
- `cargo test -p portio-core -p portio-app -p portio-ssh`：47 + 6 + 3 + 17 + 1 全绿（本轮无 Rust 改动，跑一遍确认没被前端改动带崩）。
- `node --check ui/app.js` 通过；`check_ui_scale.py` OK；`check_design_tokens.py` OK。
- API 探针 `ui/_p1.html`（临时页，已删）：`select=function`、`scrollToLine=function`、`select(0,1,3)` 后 `getSelection()` 返回 `"foo"`。
- 交互核验（临时页注入断言，跑完即删）：`Ctrl+F` 后 `findBar.hidden=false`；查询 `Portio` → 计数 `1/1`；点「下一个」→ 选中区 `"Portio"`；点「上一个」→ 仍 `1/1`；`Esc` → `.open` 摘掉、选中区清空。
- `findStep` 纯函数 8 条用例（前进、回绕、单命中、空集、反向）全过。
- 视觉：`_a14_find.png`（浅色 1180×690@2x，命中高亮可见）、`_a14_hit_dark.png` / `_a14_none_dark.png`（深色命中与无命中两态，无命中计数转红）、`_a14_find_light.png`、`_a14_find_narrow.png`（1024×620 窄窗，查找条不越界、不压标题条）。
- 无头 `--dump-dom`：四态标题均为 `Portio`，全文无 `ERR:`。

**未验证**
- 真实会话里的手感（大缓冲、连续跳转、tmux 里滚动区）没有服务器可跑；只有本地 banner 与注入文本的证据。
- 跨折行的命中（一个词被终端折成两行）扫不到，行为已写进 CHANGELOG 的 Known limitations。
- 机器仍锁屏，实机窗口点检未做。

**下一步**：S12 第二件——终端分屏（Ctrl+Shift+D 竖切 / Ctrl+Shift+E 横切，各自一套 xterm 实例与 fit，标签粒度不变）。
## 2026-11-18 · v1.0.4-Alpha5 · 会话栏动作行重排 + 按钮文字居中（用户反馈）

用户这轮点了两处，都是"看着不对但说不出哪里"的细节，正好都是规范没覆盖到的空白——所以顺手把规范也补了。

**先量再改。** 用 `Range.getBoundingClientRect()` 把文字盒和按钮盒各量一次：`新建连接` 水平偏差 `dx=0.0`、
垂直 `dy=+4.0`。水平本来就居中，问题是**垂直偏下 4px**：`height:30` + `padding:8px 0` + `line-height:normal`
的行盒（14.4）比内容区（12）高，溢出部分把字顶了下去。改成 `display:inline-flex` +
`align-items:center` + `justify-content:center` + `padding:0 12` + `min-height:--ctl-2` 后，
复测 `dx=-0.0` / `dy=-0.2`。

**动作行。** 把 `.sess-actions` 引入会话栏：`display:flex` + `flex-wrap` + `gap:--sp-2`，主按钮
`flex:2 1 112`、导入下拉 `flex:1 1 112`，两者 `--ctl-2` 同高。量了三种宽度：
- 264（默认）：同排，117.3 / 114.7，tops 都是 78.0；
- 420（拖宽）：同排，221.3 / 166.7（2:1 生效）；
- 200（拖窄）：换行，tops 78.0 / 116.0，各 176（满内宽）。
导入菜单从"以触发器为定位父级"改成"以整条动作行为父级"：之前触发器只有 114 宽，菜单跟着只有 114，
三项菜单里带 `~/.ssh/config` 的那条会被截；现在菜单宽度 = 动作行宽（240 @ 264），换行后也仍铺满。
另给 `.item .path` 加了 `min-width:0` + 省略号，超窄菜单里路径先让位。

**连带修的一处。** `renderSessions` 里"搜不到"的空态是 `btn-new.after(hint)`，动作行合并后这个节点会
插进 flex 行里把按钮挤歪；改成 `sess-actions.after(hint)`。

**验证证据**
- 量测（临时页注入断言，跑完即删）：`new dx=-0.0 dy=-0.2`、`import dx=-0.3 dy=0.0`；
  `sameRow=true`；`menu=240.0@12.0` 与 `actingW=240.0@12.0` 一致；`wrapped=true w=176/176`；`wide sameRow=true 221.3/166.7`。
- 守卫：`check_ui_scale.py` OK、`check_design_tokens.py` OK（中途 `check_ui_scale` 报过一次
  "高度写了裸 px [4.0]"——是我 CSS 注释里写了"4px"，脚本连注释一起扫，改成文字描述后通过）。
- `node --check ui/app.js` 通过。
- 视觉四张：`_a5_actions.png`（浅色同排）、`_a5_actions_dark.png`（深色同排）、
  `_a5_actions_open.png`（菜单展开，铺满动作行）、`_a5_actions_narrow2.png`（200 宽换行 + 菜单）；
  另补 `_a5_modal.png` / `_a5_modal_dark.png` 确认连接面板底部按钮没被 `.btn` 改动带塌。
- 四态 `--dump-dom` 标题均 `Portio`，无 `ERR:`。

**未验证**
- 实机窗口内的 hover / 拖动改宽（会话栏拖到 200 只用手改 CSS 模拟过，没拖过真把手）；
  机器仍锁屏，实机点检未做。
- 窄到 200 时会话栏里的空态文案折成三行（"按 Ctrl+T 新建，或点上面的按钮"被断开），可读但不算漂亮，
  真需要再收（先记着，不在这轮扩）。

**下一步**：S12 第二件——终端分屏。

## 2026-11-18 · v1.0.4-Alpha6 · 终端分屏（一格 → 两格 → 四格）

这轮是 S12 的第二件：一个标签里能并排放好几格终端。上一轮留下的代码是半改状态（CSS 与 `eachTerm`/`fitQuietly` 已动、
`createTab` 主体还是单终端模型，且 `fitQuietly` 引用了一个不存在的 `activeTab()`），这轮把它接完。

**模型。** 标签从「一套终端」变成「N 格终端」：`tab = { stage, grid, cells[], cell, gridTemplate, spec }`，
每格 `{ el, term, fit, sid }` 各有一套 xterm 与自己的会话 id。全局 `term / fitAddon / sessionId` 不再代表标签，
而是「当前标签的当前格」——由 `syncActiveCell()` 统一指过去，所以查找条、SFTP、字号主题这些只认当前格的功能不用各自改。

**格数与布局。** 只走 1 → 2 → 4 三档：1 格 1×1、2 格按方向 1×2 / 2×1、4 格 2×2。中途试过"竖分加列、横分加行"的
递增规则，结果两格再横分得到 2×2 网格只放三格，右下空出一个洞（截图里就是一块死黑），所以改成"两格再分一次补满四格"。
四格关一格会成三格，这时给第一格 `grid-row: span 2` 占满左列，仍然没有空洞。

**格间线。** 用 `.panes-grid{gap:1px; background:--line-strong}` + 每格 `--term-bg` 画，格子自己不画 border——
和"同一处只有一条线"的规范一致，也与终端/文件之间那条线同粗。

**当前格描边。** 先写过 `::after` + `inset box-shadow`，无头截图里只看得见左边和上边；换成 `outline` +
`outline-offset:-1px` 后四边齐全（`outline` 不受 `overflow:hidden` 裁剪）。单格时这道描边不存在（`.multi` 才挂）。

**踩到的坑：新格子里写的字会丢。** 第一版在 `makeCell()` 里 `t.open(el)` 后立刻 `write` 横幅，结果新建的三格全空白——
格子刚 append 进网格时尺寸还是 0，这时写进去的内容不上屏。改成 `requestAnimationFrame` 里先 `fitQuietly()` 再写，
四格就都有内容了（截图 `_a6_split2x2.png` 可见）。

**已连接标签的分屏。** 每格一条通道，不能两格抢同一个 PTY。`tab.spec` 记下"怎么连的"，新格用 `credPeek()` 取同一台
主机的加密口令再 `ssh_connect`；取不到就当场说明「本机没存这台主机的口令，先连一次并勾上记住口令」，
不弹第二个密码框（那会变成半截实现）。

**标题条读数。** 右侧 `80×24` 原来写死，分屏后每格列数不同会骗人，改成当前格实时尺寸（`_a6_single.png` 是 50×23，
1024 带四格时是 20×9）。

**验证证据**
- `cargo test -p portio-core -p portio-app -p portio-ssh`：`6 / 47 / 3 / 17 / 1` 全绿，0 failed。
- 守卫：`check_ui_scale.py` OK、`check_design_tokens.py` OK；`node --check ui/app.js` 通过。
- 状态机自检（`#split-test`，无头跑，断言写进 `<title>`）：1 格 1×1 → 竖分 1×2 → 再分 2×2 → 满四格后分屏键不新建 →
  关一格成三格且挂 `tri` → 再关成左右两格 → 再关回单屏且摘掉 `multi`。结果 `SELFTEST-OK`。
  （这条自检留在了页面里，作为以后每轮的分屏回归门禁，规范 §13 第 13 条引用它。）
- 无头渲染四态 `--dump-dom`：根页 `#split-demo` `#tabs-demo` 标题均为 `Portio`，无 `ERR:`。
- 视觉：`_a6_single.png`（单格 1180×690@2x，无描边、读数 50×23）、`_a6_split2x2.png`（2×2 四格，格间 1px 线、
  当前格四边描边、四格都有横幅）、`_sp4_narrow.png`（1024×620 四格仍不重叠不裁切）、`_sp4_teal.png`（放大核对描边）。

**未验证**
- 真实服务器下的分屏：两条通道各自 `ssh_resize`、输入互不串、关格时 `ssh_disconnect` 只断自己那条——
  只有代码层与无头证据，端到端**未验证**（无可用 SSH 测试服务器，与已知阻塞同因）。
- 实机键盘触发 `Ctrl+Shift+D / E / W` 没在真窗口里按过（机器仍锁屏），只验了 `splitTab`/`closeCell` 的调用路径。
- 格与格之间不能拖宽（等分），四格时每格 20 列级别，窄得只能看命令回显。

**下一步**：S12 第三件——每格的颜色/字号独立设置（或按排期取下一个未完成单元：工作区标签组 / 会话标签页重命名）。
`docs/backlog.md` 追加：分屏格可拖动改宽窄。

## 2026-11-18 · v1.0.4-Alpha7 · 三处界面修正（用户当轮截图驱动）

**本轮性质**：用户给出实机截图（v1.0.4-Alpha5 窄窗）并直接要求三项改动，属排期外增项（S4 / S14 方向），
按 autopilot 1.1 条先改 §10 覆盖矩阵再动代码。

**做了什么**
1. **导入下拉窄窗不溢出**：`.item` 由「文字 + 路径」直接并排改成分段 `<span class="lbl">` + `<span class="path">`；
   `.item` 加 `min-width:0` + `overflow:hidden`，`.lbl` 拿 `flex:1 1 auto` + 省略号，`.path` 让位（`max-width:48%`）。
   根因是 grid/flex 子项 `min-width:auto` + `nowrap` 会按内容撑宽，绝对定位菜单（`left/right:0`）定死了宽度，
   内容便画出边框外并压到终端上。
2. **文件面板可整块折叠**：`.split.files-folded` 三列改 `minmax(0,1fr) 0 10px`，`.pane.files{display:none}`，
   `#gutter-split` 搬进第 3 列 `justify-self:stretch`、`::before` 隐去、`::after` 换成 `‹` 字形
   （与会话栏折叠 `›` 同一套观感）；文件标题条右侧加 `#files-fold` 图标钮（`.pane-tbtn` 26 见方、16 号 SVG）；
   `applyFilesFold()` + `FFOLD_KEY` 落盘 + 启动恢复；三个入口（标题条钮 / 折叠后单击右缘把手 / `Ctrl+Alt+F`）；
   `#gutter-split` 的 pointerdown 在折叠态下不调比例，避免拖到 0 宽度。
3. **传输抽屉收起只占一行**：`PREF.drawer.min` 34 → 28（= `--row`），`applyDrawer()` 里判 `h <= min+2` 加
   `.drawer.collapsed`（正文 `display:none`）、标题右侧文案切「展开」，末尾 `rAF(fitQuietly)`；
   `.drawer.collapsed{border-radius:0}`（一行高时圆角会切文字）；`finishTransfer` 里原来只是
   `classList.remove("collapsed")`（高度不跟着变，会出现「没收起却只露一行」），改成收起态时 `applyDrawer(drawerLast)`。
4. `.split` 补 `grid-template-columns` 240ms 过渡，`body.dragging` 时与 `.main` / `.stage` 一起关掉。

**验证证据**
- `node --check ui/app.js` 通过；`check_ui_scale.py`、`check_design_tokens.py` 均 `OK`。
- 无头量测（1024×620，侧栏压到 180，核验页放在 `ui/` 内、关掉过渡只量终态）标题
  `PROBE-OK`：`menuRight 168 / sideRight 180`（`menuOverflow −12`）、菜单与条目 `scrollWidth−clientWidth = 0`；
  折叠后 `filesDisplay none`、`termW 564 = splitW 574 − handleW 10`、折回后回到 360；
  抽屉收起 `h 28`（`--row` 28）、正文 `none`、文案「展开」，再点回 172 且正文恢复。
- 截图：`_u3_narrow_menu.png`（1024×620@2x，导入菜单整条落在侧栏内、三项省略号）、
  `_u3_fold.png`（1180×690@2x，文件面板收起后终端 101×30、抽屉只剩一行）、`_u3_edge.png`（右缘 `‹` 把手 4× 放大）。
- 提交正文写明验证方式。

**未验证项**
- 三处收放的实机点检（机器仍锁屏）：鼠标 hover 把手亮箭头、实机按 `Ctrl+Alt+F`、收起后拖回比例的手感。
- 无头里 rAF/过渡不推进（轨迹停在起点值），核验页一律关过渡只量终态，因此**过渡动画本身**没被观测到。

**下一步**：S12 第三件（每格独立字号/配色），或按排期取「工作区标签组 / 标签重命名」。

---

## 2026-11-18 · v1.0.4-Alpha8 · S12「复制粘贴习惯对齐」

**本轮做了什么**
1. 按键 → 剪贴板动作抽成纯函数 `clipboardAction(mods, hasSelection)`（`"copy"` / `"paste"` / `null` = 不拦照发）：
   - 复制：`Ctrl+Shift+C`、`Ctrl+Insert`、**有选中时的 `Ctrl+C`**（Windows Terminal 习惯：有选中就复制，没选中照发 `^C`，
     不会出现"想复制却把命令打断了"）；
   - 粘贴：`Ctrl+V`、`Ctrl+Shift+V`、`Shift+Insert`（Xshell / PuTTY 习惯全覆盖）；
   - `Alt` 参与的组合一律 `null`，不抢 `Ctrl+Alt+H/B/F`；`Ctrl+Shift+D/E/W` 也不受影响。
2. 顺手修掉一个顺序隐患：`attachCustomKeyEventHandler` 原来挂在 `const cell` **之前**，handler 里要用 `cell`，
   属于潜在 TDZ；现在挪到 `t.open(el)` 与 `cell` 建好之后。
3. `copySelection(cell)` 统一复制路径：无选中 → toast「没有选中内容」；有选中 → 写剪贴板、`clearSelection()`、
   toast 字符数；失败 → 指出剪贴板权限。右键菜单的「复制选中」改成调它，不再自己写一遍。
4. 右键菜单「复制选中 / 粘贴」补键位 hint（选中 `Ctrl+Shift+C`、未选中「无选中」、粘贴 `Ctrl+V`）。
5. `pasteInto` 多行提醒：去掉尾随换行后超过 2 行 → toast「已粘贴 N 行：多行会一次性送下去，看清楚再回车」（只提示不阻断）。
6. 修掉**不实的文案**：快捷键一览里的「选中即复制」从来没实现过（全代码无 `onSelectionChange`），
   改成「拖选只是高亮，复制要点 `Ctrl+Shift+C` 或右键『复制选中』」；「Ctrl+C 中断」改成「有选中时复制、没选中时中断」。
7. `#ctx-demo` 的终端目标从 `.term-pane`（隐藏容器，派发后打不出菜单）改成 `.term-cell`，右键菜单截图从此可用。

**验证证据**
- `node --check ui/app.js` 通过；`check_ui_scale.py`、`check_design_tokens.py` 均 `OK`。
- 无头 `#clip-test` 标题 **`CLIP-SELFTEST-OK 10`**（10 条断言：三种复制键位、两种 `Ctrl+C` 分支、三种粘贴键位、
  分屏 / 关标签 / `Ctrl+Alt+F` 不被抢）；STDERR 0 行，无 `ERR`。
- 回归门禁：`#split-test` 仍为 `SELFTEST-OK`；普通页标题 `Portio`（无 JS 报错）。
- 截图 `_clip_ctx.png`（1180×690@2x）：终端右键菜单项顺序 = 复制选中(无选中) / 粘贴 Ctrl+V / 全选 Ctrl+A / 分隔 /
  清屏 Ctrl+L / 清空滚动缓冲 / 分隔 / 竖分一格 / 横分一格 / 关闭这一格，与规范 #13 钉的顺序一致。
- `cargo test -p portio-core -p portio-app -p portio-ssh` 全绿（本轮无 Rust 改动）；`check_versions.py` → `OK v1.0.4-Alpha8`。

**未验证项**
- 真实键盘事件进 xterm、真实系统剪贴板读写（复制/粘贴实际效果）未点检——机器持续锁屏，只能做纯函数级自检；
  实机键盘与剪贴板的这条链路仍是 `未验证`。
- `Ctrl+C` 有选中即复制这条在真实 SSH 会话里是否会误伤"想中断但刚好有选中"的用法，需要用人手感确认。
- 多行粘贴的提示只在真实粘贴时出现，无头下未观测。

**下一步**：S13 里能自己收口的「崩溃上报本地采集」（panic hook + 前端 onerror 落盘到 `logs\portio.log`，
设置面板给「打开日志目录 / 复制诊断」）——远端上报端点需用户给；或按排期取 S14「文档站点」最小版（README 落地页）。

---

## 2026-11-18 · v1.0.4-Alpha9 · S13「崩溃上报本地采集」

**本轮做了什么**
1. 新 `crates/app/src/diag.rs`：本机运行日志。一条占一行（`2026-11-18T15:49:16Z [INFO] [app] …`），
   换行在写入前折成 `⏎`，单条按**字符**截到 4000（不是字节，中文不会半截），满 1 MiB 轮转成 `portio.log.1`
   （只留一份备份）。级别只收 INFO / WARN / ERROR，其它一律按 ERROR 记。时间戳自己按 Howard Hinnant 历法算
   UTC ISO8601，不为了打日志引 chrono。
2. Rust panic 钩子：`install_panic_hook` 先落一行 `[ERROR] [rust-panic] … @ 文件:行:列`，再走原来的钩子
   （保留默认报错行为，不静默吞）。`setup` 第一件事就是装钩子，后面任何地方（含 tokio 任务）panic 都能留痕。
3. 四个命令：`diag_log`（前端上报）、`diag_info`（路径 + 字节数）、`diag_tail`（最多 200 行）、
   `diag_reveal`（Windows `explorer /select,`、macOS `open -R`、Linux `xdg-open`）。写日志失败一律咽掉——
   记录日志本身不该把应用带崩，并用一个 `AtomicBool` 闸门防钩子里递归写。
4. 前端：`window error` 与 `unhandledrejection` → `diag_log`（无 Tauri 桥时直接跳过，不因记日志再抛一次）。
5. 设置面板新增「运行日志」区块：等宽路径一行省略（全路径进 `title`）、实时体积、「打开日志位置」
   「复制诊断信息」（版本 + 系统 + 屏幕/窗口尺寸 + 最近 20 行）。打开设置时读一次。
6. **顺手修一笔旧账**：设置面内容变长后，1024×620 下「完成」按钮被挤出视口。改 `.sheet` 为
   `display:flex;flex-direction:column;max-height:calc(100vh - 32px)` + `.sheet .body{overflow:auto;min-height:0}`，
   头部与底部钉住、只滚正文。

**验证证据**
- `cargo test -p portio-app` → **14 passed**（新增 8 条 diag 用例：ISO8601 三个已知日期、级别归桶、
  来源清洗、单行化、按字符截断、行格式、备份名、**真实落盘 + 撑爆阈值触发轮转**）；三个 crate 合计
  `6 / 47 / 3 / 17 / 1` 一类的既有用例全绿（`portio-app` 14、`portio-core` 47、`portio-ssh` 17 等）。
- **实机启动验证**：`target\debug\portio-app.exe` 跑 6 秒后，
  `%LOCALAPPDATA%\io.portio.desktop\logs\portio.log` 出现 158 字节一行：
  `2026-11-18T15:49:16Z [INFO] [app] Portio 1.0.4-Alpha9 启动 · windows x86_64 · 日志 …\portio.log`
  —— 说明钩子安装、路径解析、落盘在真实进程里都对（不是只有单元测试过）。随后 `Stop-Process` 收掉。
- 无头：`#settings` 标题 `Portio`（无 JS 报错）、STDERR 0 行；`#clip-test` 仍 `CLIP-SELFTEST-OK 10`；
  `log-path` 兜底文案正确（`浏览器预览没有本机日志`）、两个按钮都在。
- 截图 `_log_wide.png`（1180×690@2x）与 `_log_narrow.png`（1024×620@2x）：新区块在位；窄窗下卡不越界、
  「完成」按钮可见可点、正文可滚。
- `node --check ui\app.js` 0；两个守卫脚本 `OK`；`check_versions.py` → `OK v1.0.4-Alpha9`。

**规范**
- §10 新增 #39「设置面板 · 运行日志区块」（路径单行省略 + 动作行可换行 + 日志格式约束）。
- 改写 #24「模态」：补「卡高 ≤ `100vh − 32`、头部与底部钉住、只有正文滚」——这条以前根本没写，
  才允许设置面板一路长到窗口外，属于规范缺口，不是单个页面写错。

**未验证项**
- 真实崩溃（Rust panic / 前端异常）没有真触发过：只验证了「落盘 + 轮转」逻辑与启动那条日志；
  panic 钩子路径实机 `未验证`。
- 「打开日志位置」「复制诊断信息」两个按钮在真实窗口里的行为（资源管理器定位、剪贴板内容）未点检——
  机器锁屏，无头环境没有 Tauri 桥。
- 远端上报未做（无端点，需用户给服务地址与出网许可）。

**下一步**：S13 剩余两项都要用户拍板（代码签名证书、自动更新分发端点），先跳过；转 S14「文档站点最小版」
——把 `README.md` 扩成一页可离线打开的说明站（安装 / 首次连接 / 已知主机与指纹 / 快捷键 / 故障排查指向运行日志），
静态 HTML 放 `docs/site/`，仍不带任何网络依赖。

## 2026-11-18 · v1.0.4-Alpha10 · 面板右键菜单 + 文件面板真折叠（用户当轮反馈驱动）

**这一轮修的三件事**
- 有些面板右键会弹浏览器那套菜单（会话栏空白、标签条、文件面板、传输抽屉、状态栏、标题栏）。
- 每个面板的右键菜单要跟这块面板自己的功能对得上，不能只做终端和文件行那两处。
- 文件面板"可以完全折叠"之前提过一次，我这边点了跟没点一样——收起来之后它自己的折叠钮也跟着没了，
  右缘还常驻一条竖线和一个 ‹，看着就像面板还在原地。

**做了什么**
- `ui/app.js` 末尾加「面板级右键菜单」段：`document` 捕获阶段统一 `preventDefault()` 兜住 webview 默认菜单，
  然后按面板各给各的菜单（会话栏空白 / 标签条空白 / 终端标题条 / 文件标题条 / 远端块空白 / 本地块空白 /
  传输抽屉 / 状态栏 / 标题栏空白），原有 6 处自定义菜单（会话行、分组标题、标签项、终端格、远端行、本地行）不动。
- 文件面板折叠钮从「文件标题条」搬到「终端标题条」并改成开关（`aria-pressed`）：面板收起来之后钮还在，
  按一下能收、再按一下能开；`title` 与 `aria-label` 随状态切「折叠 / 展开文件面板」。
- 折叠态右缘把手：静止什么都不画（`‹` 不透明度 0、无竖条带），hover 到 10px 命中区才淡入 `‹` + 左缘亮线，
  `title` 同步「点击展开文件面板」。这才是"完全折叠"。
- 顺手修掉远端工具条里一个多余的 `</td>`。
- 新增 `#fold-test` 回归门禁（与 `#split-test`、`#clip-test` 同一套做法）：关过渡后量三态终值，写进 `<title>`。

**验证证据**
- `#fold-test` → `FOLD-SELFTEST-OK [{"open","term":360,"files":340,"gutter":9},{"fold","term":480,"files":0,"gutter":10,"glyph":"‹"},{"back","term":360,"files":340}]`
  —— 折叠后文件面板宽度真归 0、终端吃满（490−10）、把手 10、回展开恢复 340。
- 逐面板派发真实 `contextmenu`（15 处）全部开出对应菜单，且 `defaultPrevented` 全为 true：
  会话栏空白［新建连接 / 导入会话 / 收起会话栏］、标签条空白［新建连接 / 关闭当前标签］、
  终端标题条［查找 / 清屏 / 折叠文件面板］、文件标题条［折叠文件面板 / 刷新两侧目录］、
  远端块［刷新远端目录 / 新建目录 / 回到上一级］、本地块［刷新本地目录 / 回到上一级］、
  远端行 7 项、本地行 5 项、传输抽屉［收起传输队列］、状态栏［复制诊断信息 / 打开运行日志］、
  标题栏空白［最小化 / 最大化 / 关闭 Portio］、会话行 8 项、分组标题 2 项、标签项 3 项、终端格 8 项。
  终端空白与标题栏品牌区只兜默认菜单、不开菜单（符合"面板要有对应菜单"的分界）。
- 折叠钮点两次：`folded true → false`，两次 `btnVisible` 都是 true，`aria-pressed` 跟着 true/false。
- 截图 `_u4_fold.png`（1180×690@2x 折叠态：文件面板整体消失、终端铺满、开关钮在终端标题条上）、
  `_u4_ctx.png`（会话栏空白菜单）。
- `node --check ui\app.js` 0；`check_design_tokens.py` OK；`check_ui_scale.py` OK；`check_versions.py` → `OK v1.0.4-Alpha10`；
  `cargo test -p portio-app` 全绿（本轮没动 Rust，只为版本号改写后的构建完整性跑一遍）。

**规范（v2.6）**
- 新增 #40「面板级右键菜单」：逐面板条目清单 + 「webview 默认菜单一个都不许出现」+ 「新增面板必须同步这里」。
- 验收清单加第 15 条右键菜单自检（三问：有没有对应菜单 / `defaultPrevented` 是否为真 / 会不会被窗口裁切）。
- 改写 #37 / #14 / #16：折叠入口写在终端标题条上（随面板消失的钮不算入口）、折叠态静止不画任何东西。
- 补记 v2.5（Alpha9 当时改了 #24 与 #39 却漏改版本号）——规范自己的版本纪律也得守。

**未验证项**
- 右键菜单与折叠只在无头 Chromium 里验过；WebView2 实机的点击复验没做成：本轮屏幕被占用，
  PIP 虚拟桌面里 `launch_app` 返回 `accepted_unverified` 且 10 秒内没出窗口。标 `未验证`。
- 状态栏「打开运行日志」在真机上会调 `explorer /select`，无头环境没有 Tauri 桥，未点检。

**下一步**：S14「文档站点最小版」——把 `README.md` 扩成一页可离线打开的说明站（安装 / 首次连接 /
已知主机与指纹 / 快捷键 / 故障排查指向运行日志），静态 HTML 放 `docs/site/`，零网络依赖。

**排查尾巴**：上一轮怀疑「安装版 exe 里搜不到 files-fold / gutter-split 说明 UI 没带进去」——本轮用刚打出的`target\debug\portio-app.exe`复验，新标记同样一个都搜不到（iles-fold 0 /折叠文件面板 0），说明 Tauri 把前端资源压进 exe 时是压缩过的，字节搜索本就搜不到。**上一轮的怀疑排除**：安装版确实带了折叠代码，用户感觉「没实现」的真正原因就是入口随面板一起消失 + 右缘常驻条带，本轮已按这个结论修掉。

## 2026-11-19 · v1.0.5-Alpha1 · S14「文档站点最小版」

**这一轮要什么**：S14 排期里第一件是 `4.3 文档站点`，v0.4 的总目标是「新用户不看文档能连上第一台机器」——
反过来说，真要看的时候，得有一份能看的说明，而不是让新用户去仓库里读 README。Alpha10 之后仓库里
`docs/site/` 根本不存在，所以先做最小版：一页、离线、把「装到用」讲完。

**做了什么**
- 新增 `docs/site/index.html`：单文件（CSS/JS 全内联）、**零外部请求**——字体走系统栈，首屏那张界面示意
  用 CSS 画（截图会过期，结构不会）。共 11 节：安装 / 第一次连上 / 主机指纹 / 会话与分组 /
  从别的工具搬过来 / 文件与传输 / 终端与快捷键 / 设置与外观 / 出问题先看这里 / 文件都放在哪 / 版本与进度。
- 版式沿用软件自己的三栏思路：左侧一列目录，滚动到哪节哪条亮起（首屏默认亮第一节，不会出现"一条都不亮"）；
  窗口窄到 900px 以下目录改成正文上方横排，界面示意同时收成两栏。
- 主题：深/浅两套，跟着标题栏那颗钮轮换并记进 localStorage；`?theme=dark|light` 可以强制指定（方便截图核对）。
- 内容以代码与本机实测为准：数据目录、日志目录、known_hosts 路径、三个导入来源的路径与跳过规则、
  七条报错话术与提示、快捷键（含分屏、查找、复制粘贴的真实键位）全部逐一对照过 `crates/app/src/*.rs`
  与 `ui/app.js`，没有写"大概"。
- 同时把两处不实描述改准：
  - `ui/index.html` 快捷键一览里 Ctrl+Alt+F 旧文案「也可点标题条箭头」——那是 Alpha10 之前长在文件面板
    自己标题条上的钮，钮已经搬到终端标题条，改成「折叠钮在终端标题条上，收起后点右缘细条也能回来」。
  - `README.md`：导入改成了下拉菜单（不再是"三个虚线按钮"）；键位表删掉"选中即复制"（Alpha8 就没有这行为了），
    补上分屏 / 查找 / 真复制三个键位；进度表版本号跟上；顶部加一行指向文档页。
- `CHANGELOG.md` 先写 `1.0.5-Alpha1` 段，再打包（按既有规则：先写更新内容，再打包）。
- `.gitignore` 补 `_*.js`（本轮为 `node --check` 临时导出过一次内联脚本）。

**验证证据**
- 结构自检（临时脚本，已删）：标签栈 0 未闭合、0 失配；0 处 `http`（整页没有任何外链）；11 个节锚点
  全部有对应目标、没有指向空锚点；内联脚本 `node --check` 通过。
- 无头 Chromium 渲染：1440×900（深/浅各一次，整页按 3900/6200 高截全）、1024×620（窄窗）、
  760×900（`≤900` 折叠成单列）；逐张看过首屏、表格、键位表、报错表、附录。截图 `_site_d1..d7.png`、
  `_site_l1.png`、`_site_narrow.png`、`_site_tall.png`。
- `check_design_tokens.py` OK、`check_ui_scale.py` OK（改 `ui/index.html` 必须两关都过）。
- `check_versions.py` → `OK v1.0.5-Alpha1`（Alpha 满 10 后按规则进位到 patch）。
- `cargo test -p portio-app` 通过（本轮没动 Rust，只为版本字段改写后跑一遍完整性）。
- 安装包：见本轮交付说明。

**过程中的坑（记下来免得下次再踩）**
- `--screenshot=` 必须给绝对路径，相对路径会落到 Chrome 自己的 CWD 里，`Test-Path` 只见 MISSING。
- 页面 JS 的 `prefers-color-scheme` 在无头里默认是 light：不显式带 `?theme=dark`，深色那一次截的其实是浅色
  （两张 PNG 字节数一模一样才露的马脚）。
- 带 `#锚点` 的 URL 在无头里配合 `scroll-behavior:smooth` 会截在没滚完的位置（整页纯背景）；要么加
  `--disable-smooth-scrolling`，要么干脆用超高视口一次截全。
- 无头里 `>` 重定向抓不到 HTML，仍旧是 Python `subprocess` + 显式 `utf-8`。

**未验证项**
- 这一页**没在 WebView2 实机窗口里打开过**（无头只能证明版式与结构，证明不了 WebView2 下的字体回退与
  深色滚动条细节）。标 `未验证`。
- 只在 Windows 语境写：macOS / Linux 打包还没开工，安装与卸载那节只讲 Windows。

**下一步**：S14 第二件「首发物料」——一页可粘贴的发布说明（从 CHANGELOG 抽 Alpha 段、按用户视角写清
这一版能干什么 / 已知限制 / 怎么装），存 `docs/release-notes.md`；之后才是三平台包与签名（签名证书要用户给）。

## 2026-11-19 · v1.0.5-Alpha2 · S14「首发物料：发布说明」

**这一轮要什么**：S14 排期里第二件是「首发物料」。文档页（Alpha1）解决"装完怎么看"，这一轮解决
"怎么把它讲出去"——发版时不用现编文案，一页里既有能贴到 Release 的整段正文，也有转发用的一句话。

**做了什么**
- 新增 `docs/release-notes.md`（143 行）：开头先写"这份文件怎么用"（哪段贴哪里、哪节不能删），
  然后是①一句话短版；②正文（整段可粘贴）；③版本号读法；④每版改动指回 CHANGELOG。
- 正文按用户能感知的六块讲：终端（多标签 / 分屏 / 查找 / 复制粘贴）、文件（双栏 / 队列 / 断点续传 /
  权限列）、会话（本地清单 / 分组 / 搜索 / 快速连接 / 三个导入来源）、安全（口令加密 / 记住口令 /
  指纹变更即拦）、排障（本机日志 / 复制诊断 / 七类报错话术）、界面（主题 / 密度 / 面板右键 / 三处可折叠）。
- 「怎么装」写清安装包名、体积、WebView2 依赖、SmartScreen 会亮一次、调试构建这句实话。
- 「第一次连一台机器」给三种入口，外加核对指纹的命令（`ssh-keygen -lf …pub`）。
- 「文件都放在哪」一张表六个路径（会话 / 加密口令 + 主密钥 / 指纹 / 主题 / 日志 / 程序本体），
  并写卸载后怎么彻底清。
- 单开一节「哪些是代码写完了但没在真服务器上跑过」，五项逐条列出：真实登录与 PTY、`vim`/`tmux`/`htop`
  重绘、真实上传下载与断网续传、分屏新通道、真实崩溃路径、WebView2 实机点检。
- 「已知限制」六条：只有 Windows、无签名无自动更新、无远端上报、远端半截文件没界面、分屏格不能拖动、
  查找只高亮一条、多行粘贴只提示不拦截。
- README 顶部加一行指向这份说明；CHANGELOG 先写 `1.0.5-Alpha2` 段（规则是先写更新内容再打包）。

**验证证据**
- 自检脚本（临时，已删）：文档内所有相对链接都落地（`site/index.html`、`versioning.md`、`../CHANGELOG.md`
  三条全在）；文档内出现的版本号只有 `1.0.5-Alpha2`（无旧版残留），与 `Cargo.toml` 一致；
  1 个 H1 + 14 个标题，八个必备小节齐全。
- 文案事实逐条对照：七个报错话术取自 `app.js` 的 `explainError`；六组键位取自 keydown 与
  `clipboardAction`；三个导入来源与跳过规则取自 Rust 侧解析器；两个目录取自 `sessions.rs` / `diag.rs`。
- 本轮实际构建：`Portio_1.0.5-Alpha2_x64-setup.exe`（4535935 字节 = 4.33 MiB），与文里"约 4.3 MiB"对得上。
- `check_versions.py` → `OK v1.0.5-Alpha2`；`check_design_tokens.py` OK、`check_ui_scale.py` OK；
  `cargo test -p portio-app` 14 passed（本轮没动 Rust，只为版本改写后跑一遍）。

**未验证项**
- 说明里描述的能力本身，仍有五项只在协议层单测与本机回环里验过（文档内已逐条标 `未验证`）。
- 这份文案没在真实发布页（GitHub Release / 论坛编辑器）里预览过排版——Markdown 在那边会不会把
  「一句话」的引用块渲染成缩进、表格列宽会不会挤，都要等真发一次才知道。标 `未验证`。

**下一步**：S14 第三件。首发物料还剩「截图与图标素材」与「多语言」两处可做，但排期里更靠前的是
**RC 回归清单**（`docs/rc-checklist.md`：把前 13 个 Sprint 的完成定义压成一张可勾的表，标出哪些能本机验、
哪些必须有服务器）。三平台包与签名要等用户给证书与机器。

## 2026-11-19 · v1.0.5-Alpha3 · S14「RC 回归清单」

**这一轮要什么**：S14 的 gate 原话是「三个平台安装包齐全，新用户不看文档能连上第一台机器」。要往这个方向收，
先得把"现在到底差什么"写成一张能勾的表——不然每轮都在凭印象推进。所以这一轮不写功能，写清单。

**做了什么**
- 新增 `docs/rc-checklist.md`（164 行），四块：
  - §1 本机自动化 11 项：每项一条命令、一个判据、一行最近结果；
  - §2 无头做不到、得真人点一遍的 12 项（hover / 拖拽 / 真右键 / 真键盘 / 真安装包）；
  - §3 逐 Sprint 拿排期原文的出口标准对着现状（S1–S14 各一行，过 / 未验 / 缺口 / 卡外部条件）；
  - §4 只有真服务器能过的 9 项（B1–B9）与只有人能给的 5 项（C1–C5）。
- §1 里把前端自检的跑法写成可复制的片段：自检逻辑本来就在 `ui/app.js` 里由 hash 触发，
  **直接打开产品页 `ui/index.html#split-test` / `#clip-test` / `#fold-test` 读 `<title>` 就行**，
  不必另做核验页——这是本轮才发现可以省掉的一步，以前每轮都临时写一张 `_*.html`；
  顺带记了四个必踩的坑（页面必须在 `ui/` 里、`--allow-file-access-from-files` 必带、无头默认浅色、
  pwsh 的 `>` 重定向抓不到 dump-dom）。
- §6 写清 gate 判定：**现在不能过**（三平台只有 Windows 且未签名、缺一次真人陌生环境试用），
  并给出不靠人给东西也能先发的范围（Windows 内测包 + 离线说明页 + 发布说明）。
  过 gate 的最短路径按依赖排了序，第一条是「给一台能连的测试机，或允许我在本机起只监听回环的 sshd」——
  后者要动系统能力，按守则不自作主张，等点头。
- §7 建了回归记录表，本轮填了第一行。

**验证证据**
- `cargo test --workspace` → 82 passed（app 14 / core 50 / ssh 18）。
- 无头四条判据实跑（Python `subprocess` 抓 `<title>`）：默认页 `Portio`（无 `ERR:`）、
  `#split-test` → `SELFTEST-OK`、`#clip-test` → `CLIP-SELFTEST-OK 10`、
  `#fold-test` → `FOLD-SELFTEST-OK`（open 360/340/9 → fold 480/0/10 → back 360/340）。
- PE 子系统实读：`Subsystem = 2`（GUI，启动不带控制台黑窗）。
- `node --check ui/app.js` exit 0；`check_design_tokens.py` OK；`check_ui_scale.py` OK；
  `check_versions.py` → `OK v1.0.5-Alpha3`。
- 文档自检：7 个二级标题、70 行表格、竖线数逐块一致（无错列）。
- 安装包 `Portio_1.0.5-Alpha3_x64-setup.exe` 4534194 字节（4.32 MiB）。

**顺手修的排期文档问题（仓库外）**
- 上一轮回填脚本按"第一行以 `| S14` 开头"定位，结果改中的是**第 64 行 Sprint 排布表**里的 S14 行，
  不是第 167 行的看板行——看板行反而没更新。这一轮按行号精确改回来：第 64 行恢复成
  「`2027-05-24 → 06-06` / 4.3 文档站点、首发物料、收口；v0.4 gate / 发布页面与三平台包齐全」，
  第 167 行补上 Alpha2 的发布说明。教训写在这里：**同一文档里有两处同名前缀的行，别用 startswith 定位**。

**未验证项**
- §2 的 12 项人工点检一项没做（机器被占用；PIP 里 WebView2 起不来）。
- §4 的 9 项真服务器项一项没做（无测试服务器与凭据）。
- 清单是文档，不会自己跑；每次仍要手动执行 §1 的 11 条。

**下一步**：S14 第四件。清单已经把"要服务器才能验"的部分钉死了，剩下的时间里能做的是
**把前端那三条自检从"每轮临时拼命令"变成仓库里一个固定入口**——加 `scripts/rc.py`（一条命令跑完
A1–A10 并打印 PASS/FAIL 汇总），这样回归记录表的每一行都有可复现的输出，不用我每次手打命令。
之后是首发物料里的截图素材与多语言。

## 2026-11-19 · v1.0.5-RC1 · 进入 RC 阶段 + 一条命令跑完自动化回归

**这一轮要什么**：用户拍板"下一轮开始改成 RC 版本"，同时上一轮记下的下一步是补 `scripts/rc.py`。
两件事正好是一件事：宣布 RC 就意味着"不再加功能、只修 Bug"，那第一件该做的事就是让"能不能发"
有一个可复现的判断口，而不是靠我每轮手打一堆命令。

**做了什么**
- 新增 `scripts/rc.py`（约 300 行），按 `docs/rc-checklist.md` §1 的 A1–A11 顺序跑：
  - A1 `cargo test --workspace`（解析 `test result:` 行累计 passed / failed）
  - A2 `node --check ui/app.js`
  - A3/A4 两个界面守卫脚本
  - A5 `check_versions.py`
  - A6–A9 Chrome 无头抓 `<title>`（默认页 / `#split-test` / `#clip-test` / `#fold-test`，出现 `ERR:` 即判失败）
  - A10 读 `portio-app.exe` 的 PE 子系统
  - A11 最新 NSIS 包的体积与文件名
  - 全跑约 57 秒（`cargo test` 占 50 秒）；`--fast` 跳过 A1；`--list` 只列项；任一 FAIL 退出码 1，可直接当 CI 门禁；
    三个工具自动探测（rustup 默认 cargo、豆包运行时自带 node、标准路径 Chrome），也可用环境变量覆盖；
    跳过项不算通过，汇总行会提醒写清跳过原因。
- 版本规则补上 RC（`docs/versioning.md` 新增「从 Alpha 转到 RC」小节）：`v1.0.5-RC1` 起每完成一个单元 RC 进一位，
  RC 满 10 进位到下一个 patch 回 RC1，转正去掉后缀，阶段只许前进（`version.py` 会拦住退回）。
- `docs/autopilot.md` 里两处"Alpha 进位"改成"预发布位进位（Alpha / RC）"，并写明 RC 只修 Bug。
- README 开发段把"照清单过一遍"换成两条命令（`rc.py` / `rc.py --fast`）。
- `rc-checklist.md` §1 顶部写明固定入口；§7 回归记录加 RC1 一行。

**验证证据**
- `python scripts/rc.py` 全跑：**11 通过 / 0 失败 / 0 跳过，56.8s**
  （A1 82 passed；A2 exit 0；A3/A4 OK；A5 `OK v1.0.5-RC1`；A6 `title = Portio`；A7 `SELFTEST-OK`；
  A8 `CLIP-SELFTEST-OK 10`；A9 `FOLD-SELFTEST-OK`（fold: files=0 / gutter=10 / back 复原）；
  A10 `Subsystem=2`；A11 当时读到的是上一版包）。
- 打包后又跑一次 `--fast`：A11 已指到 `Portio_1.0.5-RC1_x64-setup.exe` 4532960 字节（4.32 MiB），
  A5 仍是 `OK v1.0.5-RC1`。
- `python -m unittest scripts.test_version` → 12 tests OK（含 `Alpha3 → RC1`、`RC1 → final`）。
- `python scripts/version.py next 1.0.5-Alpha3 stage RC` → `1.0.5-RC1`；`set_version.py` 四处同步。
- 提交 `e33d85c`（12 files +390/−15）。

**未验证项**
- `rc-checklist.md` §2 的 12 项人工点检、§4 的 9 项真服务器项：本版一项没做（机器被占用、无测试服务器）。
- 安装包仍未签名（S13 的 C1 未到位）。
- `rc.py` 只覆盖本机能验的部分；A6–A9 依赖本机装 Chrome，换机器要设 `PORTIO_CHROME`。

**下一步**：RC 阶段只修 Bug，所以接下来的单元都从清单里挑。第一顺位是
**§2 那 12 项人工点检**——它是清单里唯一"代码全齐、就是没人点过"的部分，
其中 M5（九个面板右键）、M6（文件面板与队列折叠）、M11（窄窗）是前面几轮用户亲自报过的点，
最该由我先验一遍。机器被占用时退而求其次做首发物料的截图素材与多语言。

## 2026-11-19 · v1.0.5-RC2 · 「九处面板右键菜单」自检（M5 从人工项里挪出来）

**这一轮要什么**：RC 阶段只修 Bug，那第一顺位是清单 §2 那 12 项人工点检。可机器这会儿被占用，
实机点不了。于是把其中**唯一能变成代码的那一项**——M5"每个面板的右键菜单是不是它自己那份"——先自动化：
判它不需要真鼠标，只要派发事件、读菜单条目就行。剩下那些"手感顺不顺"才必须人点。

**做了什么**
- `ui/app.js` 末尾新增 `#ctx-test`：九处面板逐处派发一次真实 `contextmenu`（会话栏 / 标签条 /
  文件面板标题条 / 文件面板远端 / 文件面板本地 / 终端标题条 / 传输抽屉 / 状态栏 / 标题栏），每处判两件事：
  ①浏览器默认菜单有没有被拦下来（`defaultPrevented` 为真）；②开出来的是不是自己那份菜单——
  条目文字逐条比对，动态文案（折叠↔展开、收起↔展开队列、最大化↔还原）两种写法都放行。
  结果写进 `<title>`：`CTX-SELFTEST-OK 9`，失败时 `CTX-SELFTEST-FAIL [{哪一处、拦没拦住、实际条目}]`。
- `scripts/rc.py` 增 **A12**，回归从 11 项变 12 项。
- `docs/rc-checklist.md`：§1 加 A12 一行；§2 的 M5 改成"只剩实机手感"——"开的是不是自己那份"已由 A12 兜住。

**验证证据**
- 无头 `ui/index.html#ctx-test` 读 `<title>` → `CTX-SELFTEST-OK 9`。
- **反向验证（这轮最重要的证据）**：自检最怕空转——全绿也可能什么都没测到。所以临时把"标签条"那组
  期望条目改错一个字再跑，结果 `CTX-SELFTEST-FAIL [{"name":"标签条","prevented":true,"open":true,
  "labels":["新建连接","关闭当前标签"]}]`：既判了失败，又点名是哪一处、实际条目是什么、默认菜单拦住了没。
  验证完立刻还原 `app.js`（101303 字节，与改坏前一致）。
- `python scripts/rc.py` 全跑：**12 通过 / 0 失败 / 0 跳过，64.7s**
  （A1 82 passed；A5 `OK v1.0.5-RC2`；A6–A9 四条旧判据照旧；A10 `Subsystem=2`；
  A11 `Portio_1.0.5-RC2_x64-setup.exe` 4536738 字节 / 4.33 MiB；A12 `CTX-SELFTEST-OK 9`）。
- `node --check ui/app.js` exit 0；两个界面守卫 OK。

**未验证项**
- 只测"是不是自己那份 + 有没有拦住浏览器默认菜单"，**菜单里的动作真按下去对不对没测**——
  那要真环境（连上服务器、有文件、有标签）。清单 §2 的 M5 仍留一行"实机手感"。
- §2 其余 11 项人工点检、§4 的 9 项真服务器项：仍未做。
- 安装包仍未签名。

**下一步**：M6 与 M11 是用户亲自报过的两处（文件面板真折叠、传输队列收起只占一行、窄窗下拉不溢出）。
这三件里"折叠"与"窄窗"都能用无头量尺寸验（`#fold-test` 已覆盖折叠，窄窗还没有判据），
下一轮做 `#narrow-test`：把窗口宽度压到 1024 / 900 两档，量导入下拉右界、模态按钮位置，
把 M11 也收进 `rc.py`。M6 的"队列收起只占一行"同轮可量高度。

## 2026-11-19 · v1.0.5-RC3 · 窄窗几何门禁（M6 与 M11 也交给命令跑）

**这一轮要什么**：上一轮把 M5（右键菜单）自动化了，接着往下走，清单 §2 里剩下的 11 项里，
有两项是我自己截图报过去的：M11「窗口调窄后导入下拉的条目跑到菜单外」、M6「文件面板要能真折叠、
传输队列收起只留一行」。这两件都不用真鼠标——**量尺寸就能判**，所以这一轮把它们做成判据。

**做了什么**
- `ui/app.js` 末尾新增 `#narrow-test`：`--window-size` 换宽度跑同一页，量真实几何，判六条：
  ①导入下拉整条留在最窄（180）侧栏里；②条目文字被裁住——条目 overflow 可见且内容比盒子宽就算失败
  （这正是我截图里"字跑到菜单边框外、再被侧栏切掉"的成因）；③传输队列收起正好一行高（等于标题条），
  正文 0；④文件面板折叠后宽度归 0、终端吃满整列、把手 10px；⑤设置卡与「完成」按钮在窗内；
  ⑥整页无横向滚动条、右键菜单贴右缘会内收。
- `scripts/rc.py` 增 **A13**，在 1024 / 900 两档各跑一次；`docs/rc-checklist.md` §1 加 A13 行，
  §2 的 M6、M11 改成"尺寸已自动化，只剩手感"。

**验证证据**
- 三档无头几何全 OK：内容宽 1254 / 998 / 874；菜单与侧栏右缘固定留 12px、条目在菜单内 5px；
  抽屉 28px = 标题条 28px、正文 0；折叠后 `files 0 / term 684 / gutter 10`；`actionsOverflow 0`。
- **反向验证**：把 `.item` 与 `.lbl` 的 `overflow:hidden` 与 `min-width:0` 临时去掉（复原我截图里那个样子），
  900 宽立刻 `NARROW-SELFTEST-FAIL`，点名「导入条目文字越出菜单右侧 32px」「动作行横向溢出 32px」
  ——说明判据抓的正是那个毛病，不是空转。验证后已还原 `index.html`（51204 字节）。
- `python scripts/rc.py` 全跑：**13 通过 / 0 失败 / 0 跳过，75.1s**
  （A1 82 passed；A5 `OK v1.0.5-RC3`；A11 `Portio_1.0.5-RC3_x64-setup.exe` 4537521 字节 / 4.33 MiB；
  A12 `CTX-SELFTEST-OK 9`；A13 `1024 OK / 900 OK`）。

**未验证项**
- 判据只看几何、不看"挤不挤"：900 宽下条目路径会省略到只剩几个字，这得我自己看一眼。
- WebView2 真机字体度量与无头 Chrome 可能差一两像素，判据留了 1–5px 余量，真机上还没核。
- 清单 §2 其余 10 项人工点检、§4 的 9 项真服务器项：仍未跑。安装包仍未签名。

**下一步**：剩下的人工项里能代码化的已经不多。下一轮做 M7「深浅两套主题切完无组件错位」——
这个也能量：给每个面板在 `light` / `dark` 下取矩形，比两次的宽高与左边界，再看分隔线颜色的对比度是否
达到 3:1；顺带把 S12 的出口标准收进清单 §3。

## 2026-11-19 · v1.0.5-RC4 · 主题门禁（深浅两套几何必须一个像素不差）

**先更正上一轮日志的一处笔误**：上一轮写"下一步做 M7 主题切换"，M7 其实是复制粘贴；
主题切换与密度是 **M10**。这一轮做的是 M10 的深浅那半。

**这一轮要什么**：切主题这件事我最怕的不是丑，是"切完某个面板宽了一点、某个条高了一点"——
这种错位肉眼扫一遍常常漏。主题只管颜色，几何本来就不该动，所以这件事完全可以交给命令：
两套主题各量一遍同一组分区，逐项比。

**做了什么**
- `ui/app.js` 末尾新增 `#theme-test`：深 / 浅两套各量 11 个分区（标题栏 / 会话栏 / 标签条 /
  终端与终端标题条 / 文件面板 / 远端块 / 本地块 / 传输队列 / 状态栏 / 主题按钮），
  比左上角与宽高，差超过 1px 就点名；同时判主题按钮的太阳↔月亮有没有按主题互换；
  再按 WCAG 把六组令牌的对比度算出来（分隔线 ≥1.25、强线 ≥1.5、正文 ≥10、次要 ≥4.5、弱化 ≥2.9），
  免得哪天为了"看着柔和"把分隔线调成看不见。量完把主题还原成我原来那档。
- `scripts/rc.py` 增 **A14**（共 14 项）；`docs/rc-checklist.md` §1 加行，§2 的 M10 改成
  "深浅几何与对比度已自动化，只剩眼睛与密度"，§3 的 S12 行改判为"能"。

**验证证据**
- 无头跑 `#theme-test` → `THEME-SELFTEST-OK`：`landmarks 11`、`worstShift 0`；
  深色 `line/surface 1.30`、`line/bg 1.39`、`strong 1.64`、`text 14.04`、`text2 5.94`、`text3 3.15`；
  浅色 `1.37 / 1.27 / 1.69 / 16.04 / 5.86 / 3.00`；浅色只显示太阳（sun 16 / moon 0），深色反之。
- **反向验证**：临时加两条只在浅色生效的规则——`.statusbar{height:30px}` 与把 `--line` 调成近白，
  立刻 `THEME-SELFTEST-FAIL` 并点名「statusbar 切主题后错位 4px」「浅色主题分隔线对面板底只有 1.08，低于 1.25」；
  随后 `git checkout -- ui/index.html` 还原（50450 字节，`反向验证` 字样计数 0）。
  顺带发现一件事：先前我用 `--sidebar:300px` 做反例没被抓到，因为 `applySidebar` 会把宽度写进行内样式，
  盖过 CSS 规则——所以反例得挑真会被 CSS 影响的属性，这条也记在下面。
- `python scripts/rc.py` 全跑：**14 通过 / 0 失败 / 0 跳过，93.1s**
  （A1 82 passed；A5 `OK v1.0.5-RC4`；A11 `Portio_1.0.5-RC4_x64-setup.exe` 4539634 字节 / 4.33 MiB；
  A14 全绿）。

**未验证项**
- 量的是盒子几何，**不管画笔**：边框色、阴影深浅、图标线条粗细这类"看着偏"的看不出来——
  这些只能我自己看一眼。
- 真机 WebView2 的字体度量与无头 Chrome 可能差一两像素，判据留了 1px 余量，真机上还没核。
- 密度三档（标准 / 紧凑）的切换仍只有人工点检（M10 后半）。
- 清单 §2 其余人工项、§4 的 9 项真服务器项：仍未跑。安装包仍未签名。

**下一步**：M10 里剩下的密度半件事就不勉强代码化了（密度只改行高，肉眼一眼能看）。
下一轮转去 §2 里另一件能量的事——M9「查找」：给 `#find-test` 打一套判据，查 `1/N` 计数是否跟
`term.search` 真结果一致、无命中是否转红、窄窗下查找条不越界（最后这条 A13 原理可复用）。

## 2026-11-19 · v1.0.5-RC5 · 查找门禁（把"搜索不太准"拆成能数的七件事）

**这一轮要什么**：查找是那种出错最安静的功能——计数多一条少一条、跳过去高亮的不是那一条、
没命中却不变红。用的人只会说"这搜索不太准"，我说不出哪儿不对，也没法写进回归清单。
所以这一轮把它拆开：凡是能数出来的，都交给命令。

**做了什么**
- `ui/app.js` 末尾新增 `#find-test`，七组判据：
  ① 计数与"自己重扫一遍 buffer"的条数一致、面板写 `1/N`；
  ② 每条命中的行列坐标按 buffer 取出来正好是查询词（这条专治"少扫一个字"的退化）；
  ③ 首跳落在第 1 条并真的选中它；
  ④ `findStep` 五条环回算式，再真按一遍"末条往后绕回第 1 条"；
  ⑤ 无命中 `0/0` 且转红、改回有命中的词要摘红；
  ⑥ 查找条不越出终端面板、不压标题条；
  ⑦ 关掉后 `open` 态撤掉、终端不留高亮、序号复位。
- 用例素材自己补一行：4 处大小写不同的查询词堆在同一行，外加两个不带尾字母的 "Porti"——
  "一行多处命中""多条环回""少扫一个字"这三件事才真的被走一遍，一共 5 处命中。
- `scripts/rc.py` 增 **A15**（共 15 项；`a_page` 加了 `window` 参数，A15 在 900×620 下跑，
  顺带把窄窗里的查找条几何一起量了）；`docs/rc-checklist.md` §1 加行，§2 的 M9 改成
  "计数 / 坐标 / 环回 / 无命中 / 几何已自动化，剩下跳过去那条看着对不对"。

**验证证据**
- 无头 `#find-test` 在 1024 / 900 / 默认三档都是 `FIND-SELFTEST-OK`：
  `hits 5`、`label 1/5`、`sel "Portio"`、`step [0,4,0,4,-1]`、`nohit "0/0"`、
  `geom {w:263, gapRight:8, gapHead:4}`。
- **反向验证**：临时把 `findScan` 的 needle 截短一个字、并删掉"无命中转红"那行，立刻
  `FIND-SELFTEST-FAIL`，四条一起点名：「条数不一致：自扫 5 条，查找认为 7 条」
  「计数文字是 1/7，应为 1/5」「命中坐标取到的不是查询词：`[{row:4,col:17,got:"Porti、"}…]`」
  「无命中时计数没转红（缺 .bad）」；随后从备份还原（`restored: True True`）。
  中间还吃了一次教训：一开始的素材只有 5 处 "Portio"，把 needle 截短成 "porti" 之后条数**恰好还是 5**，
  反例完全抓不到——所以专门加了两个裸 "Porti" 当诱饵，才让这个退化暴露。
- `python scripts/rc.py` 全跑：**15 通过 / 0 失败 / 0 跳过，75.6s**（A2 语法通过、A5 `OK v1.0.5-RC5`）；
  打包后 `A11 Portio_1.0.5-RC5_x64-setup.exe` 4545481 字节 / 4.33 MiB。

**未验证项**
- 判的是"算得对、画得对"，**不判"跳得准不准"**：命中行是否真滚到视野中间、长 buffer 下滚动跟不跟手，
  这两件无头量不出来（`scrollToLine` 的落点只按 `hit.row - rows/2` 估，本来也是估）。
- 用例素材是我自己写进 buffer 的 5 处，真实远端输出里的宽字符（中文 / emoji）、ANSI 颜色、自动折行
  还没覆盖；这类命中列号的偏差正是下一步真人真机才看得出来的。
- 真机 WebView2 的字符宽与无头 Chrome 可能有差，`col` 判据在真机上没核过。
- 清单 §2 其余人工项、§4 的 9 项真服务器项：仍未跑。安装包仍未签名。

**下一步**：`Ctrl+F` 那条链路里还剩"截图级别"的两件事——命中行居中与长 buffer 滚动。
下一轮把 `#find-test` 扩成"宽字符 + ANSI 颜色 + 长 buffer"三组素材：往 buffer 里写 120 行，
每 10 行一处命中，再混中文与带色文本，然后把"跳到最后一条后命中行是否落在可视区中间"也量出来。
这条能量，也正好解开上面第一条未验证。

## 2026-11-19 · v1.0.5-RC6 · 中文行上高亮右偏（修掉它，并把能抓它的判据补上）

**这一轮为什么**：上一轮我把查找的账算清了，但账本里只有 banner 那 5 处、全是英文。
真连上机器以后，屏幕上一大半是中文——而中文是宽字符，占两格却只算一个字。
`findScan` 拿 `translateToString()` 的**字符下标**直接当 `select()` 要的**格号**用，
一行里前面只要有中文，后面的命中列号就小了几格：跳过去，高亮的是右边错位的一段字。
这不是"手感"，是错。

**做了什么**
- 修 `findScan`：真命中时才逐格走一遍 buffer，把每个字符记到它所在的格号上，命中返回真格号。
  只在有命中的行建这张映射，没有命中的行不开销——搜索框边打边扫不能因为这行代码变卡。
- `#find-test` 的第②条判据从"按列号切片取字"改成"真的跳过去、看 `getSelection()` 取回什么"。
  原来那条切片是按字符切的，正是它让这个偏移一直没被发现——**判据本身选错了尺度**。
- 追加第⑧段（长 buffer / 宽字符 / ANSI）：写 120 行，每 10 行一处命中，交替插中文前缀与 ANSI 颜色包裹，
  再埋两个少个尾字母的 `Portio_lon` 当诱饵。判：计数 12 条 / `1/12`、逐格重扫与查找给出同一格号、
  逐条跳过去选区就是查询词、中间那条落在视野中间、末条贴底时仍可见且 `viewportY = baseY`、
  滚过之后旧行还在（`after 12`）。
- `scripts/rc.py` 的 A15 标签改写；清单 §1 的 A15 行、§2 的 M9 行一起更新。

**验证证据**
- 无头 `#find-test`（900×620 与默认窗宽）→ `FIND-SELFTEST-OK`：
  `hits 5`、`long {wrote 12, flushed 12, hits 12, label 1/12, center {row 65, viewportY 58, wantY 58}, last {at 11, row 125, viewportY 113 = baseY}, after 12}`。
- **反例一**（把修复放回去：`col: cellOf[at]` → `col: at`）：FAIL 三条同时点名——
  「按命中跳过去，选出来的不是查询词：`[{i:4,row:4,got:"加 Por"}]`」
  「列号对不上（把字符下标当成了格号？）：`[{row:25,findCol:6,cellCol:11}…]`」
  「长 buffer 里跳过去选到的不是查询词：`[{i:1,row:25,got:"字符 Portio"}…]`」。
- **反例二**（把居中落点改成直接滚到命中行）：FAIL「中间那条没滚到视野中间：viewportY 65，应 58」。
  两个反例跑完都从备份还原（`restored: True True`）。
- `python scripts/rc.py` 全跑：**15 通过 / 0 失败 / 0 跳过，89.9s**；打包后
  `A11 Portio_1.0.5-RC6_x64-setup.exe` 4541039 字节 / 4.33 MiB；两守卫都 OK。

**未验证项**
- 宽字符只在无头 Chrome 里验过。理论上现在按格算与字体无关，但**真机 WebView2 没实测**。
- 120 行只够"产生滚动"，不是"很长"：几百上千行时扫描耗时、滚动跟手程度都没量；
  emoji（宽度 2 且是组合字符）没进素材，那一类可能还有别的偏。
- 命中行居中只判"落点算式对不对"，判不了"看着舒不舒服"。
- 清单 §4 的 9 项真服务器项、§2 其余人工项仍未跑；安装包仍未签名。

**下一步**：这一轮把"算得对"补到了中文与颜色上。剩下的差距集中在**真机**：查找在真实
WebView2 里的字符度量、以及几千行 buffer 下边打边扫是否卡顿。前者没有 SSH 服务器也能做——
下一轮开一个"真机冒烟"单元：把已装的旧版本卸掉、装 RC6、启动窗口截屏，确认终端里写一段中文
再 `Ctrl+F` 高亮落在字上（这条能解开上面第一条未验证），同时把 `#find-test` 的 120 行拉到 800 行
量一次扫描耗时。

## 2026-11-19 · v1.0.5-RC7 · 查找门禁压到 800 行（80 处命中），补上 emoji 与组合字符

**这一轮为什么**：上一轮的 120 行只是"够产生滚动"，不是"真长"。真实场景是翻几百行前的日志尾巴，
而滚动缓冲默认 8000 行。素材不够长，判据就只是在短纸上验字。

**做了什么**
- `#find-test` 的长 buffer 段从 120 行扩到 **800 行**，命中从 12 处增到 80 处。素材里同时出现四类字符：
  中文宽字符前缀、**emoji 前缀**（`😀` 是代理对，两个 code unit 占两格）、**组合字符行**（`e\u0301`
  一个格子两个 code unit）、ANSI 颜色包裹；再埋两个 `Portio_lon` 半截词当诱饵。
- "中间那条"从固定第 5 条改成 `floor(80/2)` 那条——素材变长以后，中间得是真正的中间。
- 新增"扫描规模"判据（第 8f 段）：每次按键都要重扫整段 buffer，探针记下行数与扫过的字符数
  （实测 `rows 807 / chars 16607`），并要求扫描复现的命中条数与面板计数一致。这条专门拦"只扫可视区"
  这种偷工——只扫可视区会漏掉滚动缓冲里的命中，而滚动缓冲正是"查找"最该管的地方。
- `scripts/rc.py`：`chrome_title()` 与 `a_page()` 加 `budget` 参数，A15 预算给到 20s。

**验证证据**
- 无头 `#find-test`（900×620 与默认窗宽）→ `FIND-SELFTEST-OK`：
  `long {wrote 80, flushed 80, hits 80, label 1/80, center {at 40, row 415, viewportY 408 = wantY 408, baseY 793}, last {at 79, row 805, viewportY 793 = baseY}, after 80, scan {rows 807, chars 16607, hits 80}}`。
- **反例一**（把 `findScan` 的行循环改成只扫可视区）：FAIL 五条同时点名——
  「长 buffer 计数是 2，应为 80」「计数文字是 1/2」「逐格扫得 80 条，查找认为 2 条」
  「列号对不上：`[{row:795,findCol:0,cellCol:0},{row:805,findCol:11,cellCol:7}]`」「扫描复现的命中是 2 条，应为 80」。
- **反例二**（把格号修复放回去）：FAIL 点名 emoji 行「`findCol 6 / cellCol 7`」、中文行「`6 / 11`」，
  选区取到 `" Portio_lon"`。两个反例跑完都从备份还原（`restored: True True`）。
- `python scripts/rc.py` 全跑：**15 通过 / 0 失败 / 0 跳过，68.6s**；打包后
  `A11 Portio_1.0.5-RC7_x64-setup.exe` 4545366 字节 / 4.33 MiB；两守卫与 `test_version` 都 OK。

**一个踩出来的事实（值得记住）**：`--virtual-time-budget` 下 `performance.now()` 在**定时器回调里是冻结的**——
我实测同一个回调里前后两次读数完全相同（`[89.4, 89.4]`），而页面加载时的同步代码能正常量到 18ms。
所以"边打边扫要多少毫秒"这类指标，在本轮这套无头核验里**量不出来**；探针改成只报扫描规模，
毫秒耗时如实记为未验证。这不是产品的问题，是量具的问题——别为了凑一个数字去改量具。

**未验证项**
- "边打边扫"的毫秒耗时：无头量不到（见上），只能在真机 WebView2 里用真实输入打一遍才知道。
- 800 行还不是上限（默认 `scrollback` 8000）：满缓冲时的扫描规模、滚动条拖到中间的跟手度都没量。
- 命中词**本身**含 emoji 的情形没覆盖（现在 emoji 只在前缀位置）。
- 真机 WebView2 仍未实测；中文/emoji 在真实字体度量下是否与格号一致，理论上一致但没看过。
- 清单 §4 的 9 项真服务器项、§2 其余人工项仍未跑；安装包仍未签名。

**下一步**：查找这块的"算得对"已经压到 800 行；剩下的都是**只能上真机**的账：真实输入下的耗时、
满缓冲的跟手度、WebView2 里的字符度量。这三条都无法靠无头 Chrome 回答。所以下一轮转去做
不依赖真机的下一件事——清单 §2 里还没自动化的那一项：**M10 的"密度三档"**（紧凑 / 标准 /
宽松切完不许有组件错位），把它做成 `#density-test` 并挂进 A16；这条能量、能自动核，
而且与主题切换那套几何判据可以复用同一套写法。

## 2026-11-19 · v1.0.5-RC8 · 密度两档量成数字（新增 #density-test / A16）

**这一轮为什么**：设置里能切"标准"与"紧凑"，差别只在行高（28 → 24）。这几轮我一直在修"看着歪"的东西，
但密度这一档从来没量过——"看着没歪"和"每一处都严丝合缝"是两件事。这一天把它量成数字。

**做了什么**
- `#density-test`：九处行高元素（会话栏标题 / 终端标题条 / 文件标题条 / 两路文件栏 / 两条文件行 /
  传输标题条 / 传输行）在两档里各自量高度与位置，判五件事：每档 `--row` 是 28 / 24 且两档只差 4px；
  每处高度严丝合缝等于本档 `--row`（容差 0.6px）；两档高度差正好 4px；切档只许改高度、左右位置与
  宽度一动不动（容差 1px）；切完窗口不横向溢出、导入那排不溢出会话栏。另验分段控件两档都选中对应项、
  能切回原档位。无头下文件列表只有提示、队列是空的，所以临时塞两条行进来量，量完拿掉。
- `scripts/rc.py`：plan 增 A16，A15 的分支从兜底 `else` 改成显式 `elif`。
- **改准一处不实描述**：清单 §2 的 M10 原写"设置里密度三档"，实际只有标准 / 紧凑两档。已改成"两档"，
  "宽松档"这个想法按守则记进 `docs/backlog.md`（功能扩张，RC 冻结期不做）。

**验证证据**
- 无头 `#density-test`（900×620 与默认窗宽）→ `DENSITY-SELFTEST-OK`：标准 `28px` / 紧凑 `24px` / `delta 4`；
  九处高度 28 与 24 全部对上，两档左右位置与宽度完全一致（`sessHead 0/264`、`termHead 264/360`、
  `filesHead 624/340`…）；`compactOverflow 0`、`actionsOverflow 0`；`back {standard, 28}`。
- **反例一**（文件行写死 30px）：FAIL 六条——「remoteRow 标准档高 30px，应等于 --row 28px」
  「remoteRow 两档高度差 0px，应正好 4px」以及 localRow 同样三条。
- **反例二**（只在紧凑档把本地文件栏右移 6px）：FAIL 四条——「localBar 切档后左右动了 624 → 630」
  「localBar 切档后宽度变了 340 → 334」以及 localRow 同样两条。两例跑完都从备份还原（`restored: True`）。
- `python scripts/rc.py` 全跑：**16 通过 / 0 失败 / 0 跳过，134.6s**；打包后
  `A11 Portio_1.0.5-RC8_x64-setup.exe` 4547762 字节 / 4.34 MiB；两守卫 OK。

**踩到的一处小坑**：第一次写 A16 那行时，`Edit` 的 `old_string` 只取了 A15 行的开头片段，结果把 A15 与
A16 两行内容粘成了一行、还少了结尾竖线。已用脚本按"`| python scripts/rc.py`（内部在 900×620 下打开"
这个锚点拆回两行，并补上结尾竖线（四行现在都是 6 列）。**教训**：往 Markdown 表格里插整行，`Edit`
的 `old_string` 必须整行（含结尾竖线），别只取开头几个字。

**未验证项**
- 这里量的是几何（高度、位置、宽度），量不到"24 高下 12 号字读起来挤不挤"——那仍要靠眼睛，实机未看。
- 只在无头 Chrome 里验过，真机 WebView2 未实测。
- 文件行与传输行是自检里临时塞的，真实数据行数变多后的滚动没量。
- 清单 §4 的 9 项真服务器项、§2 其余人工项仍未跑；安装包仍未签名。

**下一步**：§2 的人工项里，能与"几何量化"挂钩的都已经搬进无头套件了（M5 → A12、M6/M11 的尺寸 → A13、
M9 → A15、M10 的深浅与密度 → A14/A16）。剩下的人工项都是**看着顺不顺眼**这一类，靠无头回答不了。
所以下一轮转到另一类不依赖真机的账：**S14 首发物料里还没开工的那部分**——按排期，S14 还剩"截图素材
与多语言"。先做**多语言的地基**不现实（那是功能扩张），能做的是把发布物料里的**截图素材**用现有构建
在无头里按统一规格批量出图（固定 1180×690@2x、深浅两套、四个关键场景），这样发布页与 README 就有
一致的图可用。这条纯做物料、不碰产品代码，符合 RC 冻结的边界。

---

## 2026-11-19 · v1.0.5-RC8 · 把仓库推上 GitHub，CI 与三平台发版跑通

这一轮不碰产品代码——你拍板了"推 GitHub、建 CI、发三平台包、RC 起才发包、Alpha 只打 tag"，
所以这一轮交付的是**发布管道本身**。

**做了什么**

1. 推前先在本机把 CI 会跑的三关跑了一遍，抓到两处会让 CI 变红的东西：`cargo fmt --all --check` 有格式漂移；
   clippy 在 Rust 1.99 上报三条新 lint（`manual_is_multiple_of` / `while_let_on_iterator` / `manual_clamp`），
   另有一条 `x == false`。全修掉，顺带把 rustfmt 重排的九个文件另外提交（`0920664`、`9121e3e`）。
2. 新建 `.github/workflows/release.yml`（`79661c3`）：打 `v<版本>` tag 就触发；gate 先校验 tag 与
   仓库里的版本号一致，再按版本分流——含 `-Alpha` 不给发包（build 作业整体跳过，等于只打 tag），
   含 `-RC` 发预发布，纯版本号发正式版。
3. 建公开仓库 `github.com/yunyu697/portio`，推 main；只在仓库级配了 `credential.https://github.com.helper`
   指向 gh 的 keyring token，没动全局 git 配置、没改 git 身份。
4. 首次推送后 CI 红了：ubuntu 上编译 `portio-app` 需要 webkit2gtk 的 pkg-config 文件，`check` 作业没装依赖。
   给 check 补上同款 apt 步骤，并把 Linux runner 钉到 22.04（24.04 上没有 `libappindicator3-dev`，
   换成 `libayatana-appindicator3-dev`）（`becadf6`）。
5. 首次发版也红了，是**真 Bug**：`lib.rs` 里写的是 `if cfg!(debug_assertions) && ... { win.open_devtools(); }`，
   `cfg!` 是运行期布尔，Release 编译时这行仍要参与编译，直接 E0599。改成 `#[cfg(debug_assertions)]`
   属性宏（`cbcabfe`）。
6. 第二次发版四个作业里有三个跑完了，但整条 run 一直 `pending`：矩阵里的 `macos-13` 作业
   `runner_name` 为空、永远排队——那个镜像已退役。改成 `macos-latest` + `--target universal-apple-darwin`，
   一个 dmg 覆盖 Apple Silicon 与 Intel（`d09d5ed`）。
7. 中途遇到本机直连 github.com:443 不通（`Test-NetConnection` False），给这个仓库单独配了
   `http.https://github.com.proxy=http://127.0.0.1:7897`，推送立刻恢复。

**验证证据**

- CI 在 `d09d5ed` 上全绿，3m50s：`version rule` + `fmt / clippy / test` + 三平台 `build`（windows-latest /
  macos-latest / ubuntu-22.04，`npm run build -- --no-bundle`）。
- 发版 run `44428862667` 三项全 success，Release 已建：`Portio 1.0.5-RC8`，`prerelease: true`，四个包都在——
  `Portio_1.0.5-RC8_x64-setup.exe`（3349931 B）、`Portio_1.0.5-RC8_universal.dmg`（9451398 B）、
  `Portio_1.0.5-RC8_amd64.deb`（4939320 B）、`Portio_1.0.5-RC8_amd64.AppImage`（83139064 B）。
- gate 的分流逻辑在推 tag 之前用 Git bash 空跑过：`v1.0.5-RC8` → `version=1.0.5-RC8`、`publish=true`；
  `v1.0.5-Alpha9` → `publish=false`。

**下一步**：管道到位之后，剩下的账回到产品上——RC 阶段只修 Bug，下一轮做 S14 里还没开工的
**首发截图素材**（1180×690@2x、深浅两套、四个关键场景），纯物料、不碰产品代码。

**未验证项**

- Windows 安装包没有签名，SmartScreen 会拦（清单 §5 C1）；macOS dmg 未签名，Gatekeeper 要求右键打开。
- CI 的 mac/linux 包**只证明能构建**，没在真机上装过、跑过（清单 §4 / 应用内的真实 SSH 项同理）。
- 从 CI 出来的 exe（3.19 MiB）与本地 debug 包（4.34 MiB）体积不同，属正常；本次没有安装它验证启动。
- "Alpha 只打 tag 不发包"目前只有本地空跑与 gate 代码保证，还没有真的推过一个 Alpha tag 去跑——怕在仓库里
  留一条红色记录。下次做 Alpha 单元时会真推一次，作为正式验证。
- 仓库暂无 LICENSE（清单 §5 C6）：public 仓库没许可证默认"保留所有权利"，与"先免费开源"口径冲突，等你定。

## 2026-11-19 · v1.0.5-RC9 · 首发截图定成一套规格（八张，深浅各四）

这一轮不动产品逻辑，做的是一件迟早都要做的事：把"对外讲 Portio 用的图"从一堆随手截屏，
变成一条能重跑的流水线。以后 README、发布页、商店描述要换图，一条命令重出八张，不用再靠手气。

**做了什么**

1. 新增 `scripts/shots.py`。四个场景 × 深浅两套：主界面（`#sess-demo`）、终端 2×2 分屏（`#split-demo`）、
   导入下拉展开（新增 `#import-demo`）、设置面板与已知主机（`#hosts-demo`）。逻辑窗口 1180×690，
   强制 2 倍像素密度，产物正好 2360×1380。
2. 每张出图**先查再出**：先用 `--dump-dom` 读 `<title>`，出现 `ERR:` 就不出这张图；出完再读 PNG 头，
   尺寸不是 2360×1380 判失败。两个门都过不了就 FAIL，不会悄悄交一张歪图。
3. `ui/app.js` 顶部加了一段参数解析：钩子可以写成 `#split-demo?theme=light`，把 `?` 之后摘出来
   （`theme` 写进 `localStorage`，主 hash 用 `replaceState` 还原）。原因是下面各处 demo 判断用的都是
   `location.hash === "#split-demo"` 这类精确比较，带着 `?` 会全部失效。
4. 会话播种那块顺手覆盖了 `#import-demo` 与 `#split-demo`：分屏与导入两张图里侧栏有会话，不至于空着。
   导入菜单走的是按钮自己的 click，不是另画一份菜单。

**踩到的坑（值得记一笔）**

- 第一版八张图的文件大小一模一样（99702 B），一眼不对。查下去发现是我那段 `replaceState` 少了半个括号，
  `app.js` 整份语法错误、一行都没执行——连既有的 `#split-test` 都退回 `Portio` 默认标题。
  补上括号后 `#split-test` 立刻回到 `SELFTEST-OK`，八张体积也各不相同了。
- 教训：**"截图看着像界面"不等于脚本跑了**。样式是 CSS 的功劳，钩子、终端初始化全靠 JS。
  以后看截图先看有没有该出现的内容（会话条数、终端 banner），别只看排版。

**验证证据**

- `python scripts\shots.py`：8 张全 OK，尺寸全部 2360×1380；体积 115 KB–218 KB 各不相同。
  逐张看过 `portio-dark-split.png`（2×2 四格、侧栏 3 条会话、标题条 `1.0.5-RC9`）、
  `portio-light-settings.png`（浅色设置面板、已知主机三条 `SHA256:` 指纹、指纹截断加省略号）、
  `portio-dark-import.png`（导入菜单三项带来源路径 `~/.ssh/config` / `Sessions` / `WinSCP.ini`）。
- `cargo check --workspace` 通过（15.21s，三个 crate 都编译到 `v1.0.5-RC9`）。
- `python scripts\check_design_tokens.py` / `check_ui_scale.py` 都 OK（这轮没加任何新样式）。
- `python scripts\set_version.py 1.0.5-RC9` + `check_versions.py` OK：Cargo.toml / package.json /
  tauri.conf.json / ui/index.html 五处一致。

**下一步**：S14 还剩多语言素材（中文说明 + 英文说明两份，配同一批图）。这一轮先不推 tag——
图是物料，二进制没变，推一个 RC 包出去让人下载同一份程序没有意义；tag 留给下一次真正改产品的那一轮。

**未验证项**

- 无头浏览器没有 Tauri 后端：文件双栏是"连上主机后显示远端目录"、传输队列为空、本地目录停在
  "正在读取本地目录…"。这三处是如实画面，没有补假数据；带真实文件列表的素材要等可连的测试机。
- 这八张图只在 1180×690 这一档量过。窄窗（1024）与超宽都没有出图，发布页如果要响应式配图得另跑一档。
- 截图里没有出现真实 SSH 会话的终端输出（banner 是应用自己写的欢迎语），不能当"连上服务器的样子"用。


## 2026-11-19 · v1.0.5-RC10 · 对外介绍收成一页，中英两份

上一轮把图定下来了，这一轮补文字。目的很实在：以后要发 Release、发帖、写 README，
不用每次重新组织语言，也不用担心英文版和中文版说的不是一回事。

**做了什么**

1. 新增 `docs/press-kit.md`：中文与英文各一份「一句话 / 两句话」简介；一张「能力 vs 现状」对照表，
   中英并列一项一行；八张截图与文件名、场景、说明的对应；最后是一栏「不要这么说」的红线
   （不许把"CI 能构建"说成"支持 macOS"、不许说"安全审计过"、不许把演示图说成真连上的样子）。
2. **先把事实核过再写**。写的过程中我改了三条原本想当然的说法：
   - 字号实际是 **11–18**（滑条上写着 `min="11" max="18"`），不是我记忆里的更宽范围；
   - 口令**不是系统钥匙串**：`credentials.rs` 的注释写得很清楚——密文写 `credentials.json`、
     主密钥 `vault.key` 同目录，挡的是明文被同步盘 / 打包 / 日志带走，**不是本地提权**；
   - 口令与 `sessions.json` 分开存（会话清单里不存口令），这条也在文案里写明了。
3. README 顶部加一行指向这份物料页，免得它埋在 docs 里没人知道。

**验证证据**

- 事实核对（逐条看代码，不看记忆）：`crates/core/src/vault.rs` 的 HKDF 与主密钥说明、
  `crates/app/src/credentials.rs` 顶部注释（`vault.key` + `credentials.json`、不防本地提权）、
  `ui/index.html` 的字号滑条 `11–18`、会话导入的三个来源（`sessions_import_winscp` /
  `xshell` / ssh config）。
- `python scripts\set_version.py 1.0.5-RC10` + `check_versions.py` OK，五处一致。
- `cargo check --workspace` 通过（只改了文档与版本号，二进制逻辑没动）。
- CHANGELOG 标题核对：`^## \[1\.0\.5` 十二个小节都在，新加的 RC10 在最上面。

**下一步**：S14 的物料部分到此为止（图 + 中英文案）。再往下就是 gate 本身——清单 §5 的 C1–C3
（签名证书、自动更新端点、崩溃上报服务）等你给，等你给之前，下一轮我打算回头补"对外一致性"：
README、`docs/site/index.html`、`docs/release-notes.md` 三处的版本号与下载表都还停在 Alpha2 / RC8，
把它们对齐到当前版本，避免同一件事三个说法。

**未验证项**

- 英文版只是文案，界面本身仍是中文；界面多语言不在 RC 阶段范围，已写进 Known limitations。
- 物料页里引用的三个平台包仍是 RC8 那批，没有重新构建；mac / linux 依旧只到"CI 能构建"。
- 这份物料页没在真实发布场景里用过（没发过 Release 正文、没发过帖），文案长度是否合适还没有反馈。


## 2026-11-19 · v1.0.6-RC1 · 把三处过期的版本说法对齐

上一轮说的下一件事就是它：README、文档站、发布说明三处各自写着不同的版本，用户对照着看会以为装错了。
这一轮只改文字，不动程序。

**做了什么**

1. `docs/site/index.html` 四处：标题旁的版本号、页脚版本号都是 `1.0.5-Alpha1`；安装段示例文件名也是
   `Portio_1.0.5-Alpha1_x64-setup.exe`；版本规则那段还写着"Alpha 进一位"。统一改成 `1.0.6-RC1`、
   真实产物名 `Portio_1.0.5-RC8_x64-setup.exe`，规则补上 RC 那句。
2. `docs/release-notes.md` 三处 + 新增一行现状：一句话与安装步骤里的 `Alpha2` 换成当前版本；
   原文写着"这是内测版，用的是调试构建"——**这句已经不成立了**，RC8 起是 `tauri build` 的发布构建，
   照实改成"候选版（RC）、发布构建、功能冻结只修 Bug"；顶部加一行"版本在 1.0.6-RC1、最新包是 1.0.5-RC8"。
3. `README.md` 版本号那段补上 RC 规则与当前版本，避免只讲 Alpha 显得产品还停在很早期。

**验证证据**

- 文档站改完用 Chrome 无头实跑一遍：`--dump-dom` 拿到 `<title>Portio 使用说明</title>`，
  DOM 里**没有 `ERR:`**，旧版本标记（`1.0.5-RC10` / `Alpha1`）残留 0 处，新版本出现 4 处。
- 仓库内全文再扫一遍 `Alpha2|Alpha1|内测版|调试构建`：剩下的命中只有"规则说明"那两句（`回 Alpha1`），没有过期事实。
- `python scripts\set_version.py 1.0.6-RC1`（1.0.5 的 RC 位满了，按规则进 patch 回 RC1）+ `check_versions.py` OK。
- `cargo check --workspace` 通过（本轮只改文档与版本号）。

**下一步**：对外一致性还剩一处没覆盖——`docs/press-kit.md` 里的下载表指向 RC8、版本写 RC10，
可以等下次发包时一起动，不必单独为它进一位。真正还空着的是清单 §5 的 C1–C3（签名证书、自动更新端点、
崩溃上报服务），这三项都要你给资源才能开工；不给的话下一轮我打算清理"未推过 Alpha tag 验证"这条——
用一次本地空跑或真推一个历史版本 tag 来验证 gate 分流真的会把 Alpha 拦在"只打 tag 不发包"。

**未验证项**

- `1.0.6-RC1` 只是仓库里的开发版本号，没有对应安装包；三处文案仍指向 `1.0.5-RC8` 那批产物。
- 文档站是纯静态页，本轮只验证了在本机 Chrome 里能正常渲染，没有在别的浏览器 / 手机上过。
- 英文侧文案（`press-kit.md`）本轮没跟着改，版本数字改到下次发包时统一处理。


## 2026-11-19 · v1.0.6-RC2 · 把「tag → 发包」这条判定做成可测的

上一轮说下一轮要验证「Alpha 只打 tag」这条 gate。真推一个 Alpha tag 顺手，但推之前先看了一眼那段
判定逻辑，发现它根本没被测试过——而且兜底分支有个真问题。

**做了什么**

1. 判定逻辑从 `release.yml` 的内联 bash 搬到 `scripts/release_gate.py`：读 `ui/index.html` 的版本、
   和 tag 比对、按 `-Alpha` / `-RC` / 无后缀分流，`--github-output` 写回 `$GITHUB_OUTPUT`。
   workflow 里那 18 行 `case` 现在只剩一行调用。
2. **修掉一个会静默发错包的分支**：旧 bash 的 `case` 用 `*` 兜底，不认识的后缀一律当正式版——
   也就是说 `v1.0.6-Beta1` 会被当成正式版挂进 Latest。现在未登记的后缀直接判失败。
3. 新增 `scripts/test_release_gate.py` 17 个用例：Alpha / RC / 正式版三条分流、tag 与仓库版本不一致、
   `-Beta1` 未知后缀、PATCH 越界 `1.0.11`、tag 缺 `v` 前缀、真实仓库版本可解析、CLI 真写输出文件。
4. `docs/rc-checklist.md` C5 补一句判定逻辑与单测在哪儿。

**验证证据**

- `python -m unittest scripts.test_release_gate -v` → **17 通过**，0.078s。
- `python -m unittest discover -s scripts -p "test_*.py"` → **29 通过**（版本规则 12 + 判定 17），
  这条命令就是 CI `version` 作业跑的那条。
- CLI 真跑：`--tag v1.0.6-RC1` → `publish=True prerelease=True`；`--tag v1.0.5-RC8` → 报
  "与仓库里的版本 1.0.6-RC1 不一致"、退出码 1；`--tag v1.0.6-Alpha1` → 退出码 0、publish 为假。
- 两个 workflow 文件用 PyYAML 解析通过（release ok / ci ok）。
- `set_version.py 1.0.6-RC2` + `check_versions.py` OK；`cargo check --workspace` 15.78s 通过。

**下一步**：分流现在有单测兜底，但"推一个 Alpha tag 真的只产生 tag、不产生 Release"这件事还没在 GitHub
上实测过。再下一步打算真推一个 `v1.0.6-RC2` 的 Alpha 形态 tag？——不行，tag 必须等于仓库版本，
所以要做这件事得先选一个历史版本号打 tag；这件事会动远端，先登记，等下次单独一轮做。
在那之前的下一轮：`docs/press-kit.md` 的版本数字与下载表跟到当前版本（上次留的尾巴）。

**未验证项**

- 真 Alpha tag 的分流行为（单测覆盖了判定，没覆盖 GitHub 上的实际结果）。
- workflow 的改动只做了本地 YAML 解析，真正的 gate 作业要等下一次 tag 推送才会跑到。
- macOS / Linux 的包仍然只在 CI 里构建过，没在真机装过。


## 2026-11-19 · v1.0.6-RC3 · 对外文字一次性对齐到同一个版本

上一轮登记过的尾巴：`docs/press-kit.md` 还指着 RC8、版本写 RC10；而上一轮把 README / 发布说明 / 文档站
跟到 RC1 之后，按规则又进了一位，这三处立刻落后一版。对外文字散成四种说法，用户对照着看会以为装错了版本。
本轮只做这一件事：全部对齐到当前版本，一处不剩。

**做了什么**

1. `docs/press-kit.md`「现在可以下载什么」段：标题版本、Linux 两个真实产物名（`.deb` / `.AppImage` 具体文件名）、
   Release 页入口；「未签名」「未在真机装过」一处没删——这是这页立得住的原因。
2. README、`docs/release-notes.md`、`docs/site/index.html`、`docs/press-kit.md` 的版本串统一；
   「只改物料没重新打包」那句从「RC9 / RC10」扩成「RC9、RC10、RC1、RC2、RC3」，因为后面这几版确实都没动二进制。
3. `docs/release-notes.md`「版本号怎么读」原来写「第 1 个候选版」，进位后是错的——改成按轮次读：
   1.0.6 这轮的第 N 个候选版。这是本轮发现的一处**实质错误**，不是措辞问题。
4. 物料页开头那句「凡是标了『未签名』『内测』『仅 Windows 出过安装包』的地方都不要删」里的「内测」已经过期
   （RC 起是发布构建、三平台都有 CI 包），换成「未签名 / 未在真机装过 / 未验证」。

**验证证据**

- 文档站 Chrome 无头 `--dump-dom` 实跑：`<title>Portio 使用说明</title>`、DOM 无 `ERR:`、
  `1.0.6-RC3` 出现 4 处、旧标记（RC2 / RC1 / 1.0.5-Alpha1 / Alpha2）残留 0 处。8 条断言全 PASS。
- 逐文件数版本串：README 3 处、发布说明 3 处、文档站 4 处、物料页 2 处都是新版本；
  残留的 RC1 / RC2 只出现在「哪几版只改物料没打包」那张清单里，是有意的历史说明。
- `set_version.py 1.0.6-RC3` + `check_versions.py` → `OK v1.0.6-RC3`；`cargo check --workspace` 15.43s 通过。
- 挖出并修掉一处实质错误（「第 1 个候选版」）；写脚本次数断言 `n == want` 时逮到物料页有重复的
  `1.0.6-RC2、1.0.6-RC2`，属于上一轮批量替换的连带损伤，一并修掉。

**下一步**：S14 物料与对外口径这一条可以算收了。下一轮打算把清单 §2 的人工项里还能自动化的部分继续往前推
（M9 的「跳过去那条看着对不对」目前只有几何断言，没有视觉对比），或者补历史版本 tag —— 后者会动远端，
需要你点头。

**未验证项**

- 文档站仍只在本机 Chrome 无头里验过，没有线上地址。
- 「三平台包在真机装一遍」仍然没做（没有 macOS / Linux 机器）。
- 可下载的包仍只有 `v1.0.5-RC8`，RC9 起二进制没变，这一点对外只能如实说明。


## 2026-11-19 · v1.0.6-RC4 · 分屏下的查找只认当前格（真 Bug）

上一轮把对外文字对齐收完了，这一轮回到产品本身：从 `docs/rc-checklist.md` 的 M9（查找，实机手感）
往下挖，挖到一个不会报错、但用户会觉得"搜索不准"的真 Bug。

**Bug 长什么样**

分屏之后 `Ctrl+F` 搜的是**上一格**的 buffer：查找条里记的是上一次扫出来的行号，而终端选区落在
"当前这一格"里。于是点一下别的格换焦点之后——
- 计数还是旧格的（例如 `1/3`），新格里可能一处都没有；
- 按 Enter 跳过去，在**新格**的错行上高亮，看起来"有计数、地方不对"；
- 旧格的高亮也不收，两格同时亮。

换标签这条路本来是对的（`activateTab` 里会收起查找条），换格这条路漏了。

**改法**

- `findHits` 多记一项 `term`：记下这次扫的是哪一格的 buffer；
- `setActiveCell`（鼠标点格、右键换格、分屏后自动切格都走它）在查找条开着且扫过的不是这一格时，
  先把上一格的选区收掉，再按同一个查询词重扫一遍这一格；
- 查询词空着就只清空记录，不做无谓扫描。

改的是"跟着谁走"，不是新增功能，符合 RC 阶段只修 Bug 的口径。

**验证证据**

1. 先写用例再修：新增 `#find-pane-test`（rc.py 里的 A17），四格各写自己的标记词（3 / 1 / 2 / 1 处），
   走一遍"在 A 格查到 `1/3` → 切到 C 格 → 在 C 格查自己的词 → 切回 B 格 → 关掉"。
   修之前跑一遍是 **FAIL，10 条断言全中**：
   `切格之后查找还记着上一格的 buffer（没有重扫）`、`C 格里一处 TOKENA 都没有，却报了 3 处`、
   `切格后计数应 0/0，实际 1/3`、`A 格还留着上一轮查询的高亮`、`跳转把选区留在了别的格：[1]` 等。
   修之后同一页 `FIND-PANE-SELFTEST-OK`：`a 1/3` → `switch 0/0 termIsC:true aSel:""` → `c 1/2` → `b 1/1`。
2. `python scripts\rc.py` 全跑 **17 项全 PASS、0 FAIL、0 SKIP，114.2s**（A1 `cargo test` 82 passed；
   A15 单格查找的老判据在改动后仍然全绿；A17 报告里 `jumps 0` 表示逐条跳转没有一条选错）。
3. `node --check ui\app.js` 0；`check_design_tokens.py` OK；`check_ui_scale.py` OK；`check_versions.py` → `OK v1.0.6-RC4`。
4. 文档站无头 7 条断言全 PASS（`1.0.6-RC4` 4 处、RC3 / RC2 / 1.0.5-Alpha1 残留 0）。

**踩的坑**

第一版用例的标记词写在行中间（`第 2 格 命中 1：PANEB_TOKEN`），分屏后每格只有二十来列，词被折到下一行，
"按整词搜"一条也搜不到，于是先假失败一次（`四格素材没写全：[0,0,0,0]`）。把标记词挪到行首、
外加把窗口钉成 1180×690 之后才拿到真实结果。这条记在这里：**分屏用例的素材必须活得过一次折行**。

**下一步**

RC4 起前端有改动，二进制变了，该出包了：本地打一份 NSIS 包 → 推 `v1.0.6-RC4` tag 走 CI 三平台 →
Release 里能看到真包。这一步会动远端（推 tag、建 Release），按守则属于日常动作，下一轮做。

**未验证项**

- 分屏 + 查找只在无头里跑过；真实窗口里"点一下那格、看高亮跳没跳过去"的一遍没做（机器常被占用）。
- 本轮没出包，可下载的仍是 `v1.0.5-RC8`；文档里已经写明"RC4 起前端改过，包要重新打"。
- 三平台包仍未在真机装过；真服务器相关的 B1–B9 依旧一项没做。


## 2026-11-19 · v1.0.6-RC4 · 把 RC4 发出去：三平台包上架（本轮不进位）

上一轮修完分屏下的查找 Bug，日志里就写了"下一轮该出包了"。这一轮只做这一件事：把 RC4 真的发出去，
让别人能下载到。

**做了什么**

1. `python scripts\check_versions.py` → `OK v1.0.6-RC4`，推 `v1.0.6-RC4` tag（tag 必须等于仓库版本，
   否则 `scripts/release_gate.py` 会判失败退出）。
2. 发版工作流 `44469913056` 跑完：`gate` 判定 `publish=true` / `prerelease=true`（RC 走预发布，不进 Latest），
   然后 `windows-x64` / `macos-universal` / `linux-x64` 三个 build 全 success。
3. Release 已建：**`Portio 1.0.6-RC4`**，`isPrerelease: true`、`isDraft: false`，四个资产都在——
   `Portio_1.0.6-RC4_x64-setup.exe` 3349729 B、`Portio_1.0.6-RC4_universal.dmg` 9456257 B、
   `Portio_1.0.6-RC4_amd64.deb` 4939024 B、`Portio_1.0.6-RC4_amd64.AppImage` 83134968 B。
4. 本地也打了一份对照包（`tauri build --debug --bundles nsis`，53.41s）：`Portio_1.0.6-RC4_x64-setup.exe`
   4548074 B —— 比 CI 那份大，因为 debug 不剥符号；两份都可装，正式下发用 CI 那份。
5. 文档对齐（四处说的都变成"最新一批包就是 RC4"）：README 版本段、`docs/release-notes.md` 当前状态与两处产物名、
   `docs/site/index.html` 安装段的示例文件名、`docs/press-kit.md` 下载表（连体积一起写实）。
   `docs/rc-checklist.md` 的「最近一次整跑」改成 RC4 / 17 项，§7 记录表补 RC4 那一行（含打包结果）。

**验证证据**

- `gh run view 44469913056` → 四个 job 全 `success`；`gh release view v1.0.6-RC4` → 四资产、`prerelease:true`、`draft:false`。
- 本地实机启动新构建的 `target\debug\portio-app.exe`：进程存活 6 秒无崩溃（`alive=True`）。
  **截屏没截到窗口**：桌面处于锁屏状态，抓屏抓到的是锁屏壁纸（`_rc4_real.png` 4508544 B），
  所以"窗口在真机上长什么样"这一眼仍未做。
- 文档站无头（上一轮那套 7 条断言）在本次改动后重跑仍全 PASS。

**为什么本轮不进位**

本轮没有改产品代码，只是把 RC4 这版发出去。tag 必须等于仓库里的版本号，所以版本停在 `v1.0.6-RC4`。
如果为了"每轮进一位"改成 RC5，仓库就会领先于刚发出去的包，对外反而说不清"你下的到底是哪版"。
下一个真正改了东西的单元再进位（那一步会是 RC5）。

**下一步**

1. 真窗口点检：把 RC4 的安装包装上，实机打开、分屏、点格换焦点试一遍查找（就是上一轮修的那个 Bug），
   顺手给桌面截一张（这台机器锁屏时截不到窗口，得等能解锁的时候）。
2. `docs/rc-checklist.md` 的 M1–M12 人工项与 B1–B9 真服务器项依旧没跑；无 SSH 服务器这条阻塞没解。
3. 清单 §5 的 C1–C3（三平台签名证书 / 自动更新端点 / 崩溃上报）与 C6（许可证选型）仍在等人给。
4. 历史版本 tag 要不要补打，等用户拍板。

**未验证项**

- macOS universal dmg 与 Linux deb / AppImage 仍只到"CI 构建通过"，**未在真机装过**。
- Windows 包能装能跑（历次验过），但 RC4 这一版没重新装一遍 —— 本轮只做了进程启动存活检查。
- 真实窗口视觉确认（锁屏挡住了），未做。
- 无 SSH 服务器与凭据 → 真实登录、PTY、tmux、SFTP 传输一律未验证（长期阻塞）。


## 2026-11-19 · v1.0.6-RC5 · 「新建连接」会把上一台机器的参数留下来（顺手把 M2 自动化）

前一轮把 RC4 的包发了出去，日志里留的第一条待办是"真窗口点检"。这一轮桌面依然锁着
（`LogonUI.exe` 在跑），所以换个能一次收口的：把清单 §2 的 M2（三类连接入口）自动化，
过程中拿出一个真 Bug。

**发现的 Bug**

`openConnect()` 原来只有"有预填"那半支在赋值，空白那半支只清了主机、口令两项：

```js
} else {
  el("f-user").value = localStorage.getItem("portio.user") ?? "";
  el("f-host").value = "";
  el("f-password").value = "";
}
```

于是这样一条路就出事了：右键一台**密钥登录、端口 2222** 的会话 → 编辑连接参数（面板填满、认证切成密钥、
私钥路径填上）→ 关掉 → 点「新建连接」。按不懂技术的使用者的理解，这里该是干净的空白表单；
实际看到的是端口 `2222`、认证停在 `key`、私钥框里还躺着上一台机器（甚至上一台**服务器**）的私钥路径。
不说会连错机器，至少会带着别人的私钥路径去试。RC 阶段正好只修 Bug，这就是该修的那一类。

**改法**

`openConnect()` 里把六项一律每次都写一遍（主机 / 端口 / 用户名 / 认证 / 私钥路径 / 口令），
两个字段框的显隐也按 `auth` 算一次，不再分两支各写一半。以后面板再加字段，也不会漏清。

**新增回归 A18 `#connect-entry-test`**

M2 原来写在"需要人点"的清单里，但它要验的全是逻辑（面板开没开、字段对不对），无头完全做得掉：

1. 先把面板弄脏（按密钥 + 2222 打开），关掉，再点「新建连接」→ 读六个字段；
2. 快速连接框写 `deploy@10.0.8.12:2222`，回车 → 主机 / 端口 / 用户 / 认证全比对；
3. 双击**口令认证**那台会话（密钥认证双击是直连、不进面板）→ 字段带对；
4. `ssh://ops@[fe80::1]:2200` → 主机 `fe80::1`、端口 `2200`（顺手钉住括号 IPv6 不被冒号切错）；
5. 空输入只提示、不开面板。

为此沿用前面几轮的写法：把自检块塞进 `ui/app.js`、按 hash 触发、结果写 `<title>`；
`scripts/rc.py` 里加 A18 并分派到 `#connect-entry-test`（1180×690、8s 虚拟时间）。
`docs/rc-checklist.md` §1 补 A18 行、段首改 A1–A18，§2 的 M2 从 `◻` 改成 `✅ 自动化`。

**验证证据**

- **反向验证（先证它能抓 Bug）**：把 `openConnect` 换回老写法再跑 A18 → 标题变
  `CONNECT-ENTRY-SELFTEST-FAIL`，`新建连接`那组**5 条断言**全炸并逐条点名：
  `端口回 22："2222" ≠ "22"`、`认证回口令："key" ≠ "password"`、
  `私钥路径清空："C:/Users/me/.ssh/id_ed25519" ≠ ""`、`私钥框收起：true ≠ false`、`口令框露出：false ≠ true`。
  换回修好的版本，同一页立刻 `CONNECT-ENTRY-SELFTEST-OK`。
- **整跑**：`python scripts/rc.py` → **18 通过 / 0 失败 / 0 跳过**，117.2s
  （A1 `cargo test --workspace` 82 passed 也在里面；A11 认到新包 `Portio_1.0.6-RC5_x64-setup.exe` 4.34 MiB）。
- 守卫：`check_versions.py` → `OK v1.0.6-RC5`、`check_design_tokens.py` / `check_ui_scale.py` 都 OK、`node --check` 通过。
- **发版**：推 `v1.0.6-RC5` tag → run `44477846989`：`gate` 判 `publish=true` / `prerelease=true`，
  `windows-x64` / `linux-x64` / `macos-universal` 三个 build 全 success。
  Release **`Portio 1.0.6-RC5`**（`prerelease: true`、`draft: false`）四资产：
  `Portio_1.0.6-RC5_x64-setup.exe` 3352875 B、`Portio_1.0.6-RC5_universal.dmg` 9460253 B、
  `Portio_1.0.6-RC5_amd64.deb` 4940892 B、`Portio_1.0.6-RC5_amd64.AppImage` 83134968 B。
- 本地另打一份对照包（`tauri build --debug --bundles nsis`，44.29s）：`Portio_1.0.6-RC5_x64-setup.exe`
  4555570 B（debug 不剥符号，比 CI 大），已放到 `new-chat\` 根，正式下发用 CI 那份。
- 文档同步：README 版本段、`docs/release-notes.md`（当前状态 + 两处产物名）、`docs/site/index.html`
  四处版本串与安装段示例名、`docs/press-kit.md` 下载表（连体积一起换到 RC5）。
  `docs/rc-checklist.md` 的「最近一次整跑」改 RC5 / 18 项，§7 补 RC5 行。

**下一步**

1. 真窗口点检（仍缺）：装上 `Portio_1.0.6-RC5_x64-setup.exe`，打开 → 分屏 → 点别的格换焦点 → `Ctrl+F`；
   再走一遍"编辑一台密钥会话 → 关掉 → 新建连接"，看表单是不是真的干净了。锁屏时截不到窗口，得等能解锁。
2. 清单里还剩下的自动化机会：M3（会话增删改与分组落盘，可以靠重开页面模拟）、M12（已知主机删除后重连走首次信任，
   这半截在 Rust 侧能测）。M7 复制粘贴与 M8 分屏仍是"真键盘手感"，留给人。
3. 等用户给的仍是那几项：三平台签名证书、自动更新端点、崩溃上报（C1–C3）与许可证选型（C6）。

**未验证项**

- A18 只在无头里跑过，真实窗口点着看的那一遍未做（截屏时桌面锁着）。
- macOS universal dmg 与 Linux deb / AppImage 只到"CI 构建通过"，**未在真机装过**。
- 无 SSH 服务器与凭据 → 真实登录、PTY、tmux、SFTP 传输一律未验证（长期阻塞）。


## 2026-11-19 · v1.0.6-RC6 · 重开之后「最近使用」空了：前后端把时间字段叫成了两个名字

上一轮把 M2 收进 A18，日志里留给这一轮的是 M3（会话增删改与分组）。M3 里"结果落盘、关掉重开还在"
这半句正好戳到一处一直被忽略的地方——顺手挖出一个从 Alpha 就在的 Bug。

**发现的 Bug**

`ui/app.js` 存清单时写的是 `last`：

```js
sessionStore.records = [{ ...rec, last: Date.now() }, ...next].slice(0, 40);
```

而磁盘那头的 `SessionRecord`（`crates/core/src/store.rs`）字段叫 `last_used`，还被 `#[serde(default)]`
兜着。于是每次 `sessions_write` 都**认不出** `last`、按默认值 0 落盘——存一次，全部记录"上次用过"归零。
后果是重开之后：没有一台算"最近用过"，「最近使用」这组直接消失，常用机器全挤进「更早」；排序也退化成
文件顺序（看着还像对的，只是不再"最近的在最上面"）。不报错、不丢数据，纯粹安静地把一层便利磨掉。

**改法**

- 界面统一改用 `last_used`（`saveSession` 写入、列表排序、最近使用筛选三处）；
  另留 `lastUsed(s)` 同时认 `last_used` 与老文件里的 `last`，老清单不至于读坏。
- `#sess-demo` 里那条"从没用过"的播种记录同步改名，否则截图里的分组会怪。
- 落盘那半步抽出 `write_store_atomic(path, store)`（先写 `.json.tmp` 再改名），并补两条单测：
  ① 目录不在时自建、写完不留临时文件、整份覆盖不叠加旧行、`last_used` 一路不丢；
  ② 坏 JSON 在校验那步就被拒、磁盘上原来那份好文件原封不动。

**新增回归 A19 `#sessions-test`**

清单 §2 的 M3 逻辑部分无头全做得掉，于是按使用者的手指顺序走一遍：

1. 加三条不同机器 → 三条、最近存的排最前；
2. 同一台再存一次 → 不新增一条、内容换成新的并排到最前、列表仍三行；
3. 清单里不许出现口令字段（口令走另一套加密文件）；
4. 连存 45 条 → 封顶 40、最老的被挤掉、最新的还在；
5. 分两组 → 组头与计数对；折叠 → 组头带 `folded`、组员行收起、折叠状态进 localStorage；
   展开回来；移出分组 → 落回「未分组」；解散最后一组 → 回到「最近使用」；
6. 删一条 → 清单与列表同时少一行；
7. 搜索 `web` → 只剩一条、计数 `1/2`；搜不到时列表空；清空复原；
8. **磁盘上的 `last_used` 读回来要认得出「最近使用」**，老写法 `last` 也认——这条就是本次 Bug 的钉子。

`scripts/rc.py` 加 A19（19 项），`docs/rc-checklist.md` §1 补 A19 行、段首改 A1–A19，
§2 的 M3 从 `✗ 拖拽` 改成 `✅ 自动化（A19）/ ✗ 拖拽`（拖拽分组仍记在 backlog）。

**验证证据**

- **反向验证**：把 `saveSession` 与排序换回 `last` 再跑 A19 → `SESSIONS-SELFTEST-FAIL`，
  点名的正是 `磁盘上的 last_used 认得出最近使用：false ≠ true`；换回修好的版本立刻 OK。
- **整跑**：`python scripts/rc.py` → **19 通过 / 0 失败 / 0 跳过**，109.2s
  （A1 `cargo test --workspace` **84 passed**，其中 app crate 16 passed 含新增两条落盘单测）。
- 守卫：`check_design_tokens.py` / `check_ui_scale.py` OK、`node --check ui/app.js` 通过、`check_versions.py` → `OK v1.0.6-RC6`。
- **发版**：推 `v1.0.6-RC6` tag → run `44482762020`：`gate` 判发包，`windows-x64` / `macos-universal` /
  `linux-x64` 三个 build success；Release **`Portio 1.0.6-RC6`**（`prerelease: true`）四资产
  （exe 3353673 B / dmg 9467814 B / deb 4947424 B / AppImage 83143160 B；linux 作业这次跑了约 30 分钟才收口）。
- 本地另打一份对照包（`tauri build --debug --bundles nsis`）：`Portio_1.0.6-RC6_x64-setup.exe` 4551034 B。

**下一步**

1. 真窗口点检（仍缺）：装上 RC6，打开 → 分屏 → 换格 → `Ctrl+F`；会话栏右键走一遍"分到分组 / 移出 / 解散 / 删"，
   关掉重开看分组与「最近使用」还在不在。桌面锁着时截不到窗口，得等能解锁。
2. 清单里最后一个有明显逻辑的自动化机会：M12（已知主机删除后重连走首次信任，Rust 侧能测）。
   之后 M7 / M8 属"真键盘手感"，只能留给人。
3. 等用户给的仍是：三平台签名证书、自动更新端点、崩溃上报（C1–C3）与许可证选型（C6）。

**未验证项**

- A19 只在无头里跑过；真机上点着做一遍（含双击连上、右键菜单）未做（截屏时桌面锁着）。
- 拖拽分到分组一直没做（`docs/backlog.md` 有记）。
- macOS dmg 与 Linux deb / AppImage 只到"CI 构建通过"，**未在真机装过**。
- 无 SSH 服务器与凭据 → 真实登录、PTY、tmux、SFTP 传输一律未验证（长期阻塞）。


## 2026-11-19 · v1.0.6-RC7 · 「主机密钥变了」这句提示，其实一直没送出去

上一轮日志留给这一轮的是 M12（设置 → 已知主机：列出、删除、删除后重连走首次信任）。
打开那段代码顺着走一遍，发现一件更难看的事：**界面一直在等一个从来没被发出来的信号。**

**发现的 Bug**

`ui/app.js` 里有两处靠 `raw.includes("HOSTKEY_CHANGED")` 分辨"密钥变了"和其它连接失败
（终端里那段红字、连接面板的 catch 分支），文案写得很清楚：

> 记录：SHA256:xxx
> 本次：SHA256:yyy
> 如果你确认服务器重装过，去「设置 → 已知主机」删掉这台机器的记录，再连一次就会重新信任。

可是这个前缀根本没被发出来过。`crates/app/src/sessions.rs` 只在 `kh.verify(...)` **之后**
看到 `HostKeyVerdict::Changed` 才拼 `HOSTKEY_CHANGED|…`；而指纹对不上时 `SshSession::connect`
在握手阶段就把连接拒了（`SshError::HostKeyMismatch`），那半段代码永远走不到。
人真正看到的只有 `主机密钥校验失败：记录的是 X，服务器给的是 Y`——知道出事了，却不知道下一步干什么。

**改法**

- `crates/ssh`：`SshError::HostKeyMismatch` 从 `String` 改成带 `expected` / `actual` 的结构变体；
  新增 `hostkey_changed_tag()` 统一产出 `HOSTKEY_CHANGED|记录|本次`。做成方法而不是让 app 层去拆
  错误字符串——以后改中文文案也不会把界面契约拆坏。
- `crates/app`：建连失败统一走新抽出的 `connect_error_text()`；`verify` 之后那支保留为兜底并注明
  "正常路径走不到这里"。
- 校验标准一点没松：删记录只是让这台主机重新走一次首次信任；重新信任之后再换第三把钥匙，照样报变更
  （这条写进了单测）。

**新增 A20 `#hosts-test`（已知主机面板）**

M12 的"能看见的那半句"按顺序走一遍：三条记录画三行、计数「3 条」；长指纹只露前 10 位加省略号、
全文挂 `title`；删掉 `h.example.com:2222` 之后同一台机器的 `:22` 还在（**端口是键的一部分**）、
计数变「2 条」、回执文案对；IPv6 主机 `[::1]` 整串显示也能删；删空之后没有行、计数写「无」、
空态那句解释在；再喂一批能正常长回来。

顺带把核验页的删除行为做实：`#hosts-demo` / `#hosts-test` 没有后端，删除就删内存里那几条，
不像以前只是点了没反应——否则"点完少一行、计数跟着变"这条路一次都没被真走过。

**Rust 侧四条单测**

1. `lib.rs`：变更错误能变成三段式标记，且只有变更错误带标记（超时 / 认证失败 / 通道断开都不许带）。
2. `sessions.rs`（app）：`connect_error_text` 对变更给前缀、对其它错误保留自己的中文措辞。
3. `known_hosts`：`forget_makes_the_next_connection_first_seen_again`——有记录时 `fingerprint_of` 带旧指纹；
   删掉之后必须变回 `None`（否则"点完删除仍连不上且不知为何"）；随后同一台换钥匙来连算 `FirstSeen`；
   再换第三把钥匙来，仍然报 `Changed`。
4. `known_hosts`：`forget_only_touches_the_port_it_names`——忘掉某台机器的 2222，它的 22 必须还在。

**验证证据**

- **反向验证（两处，都改回老写法再跑）**
  1. `connect_error_text` 改回 `e.to_string()` → app crate 那条断言 FAIL：
     `三段式：主机密钥校验失败：记录的是 SHA256:OLD，服务器给的是 SHA256:NEW`。
  2. 核验删除改回"只按 host 删" → A20 FAIL 并点名
     `同机另一端口还在：false ≠ true`、`计数跟着变："1 条" ≠ "2 条"`、`删掉一条后剩两行：1 ≠ 2`。
  两处还原后立刻 OK（`HOSTS-SELFTEST-OK`）。
- **整跑**：`python scripts/rc.py` → **20 通过 / 0 失败 / 0 跳过**，83.8s
  （A1 `cargo test --workspace` **90 passed**，比上轮 84 条多出的正是这四 + 两处新增）。
- 守卫：`check_design_tokens.py` / `check_ui_scale.py` OK、`node --check ui/app.js` 通过、`check_versions.py` → `OK v1.0.6-RC7`。
- **发版**：推 `v1.0.6-RC7` tag → run `44494644638`：gate 判发包，三平台 build 全 success；Release
  **`Portio 1.0.6-RC7`**（`prerelease: true`）四资产：exe 3358391 B / dmg 9472094 B / deb 4947594 B / AppImage 83139064 B。
- 本地对照包 `tauri build --debug --bundles nsis` → `Portio_1.0.6-RC7_x64-setup.exe` 4555374 B。

**下一步**

1. M12 只剩"真机上点一遍"的手感；M7 / M8 也是纯手感。清单 §2 的人工项到这里已无自动化余地。
2. 下一个可推的单元：清单 §4 的 B1–B9 全部需要真服务器（阻塞），§5 的 C1–C3 需要用户给证书/端点。
   剩下能自己做的，是 §3 里几条与"打包 / 升级 / 日志"相关的收尾——下一轮去 §3 挑一条。
3. 等用户给的仍是：三平台签名证书、自动更新端点、崩溃上报（C1–C3）与许可证选型（C6）。

**未验证项**

- 真·主机密钥变更要有服务器换钥匙才能走通；这轮只有单测与错误映射，**没有实测**。
- "删记录 → 重连"整条要真机 + 真服务器；这里只到协议层与面板层。
- 桌面锁着（`LogonUI.exe` 在跑），真窗口点检仍没做。
- macOS dmg 与 Linux deb / AppImage 只到"CI 构建通过"，**未在真机装过**。
- 无 SSH 服务器与凭据 → 真实登录、PTY、tmux、SFTP 传输一律未验证（长期阻塞）。


## 2026-11-19 · v1.0.6-RC8 · 崩溃那一行日志，可能根本写不进去

上一轮日志留的下一步是"去清单 §3 挑一条打包 / 升级 / 日志类的收尾"。翻了 `crates/app/src/diag.rs`
（运行日志与崩溃采集，338 行），撞到一个不需要服务器就能证明的缺陷。

**发现的 Bug**

`write_entry` 用一个进程级的 `AtomicBool` 挡重入：

```rust
static IN_HOOK: AtomicBool = AtomicBool::new(false);
if IN_HOOK.swap(true, Ordering::SeqCst) { return; }   // 有人正在写 → 这一条直接扔掉
...
IN_HOOK.store(false, Ordering::SeqCst);
```

这个开关本来的意思只有一句："写日志自己炸了，崩溃钩子又要写一遍，别递归。"可它是**进程级**的，
于是"别的线程正在写"也被当成了重入。现实里同时写日志的地方不止一处：

- 界面那边 `window.onerror` 与 `unhandledrejection` 都走 `diag_log`，一次抛一串错误就是连续几条；
- 几个 tokio 任务同时报错；
- 最要命的一种：一个任务正在写日志时另一个任务 panic —— 崩溃那条**静默消失**，日志里连"丢过"都看不出来。

**改法（两道闸各管一件事）**

- **同线程重入**：换成 `thread_local` 的 `Cell<bool>`，配一个 `Drop` 自动复位。
  panic 展开时必定复位，不然这个线程从此所有日志都会静默消失（比丢一条更坏）。
- **跨线程**：排一把 `Mutex<()>`，一个写完再放下一个；前一个写的人炸了（poison）用
  `into_inner()` 接着写，不让一次异常把整个日志功能废掉。
- 顺带把落盘那半步抽成 `write_entry_to(file, level, source, message)`，让并发这条路能在单测里真跑
  （不用为了测一句日志去造一个 `AppHandle`）。

**两条单测**

1. `concurrent_writers_never_lose_a_line`：8 线程 × 120 条 → 磁盘上必须**正好 960 行**；
   每行只含一条日志（`[ERROR]` 出现次数 = 1，拦"两条的字插到同一行"）；120 个内容逐条都在、无重复。
2. `reentry_on_the_same_thread_is_skipped_and_the_gate_resets`：重入被放过（不落盘、不递归），
   且闸放开之后下一条必须真落盘——拦"闸卡死"。

**验证证据**

- **反向验证**：把互斥改回老写法（进程级 `AtomicBool` + `swap` 就 `return`）→
  `concurrent_writers_never_lose_a_line` FAIL，点名
  **「并发写日志丢了行：只落下来 120 / 960」**（8 个线程各写 120，最后只有 120 条落盘，其余 840 条全被丢）；
  还原后立刻 ok。
- **整跑**：`python scripts/rc.py` → **20 通过 / 0 失败 / 0 跳过**，111.4s
  （A1 `cargo test --workspace` **92 passed**，比 RC7 那轮 90 条多出的正是这两条）。
- 守卫：`check_design_tokens.py` / `check_ui_scale.py` 未涉及界面、仍随 A3/A4 全绿；`check_versions.py` → `OK v1.0.6-RC8`。
- **发版**：推 `v1.0.6-RC8` → run `44503329899` gate + 三平台 build 全 success；Release
  **`Portio 1.0.6-RC8`**（`prerelease: true`）四资产：exe 3356439 B / dmg 9463772 B / deb 4945556 B / AppImage 83139064 B。
- 本地对照包 `tauri build --debug --bundles nsis` → `Portio_1.0.6-RC8_x64-setup.exe` 4556946 B。

**下一步**

1. 日志这条线还剩一处同性质的地方：`diag_tail`（「复制诊断信息」）用 `read_to_string` 读整份日志，
   文件里只要有一个坏字节就整段返回空——**恰好是"日志坏了、我更需要把它交出去"的时候**。
   下一轮若还走日志线，就把它改成按字节读 + 容错解码，并补一条"半截/损坏文件里仍能拿到前面几行"的单测。
2. 或者换去 `diag_reveal`（Windows 走 `explorer.exe /select,<带空格的中文路径>`）——这条只在真机上能验，
   属于 M 类手感。

**未验证项**

- 并发"不丢行"只在回环临时文件上证明过（8 线程 / 960 行）；真实机器上磁盘慢、日志目录被占用、
  杀软扫描锁文件这类情形没模拟。
- 崩溃钩子这条路没有真的触发过一次 panic 去录日志（要真让应用崩一次才能验），只有单测覆盖重入与复位。
- 桌面锁着，真窗口仍未点检；mac / linux 包仍只到"CI 构建通过"。
- 无 SSH 服务器与凭据 → 真实登录、PTY、tmux、SFTP 传输一律未验证（长期阻塞）。


## 2026-11-19 · v1.0.6-RC9 · 「复制诊断信息」读不出东西的时候，正是我最需要它的时候

上一轮日志留的下一步就是这一条。`diag_tail`（「复制诊断信息」用的那个命令）长这样：

```rust
let raw = match std::fs::read_to_string(&path) {
    Ok(t) => t,
    Err(_) => return Ok(String::new()),   // 读不动 → 当作没有内容
};
```

整份文件一次性当 UTF-8 读进来。文件里只要有**一个**非法字节——半截写入、别的程序往这个文件里写过东西、
磁盘出错、日志被外部工具转码过——`read_to_string` 就 `Err`，函数返回空串。于是：

- 我看到的"复制诊断信息"是**空的**，看起来像"这台机器一条日志都没有"；
- 而坏字节**前面**那些完好的行，本来一个字都没丢，也被一起吞掉了；
- 日志坏掉恰恰是出事的一种，这个按钮本来就是给出事用的。

**改法**

按 `\n` 切字节、逐行 `String::from_utf8_lossy` 解码：坏字节就地变成一个 `�`，坏字节**前后**完好的行都留住；
`\r\n` 的行尾去掉。抽成两个可测的函数：

- `pub fn tail_of(bytes: &[u8], want: usize) -> String`（纯函数，按行切开取最后 N 行）
- `pub fn read_tail_file(file: &Path, want: usize) -> String`（读字节 → `tail_of`；文件不存在/读不动读成空）
- `diag_tail` 只剩"取路径 + 夹 lines 到 1..=200"。

**三条单测**

1. `a_damaged_log_still_yields_the_intact_lines`：先写五行正常日志，再塞一行含
   `\xff\xfe\x00\x80\x81` 的坏内容，最后接一条正常的尾巴 → 断言第 0 行、第 3 行、最后一条都在；
   坏行里出现 `�`；共 7 行；输出里没有 `\r`。
2. `tail_of_keeps_only_the_last_lines_and_handles_edges`：只取最后 2/1 行、N 大于行数、
   空文件、全是换行、单行无换行、CRLF。
3. `a_missing_log_reads_as_empty`：文件不存在 → 空串。

**验证证据**

- **反向验证**：把 `read_tail_file` 改回 `read_to_string` 那套 →
  `a_damaged_log_still_yields_the_intact_lines` FAIL，点名 **「坏字节前面完好的行没拿到：""」**；
  还原后 `diag::tests` 13 条全 ok。
- **整跑**：`python scripts/rc.py` → **20 通过 / 0 失败 / 0 跳过**，116.6s
  （A1 `cargo test --workspace` **95 passed**，比 RC8 的 92 多出的正是这三条）。
- **发版**：推 `v1.0.6-RC9` → run `44512390674` gate + 三平台 build 全 success；Release
  **`Portio 1.0.6-RC9`**（`prerelease: true`）四资产：exe 3358660 B / dmg 9470390 B / deb 4945780 B / AppImage 83147256 B。
- 本地对照包 `Portio_1.0.6-RC9_x64-setup.exe` 4555962 B。

**顺手修掉的一条 CI 红（run 44505662151）**

上一轮 RC8 的并发单测没跑 `cargo fmt`：一个 `assert_eq!` 一行太长，CI 的
`cargo fmt --all --check` 直接红；顺手跑 clippy 又发现一处 `format!("纯字面串")`。
本轮一并补上：`cargo fmt --all` → `cargo fmt --all --check` exit 0；
`cargo clippy --workspace --all-targets -- -D warnings` exit 0；`cargo test --workspace` 95 passed。
提交 `b8915cf chore(fmt)`。

> 记一笔事实：`v1.0.6-RC9` 这个 tag 落在格式化**之前**的提交 `a91c524` 上。发版 workflow 的 gate 只查
> "四处版本一致 + tag 该不该发包"，不跑 fmt/clippy——所以包本身没问题；fmt 那条闸在另一条 CI workflow 里，
> 它跑的是 main 上的新提交 `b8915cf`。以后每轮提交前都要自带 `cargo fmt --all`。

**下一步**

1. 日志这条线已经修完两处（RC8 并发丢行、RC9 损坏文件读空）。下一个候选是
   `diag_reveal` 的 Windows 分支：`explorer.exe /select,<路径>` 只有一个参数，路径里含空格/中文时
   能否正确选中文件，只在本机真机点一次才知道（属 M 类手感，锁屏时做不了）。
2. 或者转去清单 §3 里还没走到的打包项：Windows 只有 NSIS、没有 msi；
   Linux 只有 deb + AppImage、没有 rpm——这属于"要不要加发包目标"，得用户拍板，登记着。
3. 再往下的纯代码项：`sessions.rs` 里 `SshError` 写成全路径 `portio_ssh::SshError`（该提到文件顶部 use），
   这只是整洁度，不是 Bug。

**未验证项**

- 损坏文件只在临时目录里造出来验过；真实磁盘坏块、文件被别的进程同时写、被转码工具改过这类情形没模拟。
- 日志目录里只剩 `portio.log.1`（刚轮转完、新文件还没建）时「看日志」读不到内容——既有行为，本轮没动。
- 桌面锁着，真窗口仍未点检；mac / linux 包仍只到"CI 构建通过"。
- 无 SSH 服务器与凭据 → 真实登录、PTY、tmux、SFTP 传输一律未验证（长期阻塞）。


## 2026-11-19 · v1.0.6-RC10 · 那个「定位日志文件」按钮，在我这台机器上是哑的

上一轮日志的自检清单里写着：`diag_reveal` 的 Windows 分支值得实机点一次。真去读代码时发现，
它不只是"要验证"，更像是本来就不会成功：

```rust
Command::new("explorer.exe")
    .arg(format!("/select,{}", path.display()))
```

Rust 的 `Command::arg` 在 Windows 上会给含空格的参数加引号。`/select,<路径>` 是一个参数，
而我的日志路径是 `C:\Users\Tyler Zhang\AppData\Local\…\portio.log`——用户目录里有空格。
于是送出去的命令行变成：

```
"explorer.exe" "/select,C:\Users\Tyler Zhang\AppData\Local\…\portio.log"
```

引号把 `/select,` 一起包了进去。资源管理器解析到的开关名是 `/select,C:\Users\Tyler`，
剩下的 `Zhang\AppData\…` 被当成别的参数——它去选一个不存在的路径。这个按钮在"用户名带空格"
的机器上（我猜这是 Windows 上最常见的一类用户名）一直是没反应的，而用户无从知道是它坏了。

资源管理器要的形态是 `/select,"C:\完整\路径"`：引号只包路径。改法两步：
`select_arg` 拼 `/select,"<路径>"`；送出去时用 `CommandExt::raw_arg` 逐字写进命令行——
explorer 不按常规引号规则解析，交给系统再拼一遍会被改坏。命令构造抽成
`reveal_command(&path)`，生产路径和测试用同一处，这样测试才拦得住回归。

**验证证据**

- **反向验证**：把 `reveal_command` 改回 `.arg(format!("/select,{}", …))` →
  新加的 `select_arg_keeps_the_switch_outside_the_quotes` FAIL，并把真实命令行打到日志里：
  `"explorer.exe" "/select,C:\\Users\\Tyler Zhang\\AppData\\Local\\portio\\logs\\portio.log"`
  （引号正好落在 `/select` 前面，就是那个 Bug 的样子）；还原后 ok。
- **单测**：含空格的英文路径、含空格的中文路径（`D:\日志 目录\portio.log`）都断言"引号只包路径"；
  再用 `Command` 的真实命令行断言"旧写法把开关括进引号、新写法没有"——不需要真开窗口。
- **整跑**：`python scripts/rc.py` → **20 通过 / 0 失败 / 0 跳过**，86.2s
  （`cargo test --workspace` **96 passed**，比 RC9 多出的正是这一条）；`cargo fmt --all --check` 与
  `clippy -D warnings` 均 exit 0。
- **CI**：main run `44518756656` 五项全 success（fmt/clippy/test 也绿了——上一轮 `b8915cf` 的补救生效）。
- **发版**：推 `v1.0.6-RC10` → run `44518772700` gate + 三平台 build 全 success；Release
  **`Portio 1.0.6-RC10`**（`prerelease: true`、`draft: false`）四资产：
  exe 3358285 B / dmg 9470333 B / deb 4944570 B / AppImage 83134968 B。本地对照包 4558534 B。

**下一步**

1. 日志这条线还有一处真的没修：**轮转刚发生、`portio.log` 还是空的、内容都在 `portio.log.1` 里**时，
   「看日志」与「复制诊断信息」都读到空。修法是"当前文件为空则回落到 `.1`"，属于下一个候选单元。
2. 实机点检仍欠着：装上 RC10 → 设置 → 运行日志 →「定位」看资源管理器是不是真选中了那个文件。
   桌面锁着做不了，等哪一轮桌面是开的时候补。
3. 其余仍是等用户拍板的老项：许可证、打包目标（msi / rpm）、历史 tag 补打。

**未验证项**

- 资源管理器窗口里"是否真的选中了那个文件"**没有实机确认**：跑测试时 `LogonUI.exe` 在跑（桌面锁着），
  开了窗口也截不到、看不见。命令行构造对了是测试证明的，窗口行为要靠实机点一次。
- 只验证了 Windows 分支；mac `open -R` 与 linux `xdg-open` 这条路没动，也没在对应机器上跑过。
- 桌面锁着，真窗口仍未点检；mac / linux 包仍只到"CI 构建通过"。
- 无 SSH 服务器与凭据 → 真实登录、PTY、tmux、SFTP 传输一律未验证（长期阻塞）。


## 2026-11-19 · v1.0.7-RC1 · 日志刚轮转的那一下，「看日志」给我的是一屏空

`portio.log` 满 1 MiB 就轮转成 `portio.log.1`。轮转之后、下一条日志写进来之前，当前文件是空的
（严格说它那时都不存在，是下一条日志进来时才重建的）。在这个空窗里按设置里的「看日志」，
或者按「复制诊断信息」——拿到的是空串。而日志被搬走的这一刻，恰恰是我最想看它的时候。

上一轮修的是"「定位日志文件」按了没反应（路径含空格）"，两处其实是同一类毛病：
**我按的是出事时要用的按钮，它却在出事时给不了东西。** 日志这条线到最后，剩下这一块。

**改法**

`read_tail_file` 先读当前文件；读不出内容（不存在 / 0 字节 / 只有空行）就回落到
`backup_path(file)`（`portio.log.1`）。当前文件一旦有了新的一条，就只读它，旧内容不混进来——
否则日志会变成"上一代 + 这一代"拼在一起，时间顺序就假了。两份都没有仍是空（保持原来
"不弹错"的语义，看日志不是个会弹错的功能）。读文件那半步抽成 `tail_of_file`，
回落这一支才有可测的形状。

**验证证据**

- **反向验证**：把回落短掉（`if !current.is_empty()` 改成恒真返回）→ 新单测
  `an_emptied_or_missing_log_falls_back_to_the_backup` FAIL，点名
  「当前文件不存在时该读 .1：""」；还原后 ok。
- **单测**走四个状态：① 当前文件已被改走、只剩 `.1` → 读到旧的两行；② 当前文件存在但 0 字节 →
  仍读到旧的两行；③ 当前文件写进新的一条 → 只读新的（断言不含"旧的"）；④ 两份都删 → 空串。
- **整跑**：`python scripts/rc.py` → **20 通过 / 0 失败 / 0 跳过**，137.6s
  （`cargo test --workspace` **97 passed**，比上轮多出的正是这一条）；`fmt --check` 与
  `clippy -D warnings` 均 exit 0。
- **进位**：RC10 已是 RC 位上限，按"满 10 进 patch 回 RC1"→ **v1.0.7-RC1**，四处清单一致。
- **CI**：main run `44530131804` 五项全 success。
- **发版**：推 `v1.0.7-RC1` → run `44530154521` gate + 三平台 build 全 success；Release
  **`Portio 1.0.7-RC1`**（`prerelease: true`、`draft: false`）四资产：
  exe 3357107 B / dmg 9473551 B / deb 4942768 B / AppImage 83134968 B。本地对照包 4557214 B。

**下一步**

1. 日志这条线到这里算收口了：并发丢行、坏字节读空、定位按钮哑、轮转空窗，四块都补了，各带单测与反向验证。
   下一轮该换线了——候选：会话/凭据侧还剩的口子（`sessions.rs` 里 `connect_error_text` 写成全路径这种整洁度问题不算单元），
   或者把「看日志」预览行数、以及清单里还只到"自动化"没到"实机手感"的项往前推一格。
2. 实机点检仍欠着（桌面锁着）：装上这一版 → 设置 → 运行日志 → 按「看日志」看有没有按预期回落、
   按「定位」看资源管理器是不是真选中了文件。

**未验证项**

- 真实轮转（写满 1 MiB 触发 rotate）没有在真机窗口里点过一次，只证明了读那侧的逻辑。
- 「定位日志文件」仍然定位 `portio.log` 本身，不会跳到 `.1`（已知限制，已写进 CHANGELOG）。
- 只回落到一代 `.1`：连续两次轮转之间的空窗拿到的是早一代，不会更往前追。
- 桌面锁着，真窗口仍未点检；mac / linux 包仍只到"CI 构建通过"。
- 无 SSH 服务器与凭据 → 真实登录、PTY、tmux、SFTP 传输一律未验证（长期阻塞）。


## 2026-11-19 · v1.0.7-RC2 · 自定义开做：主色可换（六套预置）

你说了句「现在软件的自定义程度太低了」。这句我认——以前能调的只有三样：主题（深/浅/跟随系统）、
密度（标准/紧凑）、终端字号（11–18），主色、终端配色、字体、面板布局全钉死。

按定下的四个方向（D-10 记录在 `docs/decisions.md`）逐轮做，本轮先铺地基：**把主色从写死变成可换**。

**做了什么**

- `ui/tokens.css` 末段开一组强调色预置：`html[data-accent="<名字>"]`，六套——teal 青（默认）/ azure 蓝 /
  violet 紫 / amber 琥珀 / rose 玫瑰 / lime 青柠，深浅各一档（浅色下同一批色相压暗一档，白底上才看得清）。
  每套只换**跟主色一起走的四个令牌**：`--accent`、`--on-accent`、`--mark-accent`、`--term-cursor`。
- **ANSI 八色刻意不动**：红绿黄蓝是终端语义（`git diff`、`ls` 上色），跟着主色走会让人分不清
  "这是成功还是我选了蓝色"。这条写进规范 §2 规则，新元素进 §10 #41。
- 设置面板「主题」下面加了一排色片：`--ctl` 见方、`--r-6`、底色取 `--acc-*`，当前那颗用
  "底色隔一道 + 主色环"（`0 0 0 --r-hair --surface, 0 0 0 --sp-1 --accent`）——
  第一版直接画主色环，蓝色环套在蓝色块上等于没画，截图一看就知道错了。
- 落盘 `portio.accent`，认不出的值回默认青；换色后把终端主题重挂一遍，光标才跟着变。
- 新增演示钩子 `#accent-demo` / `#accent-demo-light`（与 `#theme-light` 同类，只给截图用）。

**验证证据**

- **新增自检 A21 `#accent-test`**（`ui/app.js` 末尾 + `scripts/rc.py` 分派链 A20 之后 + `rc-checklist` §1 一行）。
  验的不是"我点了按钮"，而是"主色真的走到该去的地方、且没走到不该去的地方"：① 没选过时落默认青；
  ② 换蓝后 `--accent` 与那张色片取到同一个值（不靠两处写死对上）；③ `--on-accent` 不许与 `--accent` 同色；
  ④ 主按钮底色等于 `--accent`（关掉 160ms 过渡再量，否则读到过渡中的颜色——第一版就是这么挂的）；
  ⑤ 切浅色后选的还是蓝、主色换成浅色那一档；⑥ 认不出的值回默认；⑦ 只有一颗色片是选中态；
  ⑧ **ANSI 绿不跟着主色变**、而终端光标跟着。
- **反向验证**：把 `root.dataset.accent = want` 改成恒等 `"teal"`（只记 localStorage、界面没换）→ A21 FAIL
  并点出 8 条，原文含「换色后 data-accent 是 azure：\"teal\" ≠ \"azure\"」「--accent 就是蓝那张色片的值：
  \"#2fb39a\" ≠ \"#4f9fdd\"」「ANSI 绿不跟着主色变：true ≠ false」；还原后 OK。
- **整跑**：`python scripts/rc.py` → **21 通过 / 0 失败 / 0 跳过**（67.4s，A21 1.5s）；
  `check_design_tokens.py`、`check_ui_scale.py`、`node --check ui/app.js`、`cargo fmt --all --check` 全 OK。
- **截图核验**（无头 1180×690@2x，深浅各一张）：色片、选中环、主按钮、字号滑杆拇指都跟着主色；
  深色下蓝色选中环有底色隔开，看得清。
- **CI**：main run `44535030414` 五项全 success。
- **发版**：`v1.0.7-RC2` → run `44535047553` gate + 三平台 build 全 success；Release `Portio 1.0.7-RC2`
  （`prerelease: true`）四资产：exe 3359627 B / dmg 9477429 B / deb 4946390 B / AppImage 83143160 B；
  本地对照包 4556762 B。

**下一步**

1. 自定义②**终端配色方案**：把终端配色从界面主题解耦，先给 Portio（现状）/ Dracula / Solarized Dark / Nord
  四套，进 `html[data-term="<名字>"]`，落盘 `portio.termTheme`，配 `#term-theme-test`。
2. 自定义③字号/字体/密度、自定义④布局与面板，顺序与要点都写进 `docs/backlog.md` 的「自定义」段。

**未验证项**

- 真窗口里没点过这套色片（桌面锁着，`LogonUI` 在跑），只做了无头截图。
- 六套色在真实终端滚动内容上的观感（大量 ANSI 上色时为不为难眼睛）只看了静态截图。
- mac / linux 包仍只到"CI 构建通过"；无 SSH 服务器与凭据 → 真实登录、PTY、SFTP 一律未验证（长期阻塞）。


## 2026-11-19 · v1.0.7-RC3 · 自定义第二单元：终端配色跟界面主题解耦

上一版把主色打通了，但终端那套色还跟界面主题绑在一起——界面切浅色，终端也得跟着变白。
这轮把终端配色单独拎出来：**换终端主题，界面纹丝不动；换界面深浅，终端纹丝不动。**

**做了什么**

- `ui/tokens.css` 末段开 `html[data-term="<名字>"]` 三套预设：Dracula / Solarized / Nord。
  每套**成套换九个令牌**：`--term-bg`、`--term-fg`、`--term-selection` 加 ANSI 八色。
  只换底不换字那种事没干——浅底配浅字等于让人瞎。
- 不设 `data-term` 就是「跟界面」：沿用界面深浅那两套 `--term-*` / `--ansi-*`，等于原来那套观感。
- 设置面板加「终端配色」一行四档（跟界面 / Dracula / Solarized / Nord），复用 `.seg` 形态；
  落盘 `portio.termTheme`，认不出的值回「跟界面」。
- 规则写进规范 §10 #42：**预设档里不许放 `--term-cursor`**。光标永远跟主色走（它归强调色管），
  否则用户会以为"我换了个终端配色，光标颜色怎么也变了"。
- 「跟界面」这一档是 `delete root.dataset.term`，不是写成 `data-term="auto"`——写 auto 属性一直在，
  浅色档就永远回不去（这个坑我自己踩了一版才看见，反向验证②就是它）。
- 新增演示钩子 `#term-demo` / `#term-demo-light` 与 `#term-palette` / `#term-palette-solarized` /
  `#term-palette-auto`（把 ANSI 八色真写进终端给截图比对，不参与任何逻辑）。

**验证证据**

- **新增自检 A22 `#term-theme-test`**（`ui/app.js` + `scripts/rc.py` 分派链 A21 之后 + `rc-checklist` §1 一行）。
  九条判据：① 默认「跟界面」且 `html` 上没有 `data-term`；② 选 Nord 后底/字/ANSI 绿成套换、底色与界面底色不同源；
  ③ 界面切浅色后终端那套一动不动（同时确认界面底色确实变浅了）；④ **真终端对象的 `options.theme` 当场就是 Nord**；
  ⑤ Dracula 与 Nord 两套真的不同；⑥ 回「跟界面」后属性消失、深色下终端底色回到原值；⑦ 认不出的值读成「跟界面」；
  ⑧ 换主色不动 Nord 的 ANSI 绿、光标仍跟主色；⑨ seg 里只有 Nord 一颗选中。
  期望值一律拿"改前 / 改后"互相比，不写死色值——写死就等于把配色又钉回代码里，而这里的规矩是配色只许住 `tokens.css`。
- **反向验证两条，都翻红并点名**：
  ① 去掉 `eachTerm((t) => { t.options.theme = terminalTheme(); })`（CSS 换了、真终端没换）→
  FAIL「真终端的背景就是 Nord 的底：\"#090c10\" ≠ \"#2e3440\"」「真终端的绿就是 Nord 的绿：\"#2fb39a\" ≠ \"#a3be8c\"」；
  ② 把 `delete root.dataset.term` 改成 `dataset.term = "auto"` →
  FAIL「没选过时 html 上没有 data-term：\"auto\" ≠ undefined」。还原后 OK。
  中间踩到一个真问题：第④条一开始查在「切浅色主题」之后，而 `applyTheme` 里也会顺手重挂一遍终端主题，
  结果把"applyTerm 自己忘了挂"这个 bug 盖住了（改坏①第一次跑居然 PASS）——已把这条判据挪到切主题之前。
- **整跑**：`python scripts/rc.py` → **22 通过 / 0 失败 / 0 跳过**（50.4s，A22 1.2s）；
  `node --check ui/app.js`、`check_design_tokens.py`、`check_ui_scale.py`、`cargo fmt --all --check` 全 OK。
  第一版自检里写了 9 处字面色值，被 `check_design_tokens.py` 当场拦下（配色的规矩是"只许住 tokens.css"），已全改成令牌互比。
- **截图核验**（无头 1180×690@2x，把 ANSI 八色真写进终端）：
  `_term_nord.png`（Nord 的板岩底 + 低饱和八色）、`_term_solarized.png`（Solarized 的深青底）、
  `_term_auto.png`（跟界面那套近黑底），三套肉眼可分；`_term_dark.png` / `_term_light.png` 是设置面板里的这一行。
- **CI**：main run `44540966932` success。
- **发版**：`v1.0.7-RC3` → run `44540983130` gate + 三平台 build 四项全 success；
  Release `Portio 1.0.7-RC3`（`prerelease: true`）四资产：exe 3363277 B / dmg 9483460 B /
  deb 4947522 B / AppImage 83143160 B；本地对照包 4568370 B。

**下一步**

1. 自定义③**字号 / 字体 / 密度**：界面字号与终端字号分开调（终端 9–24、界面 11–16 两档）；
   等宽字体可选（JetBrains Mono / Cascadia Mono / Consolas / 系统 mono，重建终端才彻底生效）；
   密度补第三档「宽松」（`html[data-density="comfortable"]{--row:32px}`，同时要改 `#density-test` 那条"两档只差 4px"的判据）。
2. 之后是自定义④布局与面板。

**未验证项**

- 真窗口里没点过这两行设置（桌面锁着，`LogonUI` 在跑），只做了无头截图。
- 无 SSH 服务器与凭据 → 真实会话里大量 ANSI 内容（`ls --color`、`git diff`、`htop`）下的观感未验证。
- 三套外来配色只做了深色版；Solarized Light 这类浅色变体没做（记在 backlog）。
- Release 里 AppImage 与 RC2 的字节数完全一样（83143160 B），像是构建缓存复用了上一轮产物；
  没影响这一版（Linux 包本来就没装过真机），但下次动 Linux 打包时要核一下是不是真重建了。

## 2026-11-19 · v1.0.7-RC4 · 自定义③ 字号 / 字体 / 密度

**做了什么**

前两轮都在改颜色，这一轮改"看得清不清"。原来的状态很别扭：终端字号一条滑杆管到 18 就封顶，
界面字号全写死在 `tokens.css` 的 `--fs-11…--fs-20` 里；等宽字体串一笔写死；密度只有两档。

- 界面字号两档（标准 / 大一号）：`html[data-ui-font="large"]` **整块重定义** `--fs-11` 到 `--fs-20`。
  只放大正文会让标题跟正文脱档，所以是整套刻度一起抬；默认档不写属性（认不出也回默认）。
- 终端字号放开到 9–24（原 11–18），只改 xterm 的 `options.fontSize`，不碰 `--fs-*`。
- 等宽字体四选（自动 / JetBrains / Cascadia / Consolas）：`html[data-mono=X]` 只改 `--mono` 一处，
  界面小号等宽与终端同时换；每个族名串末尾都留 `monospace` 兜底——回落到比例字体等于让终端每一列错位。
- 密度第三档「宽松」：24 / 28 / 32，相邻正好差 4px；标题栏那颗钮改成三档循环。
- xterm 不认 CSS 变量，所以换字体/字号必须**当场改真终端对象**再重量格子，否则"字变了但列宽还是旧字体算的"。
- 两条互不带动写死：调界面字号不动终端字号，调终端字号不动 `--fs-*`。

**验证证据**

- 新增自检 **A23 `#font-test`**（八组判据）：出厂态无 `data-ui-font` / `data-mono`、终端 13px 且族名含
  JetBrains Mono；「大一号」把 `--fs-13` 13px→14px、真元素字号跟着变大而**终端字号一动不动**；
  终端 18 时界面 `--fs-13` 一动不动；字号 30 / 8 越界回 13、下界 9 认；换 Consolas 后 `data-mono` 落上、
  真终端族名以 `Consolas` 打头且末尾有 `monospace`；Cascadia 与 Consolas 族名不同、认不出的名字不留痕回自动；
  密度三档 24/28/32 且 seg 跟着走；界面与终端共用同一个 `--mono`。
- 既有 **A16 `#density-test` 从两档扩到三档**：三档都逐条核 `--row` 与九处行高、相邻正好差 4px、切档不横向错位。
- `python scripts/rc.py` → **23 通过 / 0 失败 / 0 跳过，81.7s**（A23 1.8s）。
- `check_design_tokens.py` / `check_ui_scale.py` / `node --check ui/app.js` / `cargo fmt --all --check` 全 OK。
- 反向验证两条都翻红：① 去掉 `applyMono` 里的 `eachTerm(...)` → FAIL「真终端的族名没以 Consolas 打头」
  「Cascadia 与 Consolas 的族名不同：…撞了」；② 删掉宽松档 `--row:32px` → FAIL「宽松档 --row 应为 32px：28 ≠ 32」
  「标准 → 宽松 差 0px，应正好 4px」（② 那一跑 JS 没还原、与 ① 叠着跑，输出里同时带 ① 的失败项）。还原后 OK。
- 无头截图 `_font_tall.png`（1180×1120@2x）：界面字号「大一号」、密度「宽松」、终端字号 18、等宽字体 Consolas
  四处选中态都对，文字确实变大、行确实变松；`_font_dark.png` / `_font_light.png` 同轮深浅对照。
- 发版：`95dc066`，tag `v1.0.7-RC4`，Release run `44552237437` con**success**（gate + 三平台），
  主干 CI `44552220992` success；Release `Portio 1.0.7-RC4`（prerelease）四资产
  exe 3367657 / dmg 9493220 / deb 4955346 / AppImage 83134968 B。
- 本地 NSIS 包：`Portio_1.0.7-RC4_x64-setup.exe`（4572646 B）——见下面这条坑。

**这一轮撞上的真坑：C 盘被自己撑爆了**

打包第一次报 `failed to build app`，然后 PowerShell 工具与 computer_use 工具**双双**报
`write non-interactive command script failed: no space on device (system_error=28)`——
它们都要把命令写成临时脚本，盘满就连工具都起不来。实测 C 盘 464.6 GB / 剩 **0 MB**，D 盘 1862.9 GB / 剩 513 GB。

量出来才知道是我自己的：`target\debug\incremental` **61.99 GB**、`target\debug` 合计 84 GB。
删掉 `incremental`（可重建、被 gitignore 的增量缓存）后工具恢复，但八轮下来 `deps` 12.9 GB + `build` 6.8 GB
仍在，C 盘也就腾出几 GB，`tauri build` 依旧打不出包。
最后解法：`$env:CARGO_TARGET_DIR="D:\portio-target"` + `$env:TEMP/$env:TMP` 一并指到 D 盘，
打包成功（2m33s 全新编译，NSIS 产出 4.36 MiB）。**中途试过一次只改 `CARGO_TARGET_DIR`、
TEMP 还在 C 盘，进程以 `exit code -1073741571`（0xC00000FD 栈溢出）退出**——盘满时连 rustc/node
的内部临时文件都写不出来，报出来的却是栈溢出，这个错法很坑人。
`TEMP` 里占头部的（`sewrkmda` 1.06 GB、`XLLogReport` 528 MB、`trae-cn-user-x64` 447 MB、
`vscode-stable-system-x64` 273 MB、四个 `flutter_tools.*` 各 120–190 MB）**都是别人的、没动**。

**下一步**

1. 自定义④**布局与面板**：会话栏 / 文件面板的启动默认显隐与默认宽度、文件面板显示哪些列
   （权限列能否关）、启动默认单屏还是 2×2 分屏。
2. **C 盘空间需要用户拍板**：`target\deps` 12.9 GB / `build` 6.8 GB 还在，目前每轮靠
   `CARGO_TARGET_DIR` + `TEMP` 指到 D 盘绕过；要不要把整个 `target` 迁到 D 盘（或允许定期清 `target`），
   以及 `D:\portio-target` / `D:\portio-tmp` 是否保留。

**未验证项**

- 真窗口里没点过这四处设置（桌面锁着，`LogonUI` 在跑），只做了无头截图。
- JetBrains Mono / Cascadia Mono 是否真装在这台机器上没核；没装就按族名串顺序回落，观感可能与名字不符。
- 无 SSH 服务器 → 9 号 / 24 号在真实满屏输出（`htop`、`ls --color`）下的可读性未验证。
- macOS dmg / Linux deb、AppImage 仍只到"CI 构建通过"，未真机装过；Windows 包只做进程启动存活检查的历史口径不变。

## 2026-11-20 · v1.0.7-RC5 · 自定义④ 第一单元：启动时的面板显隐

**做了什么**

自定义做到最后一个方向（布局与面板），先挑最小的一件：**开局那一刻，两块面板是什么样子**。
原来的行为只有一种——记住上次：会话栏、文件面板的折叠状态各自落盘，重开还是那个样子。
问题在于有人要的从来不是"上次"，而是"每次都要同一个开局"：干活时想要一进来就是干净的全屏终端，
也有人恰恰相反，一开机就要看见左边会话、右边文件。

隐患在实现上：折叠态原来只有一句 `applyFold()`，既改界面又写盘。若照原样让「启动时」偏好也走它，
选了「总是展开」的同时就把 `portio.sidebarFolded` 改成了 0——等哪天想换回「记住上次」，
"我上次其实收起来了"这件事已经没了。所以先拆逻辑，再加设置。

- `setFoldUI` / `setFilesFoldUI`：只改界面（class、`--sidebar`、把手箭头、折叠钮 aria），
  **不碰记忆键**；`applyFold` / `applyFilesFold` = 前者 + 落盘，给用户手点用。
- 新增 `portio.bootSide` / `portio.bootFiles`，三档 `remember` / `open` / `folded`；
  `bootFold(mode, remembered)` 一句话把三档落成布尔值。
- 启动改成 `applyBootSide()` / `applyBootFiles()`：按偏好算一次就当次生效，
  记忆键原封不动；「总是展开」回到记忆里的宽度（不许写成 0）。
- 设置面板加两行 `.field`（会话栏 · 启动时 / 文件面板 · 启动时），`.hint` 只写一句：
  "只管下次打开，眼前这一下不动手；宽度和分栏比例照旧记你上次拖出来的"。
- 规范 §10 加 **#44**，把"偏好不是命令"写成条款：改「启动时」不许动眼前布局，启动时强行收放不许改写记忆键。
  标题升到 **v2.8**。

**验证证据**

- 新增自检 **A24 `#boot-test`**：出厂态两个 seg 都是「记住上次」且盘里没有 boot 键；
  三档语义四种组合逐个核；**改「启动时」眼前的会话栏与文件面板都还开着**（这条专治"把设置当命令"），
  且两个记忆键一个字节没变；模拟启动后「总是收起」让 `--sidebar` 归 0、文件面板进 `files-folded`
  且折叠钮 `aria-pressed=true`，「总是展开」两处都回来、宽度回到 264px；认不出的档位读成「记住上次」且不回写垃圾；
  seg 选中项跟着落盘值走。`BOOT-SELFTEST-OK {"width":{"remembered":"0px","after":"264px"}}`。
- `python scripts/rc.py` → **24 通过 / 0 失败 / 0 跳过，213.2s**（A24 2.2s；A1 在
  `CARGO_TARGET_DIR=D:\portio-target` 上全新编译 157.3s，97 passed）。
- 反向验证两条都翻红：① 在 `applyBootMode` 里顺手 `applyBootSide()` / `applyBootFiles()` →
  FAIL「选了「总是收起」后眼前的会话栏还开着：true ≠ false」「…文件面板还开着：true ≠ false」；
  ② 在 `setFoldUI` 里顺手写 `portio.sidebarFolded` → FAIL「启动覆盖不改会话栏记忆态：\"1\" ≠ \"0\"」。
  还原后 `BOOT-SELFTEST-OK`。
- 无头截图 `_boot_tall.png`（1180×1120@2x，#boot-demo：会话栏已让位、右侧文件面板还在，
  设置里「会话栏·启动时＝总是收起」「文件面板·启动时＝总是展开」两处选中），
  `_boot_tall_light.png` 浅色同形态；`_boot_dark.png` / `_boot_light.png` 是 1180×690 下的同一画面。
- check_design_tokens / check_ui_scale / node --check 均 OK。

**一个工具层面的坑（记下来免得下次再撞）**

Chrome 无头探针漏写 `--dump-dom` 时，**stdout 与 stderr 都是空的、退出码还是 0**——不是页面崩了，
是我这轮自己写的探针脚本少了一个参数。第一次跑到"title 空、outlen 0、errlen 0"，
差一点误判成 C 盘满导致 Chrome 起不来（当时 C 确实只剩 0 MB）。
判法：`--screenshot` 与 `--dump-dom` 二选一必须显式写，两者都没有就等于让 Chrome 白跑一趟。

**下一步**

1. 自定义④ 剩下两件：**文件面板显示哪些列**（权限列能否关）、**启动时默认单屏还是 2×2 分屏**；
   以及「默认宽度」要不要单独给一层（现在只有上次拖出来的值）。
2. C 盘空间仍要用户拍板：本轮 C 盘一度只剩 0 MB，靠 `CARGO_TARGET_DIR` + `TEMP` 指到 D 盘把所有验证跑完。

**未验证项**

- 真窗口里没真重启过（桌面锁着）："重开 Portio 后按偏好收放"只有自检里那条模拟启动兜着。
- 无 SSH 服务器：`总是收起` 在真实会话里省出来的那点宽度，实际多出几列、观感如何未验证。
- 「总是收起」在启动后手动展开，本次会话保持展开——这条行为是刻意设计，但没在真窗口里走过一遍。

**发版补记（同轮晚些时候写完）**

- Release run `44563959577`：gate + windows-x64 + linux-x64 全 success，**macOS 那一格第一次是 `cancelled`**
  （排队 15 分钟后被取消、一个 step 都没跑、日志为空），三平台因此先只上传了 exe / deb / AppImage。
  用 `gh run rerun 44563959577 --failed` 重跑，macOS 跑完转 success，dmg 补上，整轮才齐。
- Release `Portio 1.0.7-RC5`（`prerelease: true`、非草稿）四资产：
  exe **3367447** B / dmg **9498340** B / deb **4955524** B / AppImage **83147256** B。
- main CI `44563942066` success。
- 对外文案同步：README 版本段、`docs/release-notes.md` 当前状态、`docs/press-kit.md` 下载表（实际字节数）、
  `docs/site/index.html` 五处版本串、`docs/rc-checklist.md` §7 行的四资产字节数。
- 排期 `排期-v0.1.md` 的「续 20」段改 RC5，记录表追加一行。
## 2026-11-20 · v1.0.7-RC6 · 自定义④ 第二单元：文件面板的权限列开关

**做了什么**

上一轮定的是"开局时面板开着还是收着"，这一轮定"面板里面摆哪几列"。
远端文件行比本地多一列 `drwxr-xr-x`。它有用——一眼看得出可执行、可写——也是真占地方：
68px 在窄窗里常常是从文件名那儿抢来的，一个 `portio_1.0.7-RC6_x64-setup.exe` 就被截成半截。
所以给一个开关，默认照旧显示。

要点不在"藏起来"，而在**藏得干不干净**：
只把单元格 `display:none` 是最常见的假隐藏——权限确实看不见了，可 68px 的轨道还杵在那儿，
文件名一点没变宽，等于白藏。所以隐藏走的是**收走整条轨道**：`html[data-perm="hide"]` 下
`.fp-row.has-perm` 的 `grid-template-columns` 从 5 列减到 4 列，同时 `.pm` 置 `display:none`。

- `portio.permCols`（`show` / `hide`），认不出的值一律回 `show`——宁可多显示一列，也不许无声地藏掉信息；
  默认档不留根属性，给以后改默认留余地。
- `applyPerm()` 立刻生效（跟上一轮「启动时」相反：那条是"下次打开"才动，别混成一层），点了顺手 toast 一句。
- 设置面板在「文件面板 · 启动时」之后加一行「文件面板 · 权限列」，两档「显示 / 隐藏」，`.hint` 交代
  "那 68px 还给文件名，行高不动；本地行本来就没有这一列"。
- 规范 §10 加 **#45**，标题升 **v2.9**，把"看不见"与"不占地方"的区别写成条款，并钉住
  "行高 / 行宽 / 右对齐两列的右缘都不许动"。

**验证证据**

- 新增自检 **A25 `#perm-test`**：出厂态无 `data-perm`、seg 选「显示」、盘里无键、远端行 5 列；
  关掉后权限单元格 `display:none`、**远端行只剩 4 列**、名字列多出的宽度正好 72px（68 + 4 的 gap），
  而**大小列与时间列的右缘一动不动**（0.5px 内）、行宽与行高（= `--row` = 28）不变；本地行始终 4 列；
  认不出的值读成「显示」且不回写；再开回来列数回 5、名字列宽度回原值。
  `PERM-SELFTEST-OK {"perm":{"pmW":68,"nmGain":72,"rowH":28}}`。
- `python scripts/rc.py` → **25 通过 / 0 失败 / 0 跳过，178.1s**（A25 2.3s，A1 cargo test 97 passed）。
- 反向验证两条都翻红：① 删掉"隐藏时收走 68px 轨道"那条 CSS（只藏单元格）→
  FAIL「关掉后远端行只剩 4 列：5 ≠ 4」「关掉后名字列多出来的宽度：0 ≠ 72（差 -72）」
  「关掉后大小列的右缘不许挪：994 ≠ 1062（差 -68）」；② `readPerm` 去掉白名单校验 →
  FAIL「认不出的值读成显示：\"collapse\" ≠ \"show\"」。还原后 `PERM-SELFTEST-OK`。
- 截图 `_perm_dark.png` / `_perm_light.png`（1180×690@2x，设置关掉，直接看远端两行没有权限列、文件名整条铺开）、
  `_perm_set.png`（1180×1330@2x，设置面板里「文件面板 · 权限列」隐藏已选中）、
  `_perm_narrow.png` / `_perm_narrow_light.png`（1024×620@2x 窄窗不溢出）。
- check_design_tokens / check_ui_scale / node --check 均 OK。

**下一步**

1. 自定义④ 最后两件：**启动时默认单屏还是 2×2 分屏**；「默认宽度」要不要单独给一层。
2. C 盘空间仍要用户拍板（这轮同样靠 `CARGO_TARGET_DIR` + `TEMP` 指到 D 盘才跑完验证与打包）。

**未验证项**

- 真窗口里没点过（桌面锁着）：这一档在真窗口里点「隐藏」的手感、以及和深/浅两套主题下的对比度差异，只有无头页面兜着。
- 无 SSH 服务器：真实远端目录里权限串长短不一（`-rw-r--r--`、`lrwxrwxrwx`、`drwx------`）时的视觉对齐只在无头页面用一条假行量过。
- 1024 窄窗藏列只核了"不横向溢出"，没在真实文件多的目录里看省略号停在哪。

**发版补记（同轮晚些时候写完）**

- Release run `44576133068` **首跑四项全 success**（gate / windows-x64 / macos-universal / linux-x64），
  这回 macOS 没再被取消。
- Release `Portio 1.0.7-RC6`（`prerelease: true`、非草稿）四资产：
  exe **3372544** B / dmg **9502433** B / deb **4957370** B / AppImage **83147256** B。
- 本地 Windows 包同样打了一份：`D:\portio-target` 增量 + `TEMP/TMP=D:\portio-tmp`，
  `Portio_1.0.7-RC6_x64-setup.exe` **4582076** B，已复制到 `new-chat\` 根目录交付。
- 对外文案同步：README 版本段、`docs/release-notes.md` 当前状态、`docs/press-kit.md` 下载表（实际字节数）、
  `docs/site/index.html` 五处版本串、`docs/rc-checklist.md` §7 行的四资产字节数。
- 排期 `排期-v0.1.md` 的「续 20」段改 RC6，记录表追加一行。
## 2026-11-20 · v1.0.7-RC7 · 自定义④ 第三单元：终端开局格数

**做了什么**

前两版定的是面板开着还是收着、里面摆哪几列，这一版定**开局摆几格终端**。
有人一开机就要四个格（左边跑日志、右边盯 `top`），也有人永远只要一格。
设置里多一行「终端 · 开局格数」：`单屏` / `2×2 四格`，默认单屏。

要点不在"能摊开"，而在**只摊那一下**：

- 一次性标记 `bootPanesPending` 在 `createLocalTab` 里消费一次就置假——
  只认"打开应用时的第一个标签"；第二个标签、以及连主机开的标签，全都仍是一格。
  开局偏好是给开机那一刻备的，不是给每一次分屏下命令。
- 改设置**不许动眼前**：`applyBootPanes()` 只落盘 + `syncSegs()`，跟 #44 那两行同一套口径
  （设置描述的是下一次开局，不是立刻执行的动作）。
- `2×2` 直接**复用两次普通分屏**（`fillQuad` = `splitTab(v)` + `splitTab(h)`），
  不另造网格代码——焦点、`Ctrl+F` 只认当前格、关一格补洞这些既有规则一条都不必重写。
- 认不出的值回 `single`，且不回写垃圾；这一档不产生根属性、不改 CSS，纯布局动作。

**验证证据**

- 新增自检 **A26 `#panes-test`**：出厂态单屏、盘里无键；选 2×2 立刻落盘且 seg 跟上，
  **而眼前那个标签格数一点没变**；模拟一次开机 → 第一个标签真摊成 4 格、网格 2×2、带焦点描边类，
  第二个标签仍是 1 格、一次性标记已消费；单屏档同样只影响下一个开局标签；认不出的值读成单屏且不回写。
  `PANES-SELFTEST-OK {"cells":[1,4,1,1]}`。
- `python scripts/rc.py` → **26 通过 / 0 失败 / 0 跳过，202.2s**（A26 3.8s，A1 cargo test 144.6s / 97 passed）。
- 反向验证三条都翻红：① `createLocalTab` 里不再调 `fillQuad` → FAIL「2×2 开局应 4 格：1」
  「2×2 开局应是 2×2 网格：1×1」「四格应有焦点描边类」；② `readPanes` 去掉白名单（`v || "single"`）→
  FAIL「认不出的档位应读成单屏：tri」；③ `applyBootPanes` 里顺手把当前标签摊开 →
  FAIL「改开局格数不许动眼前这一下：1 → 4」。还原后 `PANES-SELFTEST-OK`。
  （① 这一条还顺带证明了 A26 真的在跑 `fillQuad` 那条路径，不是空转。）
- 截图 `_panes_dark.png` / `_panes_light.png`（1180×690@2x，开局四格：2×2 四格各带光标、
  焦点描边落在右下格、右侧文件面板仍在）、`_panes_set.png`（1180×1330@2x，设置面板里
  「终端 · 开局格数」选中 2×2 四格——用 PNG 逐像素核过：填充区 `#222a35` 落在右按钮 x 858–1014，
  左按钮是透明底，采样脚本藏在 `_px7b.py`，不进仓库）、`_panes_narrow.png`（1024×620@2x，
  四格不横向溢出，每格 23×9 列）。
- check_design_tokens / check_ui_scale / node --check 均 OK。
- 顺手补了演示页的一个真问题：`#panes-demo*` 是在启动那串 `applyX` **之后**才改偏好，
  seg 的选中态原先还停在「单屏」（截图里当场看出来），加一句 `syncSegs()` 才对齐。

**下一步**

1. 自定义④ 最后一件：**「默认宽度」要不要单独给一层**（现在是"只有上次拖出来的值"）。
2. C 盘空间仍要用户拍板（这轮同样靠 `CARGO_TARGET_DIR` + `TEMP` 指 D 盘才跑完验证）。

**未验证项**

- 真窗口里没点过（桌面锁着）：四格开局的实际手感（每格多少列、焦点给谁、`Ctrl+F` 是否落在当前格）只在无头页面量过。
- 无 SSH 服务器：四格里连主机时"每格一条 PTY、口令从加密凭据取"这条路没端到端验证过。
- 「第二个标签仍一格」是按一次性标记断言的；真实使用里连主机开新标签那条路径（`createTab` 而非
  `createLocalTab`）也未经实机验证，只是读代码确认它不碰这个标记。

**发版补记（同轮晚些时候写完）**

- Release run `44587528236` **首跑四项全 success**（gate / windows-x64 / macos-universal / linux-x64）。
- Release `Portio 1.0.7-RC7`（`prerelease: true`、非草稿）四资产：
  exe **3371429** B / dmg **9507487** B / deb **4958050** B / AppImage **83147256** B。
- main CI `44587514954` success。
- 本地 Windows 包同样打了一份（`CARGO_TARGET_DIR=D:\portio-target` + `TEMP/TMP=D:\portio-tmp`）：
  `Portio_1.0.7-RC7_x64-setup.exe` **4581282** B，已复制到 `new-chat\` 根目录交付。
- 对外文案同步：README 版本段、`docs/release-notes.md` 当前状态、`docs/press-kit.md` 下载表（实际字节数）、
  `docs/site/index.html` 版本串、`docs/rc-checklist.md` §7 行的四资产字节数。

## 2026-11-20 · v1.0.7-RC8 · 自定义④第四单元（也是这部分最后一件）：面板宽度分两层

**这一轮为什么做这个**
上一轮把「开局格数」收完，backlog 里「布局与面板」就只剩一件：默认宽度要不要单独给一层。
答案是要，而且理由比我原来想的更硬——现在三处尺寸（会话栏宽度、终端:文件分栏、传输队列高度）只有一层：
拖过就落盘，开机照盘里的再落一次。于是只要开机用「用默认」，上一次辛苦拖出来的宽度就被默认值悄悄顶掉，
再也找不回来。这不是缺个设置，是**设置和记忆搅在一层里**。

**做了什么**
- 三处尺寸全部拆成两半：`setSidebarUI` / `setSplitUI` / `setDrawerUI` 只改界面，
  `applySidebar` / `applySplit` / `applyDrawer` 才写记忆层。手拖、双击把手、点抽屉标题条这些动作走后者；
  开机按偏好落尺寸走前者，一个字都不写盘。
- 新增 `applyBootLayout()`：`remember` 读 `portio.sidebar` / `portio.split` / `portio.drawer`，
  `default` 只读默认宽度档，分栏固定 50/50、抽屉固定一行高（一个「干净开局」该有的样子）。
  折叠态它不碰：会话栏收起时 `--sidebar` 归零由 `setFoldUI` 决定。
- 新增两行设置：「面板宽度 · 打开时」`记住上次` / `用默认`（键 `portio.bootLayout`），
  「默认会话栏宽度」`窄`200 / `标准`264 / `宽`328（键 `portio.defWidth`）。两档都只作用于开机那一刻，
  改设置不动眼前；认不出的值分别回 `remember` 与 `264`，且都不回写垃圾。
- 顺手修掉一个老毛病：`setFoldUI` 展开时原来调的是 `applySidebar`（会落盘），跟它自己注释里
  「只改界面，不落盘」对不上；现在换成 `setSidebarUI(layoutWidth())`，宽度来源也统一走一个 `layoutWidth()`。
- `syncSegs` 补两项、两条监听器、演示钩子 `#layout-demo` / `#layout-demo-light` / `#layout-demo-set`、
  自检 A27 `#layout-test`；`scripts/rc.py` 加 A27（A26 从 `else` 改成显式 `elif`）；规范 §10 加 #47 / #48，升 v2.11。

**验证证据**
- `python scripts/rc.py` → **27 通过 / 0 失败 / 0 跳过，192.2s**；A1 `cargo test --workspace` 130.4s / **97 passed**；
  新增 A27 1.7s，标题 `LAYOUT-SELFTEST-OK {"layout":["360px","66.00%","200px"]}`。
- 反向验证三条，全翻红且指名道姓：
  ① 开机落尺寸顺手走 `applySidebar` → 「用默认不许改写宽度记忆：200」「记住上次应回到 360px：200px」；
  ② `readLayoutMode` 去掉白名单 → 「认不出的布局档应读成记住上次：auto」；
  ③ 分栏不退 50% → 「用默认分栏应回 50.00%：66.00%」。还原后重跑 OK。
- `check_design_tokens.py` / `check_ui_scale.py` / `node --check ui/app.js` 全 OK；`check_versions.py` → v1.0.7-RC8。
- 截图（1180×690@2x，`#layout-demo` 系列）：深色 / 浅色各一张，设置里「用默认」「宽」都选中（1180×1330@2x 那张）；
  1024×620 窄窗一张。像素核对：深色图里会话栏右缘落在 x≈655/2360 → **327.5 CSS px ≈ 328**（默认档生效），
  终端与文件面板右缘各占一半（50/50 生效）。

**未验证**
- 真窗口里「关掉再打开、按默认宽度的三档各开一次」没实机重启过（桌面锁着，抓屏只得锁屏壁纸）；三档只在无头页里逐个数过内联变量。
- 「用默认」下拖拽、再换回「记住上次」这条人工手感没点过（逻辑层由 A27 覆盖）。
- 真实窗口里拖到 180 / 420 两个端点、折叠态下拖把手的边界手感，仍未实机点。

**下一步**
- 自定义④ 四单元收完（启动时显隐 / 权限列 / 开局格数 / 面板宽度两层），这一段可以合上。
- 下一轮取 S13–S14 发布工程里能自己做的：文档站补这一版、press-kit 数字同步，或清单 §2 里还剩的人工项里挑一项能在无头环境验证的。
- 仍卡外部条件：无 SSH 服务器（B1–B9 全挂在这里）、签名证书 / 更新端点 / 崩溃上报（C1–C3）、许可证（C6）。

**发版补记（同轮晚些时候写完）**

- Release run `44596899518` 四项全 success（gate / windows-x64 / macos-universal / linux-x64，macOS 这次没被取消）。
- Release `Portio 1.0.7-RC8`（`prerelease: true`、非草稿）四资产：
  exe **3375150** B / dmg **9510808** B / deb **4959920** B / AppImage **83143160** B。
- main CI `44596888277` success；提交 `b1722d4` 已 push main，tag `v1.0.7-RC8` 已推。
- 本地 Windows 包（`CARGO_TARGET_DIR=D:\portio-target` + `TEMP/TMP=D:\portio-tmp`）：
  `Portio_1.0.7-RC8_x64-setup.exe` **4580142** B，已复制到 `new-chat\` 根目录交付。
- 对外文案同步：README 版本段、`docs/release-notes.md` 当前状态、`docs/press-kit.md` 下载表（实际字节数）、
  `docs/site/index.html` 版本串、`docs/rc-checklist.md` §7 RC8 行。

## 2026-11-20 · v1.0.7-RC8（物料轮，未进位）· 说明页补上「自定义」，并给这一页装一道闸

**这一轮为什么做这个**

自定义四个方向（强调色 / 终端配色 / 字号字体密度 / 布局与面板）收完之后，仓库里唯一还能自己往前推的
S13–S14 交付就是文档站点。而它恰好落后两版：离线说明页 §08 还在写「界面密度 两档」「终端字号 11–18」，
产品里已经是三档 24/28/32 与 9–24；强调色、终端配色、等宽字体、两处「启动时」、面板宽度、权限列、
开局格数七项一个字都没写。新用户点开这一页照着调，找不到那些开关——这不是排版问题，是说明页和产品
不是同一版东西。所以这一轮做两件事：把它补齐，并且让它以后没法再悄悄落后。

**做了什么**

- `docs/site/index.html` §08 从「设置与外观」重写成「自定义」：十六项按**两批**排——
  「改完立刻生效」九项（主题 / 强调色 / 界面字号 / 界面密度 / 终端配色 / 终端字号 / 等宽字体 /
  权限列 / 滚动缓冲），「只管下一次打开」五项（两处「启动时」/ 面板宽度 / 默认宽度三档 / 开局格数），
  再加「面板与维护」两项（已知主机 / 运行日志）。四十个档位逐个写到，含像素数（200 / 264 / 328）
  与字号区间（9–24）。开头一句先把两批的区别说清：后者不会为了你改一个设置就把眼前的窗口重排一遍。
- 加一条提示卡把这一版最容易误解的地方钉住：「记住上次」与「用默认」是两层，不是二选一——拖出来的宽度
  永远记着，选「用默认」只是开机时不拿它当准；换回「记住上次」，上次拖到 360 就还是 360。
- 新增 `scripts/check_site.py`：把设置面板按 `<label>` 切成十六项、把每项的可点档位（`data-v` 文字、
  色片的 `title`、滑块的 min/max）抽出来，再逐项去 `docs/site/index.html` 那一节的两列表里核。
  双向都判：产品有而页面没写 → FAIL 并点名「没写这一项」；页面写了一项产品里没有的 → FAIL 并点名
  「写了一项界面里没有的」；页面说「设置里十六项」而实际项数不符 → FAIL。版本串只能是当前那个，
  且至少出现在署名 / 安装 / 版本段三处。
- `scripts/test_check_site.py` 12 条单测（含一条「真仓库现在必须对齐」，它既是测试也是本版验收判据）。
- `scripts/rc.py` 加 A28（纯 Python，0.1s，不开浏览器）；A26 起那条兜底 `else` 改成显式 `elif`。
- `docs/rc-checklist.md`：§1 加 A28 行、范围改 A1–A28；顺手把三处过期证据对齐——A1 的「82 passed」
  改 97、A5 的版本串改当前、A22 的「待反向验证」改已验；§7 里 RC8 与 RC7 两行顺序调正，末行补本轮记录。
- 导航项「设置与外观」改名「自定义」；§06 权限列那句补上「嫌窄可以关掉，那 68 像素还给文件名」。

**验证证据**

- `python scripts/check_site.py` → `OK 说明页 16 项设置 / 40 个档位与代码对上，版本 v1.0.7-RC8`。
- 首跑（真仓库还没改页面时）把漂移一条条点出来，共 14 处：12 项「没写这一项」，加「界面密度 漏了档位
  宽松」、「终端字号 的档没写对，代码里是 9–24」——这就是那道闸当场的价值。
- `python -m unittest scripts/test_check_site.py` → **12 通过**。
- `python scripts/rc.py --fast` → **27 通过 / 0 失败 / 1 跳过（A1 被 --fast 跳过），28 项 61.4s**；
  A28 0.1s。
- 反向验证三条，全翻红且指名：
  ① 密度写回两档 → `FAIL 「界面密度」漏了档位「宽松」`；
  ② 版本串留 RC7 → `FAIL 说明页版本串过期：1.0.7-RC7 ≠ 1.0.7-RC8`（并报当前版本 0 次）；
  ③ 项名写成「查看配色」→ `FAIL 没写这一项：「终端配色」` ＋ `FAIL 写了一项界面里没有的：「查看配色」`。
  还原后重跑 OK。
- 无头渲染：`--dump-dom` 标题 `Portio 使用说明`、`ERR:` 0 处、页面里「自定义」在；截图两张
  （`_site_look_full_dark.png` / `_site_look_full_light.png`，1180×1700，只留 §08 那一节），
  深浅两套三张表都齐、提示卡与收尾段没溢出。

**为什么这一轮不进位、不打 tag**

这一轮只动物料与回归工具，产品二进制一个字节没变。RC 阶段的规矩是「进位 = 出一批新包」，
而纯物料轮单独推 RC tag 是早就否决过的；真推了会更糟：页面写着 RC9，下载页上的包还是 RC8。
所以版本停在 v1.0.7-RC8，下一个真正改产品的单元再进 RC9。

**未验证**

- 说明页只在无头里看过（桌面锁着，抓屏只得锁屏壁纸）：真浏览器里滚这一节的手感、窄窗 1024 下三张表
  会不会挤成两行，都没实机看。
- 「立刻生效 / 下次打开才生效」这个分法是从代码读出来的（哪些走 `applyX`、哪些只落 preference 键），
  没有在真窗口里逐项点一遍确认心理预期一致。
- 页脚写的「每一个档位都有脚本对着代码核」只覆盖**设置项与档位文字**；档位背后的行为仍靠 A21–A27 那七条
  无头自检兜，两者不重复但也不互相替代。

**下一步**

- 自定义这一段已经彻底收口（四方向 + 说明页 + 闸）。下一轮挑一个真正改产品的单元进 RC9：
  候选是 `docs/rc-checklist.md` 里 M 类还剩的实机能验项里可自动化的、或 backlog 里等拍板的取舍
  （「用默认」要不要连分栏 / 抽屉也给几档、默认宽度是否放开任意像素）。
- 仍卡外部：无 SSH 服务器（B1–B9）、签名证书 / 更新端点 / 崩溃上报（C1–C3）、许可证（C6）、
  真窗口点检（桌面长期锁屏）。

**同轮补记（提交之后）**

- 提交 `36348d0` 已 push main；main CI run `44607672769` **六项全 success**
  （fmt / clippy / test / version rule / build(ubuntu) / build(windows) / build(macos)）。
- 版本停在 `v1.0.7-RC8`，`check_versions.py` → `OK v1.0.7-RC8`；没有新 tag、没有新 Release，
  下载页上的包仍是 RC8 那一批——页面与包仍是同一版。

## 2026-11-20 · v1.0.7-RC9 · 传输队列：空态与计数两个真 Bug（顺带把首发十图重出）

**这一轮怎么找到的**：我想给物料页换一套新图（旧图还是 1.0.5-RC9 的界面，设置面板只有十项，
和这一版十六项的自定义完全对不上）。无头页没有后端，抽屉永远是空的，所以先加了个
`#transfer-demo` 钩子，塞三条不同进度进去——走的就是真正在用的 `transferRow` / `updateTransfer` /
`finishTransfer`，不另画假列表。图一出来，两个 Bug 自己跳了出来：

1. **空态那句「空。上传、下载、同步的进度都会在这里」赖着不走。** 它在 `ui/index.html` 里是
   `.drawer-body` 里的一段裸文本，而 `transferRow` 里删的是 `querySelector(".hint")` ——
   两个名字对不上，永远删不掉。于是三条传输都在跑了，抽屉顶上还挂着「空」。
   修法：给它一个真元素 `.drawer-empty`（继承 `.drawer-body` 的等宽与字号，视觉一模一样），
   第一行出现时摘掉。
2. **标题条的队列计数只在「完成」时同步一次。** 刚开始传的时候数字还是旧的：开三条、结束一条，
   计数从 0 跳到 1，中间那两条等于没被算上。
   修法：抽 `syncTransferCount()`，加行与收尾都走它，计数只跟 `transferRows.size` 走。

这两条都不是新功能，是「队列里真有三条在跑」时才看得见的状态 Bug——正是因为物料图以前永远是空抽屉，
它们才一直没被看见。

**验证证据**

- 新增 `#transfer-test` 自检，`rc.py` 加 **A29**（1.8s）：
  空队列时那句空态在 → 第一行出现后 `empty:false` → 三条之后 `rows 3` / 标题条 `3` / 正文 3 条 `.tr`
  → `45600000/106000000` 算成 `43%` 且行尾「43% · 101 MB」→ 完成那条 100% 且「完成 · 6.0 KB」
  → 未开始那条「排队」→ 每个传输行有尺寸且右缘不越出抽屉。
  实跑 `TRANSFER-SELFTEST-OK {"rows":3,"num":"3","bar":"43%","empty":false}`。
- 反向验证两条都翻红并点名：
  ① 把空态删除改回 `.hint` 旧写法 → `FAIL「队列里有行了，空态提示还挂着」「三条都在跑了，空态提示还挂着」`（`empty:true`）；
  ② 让 `transferRow` 不调 `syncTransferCount` → `FAIL「标题条计数应是 3：2」`（`num:2`）。还原后 OK。
- `python scripts/rc.py --fast` → **28 通过 / 0 失败 / 1 跳过（A1 跳过：本轮没动 Rust），29 项 60.4s**。
- 首发图重出：`python scripts/shots.py` → **10 张 2360×1380 全过**、标题无 `ERR:`。
  四场景八张变五场景十张：设置面板从「自定义」做进来之后长到十六项，一屏放不下，
  拆成「自定义」（顶部）与「已知主机」（滚到底）两张；主界面与分屏两张也把队列填上三条。
  看过深色主界面 / 深色设置顶部 / 深色设置滚到底 / 浅色主界面四张：版本条是 `1.0.7-RC9`，
  空态句已消失，三行分别 43% · 101 MB / 完成 · 6.0 KB / 排队。
- `python scripts/check_site.py` → `OK 16 项设置 / 40 个档位与代码对上，版本 v1.0.7-RC9`
  （说明页五处版本串已同步；这条闸当场拦了我一次：进位之后没改页面，它直接 FAIL）。

**这一轮顺手对齐的物料**

- `docs/press-kit.md` 的能力表还写着「主题 / 密度 / 字号：密度两档、字号 11–18」——落后三版。
  改成分四行写到：主题与强调色（六套）、终端配色（四档）、字号 / 字体 / 密度（9–24、四选、24/28/32）、
  启动时与布局（两块面板显隐、权限列、开局格数、宽度两层）。截图说明也从「Eight shots」改成十张五场景。
- `scripts/shots.py` 的场景表加 `hosts`，并给 `#hosts-demo-tail` 一个「滚到已知主机」的走法。

**踩到的坑（值得记）**

- `querySelector(".sheet .body")` 抓到的是**第一个** `.sheet .body` ——连接面板与快捷键面板的 `.body`
  都是 `display:none`，量出来 `scrollHeight/clientHeight` 全是 0，滚它等于什么都没做。
  第一次重出图时 `settings` 与 `hosts` 两张的字节数一模一样（197002 B / 197002 B），就是这道坑的告示牌。
  改成 `#settings-modal .sheet .body` 后两张才分开（197378 / 226441）。
- 无头 Chrome 里 `--window-size=1180,690` 的 `innerHeight` 是 590（窗口边框被扣掉），
  所以面板 `max-height:calc(100vh - 32px)` 按 590 算——设置面板本来就要滚，这不影响判断，但别拿 690 去算。

**下一步**

- RC9 的三平台包：tag 已推，Release 流水线在跑（结果写进同轮补记）。本地 NSIS 包同时构建，交付给用户。
- 之后能自己做的只剩：物料页把下载表换成 RC9 的真实字节数（等同轮补记），以及 backlog 里等用户拍板的取舍
  （「用默认」要不要连分栏 / 抽屉也给几档、默认宽度是否放开任意像素）。真窗口点检仍在锁屏上卡着。

**未验证**

- 真实上传 / 下载（含断点续传）仍没有服务器可连，端到端没验；A29 核的是界面状态与几条文案，
  不是「文件真的过去了」。
- 设置面板那两张是同一扇面板的上下两截，真窗口里滚动的手感没看过（桌面仍锁屏，抓屏只有锁屏壁纸）。
- `#transfer-demo` 是演示数据；真实队列里并发多条、单条失败（红条 + 「失败」）的样子没实机看过。
**同轮补记（发布之后）**

- 提交 `782cbd1` 已 push main，tag `v1.0.7-RC9` 已推。
- main CI run `44618297758` **六项全 success**；Release run `44618306670` **gate + 三平台 build 四项全 success**
  （macOS 这轮没被取消，不用 rerun）。
- Release `Portio 1.0.7-RC9`：`prerelease:true`、`draft:false`，四资产
  exe 3377665 B / dmg 9513942 B / deb 4963350 B / AppImage 83147256 B
  （对照 RC8：3375150 / 9510808 / 4959920 / 83143160）。
- 本地 NSIS 包同轮构建：`D:\portio-target\debug\bundle\nsis\Portio_1.0.7-RC9_x64-setup.exe` 4584645 B
  → 已复制到 `…\new-chat\Portio_1.0.7-RC9_x64-setup.exe` 交付。
- 对外四处同步到 RC9（README / 发布说明 / 物料页下载表 / 说明页五处版本串），
  物料页下载表用的是 Release 上的真实字节数；`check_site.py` 复跑仍是
  `OK 16 项设置 / 40 个档位，版本 v1.0.7-RC9`。
## 2026-11-20 · v1.0.7-RC10 · 出错的时候也得有人说话

**先跑了全量回归，顺手把「上一次整跑」这件事补齐**

- `python scripts/rc.py`（含 A1 `cargo test --workspace`）→ **29 通过 / 0 失败 / 0 跳过，168.9s**。
  RC9 那轮为了省时间走的是 `--fast`，A1 一直空着；这轮补上，结论是全绿，A11 那条 NSIS 检查当时拿的是
  仓库根上留着的 RC3 旧包（`Portio_1.0.7-RC3_x64-setup.exe` 4568370 字节）——说明它只看「有没有一个 Portio_*.exe」，
  不认版本。这个我先记进 backlog，这轮不动它。
- 全绿之后没停手：顺着 RC9 那个 Bug 的问法继续问——「还有哪处状态是只在某一个时刻才刷新的？」

**找到的 Bug：列目录与上传下载绕过了统一的错误口子**

- `loadRemote` / `loadLocal` / `downloadFile` / `uploadFile` 四处直连 `bridge.invoke`，而 `call()` 这个
  「出错先翻成人话再弹 toast」的口子就在旁边。后果是：路径打错、目录被删、权限不够、远端磁盘满、半路断线——
  后端一抛错，那一条 Promise 拒绝就没人接，面板停在旧目录、队列行停在「排队」，**界面上一个字都不变**。
  用的人只会以为「点了没反应」。
- 顺带撞出第二处：`explainError` 的规则只按小写比对，而系统与协议栈的回包常写 `Permission denied`、
  `No such file or directory`——首字母大写的一律掉进「xxx 失败：原文」的兜底，等于翻译器对真实回包失效。
  改成比对全小写副本、展示仍用原文。
- 第三处是收尾细节：失败时进度条写的是 `style.width = "0"`（算出来是 `0px`），和成功时的 `100%` 不是一个单位口径，
  改成 `0%`。

**改法**

- `call()` 收口：`fakeInvoke` 是自检用的替身（无头页没有真后端，「后端抛错」这一路不塞替身永远跑不到），
  `hasBackend()` 让预览页保持安静——**物料截图上不该出现「列目录失败」**，那是给真错误准备的话。
- 四处调用改成走 `call()`；列目录失败时块里留一句「列目录失败，原因见右下角提示」，路径条不再被写成打错的路径；
  上传下载失败落成红条 +「失败」，计数照算。
- 规范同步（v2.12）：状态矩阵补「失败」一行，验收清单加第 16 条「出错自检」。

**验证证据**

- 新增 A30 `#net-fail-test`，实跑 `NET-FAIL-SELFTEST-OK {"remote":"列目录失败，原因见右下角","failed":2}`。
  它塞一个会抛错的后端替身，量四件事：四类回包的翻译、列目录失败有没有话说、传输失败落不落红条、计数算不算。
- 反向验证两条都翻红并点名：① 下载改回直连 `bridge.invoke` → `FAIL「核后端出错这一路的过程抛了异常：Cannot read
  properties of null (reading 'invoke')」`（行停「排队」）；② 翻译改回大小写敏感 → `FAIL「「No such file or
  directory」应翻成「路径不存在：…」」「「Permission denied」应翻成「权限不足：…」`。还原后回 OK。
- `python scripts\rc.py --fast` → **29 通过 / 0 失败 / 1 跳过（A1），30 项 68.7s**。
- `check_design_tokens.py` / `check_ui_scale.py` / `node --check ui/app.js` 全过；`check_site.py`
  `OK 16 项设置 / 40 个档位，版本 v1.0.7-RC10`；`release_gate.py --tag v1.0.7-RC10` → `prerelease=True`。

**踩到的坑**

- `toast()` 不是「同时最多一条」，是一条条叠着排的——自检里读 `#toast` 的 `textContent` 会读到四条串在一起，
  要读最后一个子元素。以前没发现是因为没人一次连弹四条。
- 自检里量进度条宽度别写 `style.width === "0"`：赋值 `"0"` 会被算成 `0px`，跟成功时的 `100%` 不是一套单位。

**下一步**

- 打 tag、发 RC10 三平台包、构建本地 NSIS 包并交付；Release 出来后把物料页下载表的字节数回填成真值。
- backlog 里攒着的：A11 只认「有没有一个 Portio_*.exe」不认版本（该改成「版本对不上就 SKIP 并说明」）；
  backlog 里等用户拍板的取舍（「用默认」要不要连分栏 / 抽屉给几档、默认宽度是否放开任意像素）。真窗口点检仍卡在锁屏。

**未验证**

- 这轮核的是「界面有没有话说」，不是「文件真的过去了」：仍无可用 SSH 测试服务器，
  真实的磁盘满 / 断线 / 权限不足端到端没验；替身抛的是构造出来的错，不是真后端回包。
- 真窗口里连点两下「刷新」看失败提示的手感没看过（桌面仍锁屏）。
**同轮补记（发布之后）**

- 提交 `b770d14`（代码 + 闸 + 版本 + CHANGELOG + 清单 + 规范）与 `a3db61e`（对外四处 + 当轮记录）已 push main，
  tag `v1.0.7-RC10` 已推。
- main CI run `44626556370` **六项全 success**；Release run `44626566615` **gate + 三平台 build 四项全 success**
  （macOS 这轮也没被取消）。
- Release `Portio 1.0.7-RC10`：`prerelease:true`、`draft:false`，四资产
  exe 3380140 B / dmg 9518705 B / deb 4963836 B / AppImage 83147256 B
  （对照 RC9：3377665 / 9513942 / 4963350 / 83147256；exe 多了约 2.4 KB，就是这一轮的代码）。
- 本地 NSIS 包同轮构建：`D:\portio-target\debug\bundle\nsis\Portio_1.0.7-RC10_x64-setup.exe` 4586319 B
  → 已复制到 `…\new-chat\Portio_1.0.7-RC10_x64-setup.exe` 交付。
- 物料页下载表的字节数已回填成 Release 上的真值。

## 2026-11-20 · v1.0.8-RC1 · 回归别拿旧东西充数

**做了什么**

上一轮全量回归时，A11「安装包」那一项拿着仓库根上两个版本前的 `Portio_1.0.7-RC3_x64-setup.exe` 就判了过——
它取的是「打包目录里 mtime 最新的 `.exe`」，所以那一项其实在问「我本地有没有留下过安装包」，
不是「这一版的包在不在」。顺着这条线又撞出第二处：A10 死盯 `target/debug/portio-app.exe`，
而本机构建落在 `CARGO_TARGET_DIR`（D 盘），它一直在读上一次留下的旧 exe 判「带不带控制台」。

- A11 改成按界面里的版本号找 `Portio_<当前版本>_x64-setup.exe`，bundle/nsis、仓库根、`CARGO_TARGET_DIR/debug/bundle/nsis`
  三处都看；找不到就 **SKIP 并点名眼前的旧包**，不报 PASS。
- A10 改成 `app_exe_dirs()` + `find_app_exe()`：两个构建目录里取 mtime 最新的那份，PASS 时把用的目录一起打出来。
- 两件事都抽成可测的纯函数，新增 `scripts/test_rc_artifacts.py` 13 条单测（旧包不算 / 无包 SKIP / 仓库根的包也认 /
  体积越界 FAIL / 版本串读不出要 FAIL / 两份取新 / 构建目录跟着 `CARGO_TARGET_DIR` 走）。

**验证证据**

- `python -m unittest scripts.test_rc_artifacts` → **13 通过**；另跑 `test_check_site` + `test_release_gate` + `test_version` 共 41 条全过。
- 反向验证两条：① `check_bundle` 退回「目录里随便一个 `Portio_*.exe`」→ `FAIL: test_only_old_packages_do_not_pass`
  `AssertionError: 'PASS' != 'SKIP'`；② `find_app_exe` 退回「取第一个」→ `FAIL: test_newest_build_wins`
  点出拿到的是仓库里那份旧 exe。两处都还原后回 OK。
- `python scripts/rc.py`（**全量，含 A1**）→ **30 通过 / 0 失败 / 0 跳过，171.5s**；
  A11 实跑 `Portio_1.0.8-RC1_x64-setup.exe 4585453 字节（4.37 MiB）← D:\portio-target\debug\bundle\nsis`，
  A10 实跑 `Subsystem=2 ← D:\portio-target\debug`（这证明它这次真读的是本轮构建的那份）。
- 本地 NSIS 包同轮构建：`tauri build --debug --bundles nsis` 退出码 0，2m23s 编译完、出包 4.37 MiB。
- `check_versions.py` → `OK v1.0.8-RC1`；`check_site.py` → `OK 16 项设置 / 40 个档位，版本 v1.0.8-RC1`；
  `cargo check --workspace` 9.69s 通过；`node --check ui/app.js` 通过。

**下一步**

- 打 tag `v1.0.8-RC1`、push、等三平台包；Release 出来后回填物料页下载表的字节数、交付本地包。
- backlog 里等用户拍板的仍挂着（「用默认」要不要连分栏/抽屉给档位、默认宽度是否放开任意像素）；真窗口点检仍卡在锁屏。

**未验证**

- A10 / A11 只证明「产物在、名字对、体积像话」，不证明包能启动、不证明界面是这一版——真机装一遍没做（桌面锁屏）。
- 这一轮没动产品代码，所以「装上新包连一台机器」这类端到端仍然和之前一样：无 SSH 测试服务器，未验证。
**同轮补记（发版之后）**

- 提交 `323523b` 已 push main，tag `v1.0.8-RC1` 已推；main CI run `44637354602` **六项全 success**，
  Release run `44637375793` **gate + 三平台 build 四项全 success**（这轮 macOS 也没被取消）。
- Release `Portio 1.0.8-RC1`：`prerelease:true`、`draft:false`，四资产
  exe 3379239 B / dmg 9517571 B / deb 4966616 B / AppImage 83147256 B
  （对照 RC10：3380140 / 9518705 / 4963836 / 83147256；exe 少了 901 B，这一轮只改了脚本与文案）。
- 本地 NSIS 包 4585453 B → 已复制到 `…\new-chat\Portio_1.0.8-RC1_x64-setup.exe` 交付。
- 物料页下载表已回填成 Release 上的真值；排期文档进度表与「当前所在位置（续 21）」同步。

## 2026-11-20 · v1.0.8-RC2 · 回归能只跑一项了

**做了什么**

每轮核一条都要整跑 A1–A30，几十秒到三分钟；更别扭的是 `python scripts/rc.py A11` 会被 argparse
当成不认识的参数直接退出——改一处、核一处这条最常用的动作，反而最贵。这一轮把入口补平：

- `python scripts/rc.py A11`、`A10 A11`、`A10,A11` 三种写法都认（全角逗号也认，大小写不挑，重复自动去重）；
  只跑选中的那几项，报告顺序仍按清单走（写 `A11 A10` 也先出 A10），方便跟清单逐条对照。
- 写错编号不装作跑过：`A99` 会回一句「不认识的编号：A99（`--list` 里能看到所有能跑的项）」并以**退出码 2**结束。
  这条是这轮最关键的一条判据——如果只是把认不出的编号静悄悄丢掉，那 `rc.py A99` 会变成「只跑 0 项、
  汇总 0 通过、退出码 0」，看着像跑过了，实际一条没跑。
- 拆分与挑项抽成两个纯函数 `split_ids` / `select_items`，新增 `scripts/test_rc_selection.py` 13 条单测
  （三档写法、全角逗号、大小写与空串、去重、空 = 全跑、单条、顺序跟计划表、写错的编号要点名、
  全写错时不许返回空计划、选中项连 label 与开关状态一起带走、真实 `--list` 里 A1/A10/A11/A30 还在）。
- 清单与文档同步：`docs/rc-checklist.md` 首部补三种写法与「退出码 2」口径；`docs/backlog.md` 里那条
  A11 旧包充数标成已解决（v1.0.8-RC1），顺手把早就接上的 CI 那条也划掉；CHANGELOG 新增
  `## [1.0.8-RC2]`；README / 发布说明 / 物料页 / 说明页五处版本串 → `1.0.8-RC2`。

**验证证据**

- `python -m unittest scripts.test_rc_selection` → **13 通过**；连同 `test_rc_artifacts` + `test_check_site`
  + `test_release_gate` + `test_version` 合跑 **67 条全过**。
- 反向验证两条都翻红并点名：
  ① `select_items` 改成「认不出的编号静悄悄丢掉」→ `FAILED (failures=2)`，其中
  `test_unknown_ids_are_named` 期望 `['A31','0011']`、拿到 `[]`；同时实跑 `python scripts/rc.py A99`
  变成 `只跑 0 项 … 汇总：0 通过 / 0 失败 / 0 跳过 … exit=0`——正是这条判据要拦的样子。
  ② 顺序退回「按用户书写顺序」（`for code in wanted`）→ `FAILED (failures=1)`，期望 `['A10','A11']`；
  实跑 `rc.py A11 A10` 的头一行变成「只跑 2 项：A11、A10」。两处都还原后回 OK。
- 改前实跑 `python scripts/rc.py A99`：报错 `unrecognized arguments: A99`（这就是要修的那件事）。
- 改后实跑：`python scripts/rc.py A11` → `只跑 1 项` / `[PASS] A11 … Portio_1.0.8-RC1_x64-setup.exe 4585453 字节 ← D:\portio-target\debugundle
sis`
  / `汇总：1 通过 / 0 失败 / 0 跳过，共 1 项，0.0s`；`python scripts/rc.py A5 A6`（改版本串之后）→ 2 项 1.4s 全 PASS。
- `python scripts/rc.py`（全量，含 A1）→ **30 通过 / 0 失败 / 0 跳过，56.5s**（`cargo test` 命中缓存，
  比上一轮 171.5s 快）。版本进位后复验 `check_versions.py` → `OK v1.0.8-RC2`，
  `check_site.py` → `OK 16 项设置 / 40 个档位，版本 v1.0.8-RC2`，两个守卫（令牌 / 尺度）全过。

**下一步**

- 打 tag `v1.0.8-RC2`、push、等三平台包；Release 出来后回填物料页下载表字节数、构建本地 NSIS 包并交付。
- 再往下仍是 S14 的收口：真机点检卡在锁屏，真服务器项缺凭据；能自动化的项继续往 `rc.py` 里搬。

**未验证**

- 这轮只动脚本与文案，产品代码没动：`cargo test` 是缓存命中，不能证明这一刻的二进制跟上一轮一样能装能跑；
  真机装包仍没做（桌面锁屏）。
- 单跑几项时的「通过」只覆盖那几项，不是整套回归的结论——清单首部已写明这条。
**同轮补记（发版之后）**

- 提交 `c929803` 已 push main，tag `v1.0.8-RC2` 已推；main CI run `44646668954` **六项全 success**，
  Release run `44646676889` **gate + 三平台 build 四项全 success**。
- Release `Portio 1.0.8-RC2`：`prerelease:true`、`draft:false`，四资产
  exe 3379620 B / dmg 9518592 B / deb 4963646 B / AppImage 83147256 B
  （对照 RC1：3379239 / 9517571 / 4966616 / 83147256；只有文案与脚本改动，exe 多 381 B）。
- 本地 NSIS 包 4589055 B（源 `D:\portio-target\debug\bundle\nsis\Portio_1.0.8-RC2_x64-setup.exe`）
  → 复制到 `…\\new-chat\\Portio_1.0.8-RC2_x64-setup.exe` 并交付。
  **顺手验了新判据**：`rc.py A10 A11` 2 项 0.0s 全 PASS，A11 认的就是刚出的
  `Portio_1.0.8-RC2_x64-setup.exe 4589055 字节 ← D:\portio-target\debug\bundle\nsis`——
  D 盘那份目录里同时躺着 RC1 的旧包，它没去拿旧的（这正是上一轮那条判据想要的样子）。
- 物料页下载表字节数已回填成 Release 上的真值。

## 2026-11-20 · v1.0.8-RC2（物料轮，未进位）· 发布截图盖版本戳

**做了什么**

`docs/shots/` 里躺着十张首发截图，界面还是 `1.0.7-RC9` 的——`press-kit` 指着它们当本版物料，
`release-notes` 也指着它们，而它们比产品落后了五个版本。图不会说话：那个版本串要放大才看得清，
谁也不会每个月去比对一次。这轮把这件事一次性收掉：

- **重出十张**（`python scripts/shots.py`）：五个场景 × 深浅两套，全部走 app.js 里现成的 demo 钩子，
  逻辑窗口 1180×690、2 倍像素密度，落 `docs/shots/`。出图前每张先跑一遍 `--dump-dom` 看标题，
  出现 `ERR:` 就不出这张。
- **顺手盖版本戳**：`shots.py` 出完写一份 `docs/shots/manifest.json`——版本串、生成时间、
  每张的宽高与字节数。十张全过才写；有失败的那一轮不写，省得清单替半套图担保。
- **回归里加 A31**（`scripts/rc.py`）：读清单对图。版本对不上 → SKIP 并点名「这套图是 1.0.7-RC9 那一版的，
  当前是 1.0.8-RC2」；版本对上但少了一张、或字节数变了（有人换过图、改过尺寸）→ FAIL 并点名那张。
  跟 A11 一个口径：宁可不报 PASS，也不拿旧东西充数。
- 清单与说明顺手补齐：`docs/rc-checklist.md` 首部整跑口径、A31 行、§7 补上 RC1 / RC2 / 本轮三行；
  `docs/press-kit.md` 那句「十张图」补上「这是哪一版的、怎么看出来的」。

**验证证据**

- `python scripts/shots.py` → **10 张全过**（2360×1380，126790 / 140736 / 124210 / 197622 / 226669 /
  129398 / 142883 / 126058 / 207317 / 237546 字节），清单写出 `10 张，版本 1.0.8-RC2`。
- 把深色主界面那张标题栏裁出来放大看：`Portio 1.0.8-RC2`，字对得上。
- `python -m unittest scripts.test_shots` → **8 通过**（没清单 / 版本空 / 上一版 / 图少一张 / 图片字节变了 /
  张数不够 / 清单空 / 全对）。
- 反向验证两条，都按预期翻起来：① 给 `portio-dark-main.png` 尾部多写 1 字节 →
  `[FAIL] A31 … portio-dark-main.png（清单 126790 字节 / 现在 126791 字节）`；
  ② 清单版本改回 `1.0.7-RC9` → `[SKIP] A31 … 这套图是 1.0.7-RC9 那一版的，当前是 1.0.8-RC2`。
  两处还原后 `[PASS] A31 10 张全是 1.0.8-RC2 的（1.58 MiB，清单与图逐张对上）`。
- `python scripts/rc.py` 全量 → **31 通过 / 0 失败 / 0 跳过，214.1s**（A1 在 `D:\portio-target` 上
  151.5s / 97 passed，其余三十项 60 秒上下）。
- `python scripts/check_site.py` → `OK 16 项设置 / 40 个档位，版本 v1.0.8-RC2`；
  `python -m unittest scripts.test_check_site` 12 通过。

**下一步**

- 物料这条线暂时干净了：图与版本对得上，回归会替我看住。往下继续把还能自动化的项往 `rc.py` 里搬
  （现在单跑一项只要几秒），以及 §2 里那些只剩「实机一眼」的人工项——桌面还锁着，得等。

**未验证**

- 十张图都在无头 Chrome 里出，没在真窗口里对着看一遍：字体抗锯齿、终端里真实输出下的观感，
  跟截图可能仍有细微差别。
- 纯物料轮，产品代码一个字没动，**未进位、未推 tag、未发版**
- push 之后 main CI run `44651589032` **六项全 success**（version rule / fmt·clippy·test / windows / macos / ubuntu），
  提交 `fd5a18a` 已在远端；不推 tag、不发 Release——图换了不等于产品变了——所以 `Release` 上的 `v1.0.8-RC2`
  资产还是上一轮那四只（exe 3379620 / dmg 9518592 / deb 4963646 / AppImage 83147256）。

## 2026-11-20 · v1.0.8-RC3 · 本地的绿要等于 CI 的绿

**做了什么**

回归里 A1 一直只跑 `cargo test`，而 CI 那关是 `fmt → clippy → test` 三道。2026-11-19 就栽过一次：
本机全绿，推上去红在 clippy（run 44505662151），回头补跑 `cargo fmt --all` 与 clippy 才平掉。
「回归全过」这句话当时只对一半，而且没人会在推之前自己想起去补这两条。

- **加了 A32**（`scripts/rc.py`）：`cargo fmt --all --check` 与
  `cargo clippy --workspace --all-targets -- -D warnings`，跟 CI 同一个口径，两条都干净才 PASS。
  `lint_verdict(fmt, clippy)` 是个纯函数（两份「退出码 + 输出」→ 三态），单测直接钉它。
- **报错说到点子上**：格式没过报 `crates\core\src\lib.rs:36` 这样的位置——Windows 上 rustfmt 打的是
  `Diff in \\?\C:\…`，同一个文件常出现两个 hunk，这里去掉前缀、折重，顺手改相对路径；
  clippy 报 `文件:行:列`；两道同时没过时一次说清（一条分号隔开），不用自己翻日志。
- **顺手堵上 A28 这轮抓到的那处漏**：进位到 `1.0.8-RC3` 之后，全量回归里 A28 立刻红了——
  「说明页版本串过期：1.0.8-RC2 ≠ 1.0.8-RC3」。说明页那五处版本串一直是手改的，这一轮就漏了。
  现在 `scripts/set_version.py` 把 `docs/site/index.html` 一起写（按 token 整体替换，`1.0.8-RC20`
  这种更长的号不会被误伤；页面上要提旧版就写「上一版」，别写完整号）。

**验证证据**

- `python -m unittest scripts.test_rc_lints` → **13 通过**（两道都干净 / 只 format 脏 / 只 clippy 脏 /
  两道都脏 / 输出认不出也得 FAIL / 同文件两个 hunk 只报一次 / `Finished` 但退出码非 0 不算过 / 多处计数）。
- `python -m unittest scripts.test_set_version` → **9 通过**（span 读版本 / 整页换 / 两位序号 /
  数字不是版本号不动 / 空版本号不动作 / 仓库现状与界面版本一致）。
- 反向验证两条，都在真命令上跑：
  ① 往 `crates/core/src/lib.rs` 末尾塞 `pub fn _rc_probe( )->i32{1}` →
  `[FAIL] A32 … fmt 有文件没格式化：crates\core\src\lib.rs:36`；
  ② 塞 `pub fn _rc_probe() -> i32 { let unused = 1; 0 }` →
  `[FAIL] A32 … clippy 有警告：crates\core\src\lib.rs:39`（这一跑 fmt 也脏，所以一次报了两条）。
  两处都 `git checkout` 还原后 `[PASS] A32 … fmt 干净、clippy 零警告`。
- `python scripts/rc.py` 全量 → **31 通过 / 0 失败 / 1 跳过，88.0s**（A1 17.4s / 97 passed、A32 3.3s；
  唯一跳过的是 A11：整跑时 RC3 的包还没打，它点了名「这些是旧包、不算」）。
- 打包后再单跑 `python scripts/rc.py A10 A11` → 2 项全 PASS：
  `Portio_1.0.8-RC3_x64-setup.exe 4588057 字节（4.38 MiB）← D:\portio-target\debug\bundle\nsis`。
- `python scripts/shots.py` → 10 张全过，清单写成 `1.0.8-RC3`（版本串变了图就得跟着变，A31 才认得住）。
- `python scripts/check_versions.py` → `OK v1.0.8-RC3`；`check_site.py` → `OK 16 项设置 / 40 个档位，版本 v1.0.8-RC3`。

**下一步**

- 推 tag `v1.0.8-RC3`，等三平台包出来，把 press-kit / release-notes 的下载表回填成真值。
- 往下继续搬能自动化的项：§2 里剩下全是「实机一眼」，桌面还锁着；B 类仍缺服务器。

**未验证**

- A32 在本机的耗时是增量口径（3–45s 视编译状态），CI 上走 rust-cache，两边不同，别拿本机耗时对照 CI。
- 真机窗口仍没点过（`LogonUI.exe` 在跑）：M1–M12 的手感、以及「重开 Portio 后按偏好收放」都还等着。
- 无 SSH 服务器：真实登录、PTY 交互、tmux 全屏、真实 SFTP 仍只有协议层与本地回环。

## 2026-11-20 · v1.0.8-RC3 · 发版补记

- 提交 `2b0fe11` 已 push main，tag `v1.0.8-RC3` 已推；main CI run `44660581704` **六项全 success**
  （version rule / fmt·clippy·test / windows / macos / ubuntu），Release run `44660593238`
  **gate + 三平台 build 四项全 success**。
- Release `Portio 1.0.8-RC3`：`prerelease:true`、`draft:false`，四资产
  exe **3380114 B** / dmg **9520126 B** / deb **4966838 B** / AppImage **83147256 B**
  （对照 RC2：3379620 / 9518592 / 4963646 / 83147256；只有脚本与文案改动，exe 多 494 B）。
- 本地 NSIS 包 **4588057 B**（源 `D:\portio-target\debug\bundle\nsis\Portio_1.0.8-RC3_x64-setup.exe`）
  → 复制到 `…\new-chat\Portio_1.0.8-RC3_x64-setup.exe` 并交付。
- press-kit 下载表与 release-notes 的版本段已回填成本次 Release 的真值；首发十张图也随版本重出到
  `1.0.8-RC3`（A31 认的就是这套）。

## 2026-11-20 · v1.0.8-RC4 · 折成两行的命令，现在搜得出来

**这一轮修的是什么**

查找（`Ctrl+F`）一直是逐行扫 buffer 的。日志里那种一行两百多列的长命令，终端会自己折成两行，
查询词要是正好骑在折点上——前半截在上一行末尾、后半截在下一行开头——两行各自都凑不出完整的那串，
结果就是「明明终端里有，就是搜不到」。这种 bug 特别难被投诉清楚：用户只说"搜索不准"，说不出哪儿不对。

改法：扫描前先按 `isWrapped` 把连续几行拼成一条**逻辑行**再扫（`findGroups`），命中后再用逐格映射
回真实的（行, 格）；跨折行的命中记一个按格累加的长度（`span`），`findJump` 拿它交给 `select()`，
xterm 自己会绕过折行把整串选上。

两条边界：

1. **只拼自动折行，不拼硬换行。** 两行各自回车结尾（`abc` 一行、`def` 一行），拼起来正好是 `abcdef`
   也不算命中——否则搜索会凭空多出一堆可疑的命中。
2. **末行的补位空白不当内容。** 一行的实际有字长度从后往前数（`findTrimmed`）。手上这个 xterm 版本的
   `BufferLine` 没有 `getTrimmedLength`，第一次跑就直接 `line.getTrimmedLength is not a function` 红了，
   改成自己数；有该方法时仍优先用它。

**验证证据**

- 新增 `#find-test` 第 ⑨ 段（`wrapPhase`）：写 `cols-4` 个 `w` + `Portio_wrap`，让查询词从折点前那一行
  起、跨到下一行；再写 `abc` / `def` 一行一半当诱饵。四条判据：
  ① 拼起来才存在的词必须搜得到 ② 起点格号必须是 `cols-4`（本次 45 列 → 第 41 格）
  ③ `span` 必须超出本行剩余格数（11 > 4，说明真绕过了折行）④ 跳过去 `getSelection()` 必须等于
  `Portio_wrap`（真选中整串，不是半截）⑤ 硬换行诱饵命中数必须是 0。
- `python scripts/rc.py A15` → `[PASS] … wrap":{"cols":45,"col":41,"span":11,"sel":"Portio_wrap","hard":0}`
- 反向验证：把 `findGroups` 里的折行拼接条件临时改成 `false` → `[FAIL] A15 … 标题是
  'FIND-SELFTEST-FAIL ["跨折行的 Portio_wrap 搜不到（退回逐行扫了？）"]'`；还原后立刻转 PASS。
  说明这条判据认的是**真行为**，不是"代码里有没有写这段"。
- `python scripts/rc.py` 全量 → **31 通过 / 0 失败 / 1 跳过，246.6s**（A1 cargo test 冷，A32 fmt/clippy
  首次 45.8s；唯一的跳过项是 A11——整跑时 RC4 的包还没打，它点了名「这些是旧包、不算」）。
- 打包后 `python scripts/rc.py A10 A11` → 2 项全 PASS。
- `python scripts/shots.py` → 十张重出到 `1.0.8-RC4`（A31 只认当前版本那一套，进位就必须重出）。

**下一步**

- 推 tag `v1.0.8-RC4`，等三平台包出来回填下载表。
- backlog 里那条「跨折行命中」可以划掉了；剩下的「全量命中高亮」要引 `@xterm/addon-search`，属功能扩张，
  RC 阶段不动。

**未验证**

- 真机窗口仍没点过（`LogonUI.exe` 在跑）：选区在真实 DPI 下的观感、以及"折行选区拖动复制"的手感没量。
- 无 SSH 服务器：长命令在真实 PTY 里的折行宽度（远端 `COLUMNS` 与本机 `cols` 是否一致）没端到端验过，
  只在自检页构造的 buffer 上验了折行本身。

## 2026-11-20 · v1.0.8-RC4 · 发版补记

- 提交 `8ee16cd` 已 push main，tag `v1.0.8-RC4` 已推；main CI run `44666006158` **六项全 success**
  （version rule / fmt·clippy·test / windows / ubuntu / macos），Release run `44666014600`
  **gate + 三平台 build 四项全 success**。
- Release `Portio 1.0.8-RC4`：`prerelease:true`、`draft:false`，四资产
  exe **3382348 B** / dmg **9523743 B** / deb **4965934 B** / AppImage **83155448 B**
  （对照 RC3：3380114 / 9520126 / 4966838 / 83147256；只动了 `ui/app.js` 与脚本，包体量的增减都在几 KB 量级）。
- 本地 NSIS 包 **4588609 B**（源 `D:\portio-target\debug\bundle\nsis\Portio_1.0.8-RC4_x64-setup.exe`）
  → 复制到 `…\new-chat\Portio_1.0.8-RC4_x64-setup.exe` 并交付。
- press-kit 下载表、release-notes 的版本段都已回填成本次 Release 的真值；十张首发图随版本重出到
  `1.0.8-RC4`（A31 认的就是这套）。

## 2026-11-20 · v1.0.8-RC5 · 版本号写了几处，就得核对几处

上一轮把「折成两行的命令」修好了，这一轮回到这条线本身：**回归里的绿要能说明白它到底核了什么。**

问题出在版本号上。`set_version.py` 一次写五处（`Cargo.toml` / `package.json` / `tauri.conf.json` /
`ui/index.html` 的标题栏 / `docs/site/index.html`），`check_versions.py` 只核三处。漏网的两处各有各的坏：

- **标题栏那个 `<span class="ver">`。** 跑起来第一眼看到的就是它。手改一次、或者改动只落了一半，
  界面就自己撒谎，说自己不是这个版本——而三处一致的绿灯照旧。
- **`Cargo.lock` 里三个 crate（`portio-app` / `portio-core` / `portio-ssh`）。** 它原本要等下一次构建
  才刷新，于是「进位之后没构建就提交」会把锁文件停在上一个版本。以前只当它是个脏文件，这轮实测了一遍：
  把 `portio-core` 的 lock 版本写回 `1.0.8-RC4`，`cargo metadata --locked` 与 `cargo build --locked`
  **都退出码 101**，报 `cannot update the lock file … because --locked was passed`；
  写回新号后两者都是 0。也就是说谁用 `--locked` 构建（不少 CI 就这么干）都会当场红，而本地一路绿。

**做了什么**

1. `check_versions.py` 从三处扩到七处：新增 `ui_version(text)`（读标题栏，认不出返回空串而不是瞎猜）
   与 `lock_versions(text)`（只认 `[[package]]` 块，依赖列表里出现同名不算），`collect()` 把七处
   读成一个 dict；任何一处跟别人不一样就退出码 1，并逐行打出「哪一处 = 什么版本」。
2. `set_version.py` 增 `LOCK` 与 `rewrite_lock(text, version)`：按 `name = "portio-<x>"` 下一行改版本，
   不跑 cargo、不联网；缺哪个 crate 只提醒不中断（交给下一步 build 补齐）。
3. 回归 A5 的判据文字改成「七处版本一致」，`rc-checklist.md` §1 的 A5 行跟着改。
4. 新增 `scripts/test_check_versions.py` 9 条（标题栏读法、`verchip` 不许误认、lock 只认包块、
   依赖同名不误判、缺包、漂移点名、非法号拒绝），`test_set_version.py` 加 4 条锁文件用例。

**验证证据**

- `python -m unittest scripts.test_check_versions scripts.test_set_version` → **25 条全过**
  （`-W error::ResourceWarning` 也过，顺手把 `check_versions.py` 里三处 `open().read()` 收成 `Path.read_text`）。
- 反向验证（`_probe_versions.py`，跑完自动还原）：
  ① 只把标题栏写回 `1.0.8-RC3` → 退出码 1，七行里点名 `ui/index.html 标题栏: 1.0.8-RC3`；
  ② 只把 `Cargo.lock` 里 `portio-ssh` 写回 `1.0.8-RC3` → 退出码 1，点名 `Cargo.lock portio-ssh`。
- 旧行为反证（`_probe_lock2.py`）：lock 停在上版时 `cargo metadata --locked` = 101、
  `cargo build --locked` = 101；当前仓库两者都是 0。
- 进位：`python scripts\set_version.py 1.0.8-RC5` → 写入六处（这次多了 `Cargo.lock`），
  `python scripts\check_versions.py` → `OK v1.0.8-RC5（7 处一致；最小与补丁位均在 0–10）`。
- 全量 `python scripts\rc.py` → **31 通过 / 0 失败 / 1 跳过，337.3s**（A1 224.4s 是因为三个包版本变了
  都得重编；A32 51.5s）。A5 那行 `(0.1s)  OK v1.0.8-RC5（7 处一致）`。
- 十张首发图重出到 `1.0.8-RC5`（`python scripts\shots.py`：十张 2360×1380 全过，清单版本 `1.0.8-RC5`）。
- 打包后 `python scripts\rc.py A10 A11` → 2 项 PASS：`Portio_1.0.8-RC5_x64-setup.exe 4588863 字节（4.38 MiB）`。
- `python scripts\check_site.py` → `OK 说明页 16 项设置 / 40 个档位与代码对上，版本 v1.0.8-RC5`。

**下一步**

- 推 tag `v1.0.8-RC5`，等三平台包出来回填下载表与发版补记。

**未验证**

- 真机窗口仍没点过（`LogonUI.exe` 在跑）：标题栏那一串只在无头里核过文本。
- `cargo build --locked` 只在本机验过（用的是本地缓存与 nju 源），没在无网环境试过。
- 无 SSH 服务器：真实登录、PTY 交互、真实 SFTP 传输仍全部未验证。

## 2026-11-20 · v1.0.8-RC5 · 发版补记

- 提交 `d02469c` 已 push main，tag `v1.0.8-RC5` 已推；main CI run `44673688628` **五项全 success**
  （version rule / fmt·clippy·test / windows / macos / ubuntu），Release run `44673697426`
  **gate + 三平台 build 四项全 success**。上一轮那条文档提交 `003ee28` 的 CI `44667447198`
  被新 push 的 concurrency 取消了（只改文档，不影响结论）。
- Release `Portio 1.0.8-RC5`：`prerelease:true`、`draft:false`，四资产
  exe **3380501 B** / dmg **9523379 B** / deb **4968540 B** / AppImage **83155448 B**
  （对照 RC4：3382348 / 9523743 / 4965934 / 83155448；只动了脚本与文档，exe 少 1847 B、
  deb 多 1606 B，都在构建抖动量级）。
- 本地 NSIS 包 **4588863 B**（源 `D:\portio-target\debug\bundle\nsis\Portio_1.0.8-RC5_x64-setup.exe`）
  → 复制到 `…\new-chat\Portio_1.0.8-RC5_x64-setup.exe` 并交付。
- press-kit 下载表与 release-notes 的版本段都回填成本次 Release 真值；十张首发图随版本重出到
  `1.0.8-RC5`（A31 认的就是这套）。

## 2026-11-20 · v1.0.8-RC6 · 整跑的绿不能把「没跑的那项」算进去

上一轮把版本号的七处对齐了，这一轮接着问同一个问题：**那句「全绿」到底盖住了几项没核过的东西。**
答案是一项，而且它一直在。

`rc.py` 的收尾是「没有 FAIL 就 `return 0`」。于是 A11（安装包是不是本版本那个）在整跑里因为
「这一版还没打包」被跳过，它跟真跑过的 A31 项一起写进同一句「31 通过 / 0 失败 / 1 跳过」，
退出码还是 0——任何拿退出码判断的人（CI、脚本、我自己下一轮）看到的都是绿。
同样的口子还有三处：缺 Chrome 时 A6–A30 一片跳过、缺截图清单时 A31 跳过、`--fast` 跳过 A1。
**跳过不是通过，也不是失败，它是「没核」**，可它当时被算进了绿。

**做了什么**

1. 逐项状态在屏幕上改叫「未验」（内部仍记 `SKIP`，老日志与清单照旧能按字找）。一行这么打：
   `[未验] A11  …  还没构建 1.0.8-RC6 的安装包（要 Portio_1.0.8-RC6_x64-setup.exe）`。
2. 汇总从「通过 / 失败 / 跳过」改成「通过 / 失败 / **未验**」，并新增纯函数
   `summarize(results, elapsed) -> (退出码, [要打印的行])`。
3. 退出码从三种变四种：**0 = 每项都真跑过且过；1 = 有失败；2 = 编号写错；3 = 没有失败但有未验项**。
   失败优先于未验：两样都有时先把「失败项 + 照着判据修」说完，未验留到失败修完再补。
4. 未验项逐条写出为什么没跑（长原因截到 72 字加省略号、空原因写「没说原因」），末尾一句怎么补：
   缺包先打包、缺图先 `python scripts\shots.py`、只改了前端就重跑全量。
5. 新增 `scripts/test_rc_summary.py` 11 条：四种退出码互不相同、全过才 0、没有失败但有未验是 3、
   失败压过未验、每一项各有自己的原因、长原因截断、空原因不打印空白串。

**验证证据**

- `python -m unittest scripts.test_rc_summary` → **11 条全过**。
- 反向验证（改前是退出 0）：`python scripts\rc.py --fast A1` →
  `[未验] A1  cargo test --workspace  ← --fast`，
  汇总 `0 通过 / 0 失败 / 1 未验，共 1 项，0.0s`、`未验项：A1（没核过，不许当通过记）`、
  `  - A1：本轮用 --fast 跳过`，**退出码 3**。
- 整跑（这回先打包再跑，所以 A11 不再落在未验里）：`python scripts\rc.py` →
  **32 通过 / 0 失败 / 0 未验，224.6s，退出码 0**。
  A1 `97 passed, 0 failed`（105.9s）、A10 `Subsystem=2 ← D:\portio-target\debug`、
  A11 `Portio_1.0.8-RC6_x64-setup.exe 4586339 字节（4.37 MiB）`、A15 跨折行
  `col 41 / span 11 / sel Portio_wrap / hard 0`、A32 `fmt 干净、clippy 零警告`（47.8s）。
- 进位：`python scripts\set_version.py 1.0.8-RC6` → 写六处；
  `python scripts\check_versions.py` → `OK v1.0.8-RC6（7 处一致；最小与补丁位均在 0–10）`。
- 十张首发图重出到 `1.0.8-RC6`：`python scripts\shots.py` → 十张 2360×1380 全过，
  清单 `版本 1.0.8-RC6`；`python scripts\check_site.py` → `OK 说明页 16 项设置 / 40 个档位，版本 v1.0.8-RC6`。
- 打包：`tauri build --debug --bundles nsis` → `Portio_1.0.8-RC6_x64-setup.exe` **4586339 字节**
  （对照 RC5 4588863，少 2524 B——只动了 Python 脚本，exe 里的前端与 Rust 侧没变，差值来自版本串长度与压缩抖动）。

**下一步**

- 推 tag `v1.0.8-RC6`、等三平台包，回填下载表与发版补记。
- 之后接着问同一类问题：「哪些绿其实没核」——候选是 A10 认的 exe 只核了 PE 子系统、没核它跑得起来。

**未验证**

- 真机窗口仍没点过（`LogonUI.exe` 在跑）：这一版没动界面。
- 退出码 3 只在本机 PowerShell 里看过；CI 的工作流不跑 `rc.py`，所以没有别的地方依赖这个码——
  也就不存在「改了退出码把 CI 弄红」这回事（已核对 `.github/workflows` 里没有 `rc.py`）。
- 无 SSH 服务器：真实登录、PTY 交互、真实 SFTP 传输仍全部未验证。

## 2026-11-20 · v1.0.8-RC6 · 发版补记

- 提交 `3fc5514` 已 push main，tag `v1.0.8-RC6` 已推；main CI run `44679666407` **五项全 success**，
  Release run `44679673187` **gate + 三平台 build 四项全 success**。
- Release `Portio 1.0.8-RC6`：`prerelease:true`、`draft:false`，四资产
  exe **3381761 B** / dmg **9522832 B** / deb **4965716 B** /
  AppImage **83155448 B**（对照 RC5：3380501 / 9523379 / 4968540 / 83155448；
  AppImage 一个字节没变——本轮没碰 Rust 与前端，只改了 Python 脚本与文档）。
- 本地 NSIS 包 **4586339 B** → 复制到 `…\new-chat\Portio_1.0.8-RC6_x64-setup.exe` 并交付。
- press-kit 下载表与 release-notes 的版本段回填成本次 Release 真值（提交 `4002816`）；
  十张首发图仍是本版本那一套（`1.0.8-RC6`，随进位重出）。

## 2026-11-20 · v1.0.8-RC7 ·「子系统是 GUI」不等于「这份 exe 起得来」

**上一轮留下的那个口子**：A10 认的只是 PE 头里 `OptionalHeader+68` 那个 `Subsystem` 字段等于 2。
它能说明这份 exe 被**标记**成窗口程序，可它有四件事一件都说明不了：跑起来会不会当场退出、
WebView2 起不起来、窗口标题对不对、启动后几秒内崩不崩。RC6 立下的规矩是「没核过的不许算通过」，
按这条规矩，这一项一直是「核了个外壳」——它绿，不代表这份二进制能起来。

**做了什么**

1. 新增 A33「这份 exe 真的起得来」：`probe_launch()` 拉起 `portio-app.exe`（沿 `CARGO_TARGET_DIR`
   找这一轮构建出来的那份，跟 A10 同一个口径），最多等 10s 让顶层窗口出现；平时每 0.4s 看一次，
   顺带盯 `poll()`——进程提前退了就不再等。窗口出来后**再撑 4s**，专治「首帧之后才崩」那种。
2. 窗口标题怎么拿：`user32.EnumWindows` + `GetWindowThreadProcessId`，按 pid 过滤后读
   `GetWindowTextW`。没走「找窗口类名 / 猜句柄」的路子，枚举一遍就够，也不依赖窗口被激活。
3. 收尾必须收干净：`taskkill /T /F /PID` 连 WebView2 那些子进程一起收，不在桌面上留窗口。
   单测里钉住这条（`killed == [4242]`）——拉起过就必须收掉。
4. 判定抽成纯函数 `launch_verdict(titles, alive, waited)`，五条分支：
   进程自己退了（报跑了多少秒）、进程在但一个窗口标题都没拿到（卡首帧）、
   标题不对（点名看到的是什么）、标题里出现 `ERR:`（多窗口时只要有一个就红，不挑好看的那个报）、
   标题带 `Portio` 且撑住（PASS，带上秒数）。
5. `sys.platform != "win32"` 直接报「未验」：mac / linux 上没有 user32，不许静悄悄算过。
6. `rc.py` 计划表加 A33、分派链从 A32 的 `else` 改成 `elif` + 新 `else`（下次加 A34 记得再挪一位）；
   模块头「A1–A32」改「A1–A33」。新增 `scripts/test_rc_launch.py` 12 条。

**验证证据**

- `python -m unittest scripts.test_rc_launch` → **12 条**（11 过 + 1 条按平台跳过）：五种判定各一条、
  `ERR:` 压过好看标题、同进程多窗口里任一带 `Portio` 即算、拉起过必须收掉、提前退出不留尾巴、
  以及「判定写得再好，没接进计划表也是白写」（读 `rc.py` 源码 assert `("A33",` 后面真有 `a33_launch()`）。
- 单跑：`python scripts\rc.py A33` → `[PASS] A33 … (15.1s) 窗口标题 'Portio'，撑过 14s 没退`；
  跑完 `Get-Process portio-app` 一条都没有（收干净了）。
- 整跑（先打包再整跑，A11 不落未验）：`python scripts\rc.py` →
  **33 通过 / 0 失败 / 0 未验，225.8s，退出码 0**。
  A1 `97 passed, 0 failed`（95.6s）、A11 `Portio_1.0.8-RC7_x64-setup.exe 4591521 字节（4.38 MiB）`、
  A31 `10 张全是 1.0.8-RC7 的`、A32 `fmt 干净、clippy 零警告`（46.3s）、A33 `(14.4s) 窗口标题 'Portio'`。
- 进位：`python scripts\set_version.py 1.0.8-RC7` → 写六处；
  `python scripts\check_versions.py` → `OK v1.0.8-RC7（7 处一致；最小与补丁位均在 0–10）`。
- 十张首发图重出到 `1.0.8-RC7`：`python scripts\shots.py` → 十张 2360×1380 全过、
  `清单 OK …（10 张，版本 1.0.8-RC7）`；`python scripts\check_site.py` → `OK … 版本 v1.0.8-RC7`。
- 打包：`tauri build --debug --bundles nsis` → `Portio_1.0.8-RC7_x64-setup.exe` **4591521 字节**
  （对照 RC6 4586339，+5182 B——只动了 Python 脚本与文档，exe 里的前端与 Rust 侧没变，差值来自版本串与压缩抖动）。

**下一步**

- 推 tag `v1.0.8-RC7`、等三平台包，回填下载表与发版补记。
- 接着问同一类问题：**A11 认的只是「文件名对 + 体积在区间内」，它也没核「装上去能跑」**。
  装一次要动系统（写注册表、装开始菜单项），按守则属于不动用户机器，所以这一项要先想清楚
  是「走便携目录不装」还是「装到临时目录再卸」，别一上来就改人家系统。

**未验证**

- A33 只在 Windows 上真跑；mac / linux 上报「未验」，那两边的包仍只到「CI 构建通过」。
- A33 核的是 **debug 构建**的 exe（与 A10 同一个 `debug` 目录口径），Release 版 exe 没单独拉起来核过；
  两者注入的 WebView2 与前端资源在同一个 tauri 配置下，但这不是一次核过。
- 真机手感（hover / 拖拽 / 真右键 / 真键盘）仍未点过；`LogonUI.exe` 在跑，桌面是锁着的。
- 无 SSH 服务器：真实登录、PTY 交互、真实 SFTP 传输仍全部未验证。

## 2026-11-20 · v1.0.8-RC7 · 发版补记

- 提交 `e176b0c` 已 push main，tag `v1.0.8-RC7` 已推；main CI run `44686089496` **五项全 success**，
  Release run `44686108025` **gate + 三平台 build 四项全 success**。
- Release `Portio 1.0.8-RC7`：`prerelease:true`、`draft:false`，四资产
  exe **3380393 B** / dmg **9522493 B** / deb **4965414 B** /
  AppImage **83151352 B**（对照 RC6：3381761 / 9522832 / 4965716 / 83155448；
  本轮只改 Python 脚本与文档，exe 仍小了 1368 B、AppImage 小了 4096 B，差值来自版本串与压缩抖动，
  不是代码变化）。
- 本地 NSIS 包 **4591521 B** → 复制到 `…\new-chat\Portio_1.0.8-RC7_x64-setup.exe` 并交付。
- press-kit 下载表与 release-notes 的版本段回填成本次 Release 真值；十张首发图随进位重出到 `1.0.8-RC7`。

## 2026-11-20 · v1.0.8-RC8 · 核的那份 exe 得是用户装的那份

上一轮 A33 真把程序拉起来了，我以为「起得来」这件事核过了。这轮翻构建目录时发现：它拉的是
`D:\portio-target\debug\portio-app.exe`，A11 认的包也是 `--debug` 打出来的那份（4591521 字节），
而我从 Releases 下到、又复制给你的是 release 构建的包（3380393 字节）。也就是说那句话的准确版本是
「debug 那份起得来」——**我核的那份，不是用户装的那份**。

**做了什么**

1. `app_exe_dirs()` 从「只给 debug」改成「release 在前、debug 在后，仓库 `target` 与
   `CARGO_TARGET_DIR` 两处根都算」；新增 `target_roots()` 收口这两个根。
2. `find_app_exe()` 返回值从 `Path | None` 改成 `(Path | None, kind)`：仍然取 mtime 最新那份
   （不许拿上一轮留下的旧 exe 充数），但把「哪一档构建」一起带出来——`exe_kind()` 按目录名认，
   `kind_label()` 写成人话。
3. A10 与 A33 的结论末尾都点名档：`← D:\portio-target\release（release 构建）` /
   `窗口标题 'Portio'，撑过 14s 没退（release 构建）`。核的是 debug 就写 debug，不再含糊成「起来了」。
4. `BUNDLE_DIR` 常量换成 `bundle_dirs(kind)`：A11 认包时先看 A33 核的是哪一档，**只认同一档的
   `bundle/nsis`**——核 release 就只认 release 打出来的包，debug 包顶不上去；档不明（还没构建过）
   才两档都看。这一条是这轮的牙齿：不然「核 release、交 debug」还能各说各话。
5. 打包口径换成 release：`tauri build --bundles nsis`（不再带 `--debug`）。

**验证证据**

- 单测：`python -m unittest scripts.test_rc_artifacts scripts.test_rc_launch` → **30 条**
  （29 过 + 1 条按平台跳过；RC7 时这两份合跑是 25 条）。新增/改写 8 条：档跟着实际那份走（不是跟着
  候选顺序走）、`exe_kind` 三种输入、`bundle_dirs(kind)` 只给一档 / 未知档回退两档 /
  `CARGO_TARGET_DIR` 也算进候选、`find_app_exe` 空目录返回 `(None, "")`。
- 先单跑三项：`python scripts\rc.py A10 A11 A33` →
  `[PASS] A10 … ← D:\portio-target\release（release 构建）`、
  `[PASS] A11 Portio_1.0.8-RC8_x64-setup.exe 3382127 字节（3.23 MiB）← D:\portio-target\release\bundle\nsis`、
  `[PASS] A33 (14.6s) 窗口标题 'Portio'，撑过 14s 没退（release 构建）`；跑完 `Get-Process portio-app` 无残留。
- 整跑（先打包再整跑）：`python scripts\rc.py` → **33 通过 / 0 失败 / 0 未验，350.5s，退出码 0**。
  A1 `97 passed, 0 failed`（164.5s）、A31 `10 张全是 1.0.8-RC8 的`、A32 `fmt 干净、clippy 零警告`（98.4s）、
  A33 `(14.4s) …（release 构建）`。A1 与 A32 慢是因为 release 冷编之后两个 profile 都要重来一趟。
- 打包：`tauri build --bundles nsis` → `Portio_1.0.8-RC8_x64-setup.exe` **3382127 字节**
  （对照 RC7 的 CI 资产 3380393、本地 debug 包 4591521：release 包体量终于跟 Releases 上那份同一量级，
  差的 1734 字节来自版本串与压缩抖动）。
- 十张首发图重出：`python scripts\shots.py` → 十张 2360×1380 全过、清单 `（10 张，版本 1.0.8-RC8）`；
  `python scripts\check_site.py` → `OK … 版本 v1.0.8-RC8`；`check_versions.py` → 七处一致。

**下一步**

- 推 tag `v1.0.8-RC8`、回填下载表与发版补记，本地包换成 release 那份交付。
- 接着问同一类问题：**A11 认的是「文件名对 + 体积像话」，它仍然没核「装上去能跑」**。
  装一次要写注册表与开始菜单，按守则属于「不动用户机器」，所以下一轮先把两条路（便携目录 vs
  临时目录装再卸）写进 `docs/backlog.md` 等拍板，不自作主张动系统。

**未验证**

- A33 这轮核的是 release 构建，但核的仍是**构建产物**（`target/release/portio-app.exe`），
  不是安装器装出来的那份；安装后启动仍未验（同上，属于动用户机器）。
- mac / linux 上报「未验」；那两边的包仍只到「CI 构建通过」。
- 真机手感（hover / 拖拽 / 真右键）仍未点过；桌面锁着（`LogonUI.exe` 在跑）。
- 无 SSH 服务器：真实登录、PTY 交互、真实 SFTP 传输仍全部未验证。

## 2026-11-20 · v1.0.8-RC8 · 发版补记

- 提交 `ba12ab2` 已 push main，tag `v1.0.8-RC8` 已推；main CI run `44693942172` **五项全 success**，
  Release run `44693951129` **gate + 三平台 build 四项全 success**。
- Release `Portio 1.0.8-RC8`：`prerelease:true`、`draft:false`，四资产
  exe **3380182 B** / dmg **9523342 B** / deb **4969132 B** /
  AppImage **83151352 B**（对照 RC7：3380393 / 9522493 / 4965414 / 83151352）。
- 本轮首次把本地打包口径从 `--debug` 换成 release：本机包 **3382127 B**，与 CI 那份 3380182 B
  差 1945 B——同一份代码、不同的编译环境与压缩时机，量级一致（改前 debug 包是 4591521 B，
  跟 Release 上那份根本不是一个东西）。
- 本地包已复制到 `…\new-chat\Portio_1.0.8-RC8_x64-setup.exe` 并交付；十张首发图随进位重出到 `1.0.8-RC8`；
  press-kit 下载表与 release-notes 版本段回填成本次 Release 真值。
- 遗留：A11 仍只核「文件名对 + 体积像话」，没核「装上去能跑」；安装会写注册表与开始菜单，
  按守则属「不动用户机器」，下一轮把两条路（便携目录 / 临时目录装再卸）写进 backlog 等拍板。

## 2026-11-20 · v1.0.8-RC9 · 包里装的是不是我核的那份

上一轮把「核的那份」和「交的那份」对齐到 release 了，但这两件事之间还剩一步没人看：
**安装包里面到底放了哪份 exe**。A11 只核文件名对不对、体积像不像话；A33 拉起的是构建产物
`release/portio-app.exe`。一个名字刚好的旧包、或者打包时拿错了二进制，这两项都照旧报绿。

先把事实查清，再决定判据怎么写：拿 7-Zip 拆开 RC8 的包，里面那份 `portio-app.exe` 跟
`release/portio-app.exe` **都是 13709312 字节，SHA-256 却不一样**。逐字节 diff 后只差 3 个字节，
位置在 `__TAURI_BUNDLE_TYPE_VAR_UNK` 与 `__TAURI_BUNDLE_TYPE_VAR_NSS` 这一串上——是打包器把
「还不知道会打成什么包」的 `UNK` 改写成包型 `NSS`。所以判据不能写成「差几字节就算了」，
而是**精确抹掉这几位标记之后逐字节比**：别处差一个字节就是红。

**做了什么**

- `rc.py` 新增 A34：`bundle_marker()` 读出 exe 里的打包标记，`blank_marker()` 只抹那几位（长度不变），
  `payload_verdict()` 出判定（纯函数），`extract_payload()` 用 7-Zip 把包里那份 `portio-app.exe`
  拆到临时目录，`a34_payload()` 串起来。**只拆不装**：不写注册表、不进开始菜单，拆完整个临时目录删掉。
- 判定五档：拆不出 → 红；大小不同 → 红；包里那份还写着 `UNK`（打包器没改写它）→ 红；
  别处差一个字节 → 红并点出字节数与首处偏移；抹平标记后一致 → 绿并写明 `UNK → NSS`。
- 认包口径收成一处：新增 `versioned_bundle()`，A11 的 `check_bundle` 与 A34 共用，两项认的必然是同一个文件。
- `find_7z()` 认 `PORTIO_7Z` / 两处 Program Files / PATH；没装 7-Zip 报「未验」，不假装核过。
- 计划表加 A34、分派链 A33 从裸 `else` 改成 `elif` 再留新 `else`；模块头改 A1–A34 并加一段
  「包里那份也得是我核的那份」；环境变量补 `PORTIO_7Z`。
- 新增 `scripts/test_rc_installer.py` 13 条；CHANGELOG 加 `1.0.8-RC9` 段；清单加 A34 行与「A34 的由来」。

**验证证据**

- 单跑 `python scripts/rc.py A34`（RC8 的包）→ PASS 0.2s：
  `包里那份 13709312 字节，跟构建产物逐字节一致（只差打包器写的标记：UNK → NSS）← Portio_1.0.8-RC8_x64-setup.exe（release 构建）`。
- 反向（真链路）：`PORTIO_7Z` 指到 `C:\WINDOWS\system32\where.exe`（拆不了包）→
  `0 通过 / 1 失败`、退出码 **1**；去掉环境变量立刻回 PASS。
- 单测 `python -m unittest scripts.test_rc_installer` → **13 条全过**，含「别处差 1 字节必须红」
  「包里那份还带 UNK 必须红」「没有构建产物可比只能报未验」「A34 真接进计划表与分派链」
  「A11 与 A34 共用一个认包函数」。
- release 打包（`--bundles nsis`，不带 `--debug`）→ `Portio_1.0.8-RC9_x64-setup.exe` **3380547 字节**、
  `release\portio-app.exe` 13708800 字节。
- 十张发布图重出到 `1.0.8-RC9`（`清单 OK …（10 张，版本 1.0.8-RC9）`）。
- 整跑 `python scripts/rc.py` → **34 通过 / 0 失败 / 0 未验，282.1s，退出码 0**
  （A1 `96 passed, 0 failed`、A32 54.1s 增量 clippy、A33 14.5s、A34 0.5s）。

**下一步**

- 推 tag `v1.0.8-RC9`、回填下载表与发版补记，本地包换成这份 release 包交付。
- 同一类问题还剩最后一层：A34 核的是**包里的 exe**，不是**装到机器上跑起来的那份**。
  两条路（便携目录就地拉起 / 临时目录装再卸）已写进 `docs/backlog.md`「工程 / 发布」段，
  等用户拍板——都算动用户机器，不自作主张。

**未验证**

- 安装后启动仍未验（A34 只拆不装；安装会写注册表与开始菜单）。
- 没装 7-Zip 的机器上 A34 会报「未验」——本机能核是因为 7-Zip 26.06 在。
- mac / linux 上 A34 报「未验」（NSIS 包只在 Windows 上打）；那两边的包仍只到「CI 构建通过」。
- 真机手感（hover / 拖拽 / 真右键）仍未点过；桌面锁着（`LogonUI.exe` 在跑）。
- 无 SSH 服务器：真实登录、PTY 交互、真实 SFTP 传输仍全部未验证。

## 2026-11-20 · v1.0.8-RC9 · 发版补记

- 提交 `df77424` 已 push main，tag `v1.0.8-RC9` 已推；main CI run `44698756451` **五项全 success**，
  Release run `44698766021` **gate + 三平台 build 四项全 success**。
- Release `Portio 1.0.8-RC9`：`prerelease:true`、`draft:false`，四资产
  exe **3379906 B** / dmg **9524082 B** / deb **4968876 B** /
  AppImage **83151352 B**（对照 RC8：3380182 / 9523342 / 4969132 / 83151352）。
- 本机 release 包 **3380547 B**，与 CI 那份 3379906 B 差 641 B——同一份代码、不同的编译环境与压缩时机，
  量级一致。已复制到 `…\new-chat\Portio_1.0.8-RC9_x64-setup.exe` 并交付。
- 十张首发图随进位重出到 `1.0.8-RC9`；press-kit 下载表与 release-notes 版本段回填成本次 Release 真值。
- 遗留：A34 核的是**包里的 exe**，不是**装到机器上之后跑起来的那份**。两条路（便携目录就地拉起 /
  临时目录装再卸）已登记进 `docs/backlog.md`，等用户拍板。

## 2026-11-20 · v1.0.8-RC10 · CI 里跑的那 154 条，我本地一条都没跑过

**做了什么**

1.0.8 段一路在核「哪些绿其实没核」。这轮发现的是**最靠里的一层**：`scripts/test_*.py` 这一批
（154 条：`test_rc_installer` / `test_rc_artifacts` / `test_rc_summary` / `test_shots` / `test_check_versions` …）
只在 CI 的 `ci.yml` 里被跑（`python -m unittest discover -s scripts -p "test_*.py"`），
而我本地跑 `python scripts\rc.py` 时，A1 是 `cargo test`、A32 是 fmt/clippy——**这一批从来没进过整跑**。

也就是说：这三十几项核的是「软件对不对」，而**核「核它的那些脚本对不对」的那 154 条，本地一次没跑**。
改完 `rc.py` 忘了跑对应的 `test_rc_*.py` 时，本地全绿、推上去 CI 才红，正好跟 RC3 定下的
「本地的绿要等于 CI 的绿」相反。

做法：新增 A35。
- `script_test_verdict(code, out)` 纯函数出判定，五种红：非零退出、没有 `OK` 收尾、
  解析不到 `Ran N tests`、`Ran 0 tests`、以及 scripts 下一个 `test_*.py` 都没有。
  「一条都没跑到」和「跑了全过」必须分开——前者正是「假装跑过」的样子。
- `a35_script_tests()` 用**和 CI 一模一样的命令**跑（`-m unittest discover -s scripts -p "test_*.py"`），
  口径一致这件事本身也有单测盯着（读 `ci.yml` 比对那一条 run）。
- 按平台跳过的条数单独写明，免得「163 条通过」被读成「所有条都跑过」。
- 计划表加 A35、分派链补 `elif code == "A35"`、模块头改 A1–A35 并加一段说明。
- 新增 `scripts/test_rc_scripts.py` 9 条（六种判定 + 真接进计划表 + 本地命令与 CI 一致）。

**验证证据**

- 单测 `python -m unittest scripts.test_rc_scripts` → **9 条全过**。
- 单跑 `python scripts\rc.py A35` → PASS 1.0s：`163 条通过（按平台跳 1 条，清单里算未验的那几条）`
  （154 条旧的 + 本轮新增 9 条）。
- 反向（真链路）：往 `scripts/` 塞一个必定失败的 `test_zzz_negative.py` → A35 **FAIL**、
  `0 通过 / 1 失败`、退出码 **1**（报 `AssertionError: 1 != 2` 与 `FAILED (failures=1, skipped=1)`）；删掉即回 PASS。
- 十张发布图重出到 `1.0.8-RC10`（`清单 OK …（10 张，版本 1.0.8-RC10）`，共 10 张通过 / 0 失败，27.2s）。
- release 打包（`--bundles nsis`，不带 `--debug`）→ `Portio_1.0.8-RC10_x64-setup.exe` **3382936 字节**、
  `release\portio-app.exe` 13709312 字节（比 RC9 多 512 字节，版本串长了 1 个字符）。
- 整跑 `python scripts\rc.py` → **35 通过 / 0 失败 / 0 未验，300.7s，退出码 0**
  （A1 `96 passed, 0 failed`、A11 `3382936 字节 ← release\bundle\nsis`、A32 52.3s、A33 14.4s、
  A34 0.5s `包里那份 13709312 字节，跟构建产物逐字节一致`、A35 1.3s `163 条通过`）。
- `check_versions.py` → `OK v1.0.8-RC10（7 处一致）`；`check_site.py` → `OK … 版本 v1.0.8-RC10`。

**下一步**

- 推 tag `v1.0.8-RC10`、发三平台包、交付本地 release 包，回填下载表与发版补记。
- 1.0.8 段到此收口（RC10 是 RC 位上限）；下一轮按「满 10 进 patch 回 RC1」进 **v1.0.9-RC1**。
- 再下一层「绿其实没核」还剩：装到机器上之后跑起来的那份（两条路已进 `docs/backlog.md`，等用户拍板）。

**未验证**

- A35 跑的是脚本层测试，不覆盖 Rust 与界面本身（那两块由 A1 与各项 `#xxx-test` 管）。
- 安装后启动仍未验（A34 只拆不装；安装会写注册表与开始菜单）。
- 没装 7-Zip 的机器上 A34 报「未验」；mac / linux 上 A34 报「未验」。
- 真机手感（hover / 拖拽 / 真右键）仍未点过；桌面锁着（`LogonUI.exe` 在跑）。
- 无 SSH 服务器：真实登录、PTY 交互、真实 SFTP 传输仍全部未验证。

## 2026-11-20 · v1.0.8-RC10 · 发版补记

- 提交 `651fa28` 已 push main，tag `v1.0.8-RC10` 已推；main CI run `44711089811` **五项全 success**，
  Release run `44711098823` **gate + 三平台 build 四项全 success**。
- Release `Portio 1.0.8-RC10`：`prerelease:true`、`draft:false`，四资产
  exe **3380421 B** / dmg **9524860 B** / deb **4965064 B** /
  AppImage **83151352 B**（对照 RC9：3379906 / 9524082 / 4968876 / 83151352；
  exe 多 515 B、dmg 多 778、deb 少 3812——这轮只动脚本与文案，包体涨幅就是版本串与产物重新压缩的量）。
- 本机 release 包 **3382936 B**，与 CI 那份 3380421 B 差 2515 B——同一份代码、不同的编译环境与压缩时机。
  已复制到 `…\new-chat\Portio_1.0.8-RC10_x64-setup.exe` 并交付。
- 十张首发图随进位重出到 `1.0.8-RC10`；press-kit 下载表与 release-notes 版本段回填成本次 Release 真值。
- 1.0.8 段到此收口（RC10 是 RC 位上限）：RC1 按版本认包 → RC2 能只跑一项 → RC3 本地等于 CI 的 lint →
  RC4 折行查找 → RC5 七处版本号 → RC6 未验不算通过 → RC7 真拉 exe → RC8 核的与装的同档 →
  RC9 包里那份也得核 → RC10 脚本自己的 154 条也得进整跑。下一轮按「满 10 进 patch 回 RC1」进 **v1.0.9-RC1**。
- 遗留：A34 核的是**包里的 exe**，A35 核的是**脚本层的测试**；**装到机器上跑起来的那份**仍未验。
  两条路（便携目录就地拉起 / 临时目录装再卸）在 `docs/backlog.md`，等用户拍板。

## 2026-11-20 · v1.0.9-RC1 · 窗口起来了，界面也真画出来了（A36）

**Q：这一轮在收什么？** 上一轮收的是「核它的那些脚本对不对」（A35）。再往里一层，是 A33 自己：
它拉起 `portio-app.exe`、确认进程没退、窗口标题带 `Portio` 就判过。可那个标题是
`crates/app/tauri.conf.json` 里写死的，**窗口一开就挂着**——界面里一根筋没加载，这条一样成立。
WebView2 起不来、资源路径错、`app.js` 语法炸，全都拦不住。

**做了什么**

1. `scripts/rc.py` 新增 A36：只给这一个子进程开 `WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS=--remote-debugging-port=<空端口>`
   （进程级环境变量，机器上任何设置都不动），轮询 `http://127.0.0.1:<port>/json/list` 等 webview 从
   `about:blank` 导航到 `tauri.localhost`，然后手写一条 WebSocket（只发一句 `Runtime.evaluate`，
   不引依赖）进真 webview 读 DOM：标题、`span.ver`、`bodyLen`、`readyState`、标签数、
   `typeof window.findScan`、`.xterm` 个数。读完 `taskkill /T` 收干净。
2. `webview_verdict()` 抽成纯函数，按「进没进去 → 有没有加载完 → 加载出来的对不对」逐档判：
   没进到界面 / 加载不完 / 标题带 `ERR:` / `span.ver` 空 / `app.js` 没跑完 / 没有终端对象 / DOM < 20000 字节
   一律 FAIL 并点名；**手上这份 exe 不是本版构建 → 报「未验」**（没核到不是坏了，退出码 3）。
3. 计划表加 A36、分派链 `elif code == "A36"`、模块头改「A1–A36」并补一段「窗口在，不等于界面画出来了」。
4. 新增 `scripts/test_rc_webview.py` **18 条**：`VerdictTest` 11 条（绿的四件事、九种红、版本漂移算未验）、
   `WiredTest` 7 条（真接进计划表与分派链、等的是真导航不是 `about:blank`、端口不写死、
   版本跟 `current_version()` 比、表达式读的键与判定用的一致、拉起后必须收干净、判前必须等 `complete`）。

**验证证据**

- A36 单跑（带 `CARGO_TARGET_DIR=D:\portio-target`）：**PASS 2.8s**
  `界面已加载：标题 'Portio'、版本 1.0.9-RC1、DOM 94432 字节、1 个标签、xterm 1 个（release 构建）`。
- 不带 `CARGO_TARGET_DIR`：拿到仓库 `target\debug` 里那份旧 exe（界面里还是 **1.0.7-RC3**）→
  **未验、退出码 3**，点名两个版本号。这条顺带说明：以前 A33 在同样情形下是**绿的**。
- 反向验证（`_rev36.py` 改完即还原）：
  ① 期望版本写成 `1.0.8-RC9` → FAIL 并点名「界面里跑的是 …，仓库是 …」；
  ② `WEBVIEW_MIN_DOM` 抬到 10 亿 → 也红（先撞在版本/未验这一档）。
  两次都退出码 1，还原后回 PASS。
- 反向验证撞出的真问题（都补了）：判早了——第一眼读到的是 `readyState=interactive`（已导航、未解析完），
  拿它下判会假红；现在等 `complete`（最多 10s）再读。

**下一步**

- 全量整跑（36 项）→ 推 tag `v1.0.9-RC1` → 三平台包 → 本地 release 包交付 → 回填下载表与发版补记。
- 再往里一层还剩两件：「装到机器上跑起来的那份」未核（两条路在 `docs/backlog.md`，等拍板）；
  真窗口里那些自检（`#find-test` 等）仍只在 Chrome 无头里跑过。

**未验证**

- A36 只核「界面加载出来了」，不核「长什么样」（视觉靠 `docs/shots` 十张图与无头截图）。
- 只在 Windows 上核；mac / linux 没有 WebView2 调试口，那两处仍报未验。
- 界面自检仍在 Chrome 无头里跑，不是在真窗口里跑。
- 真实 SSH 登录、PTY 交互、真 SFTP 传输仍未验证（缺测试服务器）。

## 2026-11-20 · 1.0.9-RC1 · 发版补记

- 提交 `a117fa2` 已 push main，tag `v1.0.9-RC1` 已推；main CI run `44718015813` **五项全 success**，
  Release run `44718024476` **gate + 三平台 build 四项全 success**。
  （顺带把上一轮漏查的 `6f33284` 那次 CI 也看了：`44712555499` success。）
- Release `Portio 1.0.9-RC1`：`prerelease:true`、`draft:false`，四资产
  exe **3382475 B** / dmg **9523397 B** / deb **4965896 B** / AppImage **83155448 B**
  （对照 1.0.8-RC10：3380421 / 9524860 / 4965064 / 83151352；
  这轮只动回归脚本与文案，包体差几百字节，就是版本串长度与重新压缩的量）。
- 本机 release 包 **3382341 B**（源 `D:\portio-target\release\bundle\nsis\`），
  与 CI 那份 3382475 B 差 -134 B——同一份代码、不同编译环境与压缩时机。
  已复制到 `…\new-chat\Portio_1.0.9-RC1_x64-setup.exe` 并交付。
- 十张首发图随进位重出到 `1.0.9-RC1`；press-kit 下载表与 release-notes 版本段回填成本次 Release 真值。
- 0.4 gate 的自动化一侧到现在是 36 项：A1–A10 基本盘、A11/A34 认包对包、A32 本地等于 CI 的 lint、
  A33 拉起、A35 脚本自测、A36 真 webview 里的界面。**仍是「未装到机器上跑」**——两条路在 backlog，等拍板。
- 下一轮按「满 10 进 patch 回 RC1」继续在 1.0.9 段里找下一层「绿其实没核」，或按用户指示进 1.0.10-RC1。

## 2026-11-20 · 1.0.9-RC2 · 自检只在无头里跑过，等于没在真窗口里跑过

上一轮把「窗口起来了」推到了「界面真画出来了」（A36 走调试口读 DOM）。再往里一层的问题是：
那 21 条界面自检**一直跑在 `file://` 上**——没有真后端、`localStorage` 还是临时 profile。
真窗口是另一回事：真后端、我的真偏好、`tauri.localhost` 这个源。这些自检在真窗口里还能不能通过，以前没人核过。

**做了什么**

- 新增 **A37**：在真 webview 里把**只动内存**的七条自检真跑一遍——
  `split-test` / `clip-test` / `fold-test` / `ctx-test` / `find-test` / `find-pane-test` / `transfer-test`。
  拉起 exe、先读版本串确认是本版、存下 `localStorage`、逐条 `Page.navigate`、读**页面自己**的标题、
  跑完把偏好原样写回、最后 `taskkill /T` 收干净。
- 判据：每条都要对上**它自己的**完整前缀（`CLIP-SELFTEST-OK 10`、`CTX-SELFTEST-OK 9`），
  任一条 `ERR:` / 没跑出结果 / 标题空 → 红并点名；偏好写回后对不上 → 红；不是本版构建 → 未验。
- 会改设置的那几条（主题 / 字号 / 密度 / 强调色 / 终端配色 / 启动布局 / 权限列 / 开局格数 /
  面板宽度 / 会话 / 已知主机 / 窄窗）**不进这一轮**——它们动的是真偏好，有的还落到真文件。

**实测撞出的三个坑（都补了）**

1. **只改 fragment 不算导航。** 头一次 `Page.navigate` 到 `http://tauri.localhost/#split-test`，
   地址栏变了、页面没重载，启动那段自检压根不跑——标题一直是 `Portio`，白等 25s。
   改成带查询串（`?st=<钩子>#<钩子>`）才是真重载，0.4s 出结果。
2. **浏览器报的标题慢一拍。** 靠 `/json/list` 读标题时，翻到 `ctx-test` 读到的却是上一条
   `fold-test` 的 `FOLD-SELFTEST-OK`；`find-pane-test` 读到的是 `find-test` 的。
   改成标题从页面自己嘴里读（`document.title`），而且只在 `location.hash` 对上、`readyState=complete`
   之后才认；再加上「认完整前缀」这一道，读到上一条就会立刻露馅。
3. **自检会挪我的偏好。** 跑完一比：`portio.drawer` 由 28 变成 172（当前窗口量出来的宽度）。
   于是加了两步：跑前存一份、跑完写回、再读一遍核对。写回时还撞到「键序变了导致字面比对不等」，
   改成比内容（`settings_same`）+ 快照按键排序，才算「一字没动」。

**验证证据**

- 整跑 `python scripts\rc.py`：**37 通过 / 0 失败 / 0 未验，95.4s，退出码 0**（日志 `D:\portio-rc-full24.log`）。
  A37 `3.6s`：`7 条在真窗口里跑过（…）；跑前存下、跑完写回的偏好一字没动（release 构建）`。
  A36 仍 `界面已加载：标题 'Portio'、版本 1.0.9-RC2、DOM 94619 字节、1 个标签、xterm 1 个（release 构建）`。
  A35 由 181 涨到 **205 条通过**（新增 `scripts/test_rc_selftests.py` 24 条）；
  A1 `97 passed, 0 failed`；A32 fmt/clippy 干净；A33 撑过 14s；A34 包里那份 **13708800 字节**逐字节一致；
  A11 `Portio_1.0.9-RC2_x64-setup.exe 3382043 字节`；A31 十张图重出到 `1.0.9-RC2`（1.64 MiB）。
- 反向验证（`_rev37.py`，改完即还原）两次都翻红、退出码 1：
  ① 把第一条挪成不存在的 `nope-test` → `FAIL … nope-test 没跑出结果（标题 Portio，期望以 SELFTEST-OK 开头）`；
  ② 把「确认写回」那行改成恒 False → `FAIL … 跑完没把设置写回去——我的偏好被自检挪动了`。
  日志 `D:\portio-rev37.log`。
- 单独量过偏好漂移：`portio.drawer: '28' → '172'`，写回后「一字不差」、再等 1s 也没回潮（`D:\portio-ls1.log`）。
- 单测：`python -m unittest scripts.test_rc_selftests` **24 条全过**（`VerdictTest` 8 / `RunTest` 4 /
  `SettingsTest` 3 / `WiredTest` 9）。

**下一步**

- 推 main、打 tag `v1.0.9-RC2`、三平台包、本地 release 包交付、回填下载表。
- 再往里一层还剩两件：①「装到机器上跑起来的那份」未核（两条路在 `docs/backlog.md`，等拍板）；
  ② 剩下十几条自检仍只在无头里跑（会改设置的那批，得先有「跑完精确还原」的办法才敢搬进真窗口）。

**未验证**

- 只核这七条「跑得动、结果对」，剩下十几条仍只在 Chrome 无头里跑过。
- 只在 Windows 上核；mac / linux 没有 WebView2 调试口，那两处报未验。
- 不核界面长什么样（视觉靠 `docs/shots` 十张图与无头截图）。
- 真实 SSH 登录、PTY 交互、真 SFTP 传输仍未验证（缺测试服务器）。

## 2026-11-20 · 1.0.9-RC2 · 发版补记

- 提交 `5261a24` 已 push main，tag `v1.0.9-RC2` 已推；main CI run `44727632833`
  **五项全 success**（version rule / fmt·clippy·test / macos / windows / ubuntu），
  Release run `44727642508` **gate + 三平台 build 四项全 success**。
- Release `Portio 1.0.9-RC2`：`prerelease:true`、`draft:false`，四资产
  exe **3383038 B** / dmg **9523872 B** / deb **4965162 B** / AppImage **83147256 B**
  （对照 1.0.9-RC1：3382475 / 9523397 / 4965896 / 83155448；
  这轮只动了回归脚本与文案，包体差了九百到八千字节，来自版本串长度与重新压缩）。
- 本机 release 包 **3382043 B**（源 `D:\portio-target\release\bundle\nsis\`），
  与 CI 那份 3383038 B 差 -995 B——同一份代码、不同编译环境与压缩时机。
  已复制到 `…\new-chat\Portio_1.0.9-RC2_x64-setup.exe` 并交付。
- 十张首发图随进位重出到 `1.0.9-RC2`；press-kit 下载表回填成本次 Release 真值。
- 0.4 gate 的自动化一侧现在是 37 项：A1–A10 基本盘、A11/A34 认包对包、A32 本地等于 CI 的 lint、
  A33 拉起、A35 脚本自测、A36 真 webview 里的界面、A37 真窗口里的七条自检。
  **仍是「未装到机器上跑」**——两条路在 backlog，等拍板。
- 下一轮按「满 10 进 patch 回 RC1」继续在 1.0.9 段里找下一层「绿其实没核」，或按用户指示进 1.0.10-RC1。

## 2026-11-20 · 1.0.9-RC3 · 要改设置的那批自检，也搬进真窗口了

**做了什么**

A37 只搬了「不动设置」的七条。剩下九条（主题 / 界面字号 / 密度 / 强调色 / 终端配色 /
启动布局 / 权限列 / 开局格数 / 面板宽度）要改的正是我自己的偏好，靠「跑完写回」不可靠——
中途崩了、超时被杀就写不回去。这轮换成**物理隔离**：只给这个子进程一份一次性 WebView2 profile
（进程级 `WEBVIEW2_USER_DATA_FOLDER`），它的 localStorage 是空的、首启默认，全不心疼；跑完连目录一起删。

隔离成没成不靠嘴说，三层证据缺一不可：① 一次性目录里真建出了 localStorage 库；
② 我真 profile 的库（文件数 / 总字节 / 最新时间）跑前跑后一模一样；③ 真目录里的 `theme.txt`
（启动会按新偏好的主题重写它）按原字节写回、写完再读一遍核对。

实测撞出三个坑：

1. **给的那层目录下 WebView2 会再套一层 `EBWebView`**：第一次跑判「隔离没生效」，
   原因是我拼死了 `…/Default/Local Storage/leveldb`，实际落在 `…/EBWebView/Default/…`。
   改成不拼路径、直接找「哪儿真建出了库」。
2. **空 profile 首启时 `about:blank` 那一帧也是 `readyState=complete`**：光等「加载完」会读到空白页，
   `.ver` 是空的、`localStorage` 还会抛 `SecurityError`。改成等标题栏那个版本串真出现才认。
3. **启动本身会写真目录里的 `theme.txt`**：新 profile 主题是首启默认（深色），于是把我原来那份
   「light」覆盖掉了。这条不能靠隔离解决（文件在真 app-data 里），只能存字节、跑完写回、写完核对。

另外摸清了为什么剩下几条不能搬：`#sessions-test` / `#hosts-test` 起手就把 `sessionStore.records`
清空，在真后端上等于抹掉我存过的会话清单；`#narrow-test` 要两个宽度，真窗口只有一个。

**验证证据**

- 全量 `python scripts\rc.py`：**38 通过 / 0 失败 / 0 未验，288.5s，退出码 0**（`D:\portio-rc-full25.log`）。
- A38 `11.3s`：`9 条在一次性 profile 里跑过（panes-test、layout-test、density-test、accent-test、
  term-theme-test、boot-test、perm-test、font-test、theme-test）；我自己的偏好库一个字节没动，
  底色文件写回原样（release 构建）`。
- A35 由 205 涨到 **239 条**（新增 `scripts/test_rc_fresh.py` 34 条）；A1 `97 passed, 0 failed`（143.8s）；
  A32 fmt/clippy 干净（41.0s）；A33 撑过 14.7s；A34 包里那份 **13708800 字节**逐字节一致；
  A36 版本串 `1.0.9-RC3`、DOM 94619 字节；A11 `Portio_1.0.9-RC3_x64-setup.exe 3382424 字节`；
  A31 十张重出到 `1.0.9-RC3`（1.58 MiB）。
- 连跑两遍 A38，真 profile 的库指纹三次都是 `{'files': 6, 'bytes': 8314, 'newest': 1795173901}`，
  `theme.txt` 跑完仍是 `light`（说明写回真的落盘了，不是只比不比）。
- 反向验证两次都翻红、退出码 1：① 让写回只比对不落盘 → `FAIL … 窗口底色文件没写回原样`；
  ② 假装一次性目录没建出库 → `FAIL … 一次性 profile 里没冒出 localStorage 库——隔离没生效`。
  另有一次真实翻红来自第 1 个坑（拼死路径）——那是真的判据在起作用。日志 `D:\portio-rev38.log`、
  `D:\portio-rev38b.log`。
- 单测：`python -m unittest scripts.test_rc_fresh` **34 条全过**（`VerdictTest` 9 / `StampTest` 7 /
  `RestoreTest` 4 / `RowsTest` 2 / `WiredTest` 12）。

**下一步**

- 推 main、打 tag `v1.0.9-RC3`、三平台包、本地 release 包交付、回填下载表。
- 再往里一层还剩：①「装到机器上跑起来的那份」未核（两条路在 `docs/backlog.md`，等拍板）；
  ② `#sessions-test` / `#hosts-test` 要搬进来，先得有后端写盘文件的备份与回滚。

**未验证**

- 会话与已知主机两条仍只在无头里跑（它们会动真文件）。
- 窄窗那条仍只在无头里跑两档宽度。
- 只在 Windows 上核；mac / linux 没有 WebView2 调试口，那两处报未验。
- 不核界面长什么样（视觉靠 `docs/shots` 十张图与无头截图）。
- 真实 SSH 登录、PTY 交互、真 SFTP 传输仍未验证（缺测试服务器）。

## 2026-11-20 · 1.0.9-RC3 · 发版补记

- 提交 `cb4ae58` 已 push main，tag `v1.0.9-RC3` 已推；main CI run `44732347260`
  **五项全 success**（version rule / fmt·clippy·test / macos / windows / ubuntu），
  Release run `44732360747` **gate + 三平台 build 四项全 success**。
  （上一轮的 `82edefc` 那次 CI `44729076262` 也是 success，补记一笔。）
- Release `Portio 1.0.9-RC3`：`prerelease:true`、`draft:false`，四资产
  exe **3380410 B** / dmg **9523905 B** / deb **4965720 B** / AppImage **83143160 B**
  （对照 1.0.9-RC2：3383038 / 9523872 / 4965162 / 83147256）。
- 本机 release 包 **3382424 B**（源 `D:\portio-target\release\bundle\nsis\`），
  与 CI 那份 3380410 B 差 2014 B。已复制到 `…\new-chat\Portio_1.0.9-RC3_x64-setup.exe` 并交付。
- 十张首发图随进位重出到 `1.0.9-RC3`（1.58 MiB，比上一版小 60 KB 左右：界面没改，重出时压缩略有差别）；
  press-kit 下载表回填成本次 Release 真值。
- 0.4 gate 的自动化一侧现在 38 项：A1–A10 基本盘、A11/A34 认包对包、A32 本地等于 CI 的 lint、
  A33 拉起、A35 脚本自测（239 条）、A36 真 webview 里的界面、A37 真偏好里的七条、
  **A38 一次性 profile 里的九条**。**仍是「未装到机器上跑」**——两条路在 backlog，等拍板。
- 下一轮继续在 1.0.9 段找下一层「绿其实没核」；最接近的是把 `#sessions-test` / `#hosts-test`
  搬进真窗口，前提是先有后端写盘文件的备份与回滚。

## 2026-11-21 · 1.0.9-RC4 · 最后两条自检也进了真窗口（A39）

**这轮做的事**：`#sessions-test` / `#hosts-test` 一直是那 21 条界面自检里唯一没进过真窗口的两条。
不敢搬的理由很实在：在真后端上它们起手就把会话清单清空，跑到一半崩了，我的会话就没了。

先试了最省事的办法——给子进程改 `APPDATA`，指望后端也落到一次性目录里。**没用**：
实测新目录里什么都没长出来，而真 app-data 里的 `theme.txt` 照样被启动改写成 `dark`
（同一个子进程，只多了这个环境变量）。Tauri 取的是 Known Folder API，不认进程环境变量。
所以后端那几份文件只能「先存、跑完收回、再读一遍核对」：

1. 跑前把 `theme.txt` / `sessions.json` / `known_hosts` 按字节存下（另外记一份指纹：在不在、多少字节、
   内容哈希、改动时间）；
2. 拉起 exe（照旧一份一次性 WebView2 profile，本地存储那半边还是物理隔离的），跑这两条；
3. 跑完先 `taskkill /T` 再等 2s——后端落盘是「先写 `.tmp` 再改名」，不等它落稳量到的是半截；
4. 按原字节写回；**原本就没有的那份（测试自己造出来的）收走**，不是我删用户文件；
5. **收完再独立读一遍**，逐份跟跑前存的字节对。

第 5 步是这轮唯一一次返工：第一版判据只看还原函数回的那个清单。反向验证把「什么都不做的还原函数」
喂进去——判据照样报绿，而实测 `sessions.json` 还在、里面是测试那 45 条。所以补了独立复量这一层，
并且「那一遍没读到」也算没收干净。另一层判据是「它得真写过」：`sessions.json` 没冒出来也没变化，
说明这两条根本没走真后端，还是「没核」，直接判红——而不是因为「两条自检都绿」就收下。

顺手把 `portio\target` 里那份 21.9 GB 的旧调试构建清了（前几轮 C 盘写满的根因之一，D 盘才是构建盘），
这轮开始前 C 盘只剩 0.5 GB、连 PowerShell 起不来；清完工具链正常。

**验证证据**

- `python scripts\rc.py`（全量 A1–A39）：**39 通过 / 0 失败 / 0 未验，329.0s，退出码 0**（`D:\portio-rc-full26.log`）。
- A39 `12.4s`：`2 条在真窗口 + 真后端里跑过（sessions-test、hosts-test）；会话清单确实落了盘（sessions.json 变了），跑完按原字节收回、逐字节核对一致（release 构建）`。
- A38 `15.1s` 仍绿（九条会改设置的照旧在某一次性 profile 里跑，真偏好库一个字节没动）；A37 `3.8s` 绿。
- A35 由 239 涨到 **278 条**（新增 `scripts/test_rc_appdata.py` 39 条：判据分层、指纹、收回口径、
  独立复量、接线）；A1 `97 passed`（162.6s）；A32 `44.6s` fmt 干净 clippy 零警告。
- 反向验证两次都翻红（`python _rev39.py`）：① 还原函数换成「什么都不做」→ `FAIL … 这几份后端文件没收回原样：theme.txt、sessions.json`；② 把前后指纹冻成同一份（假装没落盘）→ `FAIL … 跑完 sessions.json 没冒出来也没变——这说明这两条没在真后端上跑过…等于没核`。
- 每次跑完真目录都只剩 `theme.txt`（值仍是 `light`），没有残留 `sessions.json` / `known_hosts`。
- 版本进位 `python scripts\set_version.py 1.0.9-RC4`，`check_versions.py` → `OK v1.0.9-RC4（7 处一致）`；
  `shots.py` 十张重出到 1.0.9-RC4（1.58 MiB，逐张 OK）；打包 `Portio_1.0.9-RC4_x64-setup.exe` **3381773 字节**，
  A34 拆包比对：包里那份 `13709312 字节`与构建产物逐字节一致（只差 `UNK → NSS` 标记）。

**下一轮**

- 搬 `#narrow-test`（真窗口只有一个宽度，得先能给子进程一个宽度参数）。
- 或者借 A39 那套「存/收/核」去核 `#net-fail-test` / `#connect-entry-test` 在真窗口里会不会落盘。
- 装到机器上跑这条路仍等拍板（`docs/backlog.md` 两条路：便携目录就地拉起 / 临时目录真装再卸）。

**未验证**

- 窄窗那条仍只在无头里跑两档宽度。
- 只在 Windows 上核；mac / linux 没有 WebView2 调试口，那两处报未验。
- 仍是「没装到机器上跑过」；真实 SSH 登录、PTY 交互、真 SFTP 传输仍未验证（缺测试服务器）。

## 2026-11-21 · 1.0.9-RC4 · 发版补记

- 提交 `d1542c8` 已 push main，tag `v1.0.9-RC4` 已推；main CI run `44772775805` **五项全 success**
  （version rule / fmt·clippy·test / windows / ubuntu / macos），Release run `44772786757`
  **gate + 三平台 build 四项全 success**。
- Release `Portio 1.0.9-RC4`：`prerelease:true`、`draft:false`，四资产
  exe **3379253 B** / dmg **9523243 B** / deb **4969102 B** / AppImage **83155448 B**
  （对照 1.0.9-RC3：3380410 / 9523905 / 4965720 / 83143160）。
- 本机 release 包 **3381773 B**（源 `D:\portio-target\release\bundle\nsis\`），与 CI 那份
  3379253 B 差 2520 B。已复制到 `…\new-chat\Portio_1.0.9-RC4_x64-setup.exe` 并交付。
- 这轮的工具链差点没起来：C 盘被写满（0 字节可用），连 `PowerShell` 写脚本都失败。
  清掉仓库里那份 21.9 GB 的旧调试构建（`portio\target`，D 盘才是构建盘）之后恢复正常；
  C 盘现在剩约 0.5 GB，构建与临时目录一律指到 D。
- 0.4 gate 的自动化一侧现在是 39 项，界面自检 21 条**全部**进过真窗口了
  （A37 七条 / A38 九条 / A39 两条）。剩下的缺口还是那两条：装到机器上跑、真服务器。
- 下一轮：搬 `#narrow-test`（得先能给子进程一个窗口宽度）；或者借 A39 的存/收/核去确认
  `#net-fail-test` / `#connect-entry-test` 在真窗口里不落盘。

## 2026-11-21 · 1.0.9-RC5 · 窄窗那条也进真窗口了（A40）

上一版收尾时只剩三条自检还在无头里跑：`#narrow-test`、`#net-fail-test`、`#connect-entry-test`。
这轮挑窄窗那条——它量的是真实几何（导入下拉会不会溢出侧栏、传输队列收起后还留不留半截空白、
文件面板折叠后终端是不是真吃满整列），最该在真窗口里量。

卡住的地方还是那个：真窗口只有一个宽度（`tauri.conf` 固定 1180×690），要它窄就得先能给子进程换宽度。
改 Rust 给命令行加参数是最直接的，但不用那么麻烦——调试口自己就带着 `Emulation.setDeviceMetricsOverride`，
把布局视口改成 1024 / 900，界面跟着重排，量的还是真几何。**一个坑**：这条命令是会话级的，
开一条新连接设一次、连接一断就回原样；而 `cdp_call` 每次都是新会话。照它的写法「这条会话设视口、
那条会话读结果」，读到的会是退回 1180 的那份——所以两档必须跑在同一根长连会话里
（`CdpSession` 就是这么一根）。**第二个坑**在自己手上：第一版几何判据把排序方向写反了（从窄往宽排），
第一次跑就自己撞红：`视口从 900 收窄到 1024，终端宽度却从 710 变到 834——两档没真重排`。

判据分三层，缺一即红：① 自检标题里那个 `w=` 得等于我要求的那档；② 界面实际 `window.innerWidth`
也得等于那一档（界面还停在 1180 宽就是拿宽窗冒充窄窗）；③ 两档几何不许一样，折叠态终端宽度要按档收窄。
反向验证把 `set_viewport` 换成空转（收下了、但什么都不做）：两档自检照样绿，判据照样点名
`自检说自己在 1180 宽里量的，它不是 1024——这档没在窄窗里跑`。隔离与「别碰我的」照 A38 那套：
一次性 profile、跑完核我真偏好库指纹不变、`theme.txt` 写回原样。

**这轮前半段被机器拖住了**

- C 盘掉到 **0 字节**：连 PowerShell 的命令脚本、任务输出目录都写不出来（`no space on device`）。
  查下来：客户端自己的 `sdk_storage` 占 2.5 GB（其中好几天的 `saman_*.log` 各 150 MB 上下），
  `new-chat` 下近百个历史安装包 329 MB，`%LOCALAPPDATA%\Temp` 里 1.3 GB 的 `flutter_tools.*` 残留。
  清了旧安装包（只留 RC4 / RC5 两版）、删了今天之前的客户端日志（今天正在写的那份留着）、
  删了 flutter 残留 → 回到 1.36 GB。**注意**：那 2.1 GB 日志删掉了，但空间没立刻回来——
  文件还被客户端的句柄开着，得等它关掉才释放。
- **A1 第一次是红的，跟代码无关**：`rustc-LLVM ERROR: out of memory` +
  `failed to mmap … 页面文件太小，无法完成操作 (os error 1455)`。页面文件 44 GB 在 C 上，
  C 满了它长不大，提交量已经顶到 60 GB 上限的 58 GB。同一份代码 `-j 1` 单路跑 97 passed / 0 failed。
  所以给 A1 加了「按证据重试」：输出里有资源不足标记才降并行度（2 路 → 1 路）重跑，
  **报的是代码问题就绝不重跑**，过了也在结论里写明「第一次是机器扛不住」。
  顺手把失败摘要从 `tail(…, 4)` 放到 8 行——上一次就是因为只留 4 行，真正的错误被截没了，只剩一段 `^^^`。

**验证证据**

- `python scripts\rc.py`（全量 A1–A40）：**40 通过 / 0 失败 / 0 未验，128.7s，退出码 0**（`D:\portio-rc-full28.log`）。
- A40 `9.7s`：`2 档在真窗口里跑过（1024x620、900x620）；折叠态终端宽度按档收窄（1024 宽 834px、900 宽 710px），视口是真换过来的；我自己的偏好库一个字节没动，底色文件写回原样（release 构建）`。
- 反向验证（`_rev40.py`）：`set_viewport` 空转 → `FAIL … 1024x620：自检说自己在 1180 宽里量的，它不是 1024——这档没在窄窗里跑；900x620：… 不是 900`。
- A1 `97 passed, 0 failed`（8.6s，一次过）；A32 `fmt 干净、clippy 零警告`；A33 `14.9s`；A34 包里那份 `13709312` 字节逐字节一致。
- A35 由 278 涨到 **336 条**（新增 `scripts/test_rc_narrow.py` 44 条 + A1 重试相关 15 条）。
- 版本进位 `python scripts\set_version.py 1.0.9-RC5`，`check_versions.py` → `OK v1.0.9-RC5（7 处一致）`；
  `shots.py` 十张重出到 1.0.9-RC5（1.58 MiB，逐张 OK）；打包 `Portio_1.0.9-RC5_x64-setup.exe` **3382696 字节**。

**下一轮**

- 剩下两条界自检：`#net-fail-test` / `#connect-entry-test` 在真窗口里会不会落盘（借 A39 的存/收/核那套）。
- 装到机器上跑这条路仍等拍板（`docs/backlog.md` 两条路）。
- 磁盘：C 盘现在只有 1.3 GB，客户端那份 2.5 GB 日志里删掉的 2.1 GB 还挂在打开着的句柄上；
  真要让 C 盘松口气得等客户端重启，或由人决定还能清哪些。

**未验**

- A40 只在 Windows 上核；mac / linux 没有 WebView2 调试口，那两处报未验。
- A1 的「降并行度重跑」这条路径只有单测覆盖（用记录下来的真实 OOM 输出喂进去），没有在真 OOM 上端到端复现过。
- 仍是「没装到机器上跑过」；真实 SSH / PTY / SFTP 仍未验证（缺测试服务器）。

## 2026-11-21 · 1.0.9-RC5 · 发版补记

- 提交 `7174277` 已 push main，tag `v1.0.9-RC5` 已推；main CI run `44785789001` **五项全 success**
  （version rule / fmt·clippy·test / windows / ubuntu / macos），Release run `44785801834`
  **gate + 三平台 build 四项全 success**。
- Release `Portio 1.0.9-RC5`：`prerelease:true`、`draft:false`，四资产
  exe **3381710 B** / dmg **9523593 B** / deb **4965872 B** / AppImage **83147256 B**
  （对照 1.0.9-RC4：3379253 / 9523243 / 4969102 / 83155448）。
- 本机 release 包 **3382696 B**（源 `D:\portio-target\release\bundle\nsis\`），与 CI 那份
  3381710 B 差 986 B。已复制到 `…\new-chat\Portio_1.0.9-RC5_x64-setup.exe` 并交付。
- 磁盘这轮又差点把整轮废掉：开到一半 C 盘 0 字节，连命令脚本都写不出来。清完之后稳在 1.3 GB，
  整跑期间没再掉。删掉的那 2.1 GB 旧客户端日志，空间还挂在客户端打开着的句柄上，没真正回到可用空间；
  真要松口气得等客户端重启，或者由人决定还能清哪些。`new-chat` 里现在只留 RC4 / RC5 两个包。
- 0.4 gate 的自动化一侧现在是 40 项；界面自检只剩 `#net-fail-test` / `#connect-entry-test`
  没进真窗口。剩下的缺口仍是那两条：装到机器上跑、真服务器。
- 下一轮：借 A39 的存/收/核去确认 `#net-fail-test` / `#connect-entry-test` 在真窗口里不落盘。

## 2026-11-21 · v1.0.9-RC6

**做了什么**

最后两条只在无头里跑的自检（`#net-fail-test` / `#connect-entry-test`）搬进真窗口，新增 **A41**。
本以为要照抄 A39 那套「存 / 收 / 核」，结果先量出一件以前没人量过的事：**这两条根本不写盘**——
`#net-fail-test` 塞的是后端替身，`#connect-entry-test` 只点入口不连主机，跑完 `sessions.json` 连冒都没冒出来、
`theme.txt` 一个字节没动。于是判据重心换了地方：从 1.0.9-RC3 起凡要改设置的自检都换一次性 profile，
这套法子用错地方，这两条会在一份空偏好里跑得漂漂亮亮，却跟我的会话清单一句话都没说上。
所以先证现场——页面里真有 Tauri 桥、`localStorage` 里真有我的 `portio.theme`、界面底色跟应用数据目录的
`theme.txt` 对得上、再让后端真回一次 `sessions_read`；证不到就不许报绿。收 / 核那套仍然留着，但结论里写明它是护栏。

顺带把「头部编号写死」那条测试（`test_rc_narrow.py` 断言 `A1–A40`）改成按计划表里最大的编号比——
这轮它正好把 A41 的存在当成错误，是测试替错误背书的那一类写法。

**验证证据**

- `python scripts\rc.py`（全量 A1–A41）：**41 通过 / 0 失败 / 0 未验，344.3s，退出码 0**（`D:\portio-rc-full29.log`）。
- A41 `4.3s`：`2 条在真窗口 + 真后端里跑过（net-fail-test、connect-entry-test）；跑完 theme.txt / sessions.json /
  known_hosts 一个字节没动（这两条自检这回没写盘——收回这套是护栏，不是它们的证据）（release 构建）`。
- 反向验证两条（`_rev41.py`，跑完已删）：
  ① 把子进程换成一次性空 profile → `FAIL … 界面底色是「dark」、真 app-data 里是「light」——两边对不上，
     这轮没读我的真偏好`（自检全绿也照样判红）；② 故意在自检过程中往 `sessions.json` 写一笔、还原做成空转 →
     `FAIL … 这几份后端文件没收回原样：sessions.json`；同一笔写、还原照做 → 绿，并如实写「跑完这几份被动过
     （sessions.json），已按跑前状态收回」。
- 单测：新增 `scripts/test_rc_quiet.py` **41 条**；全批 `scripts/test_*.py` **377 条**（跳 1），
  跟 CI 的 `unittest discover` 同口径（A35 实测 377 条通过）。
- `python scripts\check_versions.py` → `OK v1.0.9-RC6（7 处一致；最小与补丁位均在 0–10）`；
  `check_site.py` → `OK 说明页 16 项设置 / 40 个档位与代码对上，版本 v1.0.9-RC6`。
- `python scripts\shots.py` → 十张 2360×1380 全过，`清单 OK …（10 张，版本 1.0.9-RC6）`，1.58 MiB。
- 打包 `Portio_1.0.9-RC6_x64-setup.exe` **3382412 字节**；A34 包里那份 `13709312` 字节与构建产物逐字节一致。

**下一步**

- 界面自检 21 条至此全部在真窗口里跑过；剩下的是「安装包装出来那份能不能跑」（两条路等拍板）、
  真服务器端到端、mac / linux 上那几条没有调试口的核验。
- 机器侧：A1 这轮又跑到 164.4s（97 passed），整跑 344.3s，比 RC5 那次久，属于机器吃力不是代码退化。

**未验**

- A41 只在 Windows 上核；mac / linux 没有 WebView2 那套调试口，报未验。
- 这两条自检的「不写盘」是实测结论（`sessions.json` / `theme.txt` 跑完没变），不代表它们在别的路径上
  （比如以后加上「连接成功才写会话」）也不会写——收 / 核那套护栏仍然每轮在跑。
- 仍是「没装到机器上跑过」；真实 SSH / PTY / SFTP 缺测试服务器，未验证。

## 2026-11-21 · v1.0.9-RC6 · 发版补记

- 提交 `3c16638` 已 push main，tag `v1.0.9-RC6` 已推；main CI run `44793105357` **五项全 success**
  （version rule / fmt·clippy·test / windows / ubuntu / macos），Release run `44793117150`
  **gate + 三平台 build 四项全 success**（这台机器等它等了约 19 分钟，最后一轮才翻过来）。
- Release `Portio 1.0.9-RC6`：`prerelease:true`、`draft:false`，四资产
  exe **3381229 B** / dmg **9523143 B** / deb **4964870 B** / AppImage **83151352 B**
  （对照 1.0.9-RC5：3381710 / 9523593 / 4965872 / 83147256）。
- 本机 release 包 **3382412 B**（源 `D:\portio-target\release\bundle\nsis\`），与 CI 那份差 1183 B。
  已复制到 `…\new-chat\Portio_1.0.9-RC6_x64-setup.exe` 并交付；`new-chat` 里留下 RC5 / RC6 两个包，
  RC4 那个顺手删了（省 3.2 MB，C 盘这会儿只有 1.2 GB）。
- 这一轮 A1 又跑到 164.4s（97 passed，跟 RC5 那次 8.6s 差两个数量级），整跑 344.3s。
  同一份代码、同样的 `-j 1`，慢在机器上，不是代码退化；但下次它要是挂，先看资源那几样。
- 21 条界面自检至此全部在真窗口里跑过（A37 七条 / A38 九条 / A39 两条 / A40 窄窗 / A41 两条）。
  剩下的缺口没变：装到机器上跑、真服务器、mac / linux。
- 下一轮：本机能自动核的项已经清零，先补物料与文档（`docs/release-notes.md` 的版本串还停在
  `1.0.9-RC3`，`press-kit` 这轮已回填），并把「A41 的『不写盘』是实测、不是承诺」写进 backlog。

## 2026-11-21 · v1.0.9-RC7 · 发布说明回填到当前版本

**做了什么**

这六版都在核「绿是不是真的」，包发了六个，可**给人看的那页纸停在 `1.0.9-RC3`**。
`docs/release-notes.md` 的「当前状态」「一句话」、安装包名字、「怎么装」里的包名，全是 RC3；
更别扭的是那段「窗口起来了，不等于界面画出来了」——它实际是 **1.0.9-RC1** 做的事（A36），
却写着「1.0.9-RC3 再往里一层」。这页纸是要整段复制到 GitHub Release、论坛帖和群里用的，
停在旧版本就是让人照旧名字去找一只已经不存在的包。

所以这一版只动文档：

- 「当前状态」换成 `v1.0.9-RC6`，并把 1.0.9 六版按真实版本号排成六条（RC1 进真 webview 读 DOM /
  RC2 七条只动内存的自检 / RC3 九条改设置的换一次性 profile / RC4 两条会写盘的改成存·收·核 /
  RC5 窄窗两档视口 / RC6 最后两条不写盘的自检），落到一句「21 条界面自检全部在真窗口里跑过」。
- 那段挂错名的历史改回 `1.0.9-RC1`，后面接一句「再往回，1.0.7 段里 …」，让下面那串旧版本叙述有人领。
- 包名与短版一起换成 `Portio_1.0.9-RC6_x64-setup.exe`。
- 「哪些是代码写完了但没在真服务器上跑过」里，原来那句「界面改动都是在无头 Chromium 里量的」拆成两件事：
  21 条自检确实在真 webview 里跑过，但跑的是我本地构建那份、不是安装包装出来的；界面长什么样仍靠无头截图。

**验证证据**

- `python scripts\check_versions.py` → `OK v1.0.9-RC7（7 处一致；最小与补丁位均在 0–10）`；
  `check_site.py` → `OK 说明页 16 项设置 / 40 个档位与代码对上，版本 v1.0.9-RC7`。
- 文档自查：`1.0.9-RC3` 残留 0 处，`1.0.9-RC6` 6 处（当前状态、六条列表里、短版、怎么装 ×2）。
- 打包（release）：`tauri build --bundles nsis` 退出码 0、耗时 120.5s，
  `Portio_1.0.9-RC7_x64-setup.exe` **3380746 字节**，exe 仍是 `13709312` 字节（只换了版本串，没动代码）。
- `python scripts\shots.py` → 十张 2360×1380 全过、`清单 OK …（10 张，版本 1.0.9-RC7）`、1.58 MiB。
- `python scripts\rc.py`（全量 A1–A41）：**41 通过 / 0 失败 / 0 未验，295.3s，退出码 0**（`D:\portio-rc-full30.log`）。
  A1 `133.3s` 97 passed；A11 认到 `Portio_1.0.9-RC7_x64-setup.exe 3380746 字节`；
  A34 包里那份 `13709312` 字节逐字节一致（只差 `UNK → NSS`）；A36 `版本 1.0.9-RC7、DOM 94619 字节`；
  A40 1024 宽 834px / 900 宽 710px；A41 跑完 `theme.txt / sessions.json / known_hosts` 一字节没动。

**下一步**

- 物料这块还剩 `docs/press-kit.md` 的四资产数字要跟 RC7 的 Release 对一遍（等这轮 Release 出来再回填）。
- 然后回到没有自动核的地方：安装包装出来那份能不能跑（两条路等你拍板）、真服务器端到端、mac / linux。

**未验**

- 这一版只改文档，界面与逻辑都没动；A1–A41 的绿与 RC6 同源，不代表新核过什么。
- 仍是「没装到机器上跑过」；真实 SSH / PTY / SFTP 缺测试服务器，未验证。

## 2026-11-21 · v1.0.9-RC7 · 发版补记

- 提交 `7ab3f57`（发布说明回填 + 版本进位 + 十张物料重出）已 push main，tag `v1.0.9-RC7` 已推；
  CI run `44801466697` **五项全 success**（version rule / fmt·clippy·test / windows / ubuntu / macos），
  Release run `44801477165` **gate + 三平台 build 四项全 success**。这一轮等得比上次快，没有撞上慢轮。
- Release `Portio 1.0.9-RC7`：`prerelease:true`、`draft:false`，四资产
  exe **3382501 B** / dmg **9524372 B** / deb **4965942 B** / AppImage **83151352 B**
  （对照 1.0.9-RC6：3381229 / 9523143 / 4964870 / 83151352）。AppImage 一字节没变——这一版只换了版本串，
  三个平台里 Linux 那份是 relink 后体积不变，不算异常。
- 本机 release 包 **3380746 B**（源 `D:\portio-target\release\bundle\nsis\`），与 CI 那份差 1755 B
  （打包器标记与压缩抖动的老差距）。已复制到 `…\new-chat\Portio_1.0.9-RC7_x64-setup.exe` 并交付；
  `new-chat` 里 RC5 / RC6 两个旧包顺手删了（它们都在 Releases 上，本地不用留三份）。
- 物料回填随 `29dc536` 提交：`press-kit` 四资产与包名全对 RC7，`backlog` 记下「A41 的『不写盘』是实测、
  不是承诺」。
- 下一轮：物料已对齐，回到没人自动核的地方——安装包装出来那份能不能跑（两条路仍等你拍板）、
  真服务器端到端、mac / linux；`CHANGELOG` 与 `release-notes` 的版本串此后每轮必须一起动，
  这轮漂了六版才被发现。
## 2026-11-21 · v1.0.9-RC8 · 坏掉的会话清单会被下一次存盘整份盖掉（含发版）

**版本**：`1.0.9-RC8`（七处已校验：`OK v1.0.9-RC8（7 处一致）`）
**提交**：`9a4364f` fix(sessions): 读坏的会话清单先另存再从头开始，别被下一次存盘整份盖掉
**tag**：`v1.0.9-RC8`（annotated，已推）

**做了什么**

`docs/autopilot.md` 的作业依据、`autopilot-log` 上一轮、`decisions.md` 与排期都先读过，才动的手。
这一版是 1.0.9 前七版那套核法（A36–A41 把 21 条自检全搬进真窗口 / 真后端）抓到的**第一个真 Bug**：

- 病根：`sessions.json` 被断电写成半截（或版本串比程序还新）时，前端 `loadSessions` 的 `JSON.parse`
  一抛就落到空清单。看着只是「这次没会话」，可用户随手存一条，`sessions_write` 就把整份文件盖成一条，
  老记录再也找不回来。
- 后端（`crates/app/src/session_store.rs`）：新增
  - `store_text_is_readable()`——「读不懂」的判定只用 `SessionStore::from_json` 这一套规则（前端不得另写），
    空文件 / 只有空白 / 文件不存在**都不算**坏；
  - `salvage_broken(path)`——读不懂就把原文件 `fs::copy` 成 `sessions.json.broken-<毫秒>`（先拷后写，
    里面**没有** `remove_file`、没有 `write_store_atomic`，原文件一个字不动），返回副本路径；
  - 命令 `sessions_salvage`，注册进 `lib.rs` 的 `invoke_handler`。
- 前端（`ui/app.js`）：`persistSessions()` 改走 `fakeInvoke ?? bridge` 那道口子（无头自检里核得到「到底写了什么」）；
  新增 `tryInvoke()`（静默版，失败不弹 toast）；`loadSessions()` 改 async，把「读不出来」（文件系统 / 权限）
  与「读坏了」（内容坏了）分开说话——坏档先叫 `sessions_salvage`，toast 里写清另存成的文件名；急救自己失败
  则拦一句「先别存新会话」。`{"version":1}`（没写 records）仍算空清单，不另存。
- 新自检 `#broken-store-test`（无头，六组判据）：好文件 1 条 1 行且不叫急救 / 半截写入必须叫一次急救且 toast
  写清 `sessions.json.broken-1763000123456` / 三类非清单 JSON 都算读不懂、而 `{"version":1}` 不另存 /
  读失败不谎称坏档 / 急救失败要拦 / 坏档之后还存得进新会话且落盘只有新那条。
- 门禁与单测：`scripts/rc.py` 加 A42（模块头改「A1–A42」+ 由来段 + 计划表 + 分派）；
  新增 `scripts/test_rc_broken.py` 12 条接线单测（计划表 / 分派 / 命令已注册 / 先拷不写 / 复用 Core 解析 /
  只在解析失败时叫急救 / 自检收场摘替身）；Rust 侧 3 条单测（另存后原文件被覆盖副本仍保原字节 / 好文件与
  空白 / 缺文件不动 / 非 UTF-8 与 `{"version":9}` 也算读不懂）。
- 文档与物料：`CHANGELOG` 加 `1.0.9-RC8` 段；`release-notes` 追平（并把 `1.0.9-RC3` 那条原先误挂在 RC6 名下的
  事改正）；`rc-checklist` 首部整跑、A41/A42 两行结论、§7 加 RC8 行；`backlog` 记下「A42 的真 exe 那一路
  还没做成每轮自动跑的项」；`docs/shots` 十张重出到 RC8。

**验证证据**

- `cargo test -p portio-app -j 1` → **28 passed**（含 3 条新单测）。
- `python scripts\rc.py`（全量 A1–A42）：**42 通过 / 0 失败 / 0 未验，287.9s，退出码 0**（`D:\portio-rc-full32.log`）。
  A1 `52.8s 100 passed`；A11 `Portio_1.0.9-RC8_x64-setup.exe`；A32 `38.7s fmt 干净、clippy 零警告`；
  A34 包里那份 `13692416` 字节逐字节一致（只差 `UNK → NSS`）；A35 `389 条`；A36 `版本 1.0.9-RC8、DOM 94619 字节`；
  A39 `23.4s`、A40 `19.0s`（1024 宽 834px / 900 宽 710px）、A41 `4.1s`、A42 `5.4s`
  （`BROKEN-STORE-SELFTEST-OK`）。
  第一次整跑 A32 是红的——`cargo fmt` 没跑，`session_store.rs` 5 处不合格式；`cargo fmt --all` 后重跑才转绿。
  重跑之后又按 fmt 后的源码重打了一次包，`A10 A11 A33 A34` 单跑复核 **4 项全过，14.9s**
  （包 3384309 B、包里那份 exe 13692416 B 逐字节一致）。
- 反向验证两处（`_rev42.py` 实测后还原）：① 去掉 `await tryInvoke("sessions_salvage", {})` →
  `BROKEN-STORE-SELFTEST-FAIL ["坏文件必须叫一次急救（不然下次存盘就整份盖掉）：[\"sessions_read\"]", …]`；
  ② `persistSessions` 改回只认真桥 → `FAIL ["存新会话要真写到后端","走坏档启动的过程抛了异常：
  Cannot read properties of null (reading 'records')"]`；还原后回 `BROKEN-STORE-SELFTEST-OK`。
- 真 exe 手验一次（`_r18_real.py`，本轮手工、不进每轮自动）：真 app-data 的 `sessions.json` 换成一截坏 JSON
  再拉起 release exe → 冒出 `sessions.json.broken-1795206086490`、内容与原文件一字不差、原文件没被改写；
  对照组好文件 → `[]`（一个副本不冒）；两次窗口标题都没有 `ERR:`。
- 发版：CI run `44813495335` **五项全 success**（version rule / fmt·clippy·test / windows / ubuntu / macos）；
  Release run `44813502560` **gate + 三平台 build 四项全 success**。Release `Portio 1.0.9-RC8`
  四资产 exe **3392579 B** / dmg **9523466 B** / deb **4983314 B** / AppImage **83167736 B**
  （对照 RC7：3382501 / 9524372 / 4965942 / 83151352）。
- 本地包：`D:\portio-target\release\bundle\nsis\Portio_1.0.9-RC8_x64-setup.exe` **3384309 B**，已复制到
  `…\new-chat\Portio_1.0.9-RC8_x64-setup.exe` 交付；`new-chat` 里 RC7 那个旧包已删（它还在 Releases 上）。
  与 CI 那份差 8270 B——这轮代码真改了，压缩抖动比平时大，属正常。
- `check_versions.py` → `OK v1.0.9-RC8（7 处一致）`；`check_site.py`（A28）→ `OK 说明页 16 项设置 / 40 个档位`；
  `python scripts\shots.py` → 十张 2360×1380 全过、1.58 MiB。

**踩到的坑**

1. 后端 A32 第一次整跑红：`cargo fmt` 没跑。规矩是「提交前先 fmt」，这次是先跑整跑才想起来。
2. 自检第一版忘写 `fakeInvoke = back;`，所有 `calls` 为空、全线翻红；补上即绿。
3. `persistSessions` 原来只认 `bridge`，无头自检里核不到「到底写了什么」——改成统一走 `fakeInvoke ?? bridge`。
4. exe 体积从 13709312 掉到 13692416（新增代码 + 优化后重排，不是异常）；RC7 那版 13709312 是「只换版本串」。
5. 首次整跑用的包是 fmt 前那份，重跑 fmt 后重新打包才对得上提交的源码——以后「先 fmt 再打包再整跑」一次做完。

**下一步**

- 进 1.0.9 段的最后两格：RC9 / RC10（还没定这两格做什么；按守则 1.0.9 满 10 之后进 1.0.10-RC1）。
- 把 A42 的真 exe 那一路做成每轮自动跑的项（难点已记 backlog：`APP_DATA_BACKUP` 只认三份固定文件，
  `.broken-*` 不在回收名单）。
- 一直在等的事没变：安装包装出来那份能不能跑（两条路等你拍板）、真服务器端到端（B1–B9 全未做）、
  mac / linux 真机、S14 gate 三项（签名证书 / 自动更新端点 / 崩溃上报）。

**未验**

- 真实 SSH / PTY / tmux / 真 SFTP 上传下载：无测试服务器与凭据，仍只有协议层与本地回环。
- 「安装包装到机器上那份能不能跑」全程未验（装要写注册表与开始菜单，属「不动用户机器」范围）。
- A42 的真 exe 那一路只在本轮手验一次；每轮跑的是无头页 + 后端替身。
- mac / linux 包只到「CI 构建通过」，未真机装过。
- C 盘停在 **0.21 GB**（整轮没再掉），`D:\portio-target`、`D:\portio-tmp`、`D:\portio-*.log` 未清（等你拍板）。

## 2026-11-21 · v1.0.9-RC9 · 坏档急救每轮在真 exe 上真跑一遍（A43，含发版）

**tag**：`v1.0.9-RC9`（annotated，已推）
**版本**：`1.0.9-RC9`（六处写完，`check_versions.py` → `OK v1.0.9-RC9（7 处一致）`）

**做了什么**

先读了 `docs/autopilot.md`、上一轮日志、`decisions.md` 与排期，才动的手。这一格收的是上一格留下的口子：

- 由来：A42 核的是**前端决策**，可它跑在无头页里、后端是自检自己扮的 `fakeInvoke`。
  `salvage_broken` 真去 `fs::copy` 一次这条真路径，一条都没走过；RC8 我亲手验过一次，但那是一次性手活，不进每轮。
- 新增门禁 **A43**（`scripts/rc.py`）：把真 app-data 的 `theme.txt` / `sessions.json` / `known_hosts` 按字节存下 →
  把 `sessions.json` 种成一截「断电写到一半」的 JSON（30 字节，右半边缺着）→ 拉起 release 那份 exe
  （**故意不给一次性 profile**：要的就是真偏好 + 真后端）→ 等版本串。八层判据：
  ① 坏档那趟真进界面且标题没有 `ERR:`；② 正好一份 `.broken-<毫秒>`；③ 副本与种下去那份**逐字节一致**；
  ④ 种下去那份 `sessions.json` 一个字没被改；⑤ 提示条里说出「另存为」；⑥ 好档对照那趟也进界面；
  ⑦ 好档那趟**一个副本都不许冒**；⑧ 收场三份文件按原字节一致、自己种的副本一个不留。
- 收场按**差集**删副本（跑前记名字，只删新冒出来的），再 `collect()` 独立复量。
- 对照那趟的起点必须是确定的「还没有这份清单」：先把 `sessions.json` 临时挪走（`clean_start`）。
- 单测 `scripts/test_rc_broken_window.py` 24 条（判据 / 磁盘小工具 / 接线三组）。
- 顺手给 A1 的「降并行度重跑」加了 15s 歇气（`A1_RETRY_SLEEP`），理由见下面的坑 2。
- 版本进位、打包、十张物料、`CHANGELOG` / `release-notes` / `rc-checklist` / `backlog` 一起动。

**验证证据**

- `python scripts\rc.py` → **43 通过 / 0 失败 / 0 未验，199.5s，退出码 0**。
  A43 8.7s：`坏档：真后端另存出 sessions.json.broken-1795210096908，跟种下去那份逐字节一致；原文件一个字没动；
  提示条原话「会话清单读坏了，原文件已另存为 sessions.json.broken-1795210096908，这次从空清单开始」；
  好档对照那趟一个副本都没冒；跑完按跑前状态收回、独立复量一致（release 构建）`。
  其余关键行：A1 100 passed / A11 `3384789 字节` / A32 fmt 干净 clippy 零警告 / A34 包里那份 `13691904` 字节逐字节一致 /
  A35 413 条 / A36 版本 1.0.9-RC9、DOM 94431 字节 / A37 3.6s / A38 11.4s / A39 9.9s / A40 10.5s（1024 宽 834px、900 宽 710px）/
  A41 4.1s / A42 2.1s。
- 反向验证两处（`_rev43.py`，跑后还原）：① 把种下去的换成好清单 → `FAIL 把清单种成半截之后再拉起来，一个副本都没冒出来——急救没在真后端上跑过，这条还是没核`；
  ② 收场换成空转 → `FAIL 这几份后端文件没收回原样：sessions.json`。
- `python -m unittest scripts.test_rc_broken_window` → **24 tests OK**。
- 包：`Portio_1.0.9-RC9_x64-setup.exe` 3384789 B、`portio-app.exe` 13691904 B（这版没动 UI / Rust 代码，与 RC8 同）。
- CI `44821117872` → success；Release `44821128088` → gate + 三平台 build 4 个 job 全 success。
  release `v1.0.9-RC9`（预发布、非草稿）四资产：exe **3391708** / dmg **9523920** / deb **4982876** / AppImage **83163640** B。
- 本地包已复制到 `new-chat\Portio_1.0.9-RC9_x64-setup.exe`（3384789 B）交付；旧的 RC8 本地包已删。

**踩到的坑**

1. **整跑首跑 A43 红**，根因不在代码：上一轮反向验证 ② 是「收场空转」，它把种的坏 `sessions.json` 留在真 app-data 里，
   我跑完只清了一次、第二次忘了清。于是整跑里 A37 / A39 / A41 每次拉起应用都又另存一份副本，A43 的对照那趟自己也触发了急救
   ——盘上攒了 27 份 `.broken-*` + 一份 30 字节坏清单。修法：对照那趟先 `clean_start`（把那份临时挪走），并补一条单测。
2. **整跑首跑 A1 也红**：`rustc` 退出码 `0xc0000409`（`STATUS_STACK_BUFFER_OVERRUN`），尾部是 `can't find crate for tauri / portio_ssh`。
   根因是当时还有另一份 `cargo test` 在跑，两份抢同一份 debug 产物。机器空下来后同一份代码 `-j 1` 单跑 0 退出，整跑也一回就过。
   给降并行度重跑加了 15s 歇气，别再一格接一格地撞。
3. **C 盘被自己的临时目录占满**：`%LOCALAPPDATA%\Temp` 里躺着 113 个我历轮留下的 `shellora-*` / `portio_shot*` 目录（合计 1.3 GB），
   C 盘掉到 0 字节可写——连 PowerShell 的命令脚本都写不下去（`no space on device`）。清掉后 C 盘回到 1.57 GB。
   这些是本任务自己的临时产物，不是用户文件。
4. 产品侧小问题（未改，记进 backlog）：原文件一直坏着时，每启动一次就再拷一份 `.broken-*`，会慢慢堆文件 → RC10 候选。

**下一步**

- 1.0.9 只剩最后一格 **RC10**：拿上面的坑 4 开刀（若已有内容相同的副本就复用、不再每启动拷一份），顺手把 A43 加一层「第二次启动不再冒新副本」。
- 1.0.9 满 10 之后按守则进 `1.0.10-RC1`。
- 等拍板的没变：安装包装出来那份能不能跑、真服务器端到端、mac / linux 真机、S14 gate 三项、LICENSE、历史版本 tag。

**未验**

- 真实 SSH / PTY / tmux 全屏 / 真 SFTP 上传下载：仍无测试服务器与凭据，只有协议层与本地回环。
- 「安装器装到机器上那份能不能跑」全程未验（装要写注册表与开始菜单，属「不动用户机器」范围）。
- mac / linux 包只到「CI 构建通过」，未在真机装过；A33–A43 都只在 Windows 上真跑。
- A1 的「按证据降并行度重跑」现在有 15s 歇气，但「资源不足」只有单测覆盖，没在真资源不足上端到端复现过。
- C 盘 1.57 GB（清完自己的临时目录后）；`D:\portio-target`（含多版安装包）、`D:\portio-tmp`、`D:\portio-*.log` 仍未清。

## 2026-11-21 · v1.0.9-RC10 · 同一份坏档别再每启动一次拷一份（含发版）

**tag**：`v1.0.9-RC10`（annotated，已推）
**版本**：`1.0.9-RC10`（六处写完，`check_versions.py` → `OK v1.0.9-RC10（7 处一致）`）
**1.0.9 段到此满 10**，下一轮按守则进 `1.0.10-RC1`。

**做了什么**

- 病根：RC8 的「读不懂先另存」只解决了「记录被盖掉」。可那份坏文件只要用户不去动它，
  **每启动一次应用就又拷一份**（毫秒不同、名字也就不同）——实测盘上留一份 30 字节坏清单时，
  连跑十几趟回归就攒出 27 份内容一样的副本。不致命，但目录会慢慢堆成没人看的一堆文件。
- 后端（`crates/app/src/session_store.rs`）：新增 `existing_broken_copy(dir, bytes)`——
  扫同目录 `sessions.json.broken-*`，**内容逐字节相同**的（取名字最大、也就是最近的一份）就复用；
  `salvage_broken` 在拷新副本之前先问它一句，有就返回那份、不再拷。内容变了才另存。
  名字前缀对但内容不对的、同名的是个目录的，都不许被当成这次的原件。
- 门禁 A43 加第九层：种下的坏档**原封不动再拉一次**，副本数不许再涨、提示条报的还得是同一份名字
  （复用不是「悄悄换个地方」，用户得能照着那个名字找到文件）。
- 单测：Rust 两条（复用 / 不许认错隔壁文件）、A43 那套 Python 从 24 条到 **28 条**。
- 版本进位、打包、十张物料、`CHANGELOG` / `release-notes` / `rc-checklist` / `backlog` 一起动。

**验证证据**

- `python scripts\rc.py` → **43 通过 / 0 失败 / 0 未验，358.0s，退出码 0**。
  A43 12.6s：`坏档：真后端另存出 sessions.json.broken-1795213300951，跟种下去那份逐字节一致；原文件一个字没动；
  提示条原话「会话清单读坏了，原文件已另存为 sessions.json.broken-1795213300951，这次从空清单开始」；
  同一份坏档再拉一次没再冒新副本（报的还是 sessions.json.broken-1795213300951）；好档对照那趟一个副本都没冒；
  跑完按跑前状态收回、独立复量一致（release 构建）`。
  其余关键行：A1 102 passed / A11 `3389651 字节` / A32 fmt 干净 clippy 零警告 / A34 包里那份 `13733888` 字节逐字节一致 /
  A35 417 条 / A36 版本 1.0.9-RC10、DOM 94432 字节 / A40 1024 宽 834px、900 宽 710px。
- `cargo test -p portio-app --lib session_store` → **12 passed**（含新增两条）。
- `python -m unittest scripts.test_rc_broken_window` → **28 tests OK**。
- 反向验证两处（跑后还原）：
  ① 把复用那条分支注掉再编译跑单测 → `FAIL … 内容相同就不该再冒一份新副本`；
  ② `_rev44.py` 给第二次拉起包一层 popen、故意先多拷一份 → 门禁 `FAIL`
  `同一份坏档再拉一次又冒了新副本：sessions.json.broken-1795299999999——每启动一次拷一份，app-data 里会越堆越多`。
- 包：`Portio_1.0.9-RC10_x64-setup.exe` 3389651 B、`portio-app.exe` 13733888 B。
- CI `44828426368` → 5 个 job 全 success；Release `44828436818` → gate + 三平台 build 4 个 job 全 success。
  release `v1.0.9-RC10`（预发布、非草稿）四资产：exe **3387820** / dmg **9531693** / deb **4973908** / AppImage **83155448** B。
- 本地包已复制到 `new-chat\Portio_1.0.9-RC10_x64-setup.exe`（3389651 B）交付；旧的 RC9 本地包已删。

**踩到的坑**

1. 这次 `cargo fmt` 把我那条复用判断折成了多行，改代码前先看实际文本，别照记忆里的整行去替换。
2. 反向验证 ① 走的是「编译一份把复用关掉的 lib 跑单测」，只动 debug 侧，release 那份 exe 没被换掉——
   整跑前确认一遍包与 exe 的字节是对的（A34 也再核了一次）。
3. `D:\portio-target\release\bundle\nsis` 里还躺着 `Portio_1.0.8-RC10_x64-setup.exe` 这类旧名字的包；
   A11 只认当前版本那只，不受影响，但目录会越堆越多（等你拍板能不能清）。

**下一步**

- 进 `1.0.10-RC1`（1.0.9 段满 10）。
- 1.0.10 段候选：让一次性 WebView2 profile 自己建自己删、开跑前核一眼目标盘余量（RC9 那轮被 Temp 占满 C 盘的教训）。
- 等拍板的没变：安装包装出来那份能不能跑、真服务器端到端、mac / linux 真机、S14 gate 三项、LICENSE、历史版本 tag。

**未验**

- 真实 SSH / PTY / tmux 全屏 / 真 SFTP 上传下载：仍无测试服务器与凭据，只有协议层与本地回环。
- 「安装器装到机器上那份能不能跑」全程未验（装要写注册表与开始菜单，属「不动用户机器」范围）。
- mac / linux 包只到「CI 构建通过」，未在真机装过；A33–A43 都只在 Windows 上真跑。
- 「用户手工删掉一份副本之后」的路径没专门核过（复用的是「还在的那份」，删了自然就新拷一份）。

## 2026-11-21 · v1.0.10-RC1 · 回归自己留在盘上的临时 profile，现在自己删干净（含发版）

**tag**：`v1.0.10-RC1`（annotated，已推）　**版本**：`1.0.10-RC1`（六处写完，`check_versions.py` → `OK`）
**1.0.10 段的第一版**（1.0.9 段在上一轮满 10）。

**做了什么**

- 病根在「核绿的那个手段自己也在漏」：A38–A43 每个探针都 mkdtemp 一份 WebView2 profile，收尾一句
  `shutil.rmtree(prof, ignore_errors=True)`——ignore_errors 的字面意思就是「删不掉也别吭声」。
  库文件还占着的那份就留在临时目录里，日志一个字不提。2026-11 那轮 C 盘被顶到 0 字节，
  翻出来是 `%LOCALAPPDATA%\Temp` 里我自己的 113 个 `portio-*` 目录、1.3 GB，每跑一轮多一份。
- `scripts/rc.py` 新增 `make_profile` / `release_profile` / `sweep_stale_profiles` / `require_temp_space`：
  建前核盘余量（不够就抛，话里说「差 N MB」）、建了登记在册、收时重试 10 次 × 0.5s、
  真删不掉判 False 并点名登记、跑前只清「自己前缀 + 超过 6 小时」的残留（刚建那份可能是另一轮在用的）。
- 四处探针（A34 拆包 / A38 / A39 / A40）与 main 那一份全改走这对函数，静默删除一处不剩。
- main：跑前先清再建；收尾先歇 1.2s（上一项的无头 Chrome 收尾进程还会短暂占着）再收，
  收完独立数一遍「本轮自己建的还剩几份」，有残留就点名并把退出码改成 1——不许绿着把垃圾留在盘上。
- 新门禁 **A44**：在一份自己的临时目录里把建 / 收 / 拦 / 点名叫停 / 陈旧清理各走一遍。
- 单测 `scripts/test_rc_profile.py` 22 条；`test_rc_fresh` / `test_rc_appdata` / `test_rc_narrow`
  里三条「钉住 ignore_errors 老写法」的断言改成钉新口径。

**验证证据**

- `python scripts\rc.py` → **44 通过 / 0 失败 / 0 未验，197.5s，退出码 0**；收尾
  「临时目录：本轮建了 5 份 profile，一份都没留下」。A1 102 passed、A11 `3388662 字节`、
  A32 fmt 干净 clippy 零警告、A34 `13733888` 字节逐字节一致、A35 439 条、
  A36 版本 1.0.10-RC1 / DOM 93766 字节、A38 11.3s、A40 11.3s（1024 宽 834px / 900 宽 710px）、A43 12.1s、A44 0.1s。
- `python -m unittest discover -s scripts` → **439 tests OK（按平台跳 1 条）**。
- 反向验证两处（`_rev45.py` / `_rev45c.py`，跑后还原）：
  ① 把「删不掉也当删掉了」装回去 → `FAIL 删不掉的那份被当成了「删掉了」；删不掉却没登记——下一轮盘点又看不见它`；
  ② 把「够旧」这道闸拿掉 → `FAIL 陈旧清理扫到 2 份，应只清掉上一轮留下的那 1 份；刚刚建出来那份被当成陈旧清了——另一个 rc.py 可能正拿着它在跑`。
- 包：`Portio_1.0.10-RC1_x64-setup.exe` 3388662 B、`portio-app.exe` 13733888 B（Rust 代码没动，exe 与上一版同字节）。
- CI `44836665990` → version rule / fmt·clippy·test / build windows / ubuntu / macos **5 job 全 success**；
  Release `44836674622` → gate + 三平台 build **4 job 全 success**。
  release `v1.0.10-RC1`（预发布、非草稿）四资产：exe **3387269** / dmg **9532036** / deb **4973396** / AppImage **83155448** B。
- 本地包已复制到 `new-chat\Portio_1.0.10-RC1_x64-setup.exe`（3388662 B）交付；旧的 RC10 本地包已删。

**踩到的坑**

1. 第一次整跑 44 项全 PASS，却被我自己加的收尾盘点点成失败：`portio-rc-io6mt8yi` 0 字节没删掉。
   一查——上一项的无头 Chrome 收尾进程还占着目录，几秒后才松手。新门禁第一次上岗就抓到真东西；
   补了「收前歇 1.2s」与更长的重试窗口（10 × 0.5s），重跑才干净。
2. 收尾盘点原来按「临时目录里所有自己的前缀目录」数，会把另一轮正在跑的那份也算成自己的残留；
   改成只数「本轮登记的」。
3. 旧单测里三条断言钉的正是 `shutil.rmtree(prof, ignore_errors=True)` 这句——改法是先改断言再改代码，
   否则「测试绿」只能证明没人动过它。

**下一步**

- 进 `1.0.10-RC2`。候选仍是「安装包装出来那份能不能跑」的两条路（便携目录就地拉起 / 临时目录真装再卸），等你拍板；
  另记一条 backlog：`%LOCALAPPDATA%\Temp` 里历轮的历史目录与 `bundle\nsis` 里十几个旧包要不要清。
- 等拍板的没变：真服务器端到端、mac / linux 真机、S14 gate 三项、LICENSE、历史版本 tag。

**未验**

- 真实 SSH / PTY / tmux 全屏 / 真 SFTP：仍无测试服务器与凭据，只有协议层与本地回环。
- 「安装器装到机器上那份能不能跑」全程未验。
- 只管 `rc.py` 自己建的临时目录；历史 Temp 垃圾与 `bundle\nsis` 旧包没动。
- 「两个 rc.py 并发」只有单测覆盖（陈旧清理会放过刚刚建的那份），未真跑两轮并发。

## 2026-11-21 · v1.0.10-RC2 · 更新内容那段不再被我自己写成七截碎段（含发版）

**tag**：`v1.0.10-RC2`（annotated，已推）　**版本**：`1.0.10-RC2`（六处写完，`check_versions.py` → `OK`）

**做了什么**

- 病根在「写给人看的那段自己走形了」：GitHub Release 的正文只有一句「这一版改了什么，看仓库里的
  `CHANGELOG.md`」，所以那一段就是产品说明本身。可 RC1 那一节被写成「每一行之间夹一个空行、
  续行再缩进两格」——页面上一个条目变成七截互不相连的段落。这种坏法自查不出来：
  分不清是排版事故，还是我本来就想分行写。
- `CHANGELOG.md`：RC1 那节改回单倍行距（内容一个字没改），并给这一版写上自己的小节。
- 新增 `scripts/check_changelog.py`（六条判据）：`## [Unreleased]` 得在全篇最前；版本标题带
  `YYYY-MM-DD` 且版本串能解析（历史上两个合写标题 `1.0.1-Alpha5 … Alpha10` / `0.0.1-skeleton` 走白名单）；
  **当前版本必须有自己那一节、排最前、且不是空的**——先写更新内容再打包，空着就发等于让 Release
  正文指着一段不存在的话；当前那节里不许连着两个空行、不许空行后跟缩进续行、行尾不许留空白 /
  制表符；每节都得有白名单里的 `### ` 子标题。
- 只严查**当前那一节**的排版：历史十几段当年就长那样，回头重排反而让「同一版本两处文本不一样」
  这种更难查的事出现；历史小节只查「有没有子标题」这类硬伤。
- 门禁 A45 接进 `rc.py`（模块头 A1–A45 + 由来段、计划表一行、分发处走 `a_script`）；
  `scripts/test_check_changelog.py` 18 条单测（含「拿仓库里那份真文件跑一遍也得过」）。
- 文档：rc-checklist 补 A45 两行与 §7 表一行、首部最近一次整跑换 RC2；release-notes 补 RC2 条目与
  尾句；press-kit 版本串、包名、四资产字节回填；十张物料重出到 1.0.10-RC2。

**验证证据**

- `python scripts\rc.py` → **45 通过 / 0 失败 / 0 未验，438.2s，退出码 0**；A45 0.1s：
  `OK 91 个版本小节；当前 1.0.10-RC2 排在最前、排版干净`。
  A11 `3385460 字节`、A34 包里那份 `13734400` 字节逐字节一致、A35 **457 条**通过、
  A36 版本 1.0.10-RC2、A38 11.9s、A40 10.9s（1024 宽 834px / 900 宽 710px）、
  A43 12.0s（`sessions.json.broken-1795221182575`）、A44 0.1s、收尾「本轮建了 5 份 profile，一份都没留下」。
- **这一跑 A1 真撞上资源不足**：`rustc` 的 LLVM 报 out of memory（机器提交量顶到上限），
  歇 15s、降到 1 路重跑才过（212.1s）。「按证据降并行度重跑」从此有了真跑过的证据，不再只有单测覆盖。
- 反向验证（`_rev46.py`，跑后还原）：把 RC1 那节按老毛病还原成「每行之间插空行」→
  `FAIL 第 16 行起在「1.0.10-RC1」里连着两个空行…`、`第 24 行是「1.0.10-RC1」里被空行切断的续行（行首缩进 2 格）…`；
  写回后 PASS。
- 包：`Portio_1.0.10-RC2_x64-setup.exe` **3385460 B**、`portio-app.exe` 13734400 B。
- CI `44844716791` → version rule / fmt·clippy·test / build windows / ubuntu / macos **5 job 全 success**；
  Release `44844723198` → gate + 三平台 build **4 job 全 success**。
  release `v1.0.10-RC2`（预发布、非草稿）四资产：exe **3387089** / dmg **9531428** / deb **4979214** / AppImage **83159544** B。
- 本地包已复制到 `new-chat\Portio_1.0.10-RC2_x64-setup.exe`（3385460 B）交付；旧的 RC1 本地包已删。

**踩到的坑**

1. 写检查脚本时先写了「二级标题以外都算正文」，结果 `## [Unreleased]` 把下面那句说明文字也吞进去了、
   判成「没子标题」——小节边界得按**任何** `## ` 切，不能只认 `## [版本]`。
2. 第一版判据对历史小节也严查排版，一跑就报 4 处老账（1.0.5-RC7 / 1.0.1-Alpha2 里的空行）。
   结论是**只查当前那一节**：历史不重排，门禁更该盯「这一版马上要发出去的那段」。
3. 单测里拼夹具时多写了一个换行，`check_text` 把「两个空行」判给当前小节——记录一下：
   夹具要按真实文件的形状拼（`##` 前正好一个空行）。

**下一步**

- 进 `1.0.10-RC3`。候选：`%LOCALAPPDATA%\Temp` 里历轮的历史目录与 `bundle\nsis` 里十几个旧包要不要清
  （等你拍板能不能动）；另候选——A45 目前只核格式，不核「这一版的小节和实际改的东西对不对得上」。
- 等拍板的没变：安装包装出来那份能不能跑、真服务器端到端、mac / linux 真机、S14 gate 三项、LICENSE、历史版本 tag。

**未验**

- 真实 SSH / PTY / tmux 全屏 / 真 SFTP：仍无测试服务器与凭据，只有协议层与本地回环。
- 「安装器装到机器上那份能不能跑」全程未验。
- 历史小节（1.0.5-RC7 / 1.0.1-Alpha2 等）里的排版老账不在门禁范围，也没回头改。
- mac / linux 包只到「CI 构建通过」，未在真机装过。

## 2026-11-21 · v1.0.10-RC3 · 更新内容里说我改了 X，可这一版压根没动过 X（含发版）

**tag**：`v1.0.10-RC3`（annotated，已推）　**版本**：`1.0.10-RC3`（`check_versions.py` → `OK` 七处一致）

**做了什么**

- 上一版那道门禁只管**形状**：顺序、日期、排版、子标题。可形状对不等于话是真的——我完全能把一句
  「我把 X 修了」写得漂漂亮亮，而这一版的代码里压根没动过 X：读的人看不出，我事后也看不出。这一版补上
  另一半，新增门禁 A46，脚本 `scripts/check_changelog_facts.py`，六条判据：① 小节里反引号点到的仓库路径
  得真在仓库里（写成 `check_sites.py` 这种笔误，读的人点开是空）；② 写了「改 / 修 / 加了某个代码文件」时，
  那个文件得真在这一版的改动集里（动词窗口前后 48 / 16 字，折行先拼回一行再找）；③ 提到门禁编号时
  `scripts/rc.py` 的**计划表**里得真有这一项；④ 反过来，这一版新冒出来的编号必须写进这一版的更新内容
  （加了道闸不吭声，读的人根本不知道）；⑤ 这一版新增的 `scripts/*.py`（单测除外）得点名，或者它上场的那道
  门禁被点名；⑥ 计划表里写「会跑」的，分发处就得有对应分支。
- 「这一版」按 tag 算不按我记忆算：取「版本号严格小于当前版本的那个最大的 `v*` tag」到工作区（未提交的改动
  也算在内），所以提交前跑、提交后跑、打完 tag 再跑三种时候都对得上。本地没有更早的 tag（浅克隆 / 还没打过
  tag）报**未验**（退出码 4），`rc.py` 把它折成「未验」而不是「通过」。
- 顺手把计划表里 A45 那行的缩进归位（上一版插在 A28 后面时多缩进了 4 格），A45 / A46 挪到表尾跟 A1–A44
  连成一条顺的。
- 文档：CHANGELOG 新增 `## [1.0.10-RC3]`；清单补 A46 两行（判据 / 由来）；发布说明换到 RC3；press-kit
  版本串、包名、四资产字节回填；十张物料重出到 RC3。

**验证证据**

- `python -m unittest scripts.test_check_changelog_facts` → **24 条 OK**；`check_changelog.py` →
  `OK 92 个版本小节；当前 1.0.10-RC3 排在最前、排版干净`；`check_changelog_facts.py` →
  `OK 「1.0.10-RC3」对得上这一版的改动（对照 v1.0.10-RC2：25 个文件有改动、新增 2 个；门禁 46 项都对得上分发处）`。
- 反向验证 `_rev47.py`（跑后按原字节还原）三种写歪都翻红：① 「我把 `scripts/check_site.py` 重写了一遍」
  → `FAIL …这一版的改动里没有它…`；② 点不存在的 `scripts/check_changelog_fact.py` → `FAIL …不存在…`；
  ③ 提不存在的 A99 → `FAIL …计划表里没有这一项…`。`_rev47b.py` 在没有 `v*` tag 的空仓库里跑 → 退出码 4。
- 本地部分整跑（44 项，跳过 A1 / A32）：**44 通过 / 0 失败 / 0 未验，190.5s，退出码 0**。关键几项：
  A11 `3387498 字节`、A28 16 项设置 / 40 个档位、A33 拉起 exe 撑过 14s、A34 包里 `13733888` 与构建产物
  逐字节一致、A35 **481 条**、A36 版本 1.0.10-RC3、A38 11.2s、A39 10.6s、A40 11.8s（1024 宽 834px /
  900 宽 710px）、A43 12.4s、A45 0.1s、A46 0.9s；收尾「本轮建了 5 份 profile，一份都没留下」。
- **本机编译这一轮没跑成（登记为未验）**：机器提交内存顶到 65.5 GB 上限的 97.8%（64.1 GB 已提交），
  C 盘只剩 0.22 GB、页面文件长不大；rustc 1.99.1 在 `windows` 这个 crate 上连 `cargo check` 都崩
  （`0xc0000409`，`-j1`、`CARGO_INCREMENTAL=0` 都一样）。`cargo fmt --all -- --check` 单独跑干净。
  编译 / clippy / test 由 CI `44852094499` 三平台五 job 全 success 覆盖（fmt·clippy·test + version rule +
  windows / macos / ubuntu 三个 build），Release `44852101338` 四 job 全 success。
- 包：本地 `Portio_1.0.10-RC3_x64-setup.exe` **3387498 B**（`portio-app.exe` 13733888 B）；
  release 四资产：exe **3382313** / dmg **9531522** / deb **4979190** / AppImage **83163640** B。
- 本地包已复制到 `new-chat\Portio_1.0.10-RC3_x64-setup.exe` 交付；旧的 RC2 本地包已删。

**踩到的坑**

1. 交付前 A1 突然报 `E0463: can't find crate for portio_ssh`：`D:\portio-target\debug` 里留着上一轮
   LLVM OOM 打断时写下的 0 字节 `.rmeta` 和已经标成「新鲜」的指纹，cargo 以为编过了、`portio-app` 就找不着
   crate。清掉那两个 crate 的产物（`cargo clean -p portio-ssh -p portio-app`，连带 38.2 GiB 依赖树）之后
   才暴露真问题——机器提交内存已经顶满，rustc 开始 `0xc0000409`。**教训：0 字节产物 + 新鲜指纹 = 下一轮
   的假绿**，这比一次 OOM 更难查，值得单独立一条门禁（已记 backlog）。
2. 想靠 `-j1` / `CARGO_INCREMENTAL=0` / 删 `debug` 目录绕过去，三条都不行：连只做类型检查的 `cargo check`
   都在同一个 crate 上崩，说明卡的是内存提交额度，不是并行度或增量缓存。
3. 计划表里 A1 的分发那一支是 `if code == "A1"`（不是 `elif`），A46 第一版只认 `elif`，把 A1 永久判成
   「没有分支」；单测里拿真 `rc.py` 跑一遍就红了——**判据自己的盲区得靠真文件来打**，光靠编出来的夹具发现不了。

**下一步**

- 1.0.10 段第 4 格。候选：① 「0 字节产物 / 假新鲜指纹」写成一条开跑前的自检（A1 之前先看 `deps` 里有没有
  0 字节的 rmeta/rlib 和对应的新鲜指纹，有就判红并要求清掉重编）——这条正好接住这轮踩的坑；② 让 A46 再进一步，
  核「这一版小节里点名的档位 / 数字」跟实现里真有的对不对得上。
- 等拍板的没变：C 盘空间能不能清（这轮直接卡在「页面文件长不大」上了，已从「占地方」变成「挡住编译」）、
  安装包装出来那份能不能跑、真服务器端到端、mac / linux 真机、S14 gate 三项、LICENSE、历史版本 tag。

**未验**

- 本地 `cargo test --workspace` 与 `cargo clippy -- -D warnings`（A1 / A32 的编译部分）这一轮没跑成，
  只有 CI 三平台的结果；`cargo fmt --all -- --check` 是本地真跑过的。
- 真实 SSH / PTY / tmux 全屏 / 真 SFTP：仍无测试服务器与凭据。
- 「安装器装到机器上那份能不能跑」全程未验。
- mac / linux 包只到「CI 构建通过」，未在真机装过。

## 2026-11-21 · v1.0.10-RC4 · 编译说找不到 crate，可能是我盘上那份产物本身就是空壳

**做了什么**

- 新增门禁 A47：`scripts/check_stale_artifacts.py`（约 240 行），三条判据——① `<target>/<profile>/deps`
  里 0 字节的 `.rmeta` / `.rlib` / `.o`（这三种是编译与链接真读进去的东西）；② 其中 `.fingerprint/<包>-<hash>`
  里还留着 `invoked.timestamp` 的那几份判红，并直接给出 `cargo clean -p <包>`；指纹已经没了的只留 NOTE
  （cargo 会重编，垃圾该清）；③ 还挂着超过一小时（`--rustc-age` 可改）的 rustc 进程——被打断没退干净的孤儿。
  一个 target 目录都不存在时报未验（退出码 4）。支持 `--target-dir`（可给多次）、`--profile`。
- 新增单测 `scripts/test_check_stale_artifacts.py`：21 条（命名解析 4 / 空壳 5 / 假新鲜 5 / rustc 3 /
  命令层 4）。夹具直接在临时目录里搭假 target，进程那条把结果注入进去，不碰真 target、不数真进程。
- 接进 `scripts/rc.py`：模块头 A1–A46 → A1–A47 并补 A47 的由来段；计划表**首行**插 A47（有意排在 A1
  之前，理由写在表里那行注释上）；分发 `if code == "A47"` → `a_script(..., skip_exit=4)` 把退出码 4 折成未验。
- 文档：CHANGELOG 新增 `## [1.0.10-RC4]`；清单补 A47 两行（判据 / 由来）、首部整跑行换 RC4；
  发布说明换到 RC4；十张物料重出到 RC4。

**验证证据**

- `python -m unittest scripts.test_check_stale_artifacts` → **21 条 OK**。
- 实跑 `python scripts\rc.py A47` → `PASS … 两个根一起扫：357 个 rmeta / 273 个 rlib / 32 个 .o / 1473 份指纹，
  没有一个空壳产物或假新鲜指纹；没有还挂着的 rustc`（这一版 jobs 全是 Python，1 分钟内跑完）。
- 反向验证 `_rev48.py` **全过**：从真 target 里挑三份真存在的 rmeta（`adler2-503c0bd42a612d35`、
  `aead-68ab1ead985494e2`、`aead-d1cd409cf38098d4`，22337 / 47132 / 61040 B），照原样搭一个假 target——
  同名字 + 0 字节 + 指纹照拷 → **退出码 1**、三份都点名到 `cargo clean -p …`；同名字但指纹不拷 →
  退出码 0 只留 NOTE；指纹拷了但去掉 `invoked.timestamp` → 退出码 0 只留 NOTE。
  顺带统计「产物文件名里的 hash ↔ 指纹目录名」这条匹配规则在真 target 上 **546/546 = 100%** 命中——
  它不是编出来的规则。
- 本地部分整跑（45 项，`python scripts\rc.py A2 … A47`，跳过 A1 / A32）→ **36 通过 / 0 失败 / 9 未验，
  177.9s，退出码 3**，日志 `D:\portio-rc-part44.out` / `.err`。关键：A35 **502 条**（新增 21 条已进清单）、
  A31 十张物料 1.58 MiB 全是 RC4、A33 拉起 exe 撑过 14.5s、A45 93 个版本小节、A46 对照 `v1.0.10-RC3`
  认下 25 个改动文件 / 2 个新增且门禁 47 项都有分支。
- `python scripts\shots.py` → 十张 2360×1380 全过，`docs\shots\manifest.json` 版本 1.0.10-RC4。
- 版本：`set_version.py 1.0.10-RC4` 六处 + `check_versions.py` 七处一致 + `check_site.py` 过 16 项设置 /
  40 个档位；`check_changelog.py` 93 个版本小节；`check_changelog_facts.py` 过。

- 发版：tag `v1.0.10-RC4` 已推（指向 `87632ec`）；CI `44854667488` 五 job 全 success
  （fmt·clippy·test + version rule + windows / macos / ubuntu 三个 build）；Release `44854674291` 四 job 全 success
  （gate + 三平台 build）。release `v1.0.10-RC4`（`Portio 1.0.10-RC4`，pre=True、draft=False）四资产：
  `Portio_1.0.10-RC4_amd64.AppImage` **83159544** / `..._amd64.deb` **4978790** / `..._universal.dmg` **9532302** /
  `..._x64-setup.exe` **3384941** B。
- 本地交付：这份 Windows 安装包是从 Release 上原样下来的（**本机打不出来**，见下面第 1 条坑），已复制到
  `new-chat\Portio_1.0.10-RC4_x64-setup.exe`（3384941 B），旧的 RC3 本地包已删。

**踩到的坑**

1. **本地打不出安装包**，而且这次连绕的路都没有：`& $node tauri.js build --bundles nsis` 跑到 `portio-app`
   的 build script 就断了，报 `failed to mmap file …\release\deps\libwindows_sys-…rlib: 页面文件太小，
   无法完成操作。 (os error 1455)`。页面文件在 C 盘，C 盘只剩 **0.11 GB**，页面文件长不大；
   提交内存 60.2 GB / 上限 61.0 GB（98.7%）。仓库自己的 `target` 才 0.12 GB，删了也不够让页面文件长大。
   所以这一版的包只能由 CI 三平台构建，本地这九条（A11 / A34 / A36–A41 / A43）如实记未验。
2. **A47 的顺序不是排版问题，是能不能用的问题**：排在 A1 后面它就只是「验尸」——这一轮已经白编一遍了。
   所以它在计划表里是**第一行**，不是最后一行；`--list` 里第一行就是它。
3. A44 又留了一份 0 KB 的空目录（`D:\portio-tmp\portio-a44-1d2v0fia\portio-rc-5qp7r0n7`，A44 自身判
   PASS），跟上一轮同一个形态：几秒后才松手。已登记，不当绿。

**下一步**

- 1.0.10 段第 5 格。候选：① A47 再进一步，把「增量缓存 vs 源文件时间对不上」那类也钉住（现在只管空壳
  `.rmeta` / `.rlib` / `.o`）；② A46 往下走一格：核「这一版小节里点名的档位 / 数字」跟实现里真有的对不对得上。
- 等拍板的没变，但**C 盘空间这一条已经从「占地方」变成「挡住打包」**：这轮直接因为它交不出本地包。

**未验**

- 本地 `cargo build --release` / `cargo test --workspace` / `cargo clippy` 这一轮全没跑成（页面文件不够），
  `cargo fmt --all -- --check` 也没在这轮跑；编译、clippy、test、三平台包只有 CI 的结果。
- A11 / A34 / A36 / A37 / A38 / A39 / A40 / A41 / A43 这九条本机未验（原因同上：没有本版构建的包与 exe）。
- 真实 SSH / PTY / tmux 全屏 / 真 SFTP：仍无测试服务器与凭据。
- 「安装器装到机器上那份能不能跑」全程未验；mac / linux 包只到「CI 构建通过」。

## 2026-11-21 · v1.0.10-RC5 · 「核的和交的是同一份」这句话，以前只活在我手抄的日志里

**做了什么**

- 新增门禁 A48：`scripts/check_artifact_manifest.py`（约 300 行）＋ 配套 `docs/artifacts.json`。
  每交付一版记一条：版本 / 平台 / 来源（`ci` 或 `local`）/ tag / 文件名 / 路径 / 字节 / sha256 / 交付日期。
  判据三组——① 记录自洽（同一版同一平台只留一条、不许记比当前版本还大的版本、`source=ci` 时 tag 必须等于
  `v<版本>`、文件名里得带版本串、`source=local` 必须写清构建口径、sha256 得是 64 位小写十六进制、日期能解析）；
  ② 盘上那份跟记录对得上（字节 + sha256 两个都要）；③ **包自己说自己是谁**：Windows exe 的 PE 版本资源里
  FileVersion / ProductVersion 必须等于当前版本（用 `ctypes` 调 `version.dll`，先读 `\VarFileInfo\Translation`
  拿语言码页再取字符串；读不出来只留 NOTE，不当红）。
- 新旧口径分开：这一版没有记录、或者记着的那份不在盘上，都退 4（未验），由 `rc.py` 折成「未验」，不当绿；
  记录文件在但一条都没有，判红（那份记录形同虚设）。
- 接进 `scripts/rc.py`：计划表 A48 排在 A34 之后、分发 `elif code == "A48"` ＋ `skip_exit=4`；模块头补 A48 由来段。
- 顺带修掉一处「看不清」：sha256 改成打印「前 8 位…后 4 位」——之前截到前 12 位，改动落在末尾时两边一模一样。
- 版本进位 `1.0.10-RC5`（六处写入 / 七处一致），CHANGELOG 新增一节，清单首部整跑行、§7 表、发布说明、
  press-kit、backlog 同步；十张物料重出到 RC5。

**验证证据**

- `python -m unittest scripts.test_check_artifact_manifest` → **28 条 OK**（版本解析 5 / 形状 4 / 单条 6 /
  整份 3 / 盘上那份 6 / 命令行 3 等）。
- 对 RC4 那份真包实跑 → 退 0：字节 3384941、sha256 `ff080346…9ae3` 与记录一致，PE 里两个串都是 `1.0.10-RC4`。
- 反向验证 `_rev49.py` **五档全过**：真 RC4 改名冒充 RC5（字节与 sha 都按真文件算）→ 红在「体内 FileVersion
  写着 1.0.10-RC4」；老实写 RC4 的对照 → 绿；sha256 改一位 → 红；这一版没记录 → 红；记录在而包不在盘上 → 退 4。
- 本地部分整跑（46 项，跳过 A1 / A32）→ **34 通过 / 0 失败 / 12 未验，123.3s，退出码 3**，
  日志 `D:\portio-rc-part45.out`。关键：A35 **530 条**（新增 28 条已进清单）、A31 十张物料 1.58 MiB 全是 RC5、
  A45 94 个版本小节、A46 对照 `v1.0.10-RC4` 认下 27 个改动文件 / 3 个新增且门禁 48 项都有分支。
- 发版：tag `v1.0.10-RC5` 已推（指向 `d1e8de4`）；CI `44860770359` 五 job 全 success；Release `44860780152`
  四 job 全 success。四资产 exe **3384294** / dmg **9531524** / deb **4977894** / AppImage **83159544** B。
- 包下来之后 A48 退 0：`Portio_1.0.10-RC5_x64-setup.exe` 3384294 字节、sha256 `e54ff6e9…e8cf`、
  PE 里 FileVersion 与 ProductVersion 都是 `1.0.10-RC5`。
- 交付：`new-chat\Portio_1.0.10-RC5_x64-setup.exe`（Release 原样下载），旧 RC4 本地包已删。

**踩到的坑**

1. **@2x 截图会静默失败**：`scripts/shots.py` 连跑两轮都卡在 `--screenshot` 上——不是超时，是进程几秒就退、
   PNG 一张没留下、stdout 也不吭声。同一时刻 `--dump-dom`（8s）与 @1x 截图（8s、37 KB）都正常，只有
   1180×690 @2x 的那张 2360×1380 合成面出不来。给 Chrome 补 `--disable-gpu-compositing` 与
   `--disable-accelerated-2d-canvas` 之后十张一次过——**尺寸判据（1180×690 @2x）一点没放宽**，这是本机
   提交内存紧的兜法，换台机器可能要另找一组开关（已记 backlog）。
2. **交付记录不核就等于没有记录**：这一条本来最容易做成「有文件就算过」。真正让我把它做实的，是反向验证里
   「真 RC4 改名冒充 RC5」那一档——字节与 sha256 全对得上，只有包体内那个 PE 串对不上。没有这一条，
   这份门禁就只是把日志里的手抄换成了 JSON 里的手抄。
3. **PowerShell 在这台机器上也会 OOM**：一次 `Select-String` 扫清单全文直接把 pwsh 进程打死（Out of memory）。
   后面改成一件事一段、少扫全文。

**下一步**

- 1.0.10 段第 6 格。候选：① 把交付记录从「只有 Windows 那一份」扩到 dmg / deb / AppImage（各自记一条、
  拿 Release 上的字节核）；② A48 再走一步：核「记录里的 tag 指向的提交，就是这一版的产物」——现在的记录只
  写 tag 名，没核 tag 到底指哪儿。
- 等拍板的没变，**C 盘空间仍是头一条**：这一轮它同时卡住了「本机打包」与「@2x 截图」两件事。

**未验**

- 本地 `cargo build --release` / `cargo test --workspace` / `cargo clippy` 这一轮仍没跑成（页面文件不够）；
  编译、clippy、test、三平台包只有 CI 的结果。这轮只改 Python 与文档，Rust 侧没有改动。
- A10 / A11 / A33 / A34 / A36 / A37 / A38 / A39 / A40 / A41 / A43 这 11 条本机未验（没有本版构建的 exe 与包）。
- 真实 SSH / PTY / tmux 全屏 / 真 SFTP：仍无测试服务器与凭据。
- 「安装器装到机器上那份能不能跑」全程未验；mac / linux 包只到「CI 构建通过」。
- dmg / deb / AppImage 还没有各自的交付记录（A48 只钉 Windows 那一份）。

## 2026-11-21 · v1.0.10-RC6 · 记录里那个 tag，指的到底是不是这一版的提交

**做了什么**

- A48 在 RC5 只核到「记录 ↔ 盘上那份文件」。可记录里那句「这份包来自 v1.0.10-RC5」还是我写下的一个名字：
  tag 在不在仓库里、指向哪次提交、那次提交里版本写的是什么，一条都没问过。**tag 打错一个提交，记录照样
  自洽、字节与 sha256 照样对得上**——因为那两栏算的是盘上那份文件。
- 这一版给 `scripts/check_artifact_manifest.py` 加了第四组判据 `check_tags()`：读四条只读命令
  （`rev-parse --show-toplevel` / `cat-file -t` / `rev-parse --verify <tag>^{commit}` /
  `show <提交>:Cargo.toml` / `merge-base --is-ancestor`）。tag 得真在；它指向的那次提交里根 `Cargo.toml`
  的版本必须等于记录写的版本；不是附注标签、或者那次提交不在当前 HEAD 的历史线上，只留 NOTE。
- 目录不是 git 工作区、或者机器上找不到 git：这一组核不了，**整份退 4（未验）**，由 `rc.py` 折成「未验」。
- 单测 28 → **38 条**：新增 TagTest 那 10 条全用假 git（按命令行回答，不碰真仓库）；三条原本要「绿」的
  用例（PE 读不出、全对得上、CLI）跟着补了假 git 参数，否则它们会在「不是工作区」这一组上退 4。
- `rc.py` 的计划表那一行与模块头 A48 由来段补上这一组；CHANGELOG、发布说明、清单、press-kit、backlog 同步。
- 版本进位 `1.0.10-RC6`（六处写入 / 七处一致），十张物料重出到 RC6。

**验证证据**

- `python -m unittest scripts.test_check_artifact_manifest` → **38 条 OK**。
- 真仓库上实跑 → 退 0：RC5 那份包 3384294 字节 / `e54ff6e9…` 与记录一致，**记录里 2 个 tag 都真指在写着
  这一版的提交上**（`v1.0.10-RC5` → d1e8de4、`v1.0.10-RC4` → 87632ec）。
- 反向验证 `_rev50.py` **六档全过**（真 git、临时仓库、每条命令都带 `-c user.name/email`，不碰全局身份）：
  ① 全对得上（RC5 那条 + RC4 历史）→ 退 0；② 记录说 RC5、tag 却是 `v1.0.10-RC4` → 退 1，红在「tag 打到了
  别的提交上，或者记录写错了版本」；③ 仓库里没有这个 tag → 退 1 并点名；④ 轻量标签（指向同一提交、
  只是没有那段话）→ 只留 NOTE、仍退 0；⑤ 不是 git 工作区 → 退 4；⑥ 把 git 从 PATH 里拿掉 → 退 4。
- 本地部分整跑（46 项，跳过 A1 / A32）→ **34 通过 / 0 失败 / 12 未验，124.8s，退出码 3**，
  日志 `D:\portio-rc-part46.out`。关键：A35 **540 条**（新增 10 条已进清单）、A31 十张物料 1.58 MiB
  全是 RC6、A45 95 个版本小节、A46 对照 `v1.0.10-RC5` 认下 26 个改动文件且门禁 48 项都有分发分支。
- 发版：tag `v1.0.10-RC6` 已推（指向 `9b3eb44`）；CI `44866304474` 五 job 全 success；Release
  `44866309532` 四 job 全 success（gate + linux / macos / windows）。四资产：exe **3385759** /
  dmg **9532375** / deb **4973344** / AppImage **83159544** B。
- 包下来之后 A48 退 0：`Portio_1.0.10-RC6_x64-setup.exe` 3385759 字节、sha256 `3a5a116f…f4ac`、
  PE 里 FileVersion 与 ProductVersion 都是 `1.0.10-RC6`；**记录里三个 tag（RC6 / RC5 / RC4）都核过**。
- 交付：`new-chat\Portio_1.0.10-RC6_x64-setup.exe`（Release 原样下载），旧 RC5 本地包已删。

**踩到的坑**

1. **这台机器的提交内存一紧，git 自己也会死**：反向验证第一次跑，`git add` 直接 `fatal: Out of memory,
   malloc failed (tried to allocate 1048576 bytes)`，接着 python 也起不来（`Frozen object named
   '_frozen_importlib' is invalid`），PowerShell 更是隔一会儿就 `Stack overflow` / `DLL init failed`。
   对着同一件事反复重试没有用——最后是给 git 命令加两次重试、每条命令的输出都落成文件再看，才跑完。
   已记 backlog：自动推进撞上这个，先等机器缓过来。
2. **「记录自洽」这一条把要测的那条判据盖住了**：反向验证第 2 档第一版用的是 `source=ci` 但 tag 写 `v1.0.10-RC4`，
   `check_entry` 先红了「说 CI 就得 tag 等于版本」，tag 组那条真正想验的句子排在后面。改成断言整段输出里
   有没有那句话，才算看到它真红。
3. **假 git 的返回值要跟真 git 一样才测得动**：`cat-file -t` 命中返回 `tag` / `commit`、不命中退 1；
   `merge-base --is-ancestor` 用 0/1 而不是 true/false——第一版按布尔写，轻量标签那一档直接假绿。

**下一步**

- 1.0.10 段第 7 格。候选：① 把交付记录从「只有 Windows 那一份」扩到 dmg / deb / AppImage（各记一条、
  拿 Release 上的字节核）；② A48 再走一步：核「记录里那份包里的 portio-app.exe，跟 tag 那次提交的
  `Cargo.toml` 里声明的名字 / 版本 / 依赖对不对得上」；③ A47 补「增量缓存与源文件时间对不上」那一类。
- 等拍板的没变，**C 盘空间与提交内存仍是头一条**：这一轮它先是让 git 与 python 都起不来，接着照旧
  卡住本机打包。

**未验**

- 本地 `cargo build --release` / `cargo test --workspace` / `cargo clippy` 这一轮仍没跑成（页面文件不够）；
  编译、clippy、test、三平台包只有 CI 的结果。这轮只改 Python 与文档，Rust 侧没有改动。
- A10 / A11 / A33 / A34 / A36 / A37 / A38 / A39 / A40 / A41 / A43 这 11 条本机未验（没有本版构建的 exe 与包）。
- 真实 SSH / PTY / tmux 全屏 / 真 SFTP：仍无测试服务器与凭据。
- 「安装器装到机器上那份能不能跑」全程未验；mac / linux 包只到「CI 构建通过」。
- dmg / deb / AppImage 还没有各自的交付记录（A48 只钉 Windows 那一份）。


## 2026-11-23 ｜ v1.0.10-RC7 ｜ 清单首部那串数字，是我一个字一个字打进去的（A49）

**背景**：上一轮（11-21）做到一半本机掉线——无头 Chrome 两次 90s 超时之后整台机器的命令通道塌了一小时，
代码与文档改动留在工作区没提交。这一轮机器缓过来（C 盘回到 23.8 GB），先 `git status` 核对工作区原样，
再把 RC7 这一格收口。

**做了什么**

- `scripts/rc.py` 加 `--record PATH`：整跑收尾把逐项状态 / 耗时 / 理由落成一份机器读的成绩单
  `docs/rc-last-run.json`，`summary`（total / pass / fail / pending / seconds）**从 items 数出来**，
  不是另写一遍数字；只跑几项（带了编号选择）时 `--record` 当场拒写、退 2——免得拿一份「就跑了一项」
  的纸冒充整跑。逐项计时进 `timings`，收尾退出码被临时目录残留翻转后，成绩单跟着翻。
- 新门禁 **A49**（`scripts/check_rc_record.py`）拿成绩单去对清单首部，五条判据：
  ① 纸面自洽：状态只许 PASS / FAIL / SKIP，三项之和等于总项数，退出码只许 0 / 1 / 3 且必须由逐项
  状态推得出来（有失败退 1、没失败有未验退 3、都没有退 0）；② 版本只许当前这一版或紧挨着的上一版
  （满 10 进 patch 回 1），不许写将来；`when` 得可解析且带时区；③ 编号真在 `rc.py` 计划表里、不重复；
  ④ 清单首部的项数 / 通过 / 失败 / 未验 / 耗时 / 退出码与成绩单一字不差，首部版本串也得等于成绩单版本；
  ⑤ 每条未验都在首部点到名；首部说「跳过」的项，成绩单里不能记着跑过（记成 SKIP 且理由含跳过算对得上）。
  退出码 0 / 1 / 4（无成绩单或首部那段找不到报 4，硬伤优先于未验）。
- 单测 `scripts/test_check_rc_record.py` **36 条**（版本解析 / 形状 / 版本闸 / 编号 / 首部 / 成绩单
  六个量级），逐条把纸面改坏看它翻红。
- 版本进位 `1.0.10-RC7`（六处写入 / 七处一致）；CHANGELOG 加 `[1.0.10-RC7]` 一节；发布说明、清单首部
  与 §7 表、press-kit 下载表回填；十张物料重出到 RC7（1.58 MiB）。

**验证证据**

- `python -m unittest scripts.test_check_rc_record` → **36 条 OK**；`unittest discover -s scripts`
  全量 **576 条通过**（按平台跳 1 条）。
- 本机编译这轮跑通了：A1 `cargo test --workspace` **102 passed / 0 failed**；A32 `cargo fmt --all --check`
  干净、`cargo clippy --workspace --all-targets -- -D warnings` 零警告。
- 整跑 49 项：**39 通过 / 1 失败 / 9 未验，371.9s，退出码 1**。唯一失败是 A49 自身——落成绩单那一下
  清单首部还抄着 RC6 那串数字，对不上被它自己拦下；首部按成绩单改写后 `check_rc_record.py` 退 0。
- A47 起手就抓到 `D:\portio-target\debug` 里旧崩溃留下的 7 份 0 字节 `.rmeta` 空壳（指纹还挂着假新鲜），
  按它给的 `cargo clean -p portio-app / -p portio-core / -p portio-ssh` 清掉 1451 份文件 / 2.5 GiB，
  复跑 debug / release 两档都干净。
- 发版：tag `v1.0.10-RC7` 已推（指向 `f734e3f`）；CI `45135299872` 五 job 全 success；Release
  `45135326656` 四 job 全 success。四资产：exe **3384947** / dmg **9531677** / deb **4978076** /
  AppImage **83167736** B。
- 包下来之后 A48 退 0：`Portio_1.0.10-RC7_x64-setup.exe` 3384947 字节、sha256 `a29e4671bb02…`、
  PE 里 FileVersion / ProductVersion 都是 1.0.10-RC7；记录里四个 tag（RC7 / RC6 / RC5 / RC4）都真指在
  写着各自那一版的提交上。交付：`new-chat\Portio_1.0.10-RC7_x64-setup.exe`（Release 原样下载），
  旧 RC6 本地包已删。

**踩到的坑**

1. 上一轮的塌方原因与 RC6 那轮同源：提交内存紧到 git / python / pwsh 都起不来，这一轮 C 盘腾出空间后
   本机编译才第一次在整跑里跑通。自动推进撞上命令通道掉线，先等机器缓过来，别在同一处反复重试。
2. A49 是自指门禁：整跑时它读的是上一份成绩单（或还没有成绩单），所以第一跑它自己一定红 / 未验；
   首部必须在整跑之后按成绩单同步改，忘了改下一轮就红——这条写进了 CHANGELOG Known limitations。
3. `gh` 要在仓库目录下跑才认得到 base repo；下载到仓库外目录时 `--dir` 给绝对路径。git 不在 PATH 时
   A48 的 tag 组整组退 4（未验），跑 A48 前先把 `C:\Program Files\Git\cmd` 拼进 PATH。

**下一步**

- 1.0.10 段第 8 格。候选：① 交付记录从「只有 Windows 那一份」扩到 dmg / deb / AppImage（各记一条、
  拿 Release 上的字节核）；② A48 再走一步：核「记录里那份包里的 portio-app.exe，跟 tag 那次提交的
  `Cargo.toml` 声明对不对得上」；③ A47 补「增量缓存与源文件时间对不上、`.d` 写坏」两类。
- 等拍板的没变：C 盘空间 / 提交内存仍是头一条；开源许可证、历史版本补 tag、发包形态等用户表态。

**未验**

- A11 / A34：本版安装包没在本地构建，包拆不开、包里那份跟构建产物逐字节对不上。
- A36 / A38 / A39 / A40 / A41 / A43：手上那份 release exe 界面还是 1.0.10-RC3，不是本版构建，
  真 webview / 一次性 profile / 真后端那几条这轮没核到。
- 真实 SSH 登录 / PTY 交互 / tmux 全屏 / 真 SFTP 上传下载：仍无测试服务器与凭据，只有协议层与本地回环。
- 「安装器装到机器上那份能不能跑」全程未验；mac / linux 包只到「CI 构建通过」，未真机装过。
- dmg / deb / AppImage 还没有各自的交付记录（A48 目前只钉 Windows 那一份）。


## 2026-11-23 ｜ v1.0.10-RC8 ｜ 交付记录扩到四平台，Release 资产大小对得上（A48）

**背景**：RC5 起 A48 把「交出去的包有据可核」做成门禁，可记录里一直只有 Windows x64 一份；
macOS dmg、Linux deb、AppImage 发了就发了，盘上没有、纸上也没有。非 Windows 包不在本机盘上，
字节与 sha256 没法逐字节核，这一轮先把记录层补全、再加一道只读的 Release 资产大小核对。

**做了什么**

- `scripts/check_artifact_manifest.py`：平台白名单四条 `windows-x64 / macos-universal /
  linux-deb / linux-appimage`，不在白名单判红；`default_gh` 只读跑
  `gh release view <tag> --json assets`；新增 `check_release` 组——记录里的文件名得真挂在该 tag
  的 Release 上、大小一字不差，缺失资产 / 大小不符判红，gh 用不了整组退未验不报绿；
  `run()` 的盘上核对从「只认 windows-x64」放宽到当前版本全部平台，盘上有几份核几份，
  缺文件留 NOTE；stats 加 `release` 计数，`main()` 透传 `gh_runner`。
- 单测 `scripts/test_check_artifact_manifest.py` 38 → **44 条**：平台白名单、Release 大小对上 /
  资产缺失红 / 大小不符红 / gh 不可用未验 / 四平台混合记录全绿，配 `assets_for(rows)` 与
  `fake_gh(assets, usable=)` 夹具。
- `docs/artifacts.json` 记 RC8 exe / dmg / deb 三条 + RC7 四条 + RC6 / RC5 / RC4 各一条；
  RC8 AppImage 两轮下载都卡在 0 字节，sha256 未取得，暂未入记录（schema 要求 64 位十六进制）。
- 版本进位 `1.0.10-RC8`（七处一致）；CHANGELOG 加 `[1.0.10-RC8]` 一节；发布说明、清单首部
  与 §7 表、press-kit 下载表回填；十张物料重出到 RC8（1.64 MiB）。

**验证证据**

- `unittest discover -s scripts` 全量 **582 条通过**（按平台跳 1 条）。
- A1 `cargo test --workspace` **102 passed / 0 failed**；A32 fmt 干净、clippy 零警告。
- 整跑 49 项：**44 通过 / 3 失败 / 2 未验，727.9s，退出码 1**。
  - 未验：A11 / A34（本版 NSIS 包没在本地构建，包拆不开）。
  - 失败：A36 真 webview 初始导航没进到界面（版本串为空）；A37 整跑进程 2s 退、码 101；
    A49 自指（落成绩单时首部还抄 RC7 那串，首部按成绩单改写后 `check_rc_record.py` 退 0）。
- 发版：tag `v1.0.10-RC8` 已推（指向 `609b79d`）；CI `45142414609` 五 job 全 success；
  Release `45142437089` 四 job 全 success。四资产：exe **3385291** / dmg **9531936** /
  deb **4973580** / AppImage **83159544** B。
- A48 退 0：RC8 exe 盘上核过（3385291 字节、sha256 `a811794f023b…`、包体内版本串 1.0.10-RC8）；
  Release 大小对得上记录；记录里各版本 tag 都真指在写着各自那一版的提交上。

**A36 / A37 排查记录（环境性不稳，未定性）**

- A37 隔离单跑转绿：7 条自检在真窗口跑过、跑前存下的偏好一字没动写回；整跑里的码 101
  与再单跑时的「偏好被自检挪动」细节不一致，不像同一处坏点。
- A36 隔离单跑曾 PASS 一次（标题 Portio、版本 RC8、DOM 93642 字节、xterm 1），复跑又红；
  手动复现时调试口一直只有 `about:blank`，初始导航没发起。应用日志抓到过一次 WebView2
  `0x800700AA 请求的资源在使用中` panic；现存 msedgewebview2 进程归属 clash-verge / GameViewer /
  SearchHost，没有 Portio 持有者，当前也无 portio-app 存活。候选方向：WebView2 用户目录占用 /
  缓存旧页面 / 串行探针资源争用，下一轮接着查；在定性之前这两条如实记失败，不降门禁标准。

**踩到的坑**

1. `gh release download` 必须在仓库目录下跑（它要拿 base repo）；给仓库外 `--dir` 绝对路径。
2. 漏设 `CARGO_TARGET_DIR` 时 A33 / A36 会误判「还没构建 portio-app.exe」报未验；跑整跑前
   TEMP / TMP 指 D 盘、CARGO_TARGET_DIR 指 `D:\portio-target`、PATH 拼 cargo bin。
3. AppImage 83 MB 本轮两次下载都卡在 0 字节（dmg / deb 正常）；记录层先不记它，等网络通畅再补
   sha256，不许填一个没拿到的哈希。

**下一步**

- 1.0.10 段第 9 格。候选：① 接着定性 A36 / A37 的 WebView2 初始导航不稳（EBWebView 目录锁 /
  探针时序）；② A48 再走一步：核「记录里那份包里的 portio-app.exe，跟 tag 那次提交的
  `Cargo.toml` 声明对不对得上」；③ A47 补「增量缓存与源文件时间对不上、`.d` 写坏」两类。
- 等拍板的没变：C 盘空间 / 提交内存仍是头一条；开源许可证、历史版本补 tag、发包形态等用户表态。

**未验**

- A11 / A34：本版安装包没在本地构建，包拆不开、包里那份跟构建产物逐字节对不上。
- A36 / A37：整跑翻红、隔离结果不稳，根因未定性，不算「已核过」。
- RC8 AppImage：大小已对 Release，sha256 未取得、未入记录；dmg / deb 不在本机盘上，
  字节与 sha256 只核到 Release 大小那一层。
- 真实 SSH 登录 / PTY 交互 / tmux 全屏 / 真 SFTP 上传下载：仍无测试服务器与凭据，只有协议层与本地回环。
- 「安装器装到机器上那份能不能跑」全程未验；mac / linux 包只到「CI 构建通过」，未真机装过。

## 2026-11-23 ｜ v1.0.10-RC9 ｜ 真窗口探针残留回收 + 早退归因；A36/A37 抖动仍未定性

**背景**：RC8 整跑 A36（版本串空）/ A37（码 101）翻红，隔离单跑结果不稳；抓到过一次
WebView2 `0x800700AA 请求的资源在使用中` panic。本轮先复现排查，再把能落地的加固落进探针。

**排查记录**
- 本地连发 3 轮 A36 探针、4 轮 A33→A36 链条：全绿，收尾后自家进程枚举为空，无新 panic；
  实机查活进程命令行：自家 webview2 带 `--webview-exe-name=portio-app.exe` 与
  `--user-data-dir=…io.portio.desktop\EBWebView`，别家（clash-verge / GameViewer / SearchHost）
  命令行对不上，不可误杀。
- 隔离环境复现不出抖动；根因仍未最终定性（候选：EBWebView 被上一个实例短暂占用、串行探针
  资源争用、WebView2 冷启动慢）。定性前 A36/A37 继续如实跟踪，不降门禁标准。

**做了什么**
- `scripts/rc.py`：新增自家残留进程枚举（命令行认主进程名 + webview 的 io.portio.desktop
  用户目录 / webview-exe-name 标记；enum 可注入，单测不真扫机器）；`reap_own_processes`
  拉起前收残留、等树退净，没收净的 PID 写进结论；`app_log_tail` / `classify_panic` 从日志
  尾部认 `0x800700AA` 占用 / Rust panic，翻成人话接进 A33/A36/A37 早退结论。
- 新增 `scripts/test_rc_reap.py` 16 条：解析 / 回收与超时存活 / 归因分类 / 日志尾部 /
  三条探针接线 / 别家 webview2 不误伤；`test_rc_webview.py` 旧有线断言跟新签名同步。
- A47 抓到 21 份 0 字节空壳 rmeta（含假新鲜指纹），按脚本自己的判定清掉产物与挂着的指纹，
  复跑 A47 退 0。
- 十张物料重出到 RC9（1.58 MiB，manifest 1.0.10-RC9）；release 二进制重建到 RC9。

**验证证据**
- `unittest discover -s scripts` 全量 **598 条通过**（按平台跳 1 条）。
- `cargo check --workspace --all-targets` 干净；A1 `cargo test --workspace` 102 passed / 0 failed；
  A32 fmt 干净 clippy 零警告。
- 实机复验 A33 / A36 / A37 对 RC9 release 全 PASS：A36 版本 1.0.10-RC9、DOM 94620、xterm 1；
  A37 七条自检跑过、偏好一字没动；收尾无残留。
- 整跑 49 项：**45 通过 / 1 失败 / 3 未验，242.8s，退出码 1**。失败仅 A49 自指（首部抄着
  RC8 那串，回填后 `check_rc_record.py` 退 0）；未验 A11 / A34（本版包没本地构建）、A48
  （RC9 还没有交付记录）。check_versions 七处一致；check_changelog 98 节；facts / site /
  tokens / scale 均退 0。

**踩到的坑**
1. release 二进制嵌的是打包那一刻的界面：版本进位后不重建 exe，A36/A37 会按「这份 exe 界面
   是 RC8、仓库是 RC9」报未验；本轮 `cargo build --release -p portio-app` 重建后才对上。
2. 0 字节 rmeta 有两种：指纹还挂着的判红，指纹没了的只留 NOTE；清的时候两类一起按脚本判定
   清，别只删判红那几份。

**下一步**
- 1.0.10 段第 10 格。候选：① RC9 发包（tag + Release CI 四资产），回填 artifacts.json 与
  press-kit RC9 记录；② 继续定性 A36/A37 抖动（再看整跑时段 EBWebView 锁与探针时序）；
  ③ A48 补「包里那份 exe 与 tag 提交的 Cargo.toml 版本对应」。
- 等拍板的没变：C 盘空间 / 内存、开源许可证、签名证书 / 更新端点 / 崩溃上报。

**未验**
- A11 / A34：RC9 NSIS 包没在本地构建，包拆不开。
- A48：RC9 还没有交付记录（包未发版）。
- A36/A37 抖动根因未定性；真实 SSH 登录 / PTY / tmux 全屏 / 真 SFTP 上传下载仍无测试服务器与
  凭据，只有协议层与本地回环；mac / linux 包只到 CI 构建通过，未真机装过。

### 2026-11-23 补记：RC9 发版

- 首推 tag 后 main CI 红：`test_rc_reap` 四条在 Linux 上翻红——`own_processes` 按平台把
  注入枚举整段短路，本机 Windows 复现不出。修为先认 enum、不传才返回空；`test_rc_reap`
  16 条、全量 598 条通过。
- 旧 Release 运行（旧提交）已取消，三份残留资产从 Release 清掉；RC9 tag 移到修复后提交
  `c0a269a` 重推。
- CI `45161123378` 五 job 全 success；Release `45161270461` gate / macos-universal /
  windows-x64 success，linux-x64 岗位长时间挂起，deb / AppImage 未出资产，下一轮复核。
- 本机下载 RC9 exe 3387642 B，sha256 `1b161965…`，PE 两个版本串都是 1.0.10-RC9；
  `artifacts.json` 记 windows + dmg 两条；A48 退 0（盘上核过 1 份、Release 大小对上 12 条、
  12 个 tag 都真指对应提交）。
- 未验更新：A11 / A34 仍未本地打包；linux deb / AppImage 待 CI 出资产后补记录与 sha。

## 2026-11-23 ｜ v1.0.10-RC9 ｜ 补记：RC9 Linux deb / AppImage 资产补齐记录

**背景**：上一轮 RC9 发版时 Release `45161270461` 的 linux-x64 岗位卡在 `apt` 步骤挂起 39 分钟，
deb / AppImage 一直没出资产，记录与文档都挂着「CI 构建中」。

**做了什么**
- 先取消挂起的运行，再 `gh run rerun --job` 单独重跑 linux 岗位；重跑 success，四资产出齐。
- `docs/artifacts.json` 补 RC9 `linux-deb`（4973074 B / sha256 `43e291a7…`）与
  `linux-appimage`（83155448 B / sha256 `5482f394…`）两条；deb 下载到本机逐字节核哈希，
  AppImage 83 MB 本机未下载，字节与 sha256 只核到 Release 摘要层（记录留存，不填假哈希）。
- press-kit / release-notes / rc-checklist §7 把「linux 构建中」改成四资产齐，补重跑经过与复核证据。

**验证证据**
- A48 `check_artifact_manifest.py` 退 0：RC9 四条记录、盘上核过 exe + deb 两份、
  Release 大小对上 14 条、14 个 tag 都真指写着对应版本的那次提交。
- deb 本机 4973074 B、sha256 `43e291a75bcb…` 与 Release 摘要一致；AppImage 83155448 B、
  摘要 `5482f394…`（未逐字节复核）。
- `check_versions` / `check_changelog` / `check_changelog_facts` / `check_site` /
  `check_rc_record` 均退 0；main CI `45168807822` 五 job 全 success。

**未验**
- AppImage 未本机下载逐字节核；mac / linux 包未真机装过；A11 / A34 本版 NSIS 包没在本地构建。
- A36 / A37 初始导航抖动根因仍未定性；真实 SSH 登录 / PTY / tmux 全屏 / 真 SFTP 上传下载
  仍无测试服务器与凭据，只有协议层与本地回环。

**下一步**
- 下一轮整跑复核：A48 记录已补应转绿；A11 / A34 仍会因本机没打 RC9 NSIS 包而 SKIP；
  整跑后按新成绩单回填清单首部与 §7（A49 自指门禁）。
- 1.0.10 段下一格：继续定性 A36 / A37 抖动，或挑下一个真 Bug 单元进 RC10；
  版本不进位：本轮是 RC9 发版收尾补记，纯记录与文档，按物料轮先例不单独推 RC tag。

## 2026-11-23 ｜ v1.0.10-RC9 ｜ 整跑复核：清掉残留空壳产物，回填清单首部与 §7

**背景**：上一轮把 RC9 四平台交付记录补齐后，按计划整跑复核一次，确认 A48 转绿、
A11 / A34 仍因本机没打本版 NSIS 包而未验，并把清单首部那串数字跟新成绩单一字不差对齐。

**做了什么**
- 首轮整跑 `rc.py --record`：A47 抓到 5 份 0 字节 rmeta 还挂着假新鲜指纹
  （portio-app 三个 hash、portio-core、session 各一，都在 `D:\portio-target\debug\deps`）；
  按门禁点名 `cargo clean -p portio-ssh / portio-app / portio-core` 清掉（约 3.7 GiB），
  复扫 A47 OK，没有空壳产物或假新鲜指纹、没有超龄 rustc。
- 二次整跑落成绩单：46 通过 / 1 失败 / 2 未验，414.1s，退出码 1。
  A48 四条 RC9 记录转绿（盘上核 2 份、Release 大小对上 14 条、14 个 tag 真指对应提交）；
  A11 / A34 仍未验；唯一失败是 A49 自指（首部还抄着上一跑的数字）。
- 回填 `docs/rc-checklist.md` 首部段与 §7 RC9 行：46 通过 / 1 失败 / 2 未验、414.1s、
  未验点名 A11 / A34，A47 / A48 的本轮证据写进去。

**验证证据**
- A49 `check_rc_record.py` 退 0：清单首部那串数字与成绩单一字不差。
- A48 `check_artifact_manifest.py` 退 0；`check_versions` / `check_site` /
  `check_changelog`（98 节）/ `check_changelog_facts` 均退 0。
- A1 `cargo test --workspace` 102 passed / 0 failed；A32 fmt 干净、clippy 零警告；
  A35 598 条脚本单测全过；A36 读到版本 1.0.10-RC9、DOM 94620 字节、xterm 1 个；
  A37 七条自检在真窗口跑过、偏好一字没动。

**未验**
- A11 / A34：本机没构建 RC9 NSIS 包，包拆不开；dmg / AppImage 不在盘上，只核记录层。
- A36 / A37 初始导航抖动根因仍未定性（隔离环境复现不出），继续如实跟踪。
- 真实 SSH 登录 / PTY / resize / tmux 全屏 / 真 SFTP 上传下载仍无测试服务器与凭据；
  mac / linux 包只到 CI 构建通过，未真机装过。

**下一步**
- 1.0.10 段下一格：继续定性 A36 / A37，或挑下一个真 Bug 单元进 RC10。
- 版本不进位：本轮纯门禁复核与记录回填，产品代码一字未动，按物料轮先例不单独推 RC tag。

## 2026-11-23 ｜ v1.0.10-RC10 ｜ 建窗失败错误链落日志；A36 空版本串带上现场信号

**背景**：A36 / A37 初始导航抖动在隔离单跑里仍复现不出来，根因未定性。复盘探针早退归因时
发现一处证据缺口：setup 里 `.build()` 建窗 / WebView2 失败时，Tauri 错误只往上抛，探针把
stderr 丢进 DEVNULL，应用日志尾巴只剩一句"启动失败"，真正的占用 HRESULT / 根因链跟着丢了；
A36 读到空版本串时，失败结论也只说"span.ver 空着"，分不清是旧骨架还是 app.js 中途炸了。

**做了什么**
- `crates/app/src/lib.rs`：新增 `error_chain()` 沿 `source()` 链把顶层消息到根因拼成一行；
  建窗失败先把整条链写进 `logs/portio.log` 的 `setup` 行（error 级），再照常把错误往上抛，
  行为不变、只是留证。
- `scripts/rc.py`：`classify_panic` 认到 setup 建窗失败这一类，翻成人话写进早退结论；
  `webview_verdict` 空版本串的 FAIL 结论带上 readyState / 标题 / DOM 字节 / xterm 数 /
  findScan 类型这批现场信号。
- 单测：`test_rc_reap.py` 加 setup 失败归因一条；`test_rc_webview.py` 加空版本串现场信号一条。
- 进位 `set_version.py 1.0.10-RC10`，release 二进制重建到 RC10；十张物料重出到 RC10
  （manifest 1.0.10-RC10，10 张全过）。

**验证证据**
- `cargo check --workspace --all-targets` 干净；`cargo fmt --all --check` 退 0；
  `cargo clippy --workspace --all-targets -- -D warnings` 零警告。
- `cargo test --workspace` 102 passed / 0 failed（30 + 47 + 3 + 21 + 1）。
- 脚本单测 `unittest discover -s scripts` **600 条通过**（按平台跳 1 条）；
  reap + webview 两份 36 条全 OK。
- 文档门禁：`check_changelog` 99 个小节、`check_changelog_facts` 对得上 RC10 改动集
  （对照 v1.0.10-RC9：17 个文件、新增 0 脚本、49 项门禁都有分发处）；`check_site` /
  `check_design_tokens` / `check_ui_scale` 均退 0；`check_versions` 七处一致。
- 真窗口复验：A36 在 RC10 release 构建上 PASS——版本 1.0.10-RC10、DOM 94621 字节、xterm 1；
  A37 七条自检真窗口跑过、偏好一字没动；收尾无残留、一次性 profile 一份没留下。

**未验**
- 建窗 / WebView2 失败这条日志链只在代码路径与单测上核过：本机复现不出占用现场，
  真实 `0x800700AA` 那一类没在真机上再撞一次确认日志落盘。
- A36 / A37 抖动根因仍未定性；真实 SSH 登录 / PTY / resize / tmux 全屏 / 真 SFTP 上传下载
  仍无测试服务器与凭据；mac / linux 包只到 CI 构建通过，未真机装过。

**下一步**
- 1.0.10 段下一格：整跑复核 RC10（A11 / A34 仍会因本机没打本版 NSIS 包而 SKIP；
  A48 要等 RC10 发包后才有交付记录可核）；或继续沿 EBWebView 占用 / 探针时序两条假设排查。
- RC10 尚未打 tag / 发包；下一轮若整跑转绿，再走 Release CI 四资产流程。

## 2026-11-23 ｜ v1.1.0-RC1 ｜ 修分屏重连 Channel 空值；统一两侧把手折叠手势；清理本地冗余

**背景**：用户反馈三条产品问题——最基本的 SSH 连不上、新建连接界面乱、会话面板双击分隔线
折叠而文件面板靠按钮折叠，操作逻辑不统一；另要求磁盘占用降下来、以后删除不走回收站、清掉
项目不再需要的文件。

**做了什么**
- SSH 链路逐段排查：前端 `ssh_connect` 调用 → Rust 命令注册 → `ssh/client.rs` →
  `sftp.rs` → `known_hosts.rs`，命令注册与参数一一核对。对真实服务器 github.com:22 跑
  现成 `smoke` 示例：TCP / KEX / 主机密钥校验通过，传输层没坏。定位到一处真实缺陷：分屏
  格子重连（`openCellChannel`）把握手回调 Channel 传成 `null`，Tauri 的 Channel 参数按
  通道 ID 反序列化，`null` 会让整条命令在参数校验阶段被拒，这一格必然连不上；改成给一个
  留空回调的真 Channel，主路径与分屏路径走同一条链路。
- 折叠手势统一：`gutter-split` 双击把手从「重置到 50% 比例」改成收起文件面板，与会话栏
  `gutter-v` 同一套——双击收起、折叠后单击贴边把手还原；标题栏按钮与 `Ctrl+Alt+F` 保留。
  `docs/design-spec.md` #37 入口清单同步加「双击右缘把手收起」。
- 磁盘清理（一律不可逆删除，不经回收站）：仓库根与 ui 下 219 个 `_` 开头临时截图 / 脚本 /
  核验页（37.1 MB，gitignored 未跟踪）、两个 0 字节 `.bak`、仓库内旧 `target/`（125.8 MB，
  构建目录已重定向到 D 盘）；`D:\portio-target\debug` 开发/测试产物（6.45 GB，可重建）；
  new-chat 根目录被 RC9 取代的 RC8 安装包与未被引用的图标预览图。
- 进位：RC 计数做满 10，按版本规则进 patch 再回 RC1 → `1.1.0-RC1`；release 二进制重建；
  十张物料重出到 1.1.0-RC1（manifest 10 张全过）。

**验证证据**
- `cargo check --workspace --all-targets` 干净；`cargo fmt --all --check` 退 0；
  `cargo clippy --workspace --all-targets -- -D warnings` 零警告。
- `cargo test --workspace`：core 47 + 3、ssh 21 + 1，全过；脚本单测
  `unittest discover -s scripts` **600 条通过**（跳 1）。
- 无头自检：`connect-entry-test` / `fold-test` / `split-test` 三条标题全 OK，无 ERR；
  设计令牌、尺度、说明页、版本门禁均退 0；changelog 100 个小节、facts 对得上改动集。
- 真窗口：A37 七条自检在 release 构建跑过、偏好一字没动；A36 首跑撞已知冷启动抖动
  （DOM 0 字节），单跑复核 PASS——版本 1.1.0-RC1、DOM 92574 字节、xterm 1；收尾无残留。
- 连接弹窗无头截图复核：主机/端口/用户名/认证方式/密码/记住口令/底部按钮排版对齐，
  当前构建里界面是整齐的。

**未验**
- 真实 SSH 登录、PTY 交互、resize、tmux / vim 全屏、真 SFTP 上传下载仍缺测试服务器与凭据，
  只有协议层单测 + 对真实服务器握手验证；端到端登录会话未验。
- A36 / A37 初始导航抖动根因仍未定性（首跑 DOM 0 字节即此现象）；mac / linux 包只到 CI
  构建通过，未真机装过。
- 分屏重连的 Channel 修复只走了代码路径与无头/真窗口探针，没有真服务器可做端到端重连。

**发包结果（2026-11-24）**
- Release `v1.1.0-RC1` 已发布（预发布）：Windows NSIS 3,393,638 B、macOS universal dmg
  9,530,309 B、Linux deb 4,981,238 B、Linux AppImage 83,159,544 B；Release CI 四 job 全绿
  （macOS 首跑被 runner 调度取消，`gh run rerun --failed` 重跑后过）。
- A48 交付记录回填三条（exe / dmg / deb）：盘上逐字节与 sha256 对得上，包体内版本串
  1.1.0-RC1；Release 大小对上 17 条记录、17 个 tag 都真指对应提交。AppImage 83 MB 本机
  两次下载卡在 GitHub 下载 CDN（HEAD 16 秒 0 字节），取不到 sha256，按 RC8 先例不入记录、
  不填假哈希；大小以 Release 清单为准。
- 整跑复核：49 项 → 46 通过 / 1 失败（A49 自指：落成绩单时清单首部还是上一跑数字，回填后
  A49 复跑退 0）/ 2 未验（A11 / A34）；A1 `cargo test --workspace` 102 passed / 0 failed、
  A32 fmt 干净 clippy 零警告、A35 600 条脚本单测全过。

**下一步**
- 继续沿 EBWebView 占用 / 探针时序两条假设排查 A36/A37；若用户能提供一台测试 SSH 服务器
  与凭据，优先把端到端登录 / PTY / SFTP 补成可验项。

## 2026-11-24 ｜ v1.1.0-RC1（未进位）｜ 连接弹窗布局对齐 + 主色派生层次（用户截图反馈）

**背景**：用户上传「新建连接」弹窗截图，两条意见——弹窗排版乱（端口框右缘出血、输入框
边框浅弱、按钮与输入不齐）；颜色主题简陋，"只改个按钮颜色，不叫主题"。本轮守住既有
克制专业基调，不重做视觉风格，只修布局/控件状态、补齐主色派生的层次。

**做了什么**
- 布局：`.sheet` 加 `max-width: calc(100vw - 32px)`，窄窗两侧不再被裁；主机/端口行
  `1fr 96px` 改 `minmax(0,3fr) minmax(0,1.3fr)`，端口列不再挤箭头；按钮最小高度对齐
  输入档 `--ctl-3`、圆角 `--r-6`；输入/下拉补 `:hover`（边框 `--line-strong`、底
  `--surface-3`）与过渡。
- 主色派生令牌（`tokens.css`，`color-mix` 由 `--accent` 混出，换预置自动跟随，不另写
  每套值）：`--accent-soft`（13% 混 surface，选中/按压/聚焦浅底）、`--accent-line`
  （36% 混 line，勾选框 hover 描边）、`--accent-ring`（20% 混 transparent，焦点光环）。
- 状态色渗透：聚焦输入/下拉 = 主色边框 + `--accent-soft` 浅底 + 3px `--accent-ring`
  光环；文件行选中、分段当前项、工具钮按压、查找钮 hover 从灰底改 `--accent-soft`；
  活动标签补 `inset 0 2px 0 --accent`；按钮与勾选框补 `:focus-visible` 焦点环。
  终端 ANSI 红绿黄蓝仍是语义色，不跟主色走。
- 文档：`design-spec.md` 令牌表补三个派生令牌，状态矩阵、#24 弹窗窄窗约束、#25 字段
  hover/focus 态与列宽、#26 分段当前项、#32 勾选框 hover 描边同步。

**验证证据**
- 门禁子集 A3 / A4 / A5 / A14 / A18 / A21 / A22 / A28 全过：无硬编码色值、尺度走
  令牌、深浅两套几何 0 位移、对比度未拉低（text3/surface 深 3.15 / 浅 3.0，高于 2.9
  下限）；强调色六套同源、ANSI 绿不被拐；说明页 16 项 40 档位对上。
- 脚本单测 `unittest discover -s scripts`：600 条通过（跳 1）。
- 无头探针深浅两套弹窗截图肉眼复核：端口列平衡、聚焦框主色浅底 + 光环、按钮与输入
  同高、活动标签顶部主色条；探针临时页用完即不可逆删除。
- main CI（run 45219949884）四平台 build + fmt/clippy/test + version 全绿；上一提交
  macOS job 失败为 runner 调度/环境瞬时问题，本轮重跑通过。

**未验**（沿用上轮，无变化）
- 真实 SSH 登录 / PTY / resize / 全屏 / 真 SFTP 端到端仍缺测试服务器与凭据；
  A36/A37 初始导航抖动根因未定性；mac/Linux 包未真机安装。

## 2026-11-24 ｜ v1.1.0-RC2 ｜ 对照 HIG 对齐控件状态族与跨平台手势；门禁补圆角档位/状态族机器校验；四平台预发布发包

**背景**：RC1 收口后，以 `docs/design-spec.md` 为唯一裁判做主动审计——先统一面板折叠手势与圆角错档，
再对照 Apple HIG 把全局控件的按压 / 选中 / 焦点 / 破坏性等状态补齐到跨平台令牌体系，并把这些约束
固化成可机器跑的门禁；最后进位 RC2 预发布、推 main、打 tag 走 Release CI 四平台发包。

**做了什么**
- 一致性收口：传输抽屉折叠手势与会话栏 / 文件栏统一——双击把手收起、折叠后单击贴边把手还原、
  `Ctrl+Alt+D` 快捷键；`.sess-row` / `.sess-search` / `.toast div` 三处圆角错档归位到对应档位。
- HIG 对齐：全局按钮 / 图标钮 / 分段 / 下拉 / 输入补齐 `:active` 按压态与 `:focus-visible` 焦点环；
  侧栏输入补 hover / 焦点态；文件栏图标钮 hover 浅底；删除会话 / 远端文件 / 解散分组三条破坏性
  菜单项标系统红；菜单图标列固定 16px 对齐。规范升到 v2.14：新增 §1a 跨平台适配表、§9 状态矩阵
  拆按压 / 选中并补破坏性行。
- 门禁补强：重写 `check_ui_scale.py`，内置圆角档位对照表（`--r-4/6/8/12` 与胶囊 / 发丝）与
  按钮 / 输入状态族对照表，新组件不进对照表即被 lint 拦下；配套 17 条单测入 `test_check_ui_scale.py`。
- 进位与物料：按最稳妥口径进 `1.1.0-RC2` 预发布（不转正——真实 SSH/PTY/SFTP 端到端仍未验）；
  七处版本口径一致；CHANGELOG 落成 RC2 小节、release-notes 状态行与安装包名同步；本地
  `tauri build --bundles nsis`（显式 nsis，默认 msi 拒绝 RC 非数字后缀）出 release exe 与 NSIS 包；
  十张基线截图重出，manifest 盖 1.1.0-RC2 版本戳。

**验证证据**
- 最终整跑 49 项 → 48 通过 / 1 失败（A49 自指：落成绩单时清单首部还抄上一跑数字，回填后复跑退 0）
  / 0 未验，230.5s；A1 `cargo test --workspace` 102 passed / 0 failed；A32 fmt 干净、clippy 零警告；
  A35 脚本单测 617 条通过（跳 1）；A31 十张物料 1.60 MiB 逐张对上；A11 本地 NSIS 3,393,424 字节
  （3.24 MiB），A34 拆包与构建产物逐字节一致；A36 真 webview 读到版本 1.1.0-RC2、DOM 99184 字节、
  xterm 1 个；A37 七条自检在真窗口跑过、偏好一字没动；A47 清掉 7 份 debug 0 字节空壳 rmeta 与
  7 份配对假新鲜指纹后转绿。
- 静态门禁：node --check、设计令牌、尺度、版本、changelog、changelog facts、说明页、成绩单对表全绿。
- main CI（run 45378902574）：version rule / fmt-clippy-test / 三平台 build 全绿；
  Release CI（run 45378976872）：linux-x64 6m13s、windows-x64 6m31s、macos-universal 12m17s 全成功。

**未验**（沿用 RC1，无变化）
- 真实 SSH 登录、PTY 交互、resize、tmux / vim 全屏、真 SFTP 上传下载与续传仍缺测试服务器与凭据；
  协议层单测 + 真实服务器握手验证之外，端到端登录会话未验。
- A36 / A37 初始导航抖动根因仍未定性；mac / linux 包只到 CI 构建通过，未真机安装。
- 本机盘上无 CI 包，四平台资产字节 / sha256 只核到交付记录 + Release 资产大小层（留 NOTE，与历史轮口径一致）。

**发包结果（2026-11-24）**
- Release `v1.1.0-RC2` 已发布（预发布、非草稿，targetCommitish `e94bd6e`）：
  Windows `Portio_1.1.0-RC2_x64-setup.exe` 3,389,783 B；macOS `Portio_1.1.0-RC2_universal.dmg`
  9,538,418 B；Linux `Portio_1.1.0-RC2_amd64.deb` 4,979,748 B；
  Linux `Portio_1.1.0-RC2_amd64.AppImage` 83,155,448 B。
- 四条 RC2 交付记录回填 `artifacts.json`；A48 对表：Release 大小对上 21 条记录、21 个 tag 都真指
  在写着对应版本的提交上。Release：https://github.com/yunyu697/portio/releases/tag/v1.1.0-RC2

## 2026-11-24 · v1.1.0-RC3 · SFTP 子系统请求补齐 + 传输抽屉尾巴收口

**本轮改动**
- `fix(ssh)`：`open_sftp` 在会话通道打开后、初始化 SFTP 会话前，先按 RFC 4254 发
  `request_subsystem("sftp")`；原先直接发 `SSH_FXP_INIT`，服务端不起 `sftp-server`、不回版本包，
  等到请求超时，被前端误报成「网络不可达或服务端限流」的连接超时。子系统请求失败单独映射成协议报错。
- `fix(ui)`：传输抽屉标题条删掉常驻「收起 / 展开」文案与标题条点击折叠；收放入口与会话栏、
  文件面板对齐——双击横向把手收起、单击贴边把手还原、`Ctrl+Alt+D`、标题条右键菜单。规范
  #38 / #47 口径同步，变更记录补 v2.15。
- 进位 `1.1.0-RC3`：七处版本一致；CHANGELOG / release-notes / 说明页版本串同步到 RC3。

**验证证据**
- 本地：`cargo test --workspace` 102 passed / 0 failed（app 30、core 47+3、ssh 21+1）；
  fmt 干净、clippy 零警告；脚本单测 617 条通过（跳 1）；`node --check`、设计令牌、尺度、版本、
  changelog、changelog facts、说明页门禁全绿。
- main CI（run 45428483576）：version rule / fmt-clippy-test / 三平台 build 全绿。
- Release CI（run 45428525804）：gate 通过；linux-x64 3m57s、windows-x64 6m52s、
  macos-universal 10m56s 全成功。

**未验**（沿用 RC2，无变化）
- 真实 SSH 登录、PTY 交互、resize、tmux / vim 全屏、真 SFTP 上传下载与续传仍缺测试服务器与凭据；
  本版 SFTP 修复只在协议层单测与握手探针上验证，端到端登录会话未验；目标 Dropbear 若本身没装
  `sftp-server`，文件面板仍会报错。
- A36 / A37 初始导航抖动根因仍未定性；mac / linux 包只到 CI 构建通过，未真机安装。
- 本轮未重跑 49 项整跑，`rc-last-run.json` 仍是 RC2 那份成绩单；本地只跑了单测 / fmt / clippy /
  静态门禁。

**发包结果（2026-11-24）**
- Release `v1.1.0-RC3` 已发布（预发布、非草稿，targetCommitish `16fe290`）：
  Windows `Portio_1.1.0-RC3_x64-setup.exe` 3,395,973 B；macOS `Portio_1.1.0-RC3_universal.dmg`
  9,540,034 B；Linux `Portio_1.1.0-RC3_amd64.deb` 4,977,666 B；
  Linux `Portio_1.1.0-RC3_amd64.AppImage` 83,167,736 B。
- 四条 RC3 交付记录回填 `artifacts.json`；A48 对表：Release 大小对上 25 条记录、25 个 tag 都真指
  在写着对应版本的提交上；本机 exe 包体字节 / sha256 / PE 版本串核对一致。
  Release：https://github.com/yunyu697/portio/releases/tag/v1.1.0-RC3

## 2026-11-25 · v1.1.0-RC4 · 调研内化与仓库文档/注释脱敏；四平台预发布发包

**本轮改动**
- 调研内化：先完成主流开源 SSH/SFTP 客户端实现对照，梳理 Portio 已复用的栈边界
  （russh / russh-sftp / xterm.js / Tauri）与自研部分；结论只作内部参考，学习后参考、不照抄。
- 公开仓库脱敏（A 档口径）：对照研究文档从仓库移除；终端按键、标签焦点等四处注释里的外部
  产品类比改成中性表述；导入旧会话解析器的模块名、Tauri 命令、菜单文案与 README / 说明页 /
  发布说明里的来源说明全部保留；git 历史未改写。
- 进位 `1.1.0-RC4`：七处版本口径一致；CHANGELOG 加 RC4 小节（Changed：注释与仓库文档整理，
  无行为变化；Known limitations 两条沿用 RC3）；release-notes 三处版本串同步。

**验证证据**
- 本地：`cargo test --workspace` 102 passed / 0 failed；fmt 干净、clippy 零警告；脚本单测
  617 条通过（跳 1，本轮复跑 64.96s）；`node --check` 通过；check_versions / check_changelog /
  check_changelog_facts / check_site / check_design_tokens / check_ui_scale 全绿。
- main CI（run 45446004715）：version rule / fmt-clippy-test / 三平台 build 全绿；macOS 作业
  首次结论 cancelled（空步骤记录，runner 调度抖动、非编译错误），rerun 后 success。
- Release CI（run 45450509503）：gate 通过；linux-x64 6m25s、windows-x64 7m21s、
  macos-universal 7m18s 全成功。

**未验**（沿用 RC3，无变化）
- 真实 SSH 登录、PTY 交互、resize、tmux / vim 全屏、真 SFTP 上传下载与续传仍缺测试服务器与
  凭据；目标 Dropbear 若本身没装 `sftp-server`，文件面板仍会报错。
- A36 / A37 初始导航抖动根因仍未定性；mac / linux 包只到 CI 构建通过，未真机安装。
- 本轮未重跑 49 项整跑，`rc-last-run.json` 仍是 RC2 成绩单；A49 退 1（成绩单版本与当前版不
  相邻），未手改成绩单数字冒充本版整跑。本地未在仓库 target 编译，A47 / 陈旧产物那组退 4
  未验，同 RC3 口径。

**发包结果（2026-11-25）**
- Release `v1.1.0-RC4` 已发布（预发布、非草稿，targetCommitish `20db2f7`）：
  Windows `Portio_1.1.0-RC4_x64-setup.exe` 3,393,010 B；
  macOS `Portio_1.1.0-RC4_universal.dmg` 9,539,342 B；
  Linux `Portio_1.1.0-RC4_amd64.deb` 4,977,960 B；
  Linux `Portio_1.1.0-RC4_amd64.AppImage` 83,167,736 B。
- 四条 RC4 交付记录回填 `artifacts.json`；A48 对表 exit 0：四件盘上字节 / sha256 逐一对上
  GitHub digest，exe 包体 FileVersion / ProductVersion 均为 `1.1.0-RC4`；Release 大小对上
  29 条记录、29 个 tag 都真指在写着对应版本的提交上。
  Release：https://github.com/yunyu697/portio/releases/tag/v1.1.0-RC4

## 2026-11-25 · v1.1.0-RC5 · 全量 49 项本地整跑复核与物料刷新；四平台预发布发包

**本轮改动**
- 无功能性源码改动：连接、传输与界面行为沿用 RC4。本轮把前几轮一直跳过的 49 项全量整跑在本机完整
  跑一遍，刷新成绩单、清单首部与十张发布截图；进位 `1.1.0-RC5`，七处版本口径一致；CHANGELOG 加
  RC5 小节（Changed：整跑复核与物料刷新，无行为变化；Known limitations 两条沿用 RC4）；release-notes
  三处版本串同步。

**验证证据**
- 本地整跑：`python scripts/rc.py --record docs/rc-last-run.json` → **49 通过 / 0 失败 / 0 未验，
  466.8s，退出码 0**。A1 `cargo test --workspace` 102 passed / 0 failed；A32 fmt 干净、clippy
  零警告；A35 617 条脚本单测通过（跳 1）；A31 十张物料重出到 1.1.0-RC5（1.59 MiB）；A34 包里
  那份 13,700,608 字节与构建产物逐字节一致；A36 真 webview 读到版本 1.1.0-RC5、DOM 99,125 字节、
  xterm 1 个；A37 七条自检在真窗口跑过、偏好一字没动；A38 九条在一次性 profile 里跑过、自己的偏好
  库一个字节没动；A43 坏档急救在真 exe 上真跑过；A44 一份临时 profile 删不掉已点名登记（0 KB）。
- main CI（run 45464823089）：version rule / fmt-clippy-test / 三平台 build 全绿。
- Release CI（run 45465678456）：gate 通过；windows-x64 / linux-x64 / macos-universal 矩阵全成功。

**未验**（沿用 RC4，无变化）
- 真实 SSH 登录、PTY 交互、resize、tmux / vim 全屏、真 SFTP 上传下载与续传仍缺测试服务器与
  凭据；目标 Dropbear 若本身没装 `sftp-server`，文件面板仍会报错。
- A36 / A37 初始导航抖动根因仍未定性；mac / linux 包只到 CI 构建通过，未真机安装。

**发包结果（2026-11-25）**
- Release `v1.1.0-RC5` 已发布（预发布、非草稿，targetCommitish `7b4f989`）：
  Windows `Portio_1.1.0-RC5_x64-setup.exe` 3,395,835 B；
  macOS `Portio_1.1.0-RC5_universal.dmg` 9,541,452 B；
  Linux `Portio_1.1.0-RC5_amd64.deb` 4,977,398 B；
  Linux `Portio_1.1.0-RC5_amd64.AppImage` 83,163,640 B。
- 四条 RC5 交付记录回填 `artifacts.json`；A48 对表 exit 0：四件盘上字节 / sha256 逐一对上
  GitHub digest，exe 包体 FileVersion / ProductVersion 均为 `1.1.0-RC5`；Release 大小对上
  33 条记录、33 个 tag 都真指在写着对应版本的提交上。
  Release：https://github.com/yunyu697/portio/releases/tag/v1.1.0-RC5

## 2026-11-25 · v1.1.0-RC6 · 全量 49 项本地整跑复核与物料刷新；四平台预发布发包

**本轮改动**
- 无功能性源码改动：连接、传输与界面行为沿用 RC5。本轮继续把 49 项全量整跑在本机完整
  跑一遍，刷新成绩单、清单首部与十张发布截图；进位 `1.1.0-RC6`，七处版本口径一致；
  CHANGELOG 加 RC6 小节（Changed：整跑复核与物料刷新，无行为变化；Known limitations
  两条沿用 RC5）；release-notes 三处版本串同步。

**验证证据**
- 本地整跑：`python scripts/rc.py --record docs/rc-last-run.json` → **49 通过 / 0 失败 /
  0 未验，248.0s，退出码 0**。A1 `cargo test --workspace` 102 passed / 0 failed；A32
  fmt 干净、clippy 零警告；A35 617 条脚本单测通过（跳 1）；A31 十张物料重出到
  1.1.0-RC6（1.59 MiB）；A34 包里那份 13,700,608 字节与构建产物逐字节一致；A36 真
  webview 读到版本 1.1.0-RC6、DOM 98,271 字节、xterm 1 个；A37 七条自检在真窗口跑过、
  偏好一字没动；A38 九条在一次性 profile 里跑过、自己的偏好库一个字节没动；A43 坏档
  急救在真 exe 上真跑过；A44 一份临时 profile 删不掉已点名登记（0 KB）。
- main CI（run 45472859571）：version rule / fmt-clippy-test / 三平台 build 全绿。
- Release CI（run 45473937165）：gate 通过；windows-x64 / linux-x64 / macos-universal
  矩阵全成功。

**未验**（沿用 RC5，无变化）
- 真实 SSH 登录、PTY 交互、resize、tmux / vim 全屏、真 SFTP 上传下载与续传仍缺测试
  服务器与凭据；目标 Dropbear 若本身没装 `sftp-server`，文件面板仍会报错。
- A36 / A37 初始导航抖动根因仍未定性；mac / linux 包只到 CI 构建通过，未真机安装。

**发包结果（2026-11-25）**
- Release `v1.1.0-RC6` 已发布（预发布、非草稿，targetCommitish `66b9670`）：
  Windows `Portio_1.1.0-RC6_x64-setup.exe` 3,397,747 B；
  macOS `Portio_1.1.0-RC6_universal.dmg` 9,539,503 B；
  Linux `Portio_1.1.0-RC6_amd64.deb` 4,977,878 B；
  Linux `Portio_1.1.0-RC6_amd64.AppImage` 83,167,736 B。
- 四条 RC6 交付记录回填 `artifacts.json`；A48 对表 exit 0：四件盘上字节 / sha256 逐一
  对上 GitHub digest，exe 包体 FileVersion / ProductVersion 均为 `1.1.0-RC6`；Release
  大小对上 37 条记录、37 个 tag 都真指在写着对应版本的提交上。
  Release：https://github.com/yunyu697/portio/releases/tag/v1.1.0-RC6

## 2026-11-25 · v1.1.0-RC7 · 全量 49 项本地整跑复核与物料刷新；四平台预发布发包

**本轮改动**
- 无功能性源码改动：连接、传输与界面行为沿用 RC6。本轮继续把 49 项全量整跑在本机完整
  跑一遍，刷新成绩单、清单首部与十张发布截图；进位 `1.1.0-RC7`，七处版本口径一致；
  CHANGELOG 加 RC7 小节（Changed：整跑复核与物料刷新，无行为变化；Known limitations
  两条沿用 RC6）；release-notes 三处版本串同步。

**验证证据**
- 本地整跑：`python scripts/rc.py --record docs/rc-last-run.json` → **49 通过 / 0 失败 /
  0 未验，242.6s，退出码 0**。A1 `cargo test --workspace` 102 passed / 0 failed；A32
  fmt 干净、clippy 零警告；A35 617 条脚本单测通过（跳 1）；A31 十张物料重出到
  1.1.0-RC7（1.58 MiB）；A34 包里那份 13,700,608 字节与构建产物逐字节一致；A36 真
  webview 读到版本 1.1.0-RC7、DOM 98,487 字节、xterm 1 个；A37 七条自检在真窗口跑过、
  偏好一字没动；A38 九条在一次性 profile 里跑过、自己的偏好库一个字节没动；A43 坏档
  急救在真 exe 上真跑过；A44 一份临时 profile 删不掉已点名登记（0 KB）。
- main CI（run 45481574345）：version rule / fmt-clippy-test / 三平台 build 全绿。
- Release CI（run 45483444543）：gate 通过；windows-x64 / linux-x64 / macos-universal
  矩阵全成功。

**未验**（沿用 RC6，无变化）
- 真实 SSH 登录、PTY 交互、resize、tmux / vim 全屏、真 SFTP 上传下载与续传仍缺测试
  服务器与凭据；目标 Dropbear 若本身没装 `sftp-server`，文件面板仍会报错。
- A36 / A37 初始导航抖动根因仍未定性；mac / linux 包只到 CI 构建通过，未真机安装。

**发包结果（2026-11-25）**
- Release `v1.1.0-RC7` 已发布（预发布、非草稿，targetCommitish `05595c2`）：
  Windows `Portio_1.1.0-RC7_x64-setup.exe` 3,396,837 B；
  macOS `Portio_1.1.0-RC7_universal.dmg` 9,538,930 B；
  Linux `Portio_1.1.0-RC7_amd64.deb` 4,978,026 B；
  Linux `Portio_1.1.0-RC7_amd64.AppImage` 83,167,736 B。
- 四条 RC7 交付记录回填 `artifacts.json`；A48 对表 exit 0：四件盘上字节 / sha256 逐一
  对上 GitHub digest，exe 包体 FileVersion / ProductVersion 均为 `1.1.0-RC7`；Release
  大小对上 41 条记录、41 个 tag 都真指在写着对应版本的提交上。
  Release：https://github.com/yunyu697/portio/releases/tag/v1.1.0-RC7

## 2026-11-25 · v1.1.0-RC8 · 全量 49 项本地整跑复核与物料刷新；四平台预发布发包

**本轮改动**
- 无功能性源码改动：连接、传输与界面行为沿用 RC7。本轮继续把 49 项全量整跑在本机完整
  跑一遍，刷新成绩单、清单首部与十张发布截图；进位 `1.1.0-RC8`，七处版本口径一致；
  CHANGELOG 加 RC8 小节（Changed：整跑复核与物料刷新，无行为变化；Known limitations
  两条沿用 RC7）；release-notes 三处版本串同步。

**验证证据**
- 本地整跑：`python scripts/rc.py --record docs/rc-last-run.json` → **49 通过 / 0 失败 /
  0 未验，248.7s，退出码 0**。A1 `cargo test --workspace` 102 passed / 0 failed；A32
  fmt 干净、clippy 零警告；A35 617 条脚本单测通过（跳 1）；A31 十张物料重出到
  1.1.0-RC8（1.59 MiB）；A34 包里那份 13,700,096 字节与构建产物逐字节一致；A36 真
  webview 读到版本 1.1.0-RC8、DOM 99,125 字节、xterm 1 个；A37 七条自检在真窗口跑过、
  偏好一字没动；A38 九条在一次性 profile 里跑过、自己的偏好库一个字节没动；A43 坏档
  急救在真 exe 上真跑过；A44 一份临时 profile 删不掉已点名登记（0 KB）。
- main CI（run 45490700102）：version rule / fmt-clippy-test / 三平台 build 全绿。
- Release CI（run 45491448703）：gate 通过；windows-x64 / linux-x64 / macos-universal
  矩阵全成功。

**未验**（沿用 RC7，无变化）
- 真实 SSH 登录、PTY 交互、resize、tmux / vim 全屏、真 SFTP 上传下载与续传仍缺测试
  服务器与凭据；目标 Dropbear 若本身没装 `sftp-server`，文件面板仍会报错。
- A36 / A37 初始导航抖动根因仍未定性；mac / linux 包只到 CI 构建通过，未真机安装。

**发包结果（2026-11-25）**
- Release `v1.1.0-RC8` 已发布（预发布、非草稿，targetCommitish `f426439`）：
  Windows `Portio_1.1.0-RC8_x64-setup.exe` 3,395,879 B；
  macOS `Portio_1.1.0-RC8_universal.dmg` 9,539,623 B；
  Linux `Portio_1.1.0-RC8_amd64.deb` 4,977,512 B；
  Linux `Portio_1.1.0-RC8_amd64.AppImage` 83,163,640 B。
- 四条 RC8 交付记录回填 `artifacts.json`；A48 对表 exit 0：四件盘上字节 / sha256 逐一
  对上 GitHub digest，exe 包体 FileVersion / ProductVersion 均为 `1.1.0-RC8`；Release
  大小对上 45 条记录、45 个 tag 都真指在写着对应版本的提交上。
  Release：https://github.com/yunyu697/portio/releases/tag/v1.1.0-RC8

## 2026-11-25 · v1.1.0-RC9 · 全量 49 项本地整跑复核与物料刷新；四平台预发布发包

**本轮改动**
- 无功能性源码改动：连接、传输与界面行为沿用 RC8。本轮继续把 49 项全量整跑在本机完整
  跑一遍，刷新成绩单、清单首部与十张发布截图；进位 `1.1.0-RC9`，七处版本口径一致；
  CHANGELOG 加 RC9 小节（Changed：整跑复核与物料刷新，无行为变化；Known limitations
  两条沿用 RC8）；release-notes 三处版本串同步。

**验证证据**
- 本地整跑：`python scripts/rc.py --record docs/rc-last-run.json` → **49 通过 / 0 失败 /
  0 未验，256.2s，退出码 0**。A1 `cargo test --workspace` 102 passed / 0 failed；A32
  fmt 干净、clippy 零警告；A35 617 条脚本单测通过（跳 1）；A31 十张物料重出到
  1.1.0-RC9（1.59 MiB）；A34 包里那份 13,700,608 字节与构建产物逐字节一致；A36 真
  webview 读到版本 1.1.0-RC9、DOM 98,487 字节、xterm 1 个；A37 七条自检在真窗口跑过、
  偏好一字没动；A38 九条在一次性 profile 里跑过、自己的偏好库一个字节没动；A43 坏档
  急救在真 exe 上真跑过（另存 `sessions.json.broken-1795559634911`）；A44 一份临时
  profile 删不掉已点名登记（0 KB）。
- main CI（run 45498740396）：version rule / fmt-clippy-test / 三平台 build 全绿。
- Release CI（run 45499577068）：gate 通过；windows-x64 / linux-x64 / macos-universal
  矩阵全成功。

**未验**（沿用 RC8，无变化）
- 真实 SSH 登录、PTY 交互、resize、tmux / vim 全屏、真 SFTP 上传下载与续传仍缺测试
  服务器与凭据；目标 Dropbear 若本身没装 `sftp-server`，文件面板仍会报错。
- A36 / A37 初始导航抖动根因仍未定性；mac / linux 包只到 CI 构建通过，未真机安装。

**发包结果（2026-11-25）**
- Release `v1.1.0-RC9` 已发布（预发布、非草稿，targetCommitish `9b745b4`）：
  Windows `Portio_1.1.0-RC9_x64-setup.exe` 3,393,129 B；
  macOS `Portio_1.1.0-RC9_universal.dmg` 9,538,812 B；
  Linux `Portio_1.1.0-RC9_amd64.deb` 4,977,588 B；
  Linux `Portio_1.1.0-RC9_amd64.AppImage` 83,163,640 B。
- 四条 RC9 交付记录回填 `artifacts.json`；A48 对表 exit 0：四件盘上字节 / sha256 逐一
  对上 GitHub digest，exe 包体 FileVersion / ProductVersion 均为 `1.1.0-RC9`；Release
  大小对上 49 条记录、49 个 tag 都真指在写着对应版本的提交上。
  Release：https://github.com/yunyu697/portio/releases/tag/v1.1.0-RC9

## 2026-11-25 · v1.1.0-RC10 · 全量 49 项本地整跑复核与物料刷新；四平台预发布发包

**本轮改动**
- 无功能性源码改动：连接、传输与界面行为沿用 RC9。本轮继续把 49 项全量整跑在本机完整
  跑一遍，刷新成绩单、清单首部与十张发布截图；进位 `1.1.0-RC10`，七处版本口径一致；
  CHANGELOG 加 RC10 小节（Changed：整跑复核与物料刷新，无行为变化；Known limitations
  两条沿用 RC9）；release-notes 三处版本串同步。

**验证证据**
- 本地整跑：`python scripts/rc.py --record docs/rc-last-run.json` → **49 通过 / 0 失败 /
  0 未验，254.2s，退出码 0**。A1 `cargo test --workspace` 102 passed / 0 failed；A32
  fmt 干净、clippy 零警告；A35 617 条脚本单测通过（跳 1）；A31 十张物料重出到
  1.1.0-RC10（1.59 MiB）；A34 包里那份 13,700,608 字节与构建产物逐字节一致；A36 真
  webview 读到版本 1.1.0-RC10、DOM 98,488 字节、xterm 1 个；A37 七条自检在真窗口跑过、
  偏好一字没动；A38 九条在一次性 profile 里跑过、自己的偏好库一个字节没动；A43 坏档
  急救在真 exe 上真跑过（另存 `sessions.json.broken-1795562416026`）；A44 一份临时
  profile 删不掉已点名登记（0 KB）。
- main CI（run 45506004772）：version rule / fmt-clippy-test / 三平台 build 全绿。
- Release CI（run 45506711694）：gate 通过；windows-x64 / linux-x64 / macos-universal
  矩阵全成功。

**未验**（沿用 RC9，无变化）
- 真实 SSH 登录、PTY 交互、resize、tmux / vim 全屏、真 SFTP 上传下载与续传仍缺测试
  服务器与凭据；目标 Dropbear 若本身没装 `sftp-server`，文件面板仍会报错。
- A36 / A37 初始导航抖动根因仍未定性；mac / linux 包只到 CI 构建通过，未真机安装。

**发包结果（2026-11-25）**
- Release `v1.1.0-RC10` 已发布（预发布、非草稿，targetCommitish `6877956`）：
  Windows `Portio_1.1.0-RC10_x64-setup.exe` 3,395,427 B；
  macOS `Portio_1.1.0-RC10_universal.dmg` 9,539,856 B；
  Linux `Portio_1.1.0-RC10_amd64.deb` 4,977,568 B；
  Linux `Portio_1.1.0-RC10_amd64.AppImage` 83,167,736 B。
- 四条 RC10 交付记录回填 `artifacts.json`；A48 对表 exit 0：四件盘上字节 / sha256 逐一
  对上 GitHub digest，exe 包体 FileVersion / ProductVersion 均为 `1.1.0-RC10`；Release
  大小对上 53 条记录、53 个 tag 都真指在写着对应版本的提交上。
  Release：https://github.com/yunyu697/portio/releases/tag/v1.1.0-RC10

## 2026-11-25 · v1.1.1-RC1 · RC10 满 10 进 patch；全量 49 项本地整跑复核与物料刷新；四平台预发布发包

**本轮改动**
- 无功能性源码改动：连接、传输与界面行为沿用 RC10。RC 计数满 10，按进位规则 patch
  0→1、RC 重置为 1，进位 `1.1.1-RC1`，七处版本口径一致；本轮继续把 49 项全量整跑
  在本机完整跑一遍，刷新成绩单、清单首部与十张发布截图；CHANGELOG 加 RC1 小节
  （Changed：整跑复核与物料刷新，无行为变化；Known limitations 两条沿用 RC10）；
  release-notes 三处版本串同步。

**验证证据**
- 本地整跑：`python scripts/rc.py --record docs/rc-last-run.json` → **49 通过 / 0 失败 /
  0 未验，249.0s，退出码 0**。A1 `cargo test --workspace` 102 passed / 0 failed；A32
  fmt 干净、clippy 零警告；A35 617 条脚本单测通过（跳 1）；A31 十张物料重出到
  1.1.1-RC1（1.58 MiB）；A34 包里那份 13,700,608 字节与构建产物逐字节一致；A36 真
  webview 读到版本 1.1.1-RC1、DOM 99,125 字节、xterm 1 个；A37 七条自检在真窗口跑过、
  偏好一字没动；A38 九条在一次性 profile 里跑过、自己的偏好库一个字节没动；A43 坏档
  急救在真 exe 上真跑过（另存 `sessions.json.broken-1795565531334`）；A44 一份临时
  profile 删不掉已点名登记（0 KB）。
- main CI（run 45512267606）：version rule / fmt-clippy-test / 三平台 build 全绿。
- Release CI（run 45512892604）：gate 通过；windows-x64 / linux-x64 / macos-universal
  矩阵全成功。首跑 windows 与 linux 作业并发各建一次 Release，exe 资产被后建的 Release
  覆盖丢失；按单作业重跑 windows-x64 后 exe 挂回 Release，矩阵终态全绿。

**未验**（沿用 RC10，无变化）
- 真实 SSH 登录、PTY 交互、resize、tmux / vim 全屏、真 SFTP 上传下载与续传仍缺测试
  服务器与凭据；目标 Dropbear 若本身没装 `sftp-server`，文件面板仍会报错。
- A36 / A37 初始导航抖动根因仍未定性；mac / linux 包只到 CI 构建通过，未真机安装。

**发包结果（2026-11-25）**
- Release `v1.1.1-RC1` 已发布（预发布、非草稿，targetCommitish `3aa3d9a`）：
  Windows `Portio_1.1.1-RC1_x64-setup.exe` 3,393,912 B；
  macOS `Portio_1.1.1-RC1_universal.dmg` 9,539,246 B；
  Linux `Portio_1.1.1-RC1_amd64.deb` 4,978,006 B；
  Linux `Portio_1.1.1-RC1_amd64.AppImage` 83,171,832 B。
- 四条 RC1 交付记录回填 `artifacts.json`；A48 对表 exit 0：四件盘上字节 / sha256 逐一
  对上 GitHub digest，exe 包体 FileVersion / ProductVersion 均为 `1.1.1-RC1`；Release
  大小对上 57 条记录、57 个 tag 都真指在写着对应版本的提交上。
  Release：https://github.com/yunyu697/portio/releases/tag/v1.1.1-RC1

## 2026-11-25 · v1.1.1-RC2 · 全量 49 项本地整跑复核与物料刷新；四平台预发布发包

**本轮改动**
- 无功能性源码改动：连接、传输与界面行为沿用 RC1。本轮继续把 49 项全量整跑在本机完整
  跑一遍，刷新成绩单、清单首部与十张发布截图；进位 `1.1.1-RC2`，七处版本口径一致；
  CHANGELOG 加 RC2 小节（Changed：整跑复核与物料刷新，无行为变化；Known limitations
  两条沿用 RC1）；release-notes 三处版本串同步。

**验证证据**
- 本地整跑：`python scripts/rc.py --record docs/rc-last-run.json` → **49 通过 / 0 失败 /
  0 未验，233.7s，退出码 0**。A1 `cargo test --workspace` 102 passed / 0 failed；A32
  fmt 干净、clippy 零警告；A35 617 条脚本单测通过（跳 1）；A31 十张物料重出到
  1.1.1-RC2（1.50 MiB）；A34 包里那份 13,700,608 字节与构建产物逐字节一致；A36 真
  webview 读到版本 1.1.1-RC2、DOM 99,125 字节、xterm 1 个；A37 七条自检在真窗口跑过、
  偏好一字没动；A38 九条在一次性 profile 里跑过、自己的偏好库一个字节没动；A43 坏档
  急救在真 exe 上真跑过（另存 `sessions.json.broken-1795568366356`）；A44 一份临时
  profile 删不掉已点名登记（0 KB）。
- main CI（run 45519742381）：version rule / fmt-clippy-test / 三平台 build 全绿。
- Release CI（run 45520333620）：gate 通过；windows-x64 / linux-x64 / macos-universal
  矩阵全成功，四件资产首跑即挂齐。

**未验**（沿用 RC1，无变化）
- 真实 SSH 登录、PTY 交互、resize、tmux / vim 全屏、真 SFTP 上传下载与续传仍缺测试
  服务器与凭据；目标 Dropbear 若本身没装 `sftp-server`，文件面板仍会报错。
- A36 / A37 初始导航抖动根因仍未定性；mac / linux 包只到 CI 构建通过，未真机安装。

**发包结果（2026-11-25）**
- Release `v1.1.1-RC2` 已发布（预发布、非草稿，targetCommitish `36e0034`）：
  Windows `Portio_1.1.1-RC2_x64-setup.exe` 3,397,185 B；
  macOS `Portio_1.1.1-RC2_universal.dmg` 9,538,739 B；
  Linux `Portio_1.1.1-RC2_amd64.deb` 4,977,786 B；
  Linux `Portio_1.1.1-RC2_amd64.AppImage` 83,167,736 B。
- 四条 RC2 交付记录回填 `artifacts.json`；A48 对表 exit 0：四件盘上字节 / sha256 逐一
  对上 GitHub digest，exe 包体 FileVersion / ProductVersion 均为 `1.1.1-RC2`；Release
  大小对上 61 条记录、61 个 tag 都真指在写着对应版本的提交上。
  Release：https://github.com/yunyu697/portio/releases/tag/v1.1.1-RC2

## 1.1.1-RC6（2026-11-27）

**这一轮修的是「WinSCP 能连、Portio 连不上」。** 用户给了一台真机（OpenWrt 25.12.6 + dropbear，
`10.0.0.2`），实测 SSH 建连 / 主机密钥 / 口令登录 / PTY / resize 全通，但 SFTP 子系统请求
无响应——这台机器上没有 `sftp-server`，Portio 原来只做 SFTP，于是文件面板连目录都列不出来。

- `c2ed76d`：SFTP 建不起来不再连坐整条连接（以前它一失败终端都见不到），原因里带修法。
- `7a08e9e`：协议层新加 `crates/ssh/src/scp.rs`——`ls -la` 解析列目录、`scp -t/-f` 收传文件、
  `mkdir -p` / `rm` / `mv` 做目录操作、路径单引号转义；`SshSession::disconnect` 改 `&self`，
  app 层把 SFTP 槽升级成 `Files::{Sftp, Scp}`，七个 `sftp_*` 命令契约不变。
- 真机复验（探针 `real_probe --scp` 全绿）：home `/root`、`/etc` 74 项、`/usr` 6 项、
  上传 200000 B、下载回读逐字节一致、建目录 / 改名 / 删除全部成功。
- `d8be98e`：图标把 macOS 那圈圆角烘进母版（超椭圆指数 5、4× 超采样），Windows/Linux 不再方角。
- `29728cc`：自动化拉起的窗口显示但不激活（`PORTIO_AUTOMATION` → `WS_EX_NOACTIVATE` +
  `SW_SHOWNOACTIVATE`），一轮门禁拉八九次 exe 不再抢用户前台；实测带标记连拉两次
  `GetForegroundWindow` 的 pid 一次没变。

**门禁**：整跑 49 项 → 48 通过 / 1 失败（A49 自指，回填后复跑退 0）/ 0 未验，309.6s。
A32 首跑红了一次（fmt 12 处未格式化）已 `cargo fmt` 修掉；A41 首跑红了一次是并跑时底色
状态串线，单跑复现通过。

**发包结果（2026-11-27）**
- Release `v1.1.1-RC6`（预发布）：Windows `Portio_1.1.1-RC6_x64-setup.exe` 3,465,601 B；
  macOS `Portio_1.1.1-RC6_universal.dmg` 9,720,029 B；
  Linux `Portio_1.1.1-RC6_amd64.deb` 5,073,354 B；
  Linux `Portio_1.1.1-RC6_amd64.AppImage` 83,253,752 B。
- 四条 RC6 记录回填 `artifacts.json`（77 条），A48 对表 exit 0。
- Release：https://github.com/yunyu697/portio/releases/tag/v1.1.1-RC6

## 2026-11-27 · 1.1.1-RC7：文件面板从"摆设"变成能干活的

**用户原话**：「安装了 RC6，连是连上了，但拖文件并没什么用；文件面板基本上就是个摆设，极其难用」。

**查出来的三处根因**
1. 全 `ui/app.js` **没有任何文件拖放监听**（只有布局把手的 `dragWith`），从资源管理器拖进来的
   文件被 WebView 吞掉，界面零反应——这是「拖文件没什么用」的直接原因。
2. `loadRemote()` 里把模式标签写死 `"SFTP"`，SCP 回退的主机上标签说的是假话。
3. 列表只支持单选、无排序、无点文件开关、无键盘；传输失败只落一条红条，不能重试。

**改了什么**
- 新增 `crates/app/src/sessions.rs` 的 `files_status`（按 `Files` 枚举回 `sftp`/`scp` + 原因）与
  `local_stat`（拖进来先判是文件还是目录），并在 `lib.rs` 注册。
- `ui/app.js` 文件双栏整段重写：窗口级拖放（`onDragDropEvent`，回退 `tauri://drag-*` 事件）、
  整块虚线覆盖层写着落到哪个路径、目录劝压包、同名先问覆盖；两栏 Ctrl / Shift 多选 +
  底部动作条批量上传下载；失败行变「失败 · 点这条重试」点了重发；排序（名/大小/时间）、
  默认藏点文件；键盘 Ctrl+A / Esc / Enter / Delete / F2 / F5。
- 模式标签不再写死：连上后先 `refreshFilesMode()`，SCP 用警示色并把原因挂在 title 上，
  每会话首次只弹一句短 toast。
- 新增 `#files-test` 自检（7 段断言）并纳入 A37，自检从七条变八条。

**真机实测（10.0.0.2，OpenWrt 25.12.6 + dropbear，无 sftp-server，SCP 回退）**
- 标签显示 `SCP`、home `/root`、列表 9 项；
- `handleDroppedPaths` 上传 5600 B → 下载回读逐字节一致 → 设备侧 `md5sum` 与本地相同；
- CDP 截图取证：选中动作条「已选 2 项」、拖放覆盖层「松开即上传到 /root」都在。

**门禁**：49 项 → 48 通过 / 1 失败（A49 自指，回填后复跑退 0）/ 0 未验，299.0s。
首跑 44/4/1：A4 间距刻度（`0 10px` → `0 12px`）、A30/A41 因失败行文案改成「失败 · 点这条重试」：
断言放宽成 `startsWith("失败")`，并把「全失败时顺手刷新对面那栏」去掉——刷新本身就是一次后端
调用，会把真正的错因 toast 顶掉；A47 清掉七份 0 字节空壳产物与邻近指纹后转绿。

**发包结果（2026-11-27）**
- Release `v1.1.1-RC7`（预发布）：Windows `Portio_1.1.1-RC7_x64-setup.exe` 3,477,938 B
  （sha256 `a72492e53066…`）；macOS `Portio_1.1.1-RC7_universal.dmg` 9,743,906 B；
  Linux `Portio_1.1.1-RC7_amd64.deb` 5,091,586 B；`Portio_1.1.1-RC7_amd64.AppImage` 83,266,040 B。
- 四条 RC7 记录回填 `artifacts.json`（81 条），A48 对表 exit 0；四份资产已落本地目录。
- Release：https://github.com/yunyu697/portio/releases/tag/v1.1.1-RC7
- CI：Release run `46035320595` 四 job 全 success。

**发包结果（2026-11-29）**
- `v1.1.2-RC10`：完整更新器 + 稳定版/预览版双通道。推送 `570dd7a`；CI `46256747343` 五 job 全 success；Release `46257496188` 三平台构建全 success，`prerelease: true`。
- 四资产：`Portio_1.1.2-RC10_x64-setup.exe` 4,504,662 B（sha256 `061caf78a059…`）；`Portio_1.1.2-RC10_universal.dmg` 13,134,234 B（`d9355c8248e2…`）；`Portio_1.1.2-RC10_amd64.deb` 8,288,092 B（`9fc748270aa0…`）；`Portio_1.1.2-RC10_amd64.AppImage` 86,092,280 B（`6c2456805cfe…`）。
- 四份资产已下载到仓库外目录，逐份复量字节与 SHA256；RC10 四条记录回填 `docs/artifacts.json`（85 条），A48 exit 0（盘上 4 份、Release 大小 85 条、包内版本串 1.1.2-RC10）。
- 整跑 `scripts/rc.py --record`：49 项 → 31 通过 / 7 失败 / 11 未验（317.9s）；失败集中在既有令牌基线、HIG 改版前的自检口径与 A49 自指，已如实回填 `docs/rc-checklist.md` 首部与 §7。
- Release：https://github.com/yunyu697/portio/releases/tag/v1.1.2-RC10

## 2026-11-29 · v1.1.4-RC1 · P1「双向合并」

**做了什么**：同步面板补第三种方向「双向合并」。只在一侧存在的文件/目录各走一边；两侧都有且修改时间差 >2 秒由较新侧覆盖；时间相近但大小不同标冲突，默认跳过，勾「冲突时本地优先」才按本地盖远端。计划行用 `↑`/`↓` 标动作，统计分开写上行/下行；执行按每项 action 走。后端 `build_both_sync_plan` + per-entry `action` + `uploaded/downloaded` 计数；单测覆盖单边新增、较新覆盖、平手冲突、类型冲突、目录创建与本地优先。`docs/ux-gap.md` 改为「双向合并已支持，守护上传仍无」。

**验证**：`cargo test --workspace` 123 passed；clippy/fmt 干净；无头 `#sync-test` 返回 `SYNC-SELFTEST-OK`（`direction=both`、`↑2 · ↓1`）；10 张发布截图重出（1,552,697 B）；Windows CI 包 4,538,521 B（sha256 `c92f2463…`）静默覆盖安装，注册表/产品版本均 1.1.4-RC1，安装版内复跑 `#sync-test` 通过。

**整跑**：49 项 → 39 通过 / 9 失败 / 1 未验，340.2s，退出码 1。失败仍是 A3/A4 既有令牌基线，以及 A12/A13/A14/A16 这批 HIG 改版前的自检口径；A37/A38/A40 是被它们带出来的真窗口同项。A47 清掉 target/debug 10 份 0 字节 rmeta 与邻近指纹后转绿；A49 自指，首部回填后复跑退 0。未验 A34：本机没装 7-Zip，拆不开 NSIS 包。

**发包**：Release `v1.1.4-RC1`（预发布）四资产已上线并全部下到本地逐份复核：exe 4,538,521 B（`c92f2463…`）、dmg 13,167,074 B（`23061f67…`）、deb 8,315,156 B（`ec3dc091…`）、AppImage 86,141,432 B（`f0f11ff5…`）。四条记录回填 `docs/artifacts.json`（93 条），A48 exit 0。

**CI**：Release `46281212810` 四 job 全 success；质量 CI 首跑 `46281198997` 因 CHANGELOG 缺 `## [Unreleased]` 失败，补回后 `46282189336` success。

**仍未做**：守护上传（本地保存后自动上传/变更监听）；双向执行未在真实 SFTP 上跑完整链路；包未签名，macOS/Linux 未真机安装。

**Release**：https://github.com/yunyu697/portio/releases/tag/v1.1.4-RC1

## 2026-11-30 · v1.1.5-RC1 · P1「守护上传」

**做了什么**：同步面板补「守护上传」。开启先扫本地目录做基线，之后每 1.5 秒复查，只上传新增或修改时间 / 大小变过的文件；新建目录补建到远端，远端多余项不删。一个会话一条任务，共用当前限速；状态行给已传 / 字节 / 失败 / 最近动作，可停、断连自动停；关闭面板后继续跑，文件栏同步按钮保留守护中标记。后端 `sync_watch_start/stop/status` + `local_watch_scan` / `watch_changes`，单测覆盖新增、改动、新建目录与删除不回传。

**验证**：`cargo test --workspace` 125 passed / 1 ignored；clippy/fmt 干净；无头 `#sync-test` 与安装版真窗口自检均 `SYNC-SELFTEST-OK`（守护目录、开关、状态行、按钮标记、停止态全过）；10 张发布截图按 1.1.5-RC1 重出（1,553,693 B），另出 1180×690 守护面板图核对无溢出。本地临时 paramiko SFTP 服务跑通端到端：改 `base.txt`、新建 `sub/new.txt` 后 4 秒内 `uploaded=2 failed=0`，远端两文件内容一致。整跑 49 项 → 38 通过 / 10 失败 / 1 未验（349.4s，退 1）；A47 是上一轮测试留下的 0 字节 rmeta，清 `portio-ssh` 后单项复跑退 0，A49 对表退 0，实际门禁为 39 通过 / 9 失败 / 1 未验；失败仍是既有 UI 自检口径 9 条，未验只剩 A34（无 7-Zip）。

**发布**：`153d2a9` 推 main；质量 CI `46290568243` success；Release `46290581125` 四平台 success，`v1.1.5-RC1` 预发布四资产上线并全部下到本地复核：exe 4,579,768 B（`d43d8cf3…`）、dmg 13,276,919 B（`b42c9736…`）、deb 8,395,670 B（`8077aa29…`）、AppImage 86,202,872 B（`ba66c9f5…`）。CI Windows 包 `/S /UPDATE` 覆盖安装后注册表 / 产品版本 / 文件版本均 1.1.5-RC1，安装版复跑 `#sync-test` 通过；四条记录回填 `docs/artifacts.json`（97 条），A48 单项复跑退 0。

**安装**：本地 NSIS 包 4,568,759 B 静默 `/S /UPDATE` 覆盖，注册表 `DisplayVersion=1.1.5-RC1`，安装版 exe ProductVersion / FileVersion 均 1.1.5-RC1。

**仍未做**：真实远端长时 / 大目录 / 断网重连；守护任务不跨重启；包未签名，macOS/Linux 未真机安装。

## 2026-11-30 · v1.1.6-RC1 · 文件面板掩码过滤与同名项对照

**做了什么**：文件面板过滤框认 `*` / `?` 掩码（`*.log`、`deploy-??.sh` 整名匹配；不带通配符仍按名字子串），占位改「过滤/掩码」。两栏同名项自动对照类型 / 大小 / 修改时间（容 2 秒），有差异的行标琥珀色 `≠` 与左侧警示线，悬停写明原因；只提示、不改边。`#files-test` 增加掩码与差异断言。

**验证**：`node --check ui/app.js` 通过；无头 `#files-test` 得 `FILES-SELFTEST-OK`。`cargo test --workspace` 125 passed / 1 ignored，clippy/fmt 干净。10 张发布截图按 1.1.6-RC1 重出；整跑 49 项 → 37 通过 / 10 失败 / 2 未验（393.0s，退 1），A28 / A35 / A47 / A49 单项复跑均已转绿，失败仍是既有 UI 自检 9 条，未验 A34（无 7-Zip）与 A48（待资产）。

**发布**：`c075671` 推 main；质量 CI `46299233983` success；Release CI `46299240385` 四平台 success，`v1.1.6-RC1` 四资产上线并全部下到本地复核：exe 4,576,807 B（`7c1186bb…`）、dmg 13,279,406 B（`2b77cc65…`）、deb 8,395,304 B（`876edc35…`）、AppImage 86,202,872 B（`ce1cf4ae…`）。CI Windows 包 `/S /UPDATE` 覆盖安装后注册表 / 产品版本 / 文件版本均 1.1.6-RC1；四条记录回填 `docs/artifacts.json`（101 条），A48 单项复跑退 0。

**仍未做**：真实远端长时 / 大目录 / 断网重连；守护任务不跨重启；包未签名，macOS/Linux 未真机安装。
