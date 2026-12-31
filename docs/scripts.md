# 脚本台账（`scripts/` 里每个脚本谁在用）

判据在 `scripts/check_scripts.py`（门禁 **A58**）：`scripts/` 下每个 `*.py` / `*.ps1` 必须是下面五类之一，
否则红——删掉，或者登记进这一页。反过来也查：这一页点名的文件若已不在盘上，同样红。
它还顺带核 `rc.py` 自己的接线（计划表 / 分发处 / 首部编号三段对得上），见「`rc.py` 的三段接线」一节。
第三条：**自己开文件往 `docs/shots/` 写图的脚本必须调 `sync_manifest_bytes()`**，否则红——
图换了却不烙当前 `ui/` 指纹，A31 只看得出「字节对得上」，分不清「没真重拍」还是「拍了没登记」。
（走 `App.shot()` 的脚本不碰路径，不受这条约束。）

五类：**测试**（`test_*.py`，A35 的 discover 跑到）／**库**（被别的脚本 import）／**门禁**（`rc.py` 里点名调）／
**流水**（`.github/workflows/*.yml` 里跑）／**入口**（这一页登记，人直接跑）。

登记的写法就一句：**怎么跑 + 干什么 + 什么时候跑**。半年没跑不算罪，没人提才算孤儿。

## 人直接跑的入口

| 脚本 | 怎么跑 | 干什么 | 什么时候跑 |
| --- | --- | --- | --- |
| `scripts/rc.py` | `python scripts/rc.py` / `python scripts/rc.py A31` | 自动化回归总入口（A1–A67），单跑某一项也行 | 每轮改完、发版前整跑 |
| `scripts/shots.py` | `python scripts/shots.py [--only a,b] [--theme light,dark] [--sync]` | 出发布截图（基础场景 × 明暗），顺手写 `docs/shots/manifest.json` 与每条的 `takenAt` + 界面指纹 `ui`；带 sync 开关时只对齐字节数，**不改 `takenAt` / `ui`、不重拍** | 界面变了要重出物料时（A31 会核图是不是这套界面拍的） |
| `scripts/shots_round.py` | `python scripts/shots_round.py [--check]` | 把 `docs/shots/rounds.json` 的标签台账并进截图清单（e2e 重拍的图按盘上刷字节） | e2e 跑完、换图之后 |
| `scripts/alpha3_e2e.py` | `python scripts/alpha3_e2e.py` | 真链路 e2e 大盘（起假 SSH/SFTP、开真窗口、走 CDP 断言，含证据图） | 每轮功能改动后；A52 也调它 |
| `scripts/alpha4_e2e.py` | `python scripts/alpha4_e2e.py [--no-shots] [--json PATH]` | 同步 / 双向合并 / 守护上传 / 分屏 / 远端移动的专项 e2e（G6、G7、F7 的取证脚本），37 条；拍完自己记账（字节 + `takenAt`） | 动到同步、分屏或移动时按需；RC 的 A67 每轮跑一次（跑时不拍图） |
| `scripts/files_e2e.py` | `python scripts/files_e2e.py [--no-shots] [--json PATH]` | 文件操作真链路（G1 / G2 / G3 / G12），11 条：假 SSH/SFTP 服务端 + 界面自己的动作，结论站在服务端磁盘上核；拍完自己记账 | 动到文件操作、编辑、预发布态时按需；RC 的 A66 每轮跑一次（跑时不拍图） |
| `scripts/auth_e2e.py` | `python scripts/auth_e2e.py [--no-shots] [--json PATH]` | 认证与密钥真链路（F2 / F1），16 条：一台只挂 keyboard-interactive 的假服务器 + 一台把 exec 交给本机 Git Bash 真跑的假服务器，判据落在服务器侧事件与 `authorized_keys` 字节上 | 动到认证、密钥生成或部署公钥时按需；RC 的 A69 每轮跑一次（跑时不拍图） |
| `scripts/real_e2e.py` | `python scripts/real_e2e.py [--group pty/sftp/multi/all]` | T28 真 OpenSSH 日常回归（连本机 WSL Debian 真 sshd），35 条：pty 16 条（公钥握手、`$TERM`、`stty size` 对 xterm 行列、vim 全屏与运行中缩窗 `:set columns?`、tmux 状态栏与扣 1 行 `stty size` 及运行中缩窗/拉回、htop 全屏与 `q` 退出）；sftp 13 条（文件面板列真目录、256 KB 上传、128 KB 下载、512 KB 上传/下载续传各验首帧进度 ≥ 200 KB 且 sha256 对、含子目录目录上传）；multi 6 条（同主机两标签并行，A `sleep 3` 时 B 先回，断开 A 后 B 照常）。环境变量 `PORTIO_REAL_KEY`（默认 `%USERPROFILE%\.ssh\portio-real-ed25519`）、`PORTIO_REAL_USER`（默认 tyler）、`PORTIO_REAL_HOST/PORT`，sftp 组要 `PORTIO_REAL_WSL`；收尾按跑前字节收回产品数据并清远端/本地临时文件 | 动到终端 PTY、SFTP 传输/续传、多标签或做真服务器回归时 |
| `scripts/release_assets.py` | `python scripts/release_assets.py v<版本>` | 发版收口一条命令：下载四资产 → 核 sha256/字节 → 并 `docs/artifacts.json` → 跑 A48 | 每次发版 |
| `scripts/rename_e2e.py` | `python scripts/rename_e2e.py [--no-shots] [--json PATH]` | 批量重命名真链路（T10 / F8），14 条：菜单入口、序号/正则/前后缀三档预览、冲突与非法名挡住、真落盘、取消不落盘、部分成功（目标已存在被后端挡下）、互换名两段预挪 | 动到批量改名或文件栏多选时；RC 的 A73 每轮跑一次（跑时不拍图） |
| `scripts/coverage_e2e.py` | `python scripts/coverage_e2e.py [--no-shots] [--json PATH]` | 覆盖补条真机取证（T12 / T13），16 条：提示条折叠态、两格上限与比例夹取、菜单夹视口、播放条只报取回、拖放三态、进度轨三处同高、三档密度行高、字号档只放大文字 | 动到提示条/视图区/菜单/播放条/拖放/进度轨/密度/字号时；RC 的 A74 每轮跑一次 |
| `scripts/release_gate.py` | `python scripts/release_gate.py` | 发版前的闸：版本一致性 + 改动范围检查 | tag 之前（流水里也跑） |
| `scripts/preflight.py` | `python scripts/preflight.py` / 加参数 `--fix` | 出包前置闸：`cargo fmt --all --check` 不干净就红（带 `--fix` 时先就地 `cargo fmt --all` 再复查），8 秒跑完 | **`tauri build` 之前**（A32 也查 fmt，但排在整份回归第 32 位，包早出来了） <!-- token-ok: preflight 的命令行开关名不是 CSS 令牌 --> |
| `scripts/set_version.py` | `python scripts/set_version.py <版本>` | 一处改版本号，五个落点一起写 | 升版 |
| `scripts/render_design.py` | `python scripts/render_design.py --all-entries` | 按 `design/render/frames.json` 重渲稿侧帧（A55 就是跑它） | 改设计稿之后 |
| `scripts/app_icon.py` | `python scripts/app_icon.py` | 由一张主图生成各尺寸 ico / png | 换图标 |
| `scripts/make_mac_icon.py` | `python scripts/make_mac_icon.py` | 生成 macOS 的 icns（`check_mac_icon.py` 核它） | 换图标、出 dmg 前 |
| `scripts/install_quiet.py` | `python scripts/install_quiet.py <setup.exe>` | 静默装一次安装包（A56 复用它） | 手动复现更新流程 |
| `scripts/queue_shots.py` | `python scripts/queue_shots.py` | 单拍传输队列那几张图 | 只动队列界面、不想整片重拍 |
| `scripts/latency_proxy.py` | `python scripts/latency_proxy.py` | 给 SSH 端口加固定延迟的垫片（分片实测用，`alpha3_e2e.py` 也会起） | 量分片策略 |
| `scripts/skin_spec_check.py` | `python scripts/skin_spec_check.py` | 注册值与皮肤 CSS 逐项对（61 项：令牌、控件高、弹窗宽、高亮带内缩、Windows 三钮、块级间距刻度、分段控件对齐、终端内衬与边界、门厅宽窗 1004 与缝 44 与断点 1100）；`:root[data-os=windows]` 在皮肤里有两块，合并取值 | 动样式令牌；RC 的 A77 每轮跑一次 |
| `scripts/gate_layout_check.py` | `python scripts/gate_layout_check.py [--shots DIR]` | 门厅宽窗布局（T15，见 design-spec §21），6 条：1180/1920/2560 并两栏且缝≥40、内容宽到 1004 上限且左右对称、760×520 仍单列不溢出、空态不并栏、满 20 条不竖向滚动；读数来自装好的那份 exe + CDP。`--shots` 顺手把 1180×690（满 8 条）与 760×520（满 3 条）两档机侧原图存到给定目录，给「稿侧渲染 + 机侧截图」对稿用（图不写仓库） | 动门厅结构或宽窗布局；要对稿取机侧原图；RC 的 A76 每轮跑一次 | <!-- token-ok: --shots 是脚本参数，不是 CSS 令牌 -->
| `scripts/perf_list.py` | `python scripts/perf_list.py` | 万级目录首屏实测（T23）：造 12,000 文件 + 20 目录（共 12,020 项），三轮各起一台应用 + 一台服务端，页面内计时 `sftp_list` / `ls('/huge')` / 滚到底第二页；测台按真 OpenSSH 口径（`LazySFTPServer` 在 OPENDIR 只取名字、每次 READDIR 现算 16 条），断言首屏与第二页中位都 ≤200 ms、每轮读完总量 12,020；收尾自己删掉 12k 目录，每轮顺手报当时 CPU 忙闲（忙时测台自己也慢三倍，数飘先看这一栏） | 动目录列举链路；RC 的 A78 每轮跑一次 |
| `scripts/workarea_check.py` | `python scripts/workarea_check.py` | 核窄窗口 / 贴边 / 溢出这类几何判据 | 动布局 |
| `scripts/settings_layout_check.py` | `python scripts/settings_layout_check.py` | 设置页八页的行几何（11 条，见 design-spec §9；A65 就是跑它） | 动了设置页任何一行 |
| `scripts/refresh-icon-cache.ps1` | `pwsh -File scripts/refresh-icon-cache.ps1` | 救急用：停 Explorer → 删 `iconcache_*.db` → 重启 → `ie4uinit -show`（安装不再自动刷缓存，只在图标没更新时手动跑一次） | 装完新图标迟迟不生效 |
| `scripts/icon_fit.py` | `python scripts/icon_fit.py --inspect <png>` / `--fix <src> <outdir>` | 按 alpha 求内容包围盒、裁掉画布透明留白后按目标留白重排，出各尺寸 png + ico（只吃标准库） | 换了主图、图标在桌面上显得偏小；或想量现有 PNG 实际占了多少画布 |

## 由 `rc.py` 调的门禁本体

`check_versions.py`（三处版本一致）、`check_changelog.py`（版本小节排版）、`check_changelog_facts.py`（这一版改的东西都写进更新内容）、
`check_artifact_manifest.py`（交付物溯源，A48）、`check_rc_record.py`（RC 成绩单）、`check_site.py`（站点页，A28）、
`check_mac_icon.py`（icns）、`check_disk.py`（盘余，A54）、`check_stale_artifacts.py`（假新鲜产物）、
`check_scripts.py`（本页的门禁，A58）、`check_doc_refs.py`（文档引用对账，A59）、
`check_ui_colors.py`（界面色值来自令牌，A60）、`check_doc_tokens.py`（文档令牌名对账，A61）、`check_ui_coverage.py`（元素覆盖矩阵，A62）、
`check_ui_scale.py`（控件尺寸、间距、圆角、并排行与字号分档，A63）、
`check_ui_contrast.py`（文字与底色的对比，A64；含四条使用面反向核：`--text-4` 不许当 `color`、`--text-off` 只许在禁用态、整句说明不许用提示档、四个主题块里十三支文字与底色令牌一处不缺且同名同值）、
`check_ui_wording.py`（界面文案正式化，A68；词表 25 条收「点一下 / 先删一条 / 语气词 / 第二人称」四类，宽词不误伤，内部串用 `wording-ok:` 交代），
`settings_layout_check.py`（设置页八页的行几何，A65；11 条量的是几何不是色值——八页不溢出、行内开关控件右缘同一条线、不许有元素被压成窄条（宽<24 且高>60）、说明句与行名左缘齐、关于页值列同一左缘且行名与值首行上下齐、键位页三段共用同一对键位轨道、站点页说明与输入行间距≥6、八页同一个右缘，再切字号大+紧凑重量一遍）、
`update_cycle_check.py`（更新整圈，A56）、`theme_live_check.py`（跟随系统，A57）、
`skin_spec_check.py`（注册值与 CSS 对账，A77）、`gate_layout_check.py`（门厅宽窗，A76）、
`perf_list.py`（万级目录首屏，A78）。

## `rc.py` 的三段接线（同一批改完）

加或删一条门禁时，`rc.py` 里有**三处**必须一起动，缺一处就红：

1. **计划表**——`main()` 里的 `plan = [(号, 说明, 是否跑), …]`；
2. **分发处**——`elif code == "Ax"` 那个分支；
3. **模块首部那行**——`对应 docs/rc-checklist.md §1 的 A1–Ax`。

第 3 处看着像注释，其实是四条 `test_rc_*.py` 的真值来源（它们拿「首部最大号 == 计划表最大号」判接线完整）。
A58 现在自己也核这三段：计划表重号、计划表点名而分发处没分支、分发处有分支而计划表没点名、
首部没跟着进位，四种都判红并点名到号。

来历：1.4.9-Alpha6 加 A58 时前两处进了、首部还写着 A57，单跑门禁和四道文档门禁全绿，
整库 703 条单测却有 4 红（`57 != 58`）——门禁只覆盖自己看得见的两段，抓不到叙事行。
这一版把这条从「靠人记」改成机器判，顺带查出 A28 早被从计划表里摘掉、`elif` 分支和 `check_site.py` 还留着
（它的检查本身是绿的），已按「它还在用」重新接回计划表。

## 被复用的库

`version.py`（版本号的唯一读法）、`check_versions.py`（也被 `release_assets.py` 用）、`vdesktop.py`（把被测应用放进私有桌面）、
`ux_smoke.py`（CDP 通道）、`ssh_e2e.py` / `files_e2e.py`（假 SSH/SFTP 服务端）、`icon_fit.py`（图标包围盒测量）、
`release_assets.py`（`shots_round.py` 借用它的 `current_version`）、`shots_round.py`（`rc.py` 的 A31 借用它的台账校验）、
`shots_manifest.py`（拍图记账：`alpha3_e2e.py` / `alpha4_e2e.py` / `files_e2e.py` 拍完一张就把字节数、`takenAt`
与界面指纹 `ui` 写进 `docs/shots/manifest.json`；A31 的「图是不是这套界面拍的」只认那个指纹——内容哈希，
不认 mtime 与提交顺序，DT-2215）。

## 测试

`test_*.py` 由 A35 用 `python -m unittest discover -s scripts -p "test_*.py"` 全跑；一条都没跑到也算红。

## 一次性的东西不留在 `scripts/`

现场量完就再没人碰的探针（量桌面图标占位这类）不占这个目录：结论写进文档或台账，脚本删掉，
要看过程翻 git 历史。门禁 A58 就是拦这个。
