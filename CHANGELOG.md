# Changelog

格式遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，
版本号遵循 [SemVer](https://semver.org/lang/zh-CN/)。

## [Unreleased]

下一版在整理中；最近发布的改动见下方 `[1.5.0-Alpha1]`。

## [1.5.0-Alpha1] - 2026-12-25

只挂 keyboard-interactive 的机器（RHEL 系、多数堡垒机）以前永远登不进去：产品只会发
password 与 publickey，服务器一个都不认，用户看到的是「密码被拒绝」——明明口令是对的。
这一版把这条路打通，并顺手把「造钥匙、把公钥送到对面」两步收进界面。

版本号进位到 1.5.0：本批是两整块能力（认证方式 + 密钥管理），不是修补，按点位进位。
（版本脚本的规则是补丁位 0–10，1.4.11 不合规。）

### Added

- **keyboard-interactive 认证 `F2`**：`authenticate` 在 password 被拒后，若服务器还留着
  keyboard-interactive（或压根只挂这一种），就转交互认证；多轮一问一答最多 8 轮。
  口令 + 动态码这类两问，第一问不回显时用已填的口令自动答（只答一次），其余一律问人——
  猜错会锁账号，宁可多一步。
- **只挂交互认证也能连**：口令与私钥都留空时走 `AuthMethod::Interactive`，凭据全靠现场问；
  跳板机同款。以前这种情况直接报「缺少认证方式」。
- **服务器提问弹窗**：服务器问几项就摆几行，`echo=false` 用口令框；标题与说明用服务器原话，
  不加工。三分钟没人答自动放弃并断开，不留半连会话；点「取消」＝这次连接作废。
- **生成密钥 `F1`**：连接弹窗与补全信息弹窗各有一个「生成…」，ed25519 / rsa-3072 二选一，
  写 OpenSSH 格式到 `~/.ssh`，同名自动顺延 `-2`、`-3`，**绝不覆盖**；生成完把私钥路径填回表单。
  Unix 上私钥落盘 0600；Windows 靠用户 profile 的 ACL 继承。
- **部署公钥到这台 `F1`**：终端条 ⋯ →「部署公钥到这台…」，用已连接会话把公钥追加到远端
  `~/.ssh/authorized_keys`。已经在里面就一个字节都不写，只追加不重写，不碰既有权限制
  （StrictModes 下改权限反而会把登录弄坏）。只有私钥、没有 `.pub` 时现导公钥。

### Fixed

- **`~/.ssh/authorized_keys` 只追加**：公钥行按白名单校验后才进远端命令（只允许字母数字与
  `+/=@._-` 与空格），单引号、换行、反引号一律拒绝——那串最终要进 shell。
- **A31 的「图是不是这套界面拍的」改按内容判**：原先比 `takenAt` 与 `ui/` 最后一次改动的
  时间，而 `git add` 规范化行尾会把 ui 下每个文件的 mtime 刷成提交那一刻，于是「先拍图、
  后提交」这个正常顺序让 157 张图全被判旧（DT-2215）。现在拍图时把界面指纹（行尾归一的
  内容哈希）写进清单，A31 只核指纹；时间锚点那套函数连同单测一并换掉。

### 验证方式

- `scripts/auth_e2e.py`（新，16 条）：一台只挂 keyboard-interactive 的假服务器（两轮：口令
  不回显 → 动态码回显）+ 一台把 exec 交给本机 Git Bash 真跑的假服务器（`grep -qxF` 那串
  远端脚本不能被假 shell 糊过去）。判据落在服务器侧收到的回答与 `authorized_keys` 字节上。
- 新增 `A69` 进 RC；`crates/ssh/src/keys.rs` 4 条单测（写盘可读回、rsa 真 3072 位、同名不覆盖、
  类型解析），`crates/app` 3 条（公钥行白名单、keygen 落地、提问表单次应答）。

## [1.4.10-Alpha3] - 2026-12-25

远端里搬一个目录，此前只能下载再上传——同一块盘上搬 2 GB，等于先从网上拉一遍再推一遍。
这一版把「移动到…」补上：同盘交给服务端的 `rename` 一次系统调用完成；服务端顶回来
（跨分区）时**先什么都不动**，由用户决定要不要退成「复制后删」，不在底下偷偷改语义。

### Added

- **远端内移动 `sftp_move`**：文件面板右键「移动到…」，只换目录、不改文件名，弹窗默认填当前目录。
  SFTP 通道同盘走 `rename`；被拒时返回 `needs-copy`（附服务端原话，源与目标都没动），
  确认后改走「复制 + 删源」——复制分片流式、不整读进内存，权限位与 mtime 照抄源，
  全部复制成功才删源。目标已存在时直接报错，不做合并。
- **本机同款「移动到…」`local_move`**：同盘 `rename`；跨盘确认后复制再删，删源是不可逆的
  `remove_file` / `remove_dir_all`，不进回收站。
- **测试口 `test_move_force_copy`**：同盘的 rename 永远成功，跨盘的失败在自动化里造不出第二块盘；
  打开它跳过 rename 直取「复制后删」分支，走的是正式代码路径本身。

### Fixed

- **复制目录时根目录没有先建**：`copy_tree` 把「源 → 目标」这一条当成已存在跳过，
  建子目录时服务端直接回 `建远端目录：No such file`（e2e 第一轮就抓到）。

## [1.4.10-Alpha2] - 2026-12-25

形状、材质、字形都收过口了，这一版收的是「界面说什么」。此前界面里成片是「点一下左上角」「还没扫描」
「先连一台再来」，读起来像聊天记录，跟原生提示句那种「无法完成此操作，因为…」不在一个语域上。逐条
改成正式表述，并把这件事落成门禁，免得下一个人再写回去。

### Changed

- **界面文案全面改正式（约 200 处，index.html 约 70、main.js 约 130）**：动作统一「点击」、约束句补「请」、
  状态用「尚未 / 已 / 无法」、句尾不留语气词。样例：`先连一台机器` → `请先连接会话`；`还没扫描` →
  `尚未扫描`；`点右边才装，装的时候 Portio 会关一下` → `点击右侧按钮安装，安装期间 Portio 将退出`；
  按钮单字 `建` / `定` → `创建` / `确定`；`加一条` → `添加`；`自动重连试了 5 次都没连回来` →
  `自动重连已尝试 5 次，均未成功`。
- **`#q-note` 压到 31 字**：原句有「≤40 字」断言，改正式后 38 字会撞上限，改为「暂停仅停新任务；
  单条限速用行尾档位。机制见「设置 · 传输」。」。
- **`docs/design-spec.md` 新增 §10 文案**：三条规矩 + 两类例外 + 验收口径；§6 的验收清单补第 12 条。

### Added

- **门禁 A68 `check_ui_wording.py`**：扫 `ui/index.html` 与 `ui/main.js` 的每段中文串，命中口语词表即判红，
  除非就地写 `wording-ok: 理由`（≥4 字）。词表 25 条；宽词不误伤（站点 / 重点 / 返回一个值）；
  Windows 用户名占位路径豁免；单测 7 条；已接进 `rc.py`。
- **`docs/roadmap.md`**：功能缺口 F1–F15（P0–P3）+ 五批计划，判据只认三种——协议有能力产品没接、
  后端有命令界面没入口、日常主路径缺一步。

### 验证方式

- `python scripts/rc.py A68` → `PASS`；`python -m unittest scripts.test_check_ui_wording` 7 项通过；
  `node --check ui/main.js` 通过。

## [1.4.10-Alpha1] - 2026-12-25

这一版补的是「按 HIG 做」在**材质与字形**这两层欠的账。形状与尺度一直是对的——`--r-sm 5 / --r 6 /
--r-lg 10`、`--h-sm 22 / --h 28 / --h-lg 36` 与 HIG 桌面档一致，正文 13px 等于 body 13pt；差的是
玻璃一刀没做、字体不是 SF Pro、以及把描边当成了主要分层手段（1px 边框 70 处 vs 阴影 34 处）。

字体这一层先做了举证，不靠猜：canvas 量同一串字符，`"SF Pro Text"` = `"SF Pro Display"` =
故意写错的名字 = `"Segoe UI Variable"` = **2106.44**，只有 `"Segoe UI"` = 1999.71。也就是说字体栈里
排在 Segoe UI 前面的四个名字**在本机一个都不存在**，落地的一直是 Segoe UI。顺带纠了一个错判：
`document.fonts.check('13px "SF Pro Text"')` 对本地字体恒返回 true，此前一直靠它以为栈在生效。

### Changed

- **玻璃降级为薄底色**：浅色 `--bar-glass` / `--stage-glass` 压到 `.45`，暗色直接回 `--bg-layout`
  实色。真玻璃只对浅色有收益、且吃壁纸；Mica Dark 比界面还暗，顶栏和画布会糊成一片。
- **顶栏与画布的分层改由阴影承担**：`.bar` 补 `inset 0 -1px 0 var(--hairline)`，撤掉玻璃之后靠这条
  1px 的 6%/7% 线把两层分开。
- **去描边**：新增 `--edge`（浅 7% / 暗 9%）与 `--hairline`（浅 6% / 暗 7%）；四边框 34 处从
  14%/8% 降到 `--edge`，结构线 34 处改用 `--hairline`。旧 `--border` 令牌引用归零并删掉 4 处定义
  （`--border-2` 保留 3 处非边框用途：菜单分隔线、进度轨道、滚动条）。
- **字号令牌化 190 处** → `--fs-10 … --fs-23`，**数值一个没改**：改值会连锁行高与固定容器高，
  这一版只做改名，密度迁移留给单独的批次。
- **随包一支 Inter**：`ui/fonts/inter-latin-variable.woff2`（48 KB，wght 100–900 一个文件，
  SIL OFL 1.1，`unicode-range` 钉在拉丁区间），`:root[data-os="windows"]` 才把 Inter 排进栈首；
  macOS 保持原栈（`-apple-system` 就是 SF）。SF Pro 不许随包分发，所以 Windows 上只能用等价的
  开源字重。汉字仍由 `PingFang SC` / `Microsoft YaHei` 接住。
- **设置页右栏不再硬算高度**：`.set-panes` 原来写 `max-height: calc(100vh - 200px)`，那个 200 是
  「头 57 + 脚 53 + 猜 90」，视口一变就跟真实可用高对不上、最后一行被脚线压掉一半。改成
  `.set-body` 走 `grid-template-rows: minmax(0, 1fr)`、`.set-panes` 只留 `min-height: 0`。

### Fixed

- **A63 在字号令牌化之后会整表作废、还反过来说「没有成员在用」**：原判据 `if not raw_f.startswith("var(")`
  直接跳过令牌字号，令牌一铺开档位表就空了；`DECL` 正则 `([-a-zA-Z]+)` 也不认 `--fs-13` 这种带数字的
  令牌名。现在先用 `px_tokens()` / `resolve_tokens()` 解析回真值再对档位，解析不出报「解析不出档位」
  （`var(--fs)` 未定义是真缺陷，不再放过）。单测 `test_var_font_is_skipped` 拆成
  `test_font_token_is_resolved_and_checked` 与 `test_unknown_font_token_is_red`，884 → 885 项。

### 验证方式

- `document.fonts` 里 `{family:"Inter", status:"loaded", weight:"100 900"}`；body 计算栈首位 Inter；
  canvas 测宽 `Inter` 2091.11 / 不存在的名字 2106.44 / `Segoe UI` 1999.71 —— 三者互不相同，
  字体真加载（比 Segoe UI 宽约 4.6%，逐张看过五张机侧图，没有溢出或错位）。
- 构建产物 20249600 字节，比上一版多 49152，正好是字体体积加对齐，资源确实进包。
- 设置 sheet 600×642、键位 sheet 600×580，两页 x 都是 290；页面里 `scrollWidth > clientWidth`
  的元素一个都没有。

## [1.4.9-Alpha10] - 2026-12-24

这一版只修一件事：**证据图不许再骗人**。Alpha9 收口时 A31 判绿，图里却仍是修前的设置页——
A31 只核「清单版本串 + 每张字节数对表」，而 `shots.py --sync` 能把这两样全对齐、一张图不重拍。
现在 A31 加第二条判据（看拍摄时刻），并把两份从未进过回归的 e2e 接进 RC：它们的证据图烂了半个多月，
没人替它们跑过，也就没人发现。

### Added

- A31 第二条：**每张图都要拍在 `ui/` 最后一次改动之后**（`rc.shots_follow_ui` 读清单里的 `takenAt`，
  锚点取 `ui/` 最后一次提交的提交时刻；工作区里还有没提交的 `ui/` 改动时改取那些文件的 mtime，
  否则「改了界面还没提交」会被旧提交时刻盖过去）。这一条当场抓出 **148 张停在旧时刻的图**，
  最旧的是 12-07 拍的，而原判据一直判绿。
- 门禁 **A66**（`scripts/files_e2e.py` 共 11 条）：文件操作真链路终于进回归——本机起真 SSH/SFTP
  服务端，走界面自己的 `doMkdir` / `doRename` / `doDelete` / `editRemote` / `saveEditor`，
  站在服务端磁盘上核远端三条、本机三条、远端编辑写回、预发布态置灰。
- 门禁 **A67**（`scripts/alpha4_e2e.py` 共 28 条）：同步、双向合并、守护上传与分屏也进回归。
- 新脚本 `scripts/shots_manifest.py`：拍图记账收成一处（谁写图谁记账：字节数 + `takenAt`），
  `alpha3_e2e.py` / `alpha4_e2e.py` / `files_e2e.py` 共用，不再各写一份。
- `files_e2e.py` 与 `alpha4_e2e.py` 支持 `--json` / `--no-shots`：与 `alpha3_e2e.py` 同一种
  JSON 形状，RC 整跑只核功能、不重拍证据图（图一换 A31 的字节对数就红）。
- 单测 `scripts/test_rc_shot_fresh.py` 14 条：刚拍的绿、拍在改动之前红、没有拍摄时刻红、
  乱写的时刻红、`ui/` 改了还没提交时按 mtime 判、两张里混一张旧时刻的只红旧的那张、
  只换版本串的提交不许顶掉锚点、版本串之后的真改动照样算改动，外加三条「`takenAt` 该写 /
  `--sync` 不许改 / e2e 也要写」。

### Fixed

- `alpha4_e2e.py` 端口常量改成 2235 却骗不到 `SshServer(port=PORT)` 那个默认参数（定义时就绑了
  2225）：服务端起在 2225、客户端连 2235，一跑就是「30s 内没等到两台会话」。显式传端口后 28/28 转绿。
- `alpha4_e2e.py` 的「两栏各占一半」按舞台宽直接除 2，两栏之间那条 9 px 缝被判成没占满
  （586+586 vs 1180）：改成用两栏实际 left 差量出缝宽再对半分。
- 155 张证据图按本版整轮重拍（`shots.py` 37 场 74 张 + `alpha3_e2e.py` 76 张 + `files_e2e.py` 5 张
  + `alpha4_e2e.py` 4 张），四个拍图脚本各按自己的场景记账；`shots_round.py` 并台账时不再抹掉
  `takenAt`（台账说不出哪一刻拍的，只能保留原值）。
- A31 的锚点把「只换版本串的提交」也算成界面改动：`set_version.py` 每版都改 `ui/index.html` 的
  标题，提交时刻必然晚于拍图时刻，**155 张永远判旧**（整跑实测红）。新增 `_only_version_bump()`——
  把 diff 的减/加行排序后抹掉版本串再比，一样就跳过这次提交，锚点落到最近一次真改界面的提交。
- `alpha4_e2e.py` 的 2235 / 2236 不在 `ssh_e2e.LOOPBACK_TEST_PORTS` 里：跑挂一次就把那轮主机密钥
  留在产品的 `known_hosts`，下一轮现生成的新密钥被 HOSTKEY_CHANGED 拦下，症状恒为「30s 内没等到：
  两台会话」（连跑两次稳定红）。名单补 2224 / 2235 / 2236，并加 `register_test_ports()` 让脚本
  自己登记自己的口（`files_e2e.py` 已接）。

### Removed

- 退役 7 张没有生成入口的老图：`portio-dark-aliaslist.png`（同场景浅色版已重拍、另有
  `portio-dark-aliasgroup.png`）、`hig-updbar.png`（同场景 `portio-light/dark-updbar.png` 已重拍）、
  `hig-workspace-light/dark.png`、`portio-light/dark-workspace.png`、`portio-dark-drawerpush.png`
  （工作区减重与内衬同色的证据改由 A53 的 13 条断言守，比截图硬）。清单与 `rounds.json` 同步退行。
- 清掉 `docs/shots/` 下 87 张不在清单、也不被任何文档引用的历史散图（释放 9.6 MiB）。

**未完成**：macOS 包（`macos-universal`）本轮没出——tag CI 里该 job 连续 4 次在托管池空等约 15 分钟后被
取消（一步没跑，`attempt=4`），Release 现在只挂 Windows / Linux 三件套。按「少一份不写清单」的规矩，
`docs/artifacts.json` 未回填，A48 记未验；池子有 runner 时 `gh run rerun 51607650353 --failed` 补出 dmg，
再跑 `python scripts/release_assets.py`。
## [1.4.9-Alpha9] - 2026-12-24

这一版处理「设置界面还是变形错位」：不猜位置，先在真机上把八页的每一行量一遍，量出的五类
全是几何问题（色值一个没动），再逐类修掉，并把这一组读数固化成门禁 A65。

### Fixed

- 外观页「默认比例」「记住上次比例」两行漏了 `fp-row`：说明句不换行、跟控件抢宽，页面凭空多出
  一条横向滚动条（`scrollWidth 646 / clientWidth 410`）；复选框被压成 43×224、「这两格下次分屏还用
  这个宽度」逐字竖排；段器被顶到行中间（左缘 522，其它行都在 844 收右）。
- 外观页与传输页内容高、出竖向滚动条，滚动条一占宽，这两页整列控件比其余六页左移 10 px
  （右缘 844 vs 854），切页时肉眼可见地抖一下。
- 键位页三段各按自己的框加 12 内距，同页长出两套列线：全局段第一列的键位与「文件抽屉里」的
  差 12 px，键位竖轨断成两截。
- 关于页行名按文字宽度自适应（「版本」26、「安装位置」52），值列左缘在 496 与 522 之间跳 26 px；
  行名还带 6 px 上内距，文字比路径文字低 3 px。
- 站点页说明句的上边距被 `#set-panes .set-note` 更具体的规则盖成 0，说明紧贴输入行。

### Changed

- `.set-panes` 加 `scrollbar-gutter: stable`：八页共用一个右缘，不再随内容高矮左右移动。
- 键位页缩进收到 `.sk-grid` 一层：三个段共用一套列线，`.sk-rows` 与 `.sk-group` 不再各加 12。
- 关于页行名定宽 `4em`（13 px 字号下正好 52，字号放大跟着放大，正好四个汉字），行高与路径框
  同为 22，文字中心落在同一条线上。
- `.fp-note` 加 `min-width: 0`，`.setting-row:has(> .fp-note)` 兜一层换行——类漏写了也不许把布局压坏。

### Added

- 门禁 **A65**（`scripts/settings_layout_check.py`）11 条：八页逐页量几何，再切「字号大 + 密度紧凑」
  重量一遍。判据口径写进 `docs/design-spec.md` §9，验收清单 §6 加第 11 条。

### 验证方式

- `python scripts/settings_layout_check.py` → `设置页行几何 11 条全过（八页 × 标准/大字号两态）`；
  单测 9 条。
- 反向验证：把这一版的四处 CSS 与两处 `fp-row` 全部回退后重建，门禁 **11/11 全红**（L1 读到
  `look sw=646 cw=410`、L3 读到 `SPAN 15x224`、L7 读到左轨 644/632、L5 读到 `[496, 522]`、
  L8 读到间距 0、L11 读到 `[591, 694, 844, 854]`）；恢复后重建，11 条全过。
- `python scripts/rc.py A65` → PASS（15.7s）。

## [1.4.9-Alpha8] - 2026-12-24

### Fixed

- 跟随系统主题在运行中真切暗色时，终端底色没跟着翻：系统偏好那一块少定义 `--term-bg` / `--term-fg`，切暗后终端仍是白底黑字。
- 设置里手选亮/暗时，文字色与状态色跟系统那一档不一致：显式主题两块漏了上一版新加的 `--error-ink` / `--success-ink` / `--warning-ink`，`--text-3` 与 `--primary-ink` 也还是旧值。

### Changed

- 同一支令牌在四个主题块（`:root` 亮基础、系统暗、显式亮、显式暗）里一处不缺、亮两套与暗两套同名同值。

### Added

- A64 加「主题块同步」核（`check_ui_contrast.py`）：四个主题块里有文字或底色令牌缺失判红，亮两套或暗两套同名令牌值不同也判红。

### 验证方式

- `python scripts/check_ui_contrast.py` → `OK 文字与底色 16 对按五档算过，没有一笔欠账`；单测 33 条。
- `python scripts/rc.py A57` → 6 条全过（跟随系统由亮切暗，终端配色 `#ffffff → #161616`）。

## [1.4.9-Alpha7] - 2026-12-24

这一版只做一件事：把 A64 量出来的 11 笔对比度欠账一次销掉，并让「量出来合格」与
「真的按规范用色」两件事都由脚本判。

### Changed

- **语义色的文字版独立成令牌**：新增 `--error-ink` / `--success-ink` / `--warning-ink` 三支
  （浅色 `#b42318` / `#17742f` / `#8a5a00`，暗色 `#ff7a72` / `#4fd66a` / `#ffb340`）。
  亮绿 / 亮红 / 亮橙的明度天生过不了正文 4.5，当文字用一律换到 ink 三支；色块、圆点、
  竖条仍用原来那三支。皮肤里 **31 处** `color:` 改源。
- **`--text-4` 退成非文字淡色**：新增 `--text-off: var(--text-4)` 专给禁用态文字，
  **10 处** `:disabled` / `.off` 改用 `--text-off`；其余 **37 处**淡文字改用 `--text-3`。
  浅色 `--text-3` 从 `rgba(0,0,0,.40)` 提到 `.48`（白底 3.69、`#ececec` 3.12）。
- `--primary-ink` 浅色 `#0071d6` → `#0066c4`（铺窗口底 4.10 → 4.81）。
- 暗色块补齐三支 ink 的定义——上一版量出来「暗色 6.88 → 2.83」就是因为暗色一直继承亮色。

### Added

- **整句说明与空态句升一档**：`.hint` / `.foot-note` / `.p-note` / `.compose-hint` / `.foot-hint` /
  `.sy-dir-hint` / `.empty` / `.h-empty` / `.p-empty` / `.q-empty` / `.cmp-empty` / `.cmdbar-empty`
  共 **12 处**从提示档 `--text-3` 换成说明档 `--text-2`（白底 3.69 → 4.56）——一句话要读完才懂，
  跟列头计数不是一个层级；列头、计数、徽标、键位仍留提示档。
- `check_ui_contrast.py`（A64）加**三条使用面反向核**：`color: var(--text-4)` 一律破格；
  `color: var(--text-off)` 所在规则的选择器必须含 `:disabled` 或 `.off`；整句说明类选择器
  不许用提示档 `--text-3`。登记表反向核从
  八支文字令牌全覆盖，漏一支就红。
- 令牌值可以引用另一支令牌（`--text-off: var(--text-4)`），门禁一路解析到真值；
  循环引用直接报错。暗色继承判定改为看解析链——跟着走的令牌在暗色有定义就不算继承。
- 单测 20 → 30 条（令牌引用、循环引用、淡色当文字、禁用色跑出禁用态、整句说明用错档、跟随不算继承）。

### Notes

`v1.4.9-Alpha6` 打 tag 之后，仓库里还陆续落地过一批门禁与脚本——它们都进了这一版的二进制与
流程，但没进过任何一份更新记录。一并交代在这里，免得读的人以为它们是凭空出现的：

- **A28**：`rc.py` 里的资产与清单对账那道闸。
- **A58**（`scripts/check_scripts.py`）：`scripts/` 下每个脚本都得说得出谁在用（入口 / 库 / 测试 / 门禁）。
- **A59**（`scripts/check_doc_refs.py`）：文档里提到的仓库路径必须真在盘上。
- **A60**（`scripts/check_ui_colors.py`）：两个界面文件里每处色值必须交代来源（令牌或 `token-ok:` 理由）。
- **A61**（`scripts/check_doc_tokens.py`）：文档反引号里的令牌名必须真在皮肤 CSS 里。
- **A62**（`scripts/check_ui_coverage.py`）：16 个结构区域 + 20 个控件族一张覆盖矩阵，表内自洽；
  界面骨架的直接子元素不许有没人登记的。
- **A63**（`scripts/check_ui_scale.py`）：间距只认 0/1/偶数；三族控件的有效高度逐成员核；
  圆角裸值等于令牌值就红；并排的行在三档密度下同尺。
- `scripts/release_assets.py`：按 tag 下载四资产、逐份核 sha256 与字节、并进 `docs/artifacts.json`、
  跑 A48，取代 19 份一次性脚本。
- `scripts/shots_round.py`：把证据图并进 `docs/shots/manifest.json`（表在 `rounds.json`），
  取代 30 份 `merge_*_shots.py`。

### Removed

- `docs/design-spec.md` §8.3 那 11 行欠账账目清空——账是「只减不增」的，改完就销。

## [1.4.9-Alpha6] - 2026-12-24

这一版同样不碰界面，补的是上一版留下的两条「只能靠人」：**更新整圈**（真下载 → 真装 → 新版本真起来）
和**跟随系统的实时切换**（系统在运行中换亮暗，界面跟不跟）。这两条一直是拆开验的，合起来那一段没人走过——
用户报过的「点更新没有任何反馈、操作时突然自动退出」正落在这条缝里。

### Added

- **`scripts/update_cycle_check.py`：更新整圈门禁**（门禁 A56，10 条）。从 `docs/artifacts.json` 取本版
  Windows setup 资产的字节数与 sha256，真发一次应用自己的 `update_download` 走网络（断言进度单调不回退、
  终态哈希与清单一致、落点在系统真正的下载目录、盘上字节对得上），再真发一次 `update_install{auto}`：
  应用自己退出、NSIS 静默安装、看门进程把新版本拉起来，最后核「装进安装目录的那份 == 刚下载的包里那份」
  （允许打包器标记差异）、exe 版本串是本版、窗口能出标题。网络不通按**未验**走，不记红。
- **`scripts/theme_live_check.py`：跟随系统实时切换门禁**（门禁 A57，6 条）。档位固定 auto，改注册表
  `AppsUseLightTheme` 并广播 `WM_SETTINGCHANGE(ImmersiveColorSet)`，然后核 `prefers-color-scheme` 翻转、
  解析结果翻转、body 底色真变、JS 侧算出来的终端配色也翻（holder 底色吃它）、设置行状态位文案对得上；
  跑完把注册表按原值写回并复查写回成功。
- **单测 `scripts/test_gate_a56_a57.py`**（5 条）：只钉三处容易悄悄写错的地方——清单里挑 setup 资产的规则、
  「下载」目录要从 User Shell Folders 解析（这台机器重定向到了 `D:\Data\Downloads\Downloads`）、
  主题那条的注册表路径必须带 `CurrentVersion`。

### Changed

- **`scripts/rc.py`**：计划表加 A56 / A57 与分派分支，模块头编号同步成 `A1–A57`（A58 落地时再进位到
  `A1–A58`，见本版末条）；`a_script()` 支持
  `timeout`（A56 要跑几分钟，默认 180s 不够）。
- **macOS 编译不再等到打 tag 才第一次验**：`ci.yml` 加 `schedule`（每晚 18:00 UTC / 北京 02:00），
  把原来的手动 `build-macos` 改成「夜间 + 手动」两处跑，并且**编的就是发版真发的那种包**——
  `rustup target add` 两个架构后按 `--target universal-apple-darwin` 编，Intel 侧那一半也进验；
  这样一来「日常不验 macOS、打 tag 才发现编不过」的空窗就不存在了。新增单测 `scripts/test_workflow_macos.py`（4 条）
  把这条口径钉住：夜间作业必须带 `schedule`、必须编 universal、发版流水也必须留 universal。
- **回归脚本**：`scripts/workarea_check.py`（A53）的失败信息不再只有一句 `会话没建起来：{}`——连之前先探
  假 SSH 端口，失败时打出 promise 状态与假 SSH 收到的事件，只对「没量到」做一次进程级重启重量，量错照样红。

### Fixed

- **A53 的偶发哑红**：`{}` 把「连接还挂着」与「压根没发出去」压成同一句话，门禁自己又不记假 SSH 侧的事实，
  红得没线索。现在失败时会说明是哪一种，并给出「应用一次都没连上来（握手都没发生）」这类明确结论。

### Changed

- **发版收口收成一条命令（收口补）**：新增 `scripts/release_assets.py`，按 tag 下载四资产 → 逐份核 sha256
  与字节（对 Release digest / size）→ 并 `docs/artifacts.json`（同 tag + 同资产原地替换，可重跑）→ 跑门禁 A48；
  `MergeError` 保证任何一份对不上就整批不写。它取代 `scripts/` 下 19 份一次性脚本
  （18 份 `merge_*_artifacts.py` + `fetch_release_assets.py`，共 1,562 行），这些脚本已删除。
- 新增 `scripts/test_release_assets.py`（9 条离线单测，含护栏「`scripts/` 下不许再出现 `merge_*artifacts*.py`」）。
  真数据实证：`v1.4.9-Alpha6 --no-download` 重跑幂等（465 条、新增 0、清单零改动），整链含 A48 exit 0 / 84.8 s。
- **证据图合并也收成「一份代码 + 一张台账」**：新增 `scripts/shots_round.py` 与数据文件
  `docs/shots/rounds.json`（73 条标签台账，一张图一条），取代 30 份 `merge_*_shots.py`（2,220 行，已删除）——
  那些脚本彼此差三处：版本号来源三种、老图字节刷新策略三种、同一张图被多份脚本重复登记（13 张 ×2～×3）。
  新入口：按文件名 upsert → 老条目按盘上刷新字节 → 版本从 `package.json` 取 → 原子写；台账重复登记、
  清单标签与台账不一致（要改须显式 `--update-labels`）、台账有盘上无（`--allow-missing` 才放行）都整批不写；
  另有护栏单测「`scripts/` 下不许再出现 `merge_*shots*.py`」。新增 `scripts/test_shots_round.py` 13 条离线单测。
- **A31 补一条判据**：除「清单 vs 盘上」，还核「标签台账 vs 清单 vs 盘上」三方一致——只改清单不改台账的漂移
  以前没人看得见，而下一轮照台账重跑会把改过的标签盖回去。
- **新增门禁 A58「脚本台账」**（`scripts/check_scripts.py`）：`scripts/` 下每个 py/ps1 必须说得出谁在用——
  测试 / 被 import 的库 / `rc.py` 点名的门禁 / 流水里跑的 / `docs/scripts.md` 登记的入口，一样不占就判红点名；
  反向也查台账点名而文件已不在。配套新增 `docs/scripts.md`（入口表：怎么跑 + 干什么 + 什么时候跑）。
  按这条清掉两个 2026-11-18 现场量完就没人碰的一次性探针（`desktop_icon_compare.py`、`desktop_icon_size.py`），
  留下真在用的 `icon_fit.py`、`refresh-icon-cache.ps1` 并登记进台账。新增 `scripts/test_check_scripts.py`（7 条单测）。
- **新增门禁 A59「文档引用对账」**（`scripts/check_doc_refs.py`）：现状文档（`docs/` 顶层 md 与根 `README.md`）
  反引号里点到的仓库路径（`scripts/` `ui/` `crates/` `design/` `.github/` `assets/`）必须真在盘上，带 `*` 按 glob 判。
  历史记录不回改——`docs/progress.md` / `autopilot-log.md` / `release-notes.md` / `audit-spacing.md` 与 `CHANGELOG.md`
  整份跳过，带日期或三段版本号的行、围栏代码块、`docs/shots/` 证据图也跳过。
  一跑就查出 6 处空头支票：规范里写的令牌文件名与前端脚本名都换过（`tokens.css`、`app.js` 这两个名字库里早没了）、
  `check_design_tokens.py` 与 `check_ui_scale.py` 两个脚本随四皮肤坍缩退场，规范仍写着它们会把关。
  文档按现状改写；「补回裸色值与刻度的自动扫描」记进 backlog。新增 `scripts/test_check_doc_refs.py` 14 条离线单测。
- **`scripts/rc.py` 接入 A59**：计划表 + 分发分支 + 首部编号三处一起进位到 `A1–A59`（A58 的接线判据当场核过）。
- **`scripts/rc.py` 模块头编号曾经没跟着进位**：A53 那次就栽在这行——四条 `test_rc_*.py` 拿
  「首部计数 = 计划表最大号」把整组单测判红（703 条里 4 红），而门禁自己是绿的。加完 A58 时一并补上。
- **A58 补一条判据：`rc.py` 自己的三段接线**（计划表 / 分发处 / 首部编号）。以前这三段只靠四条
  `test_rc_*.py` 比对，而那四条文只在整库单测里跑，单跑门禁与文档门禁都看不见。现在 A58 直接判四种错：
  计划表重号、计划表点名而分发处没分支、分发处有分支而计划表没点名、首部没跟着进位，都点到具体号。
  顺带查出 **A28 的死分支**——`elif code == "A28"` 和 `check_site.py` 都还在、检查本身也是绿的，
  但它早被从计划表里摘掉，所以整跑从不跑它；已按「它还在用」接回计划表（A28 实跑 1.3s 通过）。
  计划表按语法树取（`plan = [...]`），不按全文正则——后面 `results.append(("A49", …))` 这类结果元组
  会被全文正则数成重号，判据自己先得选对对象。新增 8 条单测（含注入真 rc 的三种错各自点名）。
- **新增门禁 A60「界面色值来自令牌」**（`scripts/check_ui_colors.py`）：`ui/index.html` 与 `ui/main.js` 里
  每一处 `#hex` / `rgb()` / `rgba()` / `hsl()` 都得交代来源——改用令牌，或就地写 `token-ok: 理由`
  （成段写的用 `token-ok-begin` / `token-ok-end` 圈住），理由为空或不足 4 字算没交代；注释里提到色值不算、
  锚点 `#/hosts` 与选择器不算、CSS 令牌本体不在扫描范围。这就是 A59 那条 backlog 的色值一半：原先
  `check_design_tokens.py` 退场后，「界面里出现硬编码色值」没有任何门禁在管。
  新增 `scripts/test_check_ui_colors.py` 20 条离线单测（裸色值红、上一行与同行标记绿、空理由与过短理由红、
  行标记不向下传、块标记开与闭、注释里的色值不算、锚点与选择器不算、缺文件退 2、真仓库须绿）。
- **43 处裸色值收进令牌**：强调色芯片此前显示的是另一套旧色值（青 `#13c2c2`、绿 `#52c41a`、紫 `#722ed1`，
  而真点下去生效的是 `#00b8d4`、`#28c840`、`#8944ab`——看到的和用到的不是同一个颜色），现改为
  `ui/skins/hig.css` 里新增 `--accent-*` 与 `--rule-*` 两套令牌、芯片只引用令牌；终端配色的底色与字色
  改取 `--term-bg` / `--term-fg`，暗色下不再出现「纯黑画布压在 `#161616` 边距上」的接缝（正是用户提的
  「边距区域要和终端底色一致」）。剩下的 xterm ANSI 16 色与配色兜底值按语义就地写明理由。
- **`scripts/rc.py` 接入 A60**：计划表 + 分发分支 + 首部编号三处一起进位到 `A1–A60`（A58 的接线判据当场核过）。
- `docs/design-spec.md` §2 色彩与 §13 验收清单改指门禁 A60（「靠评审与 diff 查」的说法作废）；
  `docs/scripts.md` 门禁表补 `check_ui_colors.py`、总入口区间改 `A1–A60`；`docs/backlog.md` 把「补两条扫描」
  标成色值一半已完成，并记下 A60 顺带量出的事实：`docs/design-spec.md` 点到 61 个令牌名，
  其中 54 个在 `ui/skins/hig.css` 里不存在——规范里那两张令牌表还是上一代体系，按现状重写另起一条备着。
- **新增门禁 A61「文档令牌名对账」**（`scripts/check_doc_tokens.py`）：A59 管路径、A60 管界面文件，中间还空着一格——
  文档说「这个令牌管着那块颜色」而 CSS 里根本没这个令牌。判据扫 A59 同一批现状文档（流水与历史跳过），
  围栏代码块、带日期或三段版本号的行不查；反引号里的内容按三形态判：纯令牌 `--x` 要有 `--x:` 定义、
  `var(--x)` 取名字判、家族 `--x-*` 至少一支存在。例外只在现场交代：同行或上一行写 `<!-- token-ok: 理由 -->`
  （Markdown 里不可见，理由 ≥4 字），命令行开关 `--dump-dom` 这类就靠它，脚本里不养「哪些不是令牌」的名单。
  新增 `scripts/test_check_doc_tokens.py` 20 条离线单测（纯令牌红绿、`var()` 判、家族开闭、围栏与日期行/版本行跳过、
  历史文档跳过、标记同行与上一行有效、空理由红、标记只管紧接下一行、缺目录退 2、真仓库须绿）。
- **一跑就是 291 处，根因是规范整份换了世界**：`docs/design-spec.md` 占 269 处——§2 色彩表、§3 尺度表、
  §10 那张 31 元素覆盖矩阵、§12 沿革、§13 验收清单，全在描述四皮肤时代那套令牌（`--bg` / `--surface` /
  `--r-4` / `--ctl`），逐行修正等于重写 330 行。处置：旧文改名 `docs/design-spec-v1.md`，抬头写明「2026-12-06
  界面重写后作废、只作沿革」，并加进 A59 的历史跳过名单（写的是当时的事实，不回改）；另写一份短而真的新规范，
  只写今天成立的东西——色彩令牌表（含深色值）、尺度的真实令牌（高度三档 / 圆角三档 / 顶栏 / 窗口钮 / 动效 / 等宽字体）、
  状态与可达性要求、每轮验收清单，以及如实标出的缺口：间距与字号没有令牌、也没有门禁在核。
- **`docs/design-tokens.md` 整体重写**：原文 33 行全是旧令牌（`--bg` / `--surface` / `--info` / `--sp-*` 那套），
  现按 `ui/skins/hig.css` 的 45 个令牌逐条对齐，浅深两套同结构，并分清「`--accent-*` 是芯片自己显示的颜色、
  必须与它真生效的主色同值」和「`--rule-*` 是命令规则标色」两套并列色值。
- **`scripts/rc.py` 接入 A61**：计划表 + 分发分支 + 首部编号三处一起进位到 `A1–A61`；`docs/scripts.md` 门禁表
  补 `check_doc_tokens.py`、总入口区间改 `A1–A61`；`docs/backlog.md` 把 A61 那条标成已完成，并新起一条
  「§10 的 31 元素矩阵按现状重做」——A61 保证名字不假，保证不了元素有没有被条款盖到。
- **新增门禁 A62「界面元素覆盖矩阵」**（`scripts/check_ui_coverage.py`）+ 新文档 `docs/ui-coverage.md`：
  A59 管「文档点的文件在不在」、A61 管「文档点的令牌名在不在」，中间还缺一格——**界面上这个元素归哪条条款管**。
  旧矩阵（`docs/design-spec-v1.md` §10）写的是四皮肤时代的元素，重写之后新增的十四个浮层、队列侧栏、播放条
  从没进过任何清单，于是「该多高、什么状态、窄窗怎么退化」全靠临场决定。新表 16 个结构区域 + 19 个控件族，
  每行六格：元素 / 选择器 / 归属条款 / 现在真写的值 / 状态（✓ 有条款、⚠ 条款不全、✗ 缺）/ 缺口。
  判据两半：表内自洽（六格都填、选择器真在 index.html / main.js / 皮肤 CSS 里、条款指到规范真有的节、
  状态列只认三种开头），**结构反向**（`body` 与 `main` 的直接子元素，script/style/svg 除外，
  每个都得在「结构区域」里有一行——加了新区域却没登记就红）。
  新增 `scripts/test_check_ui_coverage.py` 19 条离线单测（缺格与列数不对红、未知选择器红、`.drop` 不能靠
  `.drop-card` 蒙过、`#id` 两种写法、§N 不存在红、状态乱写红、漏登记区域红、新加区域红、script 不算区域、
  嵌套子元素不要求单独登记、缺文档或缺界面退 2、真仓库须绿）。
- **顺带量出刻度判据的底数**（写进 `docs/ui-coverage.md` §三）：`padding` 201 处、`gap` 101 处、
  `font-size` 190 处、`border-radius` 79 处、`height` 146 处，分布全列出来。结论是「只许 4/8」这个口径
  **不成立**：现行界面 2px 起、以 2 的倍数为主，再叠三类光学值（图标字形 7/13/15、发丝与轨道 1/3、
  热区与微调 5/7/9、胶囊 100）。所以刻度门禁要按属性分档、并给光学值留「就地写理由」的出口，
  白名单式口径会直接一片红。这一条仍等实现，但边界不再需要猜。
- **`scripts/rc.py` 接入 A62**：三处一起进位到 `A1–A62`；`docs/scripts.md` 门禁表补 `check_ui_coverage.py`、
  总入口区间改 `A1–A62`；`docs/design-spec.md` §1 判据表补 A62 一行并指向 `docs/ui-coverage.md`；
  `docs/backlog.md` 把「§10 矩阵重做」标成已完成、把实测分布补进刻度那条。

### Added

- **新增门禁 A63「控件尺寸与间距栅格」**（`scripts/check_ui_scale.py`）：两半判据。① `padding*` / `margin*` /
  `gap*` 的裸像素只认 0、1（发丝与微调）与偶数，奇数须就地写 `scale-ok: 理由`（≥4 字，同行或紧接的上一行）；
  `ui/index.html` 的内联 `style` 与 `ui/main.js` 里 `el.style.*` 设的间距一并扫。② `docs/design-spec.md` §7
  登记的三族（按钮与小控件 / 图标钮 / 输入框与搜索框）逐成员核**有效值**（同一规则内后写的盖先写的）落在
  允许的高度与字号档位里，标了「同尺」的族高度必须跟 `var(--h)` 走、不许写死 px；反向核每个允许档位至少
  有一个成员在用（防先铺一张空档位表）。写法与 A60/A62 一致：光学值走「就地写理由」，不列白名单。
- **新增 `docs/design-spec.md` §7「控件尺寸族与间距栅格」**：三族成员清单、允许档位、同尺标记的唯一登记处；
  同时如实写明不归这条管的三样——行高（由内容决定）、圆角（`--r-*` 三档 + 胶囊 100 + 5/7 光学微调）、
  字号（只在这里登记档位，没有令牌也没有门禁）。
- **`scripts/test_check_ui_scale.py` 26 条离线单测**：偶数与 1 放行、奇数红、负偶数外边距放行、同行与上一行
  理由放行、理由过短红、隔一行无效、注释掉的声明不算破格、同规则后值覆盖前值、内联 style 与脚本设的间距都扫；
  族成员缺规则红、高度 / 字号出档红、同尺族写死 px 红、空档位红、一族只一个成员红、列数不对红、同尺列乱写红、
  没表红、字号走令牌时跳过拟合、缺规范或缺皮肤退 2、真仓库须绿。

### Changed

- **间距收敛到偶数格（10 处）**：`.lights` 的 `gap: 9px → 8px`、`.tab.pend` 与 `.btn-sm` 与 `.chip` 的
  `padding: 0 9px → 0 10px`、`.updbar` 的 `0 8px 3px 12px → 0 8px 2px 12px`、`.updbar-body` 的 `gap: 3px → 2px`、
  `.field input` 的 `4px 11px → 4px 10px`、`.p-search` 的 `gap: 7px → 8px`、`.lib-site` 与 `.lib-cmd .lib-where`
  的 `padding: 0 5px → 0 6px`。全是 1px 级调整。
- **输入族统一由 `--h` 定尺**：`.find input` 的 `height: 24px` 改 `calc(var(--h) - 2px)`、字号 `14 → 13`；
  `.lib-search` 与 `.lib-group-form input` 的 `height: 26px` 改 `var(--h)`，`.lib-search input` 改 `height: 100%`。
  此前三个输入框高度散在 24 / 26 / 28，换密度（紧凑 24 / 宽松 32）时只有 `.field input` 会跟，另外两个掉队。
- **`docs/ui-coverage.md` 按有效值改正三处登记**：`.btn-sm` 原写「内边距 7、字号 14」是被同一规则里后一条
  声明盖掉的旧值（有效值是 `0 10px` 与 12，本来就比常态按钮小），改判 ✓；`.field` 输入框高度已全族统一，
  改判 ✓；`.sk-item` 高 26 属行高、不归控件族，改判 ✓ 并写明依据。§三那段「刻度判据下一轮做」改为已做。
- **`scripts/rc.py` 接入 A63**：计划表 + 分发分支 + 首部编号三处一起进位到 `A1–A63`；`docs/scripts.md`
  门禁表补 `check_ui_scale.py`、总入口区间改 `A1–A63`；`docs/design-spec.md` §1 判据表把原「间距/字号/圆角
  没有脚本」一行换成 A63，§4 的缺口段按现状改写，§6 验收清单加 A63 一条与「新加控件先认族」一条。

### Added

- **A63 扩到圆角：同值不同源判红**（补十）。`border-radius` 四向都扫，裸值只要**等于某个 `--r-*` 令牌的值**
  就判红——`6px` 和 `var(--r)` 今天长得一样，令牌哪天从 6 调到 8，写死的那处不会跟；这类「同值不同源」
  正是 A60/A63 前半都拦不住的一格。除 `var(--r-*)` 与 `calc(var(--r) ± Npx)`（对令牌的有限位移）外，
  只放光学小档 1 / 2 / 4 / 8、胶囊 `100px`、圈 `50%`、`0`，别的裸数字一律破格，就地交代仍走同一个
  `scale-ok: 理由`。与尺寸族不同，这一条不做反向核——令牌可以留着备用，不逼每支立刻有主。
- **`docs/design-spec.md` §7 加圆角一段**：写清「同值必须同源」的理由与允许的几种写法，并把末段
  「圆角暂无门禁」删掉；§1 判据表、§4 缺口段、§6 验收清单（加一条「改圆角先问是不是令牌该管的事」）同步。

### Changed

- **11 处同值裸圆角改回令牌**：`--r-sm`（5px）5 处 —— `.tab-edit`、`.btn-sm`、`.field input`、`.menu button`、
  `.set-nav-item`；`--r`（6px）4 处 —— `.bar .icon-btn`、`.bar .btn`、`.btn`、`.input-group`；
  `--r-lg`（10px）2 处 —— `.modal`、`.menu`。渲染值一个都没变，改的是来源。
- **`.q-badge` 的 7px 改 8px**：7 既不在令牌上也不在光学小档上，与 `--r-sm` 差 2px，肉眼分不出却多出一个数字。
- **`docs/ui-coverage.md` 按现值重写圆角口径**：§三的 `border-radius` 分布改成实测的 90 处
  （`var()`×61、`calc()`×1、胶囊 6、0 ×6、圈 5、4×4、2×3、8×2、1×2）；§二里「圆角 5 是字面量」
  「胶囊半径没有令牌」「行高与圆角都没有门禁」四处说法按现状改掉。
- **`scripts/test_check_ui_scale.py` 26 → 36 条**：新增 10 条钉圆角（同值裸值红、令牌绿、`calc` 位移绿、
  档外 7 红、光学小档绿、胶囊 / 圈 / 0 绿、四向属性也扫、理由放行、理由过短红、同规则后值覆盖）。
  真仓库 5 例双向反证全中（`6px` / `7px` / `border-top-right-radius: 5px` 红，`var(--r-lg)` / `2px` 绿）。

### Added

- **A63 再加一半：并排的行同尺**（补十一）。文件区是两列并排（左 `.list li` 本地、右 `.files li` 远端），
  但只有左列写了密度覆盖——紧凑档左 28 / 右 32、宽松档左 38 / 右 32，切密度时两列行**当场不对齐**，
  而默认档完全正常，所以只有把密度真切过去才看得见。判据不写死任何具体值：`docs/design-spec.md`
  §7.1 登记「哪几列是并排的」，门禁对每族逐档（常规 / 紧凑 / 宽松）取成员的有效 `height` 再**互相**
  比，任何一档不相等就点名是哪一档、谁跟谁差多少。同一族至少两个成员、每个成员每档都得有 height 规则。
- **`docs/design-spec.md` §7.1「并排的行」**：唯一登记处，写明「同一族在同一密度档下的有效高度必须全等，
  逐档比，不只看默认档」；§7 开头由「三件事」改为「四件事」，§1 判据表、§6 验收清单（加一条「改行高
  三档都跑」）同步。

### Changed

- **`.files li` 补上密度覆盖**：紧凑 28、宽松 38，与 `.list li` 合并成同一条规则
  （`:root[data-density="compact"] .list li, … .files li { height: 28px; }`）。这是 4 / 6px 的真实视觉
  变化，本轮只跑了静态判据与单测，未走两图验收。
- **`scripts/test_check_ui_scale.py` 36 → 44 条**：新增 8 条钉并排（三档同尺绿、默认档不一致红、
  只有一列跟紧凑档红、成员缺 height 红、一族只一个成员红、列数不对红、缺 §7.1 表红、
  §7.1 的三格表不被 §7 的五格判据串进去）。真仓库 3 例双向反证：默认档改 34 红、只留左列跟紧凑档红、
  两列一起改 40 绿（判据比的是「成员之间是否相等」，不是绝对值——这一点刻意如此）。
- **`scripts/rc.py` 的 A63 描述、`docs/scripts.md` 门禁表**：补上「并排行」这一半。

### Added

- **A64：文字与底色的对比**（补十二）。新增 `scripts/check_ui_contrast.py`：按 `docs/design-spec.md`
  §8 的登记表逐对算 WCAG 相对对比（带 alpha 的前景先按 alpha 叠到底上，浅深各算一遍取更差的那侧），
  五档下限（正文 4.5 / 说明 4.5 / 提示 3.0 / 占位 3.0 / 禁用 1.6）钉死在脚本里，文档只能引用。
  这是 `docs/ui-coverage.md` §四 第三项「暗色下逐元素的可读性没有逐条量过」第一次有了数字。
- **§8「已知不达标（只减不增）」这本账**：首轮量出 16 对，其中 **11 对不达标**——浅色下
  `--text-3` 2.85 / `--text-4` 1.83、`--primary-ink` 铺窗口底 4.10，以及 `--error` / `--success` /
  `--warning` 当文字用的 1.74～3.41（HIG 亮红、亮绿、亮橙的明度天生过不了 4.5）。账里每条写清改法，
  三种情况判红：新出现不达标没记账、账里记的已达标没销账、账里记的不在登记表里。
- **反向核**：`--text` / `--text-2` / `--text-3` / `--text-4` / `--primary-ink` / `--error` /
  `--success` / `--warning` 八支文字令牌一支都不许漏在登记表外；暗色块里没定义的按继承算并标出来。
- **`scripts/test_check_ui_contrast.py` 20 条单测**：档位改数字/加档/缺档、alpha 合成、令牌缺失、
  颜色认不出、不达标未记账、记账后转绿、已达标未销账、账里写不存在的对、计划过短、文字令牌漏秤、
  暗色继承被标出、暗色覆盖后两侧都变、规范或皮肤缺失退 2。

### Changed

- **`scripts/rc.py` 接线 A64**（计划表 + 分发 + 首部 `A1–A64`）；`docs/scripts.md` 门禁表、
  `docs/design-spec.md` §1 判据表与 §6 验收清单（新增第 10 条）同步。
- **本轮只立秤、不动色**：11 对全部记账，一处颜色没改——改色是视觉变更，必须配「稿侧渲染 + 机侧截图」
  两张原图，而机侧那张要先把这一版构建出来。真仓库 3 例双向反证：浅色 `--text-2` 压到 40% 红并点名
  「说明句」、删掉账里一行红「没记账」、把 success 两套都改到达标后红「请销账」。

## [1.4.9-Alpha5] - 2026-12-23

这一版不碰界面，收的是两件一直用手做的事：**量盘**和**出稿侧帧**。两件都栽过——盘满了被误诊成代码坏
（`os error 112`），稿侧帧靠肉眼在 2 倍大图里找坐标裁，写错一个数就裁到隔壁帧，而 DPP §7.7 只认
「稿侧渲染 + 机侧截图」两张原图，裁歪了等于这一轮没有证据。

### Added

- **`scripts/check_disk.py`：开编前的盘余门禁**（门禁 A54）。盘余低于 `--min`（默认 8 GB）直接判红并说清差多少；
  同时列出该清的三类可再生东西——`target/debug`、`.tmp` 里够旧的诊断日志、只留最近两版的旧 `assets-*`。
  体积按**唯一文件**算（`st_dev`/`st_ino` 去重）：cargo 把最终产物从 `deps/` 硬链接一份到 profile 根，
  逐个文件累加会把同一块数据数两遍，实测 `target/release` 逻辑 6.67 GB 里有 1.56 GB 是这种重复。
- **`scripts/render_design.py` + `design/render/frames.json`：稿侧渲染与按登记裁帧**（门禁 A55）。整页按
  `--scale`（默认 2x）渲出来，逐行扫页面底色找帧，帧依次编号 A、B、C…；`--entry`/`--all-entries` 按登记
  重出已提交的帧，裁框不在帧内就判红——宁可红，不许悄悄裁到隔壁帧。坐标只写在登记里一处，文档只写「按登记渲」。
- **单测两份**：`scripts/test_check_disk.py`（22 条：版本键排序、只清三类、留最近两版、硬链接只算一次、
  `--apply` 真删后路径不在、源码里不许出现回收站 API）、`scripts/test_render_design.py`（17 条：底色取左上角、
  细条不成帧、单像素噪声不切帧、帧号越界、裁框越界拒裁、已提交帧尺寸）；A35 的 discover 会跑到它们。

### Changed

- **订正 Alpha4 更新内容里的一句话**：那里写着状态位「固定 60px 宽并始终占位」，实际交付的是**状态位贴着标签、段器
  `margin-left: auto` 顶到右缘**——60px 那版会让主题段器比同页「界面字号」段器左移约 50px，右缘不齐，做的时候就被换掉了。
- **`design/render/hig-themerow.png` 改由脚本出**：`python scripts/render_design.py --entry hig-themerow.png`
  （帧 F、裁框 568,6521,1806,7131、应有尺寸 1238×610），与改前那张不是同一裁框，重出后逐像素可复现。

## [1.4.9-Alpha4] - 2026-12-23

「跟随系统」跟的是谁、此刻跟成了什么，界面上一个字都没有。Alpha3 把行为修对了，可用户仍会以为它没生效：
Windows 的「应用」模式与「Windows 模式」是两项独立设置，跟的是前者，界面上却看不出来；档位选中「跟随系统」
之后也没有任何地方写着「现在画成亮还是暗」。这一版把这两个事实放到行上。

### Added

- **主题行加一格「现在：亮 / 暗」**（`#s-theme-now`）：只在「跟随系统」档写，写的是这一刻 `prefers-color-scheme`
  解析出来的结果；选亮 / 选暗时留空——那两档自己就是答案。格子贴在标签右边、不占段器的地方，段器仍
  `margin-left: auto` 顶到行右缘（这一条中途改过：状态位若放段器右侧并固定 60px，「主题」段器会比同页
  「界面字号」段器左移约 50px，右缘不齐）。
- **主题标签后加 `?` 说明位**（`#s-theme-q`，16px 圆徽）：悬停给一句「跟随系统：读 Windows 的『应用』模式
  （设置 › 个性化 › 颜色 › 选择默认应用模式），不是『Windows 模式』；亮 / 暗是固定档，不看系统」。这句话不常驻行里。

### Changed

- **稿侧同步**：`design/portio-shell.html` 的设置帧里，主题行由旧的「标签 + 一行说明文字」改成与机侧同形的
  「标签 + 段器 + 状态位」，段器在这一行按机侧同值取 32（内钮 28、字 13），稿侧渲染 `design/render/hig-themerow.png`。

## [1.4.9-Alpha3] - 2026-12-23

「跟随系统」跟不动：建窗时窗口被写死成深色（`.theme(Some(Theme::Dark))`），WebView2 的
`prefers-color-scheme` 跟着被钉死，永远报「深色」。设置里选「跟随系统」时 `data-theme` 是清空的、
界面全靠媒体查询决定，于是系统明明是浅色，Portio 照样画成暗的——档位是 auto、画出来却是暗的，
用户看到的就是「跟系统不一致」。

### Changed

- **主题拆成「档位」与「解析结果」两份**：设置里选的 auto / light / dark 叫档位，交给后部落
  `theme_mode.txt`；此刻实际画哪一档（auto 时问系统）落 `theme.txt`，只给下次启动定窗口底色。
  以前只有一个 `theme.txt`，auto 被解析成具体一档后就没法还原「用户其实选的是跟随」。
- **auto 时窗口不设主题**：`theme_of_mode("auto")` 返回 `None`，WebView2 才会真的跟随系统；
  选亮 / 选暗才 `Some(Light)` / `Some(Dark)`，把原生那层（滚动条、右键菜单、系统绘制的部件）
  也钉到同一档，不再出现「界面是亮的、原生控件还是暗的」。
- **开机就按上次的档位建窗**：`read_theme_mode()` 先读档位再决定建窗主题，选亮的人不会先被画一帧暗的再翻过来。
- **系统在运行时切换也跟得上**：监听 `prefers-color-scheme` 的 change，auto 档下补一次 JS 侧算出来的部分
  （终端配色、`.term-holder` 底色）并把新的解析结果写回 `theme.txt`，下次启动直接对。

### Fixed

- **系统是浅色、Portio 还是暗的**（本轮用户报的那条）：根因就是建窗时的 `Theme::Dark`。
  实测同一台机器注册表 `AppsUseLightTheme=1`、修前 WebView2 报 `prefers-color-scheme: dark = true`，
  修后报 `false`、`--bg-container` 从 `#252525` 变 `#ffffff`。
- **选了「亮 / 暗」但媒体查询没跟着翻**：以前只改 `data-theme`，凡是用媒体查询写的零碎样式
  仍按系统走；现在窗口主题一并钉住，两边同一份。

### 验证方式

- 装机前先用 `target\release\portio-app.exe` 挂 CDP 走一圈档位：默认 auto（系统浅色）→ 媒体查询 false /
  底色 `#ffffff` / 文件 `auto+light`；选暗 → 媒体查询 true / `#252525` / `dark+dark`；
  选亮 → false / `#ffffff` / `light+light`；再选回 auto → 恢复 `auto+light`。
- `alpha3_e2e.py` 新增 `themesys` 组 7 条：dataset 交还媒体查询、**WebView2 报的深色偏好与注册表真值一致**
  （这条是主判据，钉死窗口主题时它必红）、底色随解析结果、两个文件内容、亮/暗两档的界面与文件、
  选回 auto 后档位与 dataset 双双还原。
- 证据图：`docs/shots/portio-{light,dark}-themesys.png`——都停在设置 › 外观、档位都是「跟随系统」，
  机器系统此刻浅色，所以两张都是浅色（传 `--theme dark` 抢拍也一样，这才是「听系统的」）。
## [1.4.9-Alpha2] - 2026-12-23

更新这条路原来是「借错误条说话 + 背后自己退出去装」：有新版时弹的是红底红字的故障条，点「更新」之后
门厅一个字的反馈都没有（进度画在设置页里），下完 800ms 进程自己没了，用户眼里就是「操作的时候突然自动退出」。
这一版把这条链路重做成一条自己的更新条，并且**默认下载完就停下**。

### Changed

- **独立的更新条，不再借错误条**：面板底色 + 一条 1px 分隔线、图标底色用主色淡层、标题 13 / 副行 12，
  主钮与全站同高（22）同圆角（5）。错误条还是红的——它说的是「有事打断你了」，更新条只是「可以顺手做的事」。
  进度条不走文字行里，而是贴在这条的下沿、通栏 3px——压在字底下会被读成下划线。
- **四种状态各有字**：可更新（版本 + 体积 + 「下载并安装 / 跳过这一版」）、下载中（百分比 / 已下 / 总量 /
  实时速率 / 剩余时间 + 条内进度）、已就绪（「点右边才装，装的时候 Portio 会关一下」）、失败（整条转错误色 + 「重试」）。
  校验阶段没有可划的比例，用一道来回走的浅色条表示「在算，但不知道还剩多少」。
- **下载完不再自己装**：默认停在「已就绪」，要点「重新启动并安装」才走安装；按下去先说清
  「Portio 会关闭，装好自动打开新版本」，1.2 秒后才交给安装器——那 1.2 秒是给用户看清发生的什么。
  设置 › 更新检查新增「下载完：等我点安装 / 自动安装并重启」，默认前者；偏好进设置导出白名单。
- **更新条与错误条同一列叠放**：`--alert-h` 改成一并量两条的高度，抽屉与浮层的起点跟着下移；
  错误条在时更新条让位，只有「下载中 / 安装中」例外——那时进度更急。

### Fixed

- **点更新后没有任何反馈**：原先进度只写设置页的 `u-bar`，门厅那条提示条不显示任何数字；
  现在百分比、已下载、总量、速率、剩余时间都写在更新条上，门厅和会话页都能看见。
- **装的时候窗口突然消失**：`update_install` 之后 800ms 进程就退，界面上没有任何「要关了」的提示；
  现在先转「正在安装」并写明会关闭、会自己回来，再延迟 1.2 秒退出。

### 验证方式

- `python scripts\alpha3_e2e.py --json .tmp\e2e-a149a2.json` → 见 docs/rc-last-run.json；新增 6 条更新条断言：
  可更新态（高 44、底色与 `--bg-container` 同色、主钮 22/圆角 5）、下载中（进度条 3px 填充 58%、
  文案带 58% / 2.8 MB / MB-per-s / 还剩）、已就绪（主钮「重新启动并安装」、副行「点右边才装」）、
  按下主钮 0.5 秒后仍是「正在安装」且进程活着（不是一点就退）、失败态整条转错误色 + 「重试」、
  错误条与更新条的让位关系与 `--alert-h`。
- 证据图：`docs/shots/portio-{light,dark}-updbar{,_dl,_ready}.png`（6 张，只摆状态不联网）。

## [1.4.9-Alpha1] - 2026-12-23

分屏宽度从「全局记一个数」改成「按这两台分别记」：A↔B 调好的 6:4 不会被下一次随手拖成 3:7 覆盖，
换一对机器就回默认档；把手上多了右键三档与「忘记这两台的宽度」。

### Changed

- **记忆按「这两格」分桶**：偏好里新增 `splitPairs`，键是两格的标签号（`stripId`）排序拼接——
  分屏记的是这两格，不是这两个站点：同一台机器开两格（两个目录 / 两个用户）也很常见，按站点记会撞成同一个键、
  记忆整条失效。拖把手松手只写这两格的桶，满 40 对按最近使用淘汰；老版本留下的全局 `splitRatio`
  只在这两格还没有记录时兜一次，不再写。
- **把手上右键可挑档**：均分 / 左宽 / 右宽 / 忘记这两格的宽度。挑档 = 落 `splitDef` 并删掉这两格的记忆
  （否则旧记忆会一直压着，点了「左宽」看不出变化）；这两格没记过时「忘记」按 disabled 呈现。
- **键盘大步**：左右方向键仍是每次 2%，按住 Shift 每次 5%。
- **设置文案讲清粒度**：「记住上次比例」那行改成「这两格下次分屏还用这个宽度」，
  并补一行「按这两格分别记：同一台机器开两格也各记各的，换一对标签不会跟着改」。

### Fixed

- **拖拽中 `aria-valuenow` 读的是偏好不是在手值**：同族残留缺陷（与 1.4.8-Alpha4 的拖拽不回写同源），
  拖拽途中读屏一直停在旧数；改成用 `splitSetRatio` 的返回值。
- **关掉「记住比例」后一重画就跳回默认**：`paintRatio()` 无参时回偏好，于是窗口一缩、抽屉一开就把刚拖的宽度
  抹掉；改成有在手值就按在手值画，开分屏时才从偏好取初值。

### 验证方式

- `python scripts\alpha3_e2e.py --json .tmp\e2e-run3.json`（A13/A14）→ **526/526 通过**：新增 8 条
  「分屏记忆按这两格分桶」——桶键形状（标签号排序拼接）、只写 `splitPairs` 不再写全局、
  同一对左右互换仍生效、别的一格的桶不压过来、把手右键菜单 4 项、忘记后回默认档、
  右键挑「左宽」压掉旧记忆、Shift+方向键 5%。首跑 515/526 正是这条的取证价值：按站点记时两台都在 2225
  撞成同键、记忆整条失效，改成标签号后才全绿。
- `python scripts\skin_spec_check.py` / `check_versions.py` / `check_changelog.py` / `check_changelog_facts.py` /
  `test_shots_manifest.py` / `workarea_check.py` / `python -m unittest discover -s scripts -p "test_*.py"` 全绿。
- 完整 RC：`python scripts\rc.py --record docs\rc-last-run.json`。

## [1.4.8-Alpha4] - 2026-12-23

三个窗口按钮不再被看成「三个方块」：常态底色就是标题栏自己的颜色、字形降到顶栏次要层级，只有关闭钮悬停才变红。

### Changed

- **常态彻底不像按钮**：Windows 支三钮底色保持 `transparent`（跟着标题栏走，实测取色与 `.bar` 完全同值），
  字形色从 `--text` 收到 **`--text-2`**——和顶栏其它图标同级，不再比它们更黑、更抢眼。
- **细线不再糊**：`.i-win` 的 SVG 加 `shape-rendering: crispEdges`，200% 缩放下 1px 细线按设备像素画实，
  不再是带抗锯齿灰边的粗笔画。
- **悬停分工**：最小化 / 最大化按 Windows 正常行为铺 `--fill` 并把字形提回 `--text`；关闭钮悬停 `#c42b1c`、
  按下 `#b22a1b`、字形转白（不变）。
- **稿同步**：`design/portio-shell.html` 的 `.win` 段同步 `--text-2` 与 `crispEdges`；顺手删掉稿里一条
  遗留的 `.win .icon-btn { width:30px; height:28px }` 覆盖（它把稿侧三钮压成 30×28，与机侧 46×44 对不上）。

### Fixed

- **分屏把手拖不动**（整份 e2e 抓到的真缺陷）：拖拽中走 `splitSetRatio(v, keep=false)` 的 `else paintRatio()`，
  而 `paintRatio()` 用 `splitRatio()` 从偏好读旧值——拖了画面不动，松手 `onUp` 又把旧比例写回盘，等于全程无效。
  键盘 `ArrowRight` 走的是另一条落盘路径，所以一直好使，缺陷被藏住了。改成 `paintRatio(use)` 接受在手比例、
  拖拽中传当前值、`onUp` 用 `split.ratio` 落盘。

### 验证方式

- `python scripts\skin_spec_check.py` → 58 项 0 不一致。
- `python scripts\workarea_check.py`（A53）→ **13/13**：新增「常态不抢眼：三钮字形等于 `--text-2`、
  细线 `crispEdges`」一条，读的是装好的那份 exe 的算后样式；原有「底色必须 `rgba(0,0,0,0)`」继续拦住 id 覆盖回归。
- `python scripts\alpha3_e2e.py --json .tmp\e2e-run2.json`（A13/A14）→ **518/518 通过**：整份 e2e 首次跑到尾。
  此前「跑不完」的根因是共享 `EBWebView` profile 让渲染进程在原生层卡死（`Debugger.pause` 停不住、
  单核 99%～102%）——`scripts/vdesktop.py` 改成每次 `popen()` 注入一次性 `WEBVIEW2_USER_DATA_FOLDER` 后消失，
  详见台账 DT-1536。同一轮把 24 条红按成因分开处理：分屏拖拽是产品缺陷（见上），抽屉 360→320 / 双栏 660→640 /
  命令栏 40→36 / 外观页三带五行→四带八行是断言过期，多会话之后 `.xterm-screen` 与 `.cmdbar` 会取到隐藏那份是探针取错对象，
  alpha10 冷却用例改成数真写进通道的字节（回显被 `\r` 覆盖，数行数恒为 0）。
- `python scripts\rc.py --record docs\rc-last-run.json`：发版前 **29 项 → 28 通过 / 0 失败 / 1 未验（690.2s）**，
  发版回填资产后重跑 **29 项 → 29 通过 / 0 失败 / 0 未验（623.4s，exit 0）**：cargo test 188 绿、clippy 零警告、
  A13/A14 两组真链路 422 条全过（同轮 e2e 共 518 条）、装机那份 A50/A51/A53 全过、截图清单 153 张对得上、
  成绩单与清单首部对表（A49）一致。顺带修了 A35：`rc.py` 首部那句「对应 docs/rc-checklist.md §1 的 A1–A52」
  没跟着 A53 一起进位，四条 `test_rc_*.py` 的「首部计数 = 计划表最大号」断言把 626 条单测整组判红；
  改成 `A1–A53` 后 626 条全绿。
- `docs/artifacts.json`：tag `v1.4.8-Alpha4` 推上去后 Release 三平台全绿、四份资产（setup 4,989,640 / dmg 14,448,263 /
  deb 9,925,740 / AppImage 87,722,488 字节）逐份下载核 sha256，记录 441 → **445**，A48 由未验转 **PASS**
  （盘上 4 份、包体内版本串、tag 指向、Release 大小全对上）。

## [1.4.8-Alpha3] - 2026-12-23

Windows 上那三个窗口按钮回到 Windows 的样子：贴右上角、细线 SVG 字形，不再是左上角的三颗红黄绿圆点。

### Changed

- **窗口三钮按平台分两套，同一份 DOM**：平台在首帧之前由 `ui/index.html` 里的一行脚本判成
  `:root[data-os="windows|macos|linux"]`。macOS 支照旧是左上角 12px 圆点（图形悬停才出现）；
  Windows 支改成 Windows 11 标题栏口径——**46×44 命中区贴住窗口右上角**、自左向右
  最小化 → 最大化 → 关闭（靠 `order` 摆，不动 DOM）、图形换成 **10×10、1px 细线 SVG** 且常显、
  悬停铺 `--fill`、**关闭钮悬停整块变 `#c42b1c`**、顶栏右侧内距归 0（钮与窗口角齐平）。
- **三钮的尺寸进注册表**：`hig.spec.json` 新增 `winBtn 46 / winBtnH 44 / winIcon 10`，
  `skin_spec_check.py` 新增「窗口三钮」一组校验（55 项 → **58 项**）。
- **最大化与还原两套字形**：Rust 侧 `window_state` / `window_control` 本来就回状态串，前端现在把它
  落到 `:root[data-win]` 上，Windows 支据此在方框与「两枚叠角方块」之间换字形；双击拖拽区
  最大化也跟得上（窗口一 resize 就重问一次）。
- **底色的 id 覆盖**：macOS 支那三颗点是用 id 写底色的（`.lights #btn-min { background: #febc2e }` 等），
  权重高于 Windows 支的类选择器——第一版装机出来是「黄绿红三块整色块」，尺寸字形全对、只有底没盖住。
  Windows 支现在按 id 再盖一遍（常态透明 / 悬停 `--fill` / 按下压深），不用 `!important`。
- **稿同步**：`design/portio-shell.html` 10 屏的 `.win` 由「24px 通用图标按钮」换成 46×44 命中区、
  10×10 细线字形、关闭钮悬停 `#c42b1c`，顶栏右侧内距归 0；稿的 `.cmdbar` 也从 `inset:0 0 auto 0` 改到
  `top:44`（旧稿把它钉在帧顶，渲染时整条标题栏都被盖住）。

### 验证方式

- `python scripts\skin_spec_check.py` → 58 项 0 不一致（含新增的三项）。
- `python scripts\workarea_check.py`（A53）→ **12/12**：新增「三钮按 Windows 摆在右上角」、
  「命中区与字形」（含底色必须是透明的 `rgba(0,0,0,0)`——就是上面那条 id 覆盖的回归）、
  「关闭钮悬停 #c42b1c」三条，全部在装好的那份 exe 上量。

## [1.4.8-Alpha2] - 2026-12-23

工作区减重，按 `docs/ui/plan-ui-weight.md` 的 B 档落地（拆盒 + 一层一种 + 固定带宽收窄）。

### Changed

- **终端那层没有盒子**（`.term-holder`）：去掉 `margin:12` / `border:1px` / `border-radius:10`，
  padding 由 `10px 12px` 收到 `6px 10px`。第一行字的 y 从 **75px 降到 50px**（顶栏 44 + 内衬 6），
  左右内衬从 25 降到 16，终端可视区 1130×592 → **1164×628**（+9.3% 面积）。分区改由底色差表达。
- **内衬与终端同一个底色**：`.term-holder` 的底色不再取主题的 `--term-bg`（浅色界面是白），
  而是跟 xterm 实际的配色背景走（`holder.style.background = termPalette().background`）。
  此前浅色界面配深色终端，6/10 的 padding 会露出一圈白边，看着像「终端套在卡片里」；
  现在终端从顶栏下沿一路铺到窗口四边。配色/主题一改就跟着重算。
- **顶栏一条 44**：`--bar-h` 52 → 44，`.bar` 不再画 `border-bottom`（线与底色在说同一件事）。
- **命令栏变浮条**：`.cmdbar` 由「在流里占 36」改成 `position:absolute` 浮在终端顶上（只用阴影表态），
  默认仍是折叠。展开前后 `.term-holder` 高度不变——被 e2e 断言钉住。
- **文件面板两种打开方式**（设置·外观 ·「文件面板」·「打开时」）：`浮在上面`（默认，不挡命令）/
  `挤开终端`（右栏并排，`#views` 让出 `--drawer-w`）。挤压态是分区，不画阴影、不画左边线；
  只有抽屉真打开时才让位，关上立刻回满宽。宽度 360 → **320**（双栏 660 → 640）。
- 分屏焦点从「卡外沿 3px 环」改成 **2px 内环**：终端已经贴边，往外画环会被窗口裁掉一半；
  稿 `design/portio-shell.html` 的 `.pane.focus` 同步改成 `inset` 环。
- 稿件同步：顶栏 32 → 44、命令栏改成浮条 36、`.term` 内衬 6/10；**单栏屏去掉焦点环**
  （代码里 `focused` 只在分屏时加，稿里却给单栏也画了 2px 内环，对稿时看着像机侧漏了）。
- `hig.spec.json` 注册 `termPadY 6` / `termPadX 10` / `termBorder 0` / `drawerW 320`、`bar 44` / `cmdbar 36`；
  `skin_spec_check.py` 新增「内衬」与「边界」两组（52 → **55 项**，0 不一致）。
- e2e 增 **8 条**：顶栏 44 / 终端无盒（border 0、margin 0、padding 6/10）/ 第一行字 y=50 /
  内衬底色 = 终端背景色 / 命令栏是浮条且不挤高度 / 抽屉默认浮层 320 无左边线 /
  挤开态会话区让出 320 且无阴影 / 关上回满宽。
- 新增 `scripts/workarea_check.py`（RC **A53**）：上面这 8 条单独拎成一条能独立跑的门禁——
  自己起一台假 SSH、拉起装机的那份 exe、真开一台会话，量顶栏 / 内衬 / 首行字 / 内衬底色 /
  命令栏浮条 / 抽屉两态，量完就收（**9/9**）。e2e 里同名断言这两周遭「开完会话后调试通道不回声」
  挡在半路（DT-1489），这条给它们留一条总能跑到的路。
- `shots.py` 增 `--theme light|dark` 与断线自愈：拍到二十几张图调试通道不回声时，先重连一次，
  还不行就重启应用、从这一场接着拍（此前整轮直接崩，只留半套图）。本版按新口径把 70 张证据图整轮重拍。
- 测试侧：CDP 通道卡住或断开时先重连再重试一次（`ux_smoke.Cdp.call`）。此前渲染进程一停顿，
  `eval` 的 `awaitPromise` 拖过 20s，整条调试通道报 `Connection timed out`，整轮门禁直接判红，
  看着像应用挂了——实际会话还在、shell 还在跑。

## [1.4.8-Alpha1] - 2026-12-23

### Added

- 分屏可拖比例 + 比例记忆（把界面重写时丢掉的 1.1.10-RC1 能力补回来）：
  `#views` 内新增 `#pane-grip`（`role=separator`，`aria-valuemin/max/now` 25/75/当前值，
  `tabindex` 可聚焦，`7` 号位 `hidden` 到开分屏才露），9px 命中区；CSS 改成
  `.views.split{--pane-a:50%}` + `.pane-a{flex:0 0 calc(var(--pane-a) - 4.5px)}` 的量宽，
  右栏不再自己画 `border-left`（线由把手画，避免双线）；比例夹在 25%–75%，拖到边上不会把另一栏挤没。
  鼠标拖（`mousedown` 在把手、`mousemove/mouseup` 挂 window 捕获阶段，**松手才落盘**）、
  双击把手回默认档、键盘 ←/→ 每次 ±2% 且 `aria-valuenow` 跟着改写。
- 设置·外观页新增「分屏」band：均分 / 左宽（60）/ 右宽（40）三档 seg + 「记住上次比例」开关；
  关掉记忆后重开分屏回默认档，勾选框与落盘值同步。
- `hig.spec.json` 注册 `paneGrip 9` / `paneMin 25`；`skin_spec_check.py` 加 `.pane-grip` 宽度一档
  （52 → **53 项**，0 不一致）。
- 稿件 `design/portio-shell.html` 的分屏屏补 `.grip`（9px、`::after` 1px 线）与 `ratio-a/ratio-b`（62/38），
  删掉 `.pane + .pane` 的 border；稿侧帧 `docs/shots/hig-splitpane-{light,dark}.png`（各 2360×1380）。
- 机侧帧 `docs/shots/portio-{light,dark}-splitpane.png`（各 2360×1380，62% 分屏 + 两栏各敲一条命令）；
  清单 146 → **148 张**。

### Fixed

- e2e 假服务器的主机密钥从「每轮现生成」改成跨轮固定（`.tmp/e2e-host-rsa`）：端口是固定的
  （2225/2226/2227/2231），密钥一轮一换就必然把上一轮留在 `known_hosts` 里的那行判成
  `HOSTKEY_CHANGED`，`connect` 直接返回 `{ok:false,hostkey:true}`、一条会话都不建——整轮从第一次
  连接起全红，红点还落在与本轮改动无关的断言上（本轮复现 6 次）。
- `alpha3_e2e.py` 的第一次连接改成「不 await + 等会话」，并在返回 `{ok:false,hostkey:true}` 时
  清掉该测试口的残留指纹重连一次；`ux_smoke.py` 的 CDP 超时可用 `PORTIO_CDP_TIMEOUT` 覆盖
  （默认 20s，慢机上一条 `awaitPromise` 的 eval 会把整条连接带崩，看起来像应用卡死）。

## [1.4.7-Alpha2] - 2026-12-23

### Added

- 弹窗层稿 `design/portio-modals-hig.html`：补全连接 / 改名 / 新建文件夹 / 同步 / 权限 / 编辑器六屏各 1180×742，
  DOM 照 `ui/index.html` 现行节点摆，骨架统一头 57 / 脚 53 / 体 `16 24`。出四张帧
  `design/render/hig-modals1{,2}.png` 与 `-dark`（各 2456×4884 @2x，`?part=1|2` 拆图）。
- 机侧六屏：`scripts/shots.py` 增 `modalask` / `modalname` / `modalnew` / `modalsync` / `modalperm` / `modaledit`
  六场，明暗共 12 张（`docs/shots/portio-{light,dark}-modal*.png`），清单 126 → **138 张**。
  同步那屏的计划用 `paintSyPlan()` 摆，跟真扫描同一套渲染，不是手拼 DOM。
- `hig.spec.json` 注册九个弹窗宽度：`modalW 416` / `modalWide 520` / `modalSet 600` / `modalName 420` /
  `modalSync 620` / `modalPerm 460` / `modalEditor 720` / `modalCmp 720` / `modalMask 560`；
  `skin_spec_check.py` 按选择器逐档复核（43 → **52 项**，0 不一致）。
- 弹窗层另三屏进帧：掩码（`.modal-mask` 560）/ 同机提示满 40 对（`#twinpick` 416）/ 站点别名满 40 条
  （`#aliaspick` 416）。稿 `design/portio-modals-hig.html` 增 G/H/I 三屏与 `?part=3`，出 `hig-modals3.png`
  与 `-dark`（各 2456×2442 @2x）；机侧 `shots.py` 增 `mask` / `twinpick` / `aliaspick` 三场，清单 138 → **140 张**。
- `shots.py` 增 `--only a,b`：只重拍点名的几场，补一两屏不必整跑（清单里别的行一条不动）。
- 弹窗层补两处互动态（此前九屏只有终态）：补全连接的键盘焦点态、同步的扫描中态。稿 `?part=4` 出
  `hig-modals4.png` 与 `-dark`（各 2456×1644 @2x）；机侧 `shots.py` 增 `modalaskfocus` / `modalsyncscan`，
  `shot()` 加 `keep_focus`（焦点那场不再 blur），清单 140 → **144 张**。
- 弹窗层补删除确认一屏（`.modal` 416）：稿加 L 屏与 `?part=5`，出 `hig-modals5.png` 与 `-dark`（各 2456×1692 @2x）；
  机侧 `shots.py` 增 `confirm` 一场（走真的 `askConfirm`，收尾 `closeConfirm`），清单 144 → **146 张**。
  稿里补 `.btn-danger`（实底 danger、白字、圆角仍 6）与 `.modal-confirm .modal-body > p`（两段各 16 下留白，
  对上 `hig.css` L683）。
- `scripts/alpha3_e2e.py` 再补两条管这一屏的断言（499 → **501**）：正文两段 `margin-bottom` 都是 16px；主钮底色 =
  `--error`、白字、圆角 6px（危险动作不跟主色胶囊）。
- `scripts/merge_a1470_artifacts.py` 改成通吃任一本版：tag 与下载目录走参数（省略时取 `package.json` 当前版本、`assets-<版本>`），
  四份资产的 sha256 与字节数必须与 Release 上的 digest 一一对上才写 `docs/artifacts.json`，对不上就整套退出。

### Changed

- 版本进位 **1.4.7-Alpha2**：`Cargo.toml` / `package.json` / `crates/app/tauri.conf.json` / `ui/index.html` 标题栏 / `Cargo.lock` 三个 crate
  七处一致（`check_versions.py`）；机侧 146 张按新版本整轮重拍（`shots.py` 70 张 + e2e 自带 76 张），清单换成本版。
- `docs/DEVIATIONS.md` 补一行「双行列表行 `.q-row` 40」（合同 kit `List Item` 24；32 装不下两行字 + 进度条）。
- `docs/ui/parity-hig.md`：稿侧帧表补弹窗层六行（含 `hig-modals3` 明暗两行），第 4 条「暗色映射」把九屏从「按令牌推导、
  不算已对稿」改为已进帧且成对，图证对应表补机侧 12 张与另三屏 6 张。
- `scripts/alpha3_e2e.py`：弹窗骨架那组顺手读宽度，新增一条「十个弹窗宽度 = 注册值」断言（496 → **497**）。
- 两处互动态从「只有截图」升级成可重复断言（497 → **499**）：补全连接聚焦口令字段后读 computedStyle
  （边框 = `--primary`、光圈含 2px，且与未聚焦时不同，中间等一拍避开 `border-color`/`box-shadow` 的 transition）；
  同步入口 `sySetBusy(true)` 后方向分段 / 两个路径 / 扫描一起 `disabled`，解锁后复原。

## [1.4.7-Alpha1] - 2026-12-22

面板层第二批稿侧帧顺出来的三处口径收口：分段选中态画出边界、队列行装得下两行字、队列脚注收成一句。

### Changed

- 会话面板分段选中钮补一圈 1px `--border` 描边：选中底色就是面板底色，只留 `.06` 阴影时明暗都看不出两态边界。
  只加在 `.p-tabs button.on`，`.seg` 的通用档不动（抽屉那组坐在 `--fill` 轨道上本来就分得开）。
- 队列行 32 → **注册 `qRow = 40`**：行里两行字再贴一条 2px 进度条，14×1.25 + gap 1 + 12×1.25 + 副行下留 6 = 39.5，
  旧值 32 装不下（旧注释写「36 装得下」，漏算了副行下那 4 留白）；`.q-main` 副行下留 4→6。
  `hig.spec.json` 增注册值、`scripts/skin_spec_check.py` 的 `.q-row` 改读 `qRow`。
- 队列脚注五行说明文收成一句状态 + 出口（「暂停只停新任务；单条变速用行尾档位。机制与并发口径见「设置 · 传输」。」），
  细则（32 KB 分片边界、并发位分配、两道限速串联）挪进设置「传输」页新增的「队列与限速」段。

### Added

- e2e 新增三条断言（整份 493 → 496）：分段选中钮带 1px 描边、队列行高 = 注册 40 且内容不溢出、队列脚注 ≤40 字。
- 截图新增 `portio-light-qlimit.png` / `portio-dark-qlimit.png`（设置 · 传输中段「队列与限速」带），共 126 张。
- `scripts/merge_a1470_artifacts.py`：把 `v1.4.7-Alpha1` 的四份 Release 资产按 digest 核过后并进 `docs/artifacts.json`（升到 437 条）。

## [1.4.6-Alpha4] - 2026-12-21

版面节奏归 4px 刻度、会话面板的分段控件不再被拉满，空态里两处指错入口的文案纠回。

### Changed

- 块级间距全部落到注册刻度（4/8/12/16/20/24…）：`.list-head` 26→24、`.field` 与 `.set-note`、
  `.set-nav-group`、`.site-tabs` 的 14→16、`.brandline` 18→20、`.gate .muted` 22→24、
  `.alert-row` 7→8、`.alert-more` 底 9→8、`.alias-group` 与 `.twin-off-list` 5→6、
  `.alias-empty` 7→8、`.p-group` 与 `.q-main` 的 3→4、`.bar-sess` gap 3→4、`.upd-freq` 22→24、
  `#fwd-list .p-empty` 18→16。按钮/输入框/徽标的水平内距这类光学值不动，理由登记在 `docs/DEVIATIONS.md`。
- 会话面板的「会话 / 转发」分段控件改 `align-self: flex-start`：两个词的轨道不再被 flex 列拉满成
  横跨整张面板的空槽，与站点子页、设置里的二选一形态一致。

### Fixed

- 门厅「最近连接」空态与会话面板空态都在教用户「点右上角 / 右下角「新建连接」」，而新建入口实际是
  顶栏左侧的 `+`；两处文案改成「点左上角「+」」，方向与真实入口一致。

### Added

- `hig.spec.json` 增 `spacingScale` 与 `segTabsAlign`；`scripts/skin_spec_check.py` 从 24 项增到 43 项：
  18 处块级节奏必须落在刻度上、`.p-tabs` 必须是 `align-self: flex-start`。
- e2e 新增 rhythm 组三条：空态文案指到 `+`、界面全文不出现「右上角 / 右下角」、分段控件宽度小于面板宽的六成。
- 面板层稿侧帧：`design/portio-panels-hig.html`（文件抽屉 / 设置 / 比较目录三屏，明暗同一份稿），
  渲染出 `design/render/hig-panels.png` 与 `hig-panels-dark.png`。此前 HIG 稿只画壳层，面板层连明色都没有。
- 面板层稿侧帧第二批：`design/portio-panels2-hig.html`（会话面板 / 命令库 / 队列侧栏 / 确认弹窗四屏）。
  四帧叠一张 @2x 会到 6480 px 高，改用 `?part=1|2` 拆两张：`hig-panels2a.png` / `hig-panels2b.png`
  与各自暗色帧，均 2480×3288。帧里标出三处代码口径问题（面板内分段选中态无边界、队列行 32 装不下 37.5、
  队列脚注五行说明文），已记入 `docs/backlog.md`。

## [1.4.6-Alpha3] - 2026-12-21

列表行的热区与高亮分层：整行 32 仍然都能点，看得见的高亮带只铺 24（上下各让 4）。

### Changed

- `.list li` 的悬停/选中底色改由 `::before` 铺 24 高内层带，行盒仍是 32、命中区不变；
  带子的垂直内缩按行高算（紧凑 28 → 2、默认 32 → 4、宽松 38 → 7），密度切换不用再各写一份。
- 文件面板的选中（`.files li.sel`）与拖出源（`.files li.drag-src`）同步改成带子着色，不再整行铺满。
- 已知主机名录（`.hosts li`，44 双行只读）显式关掉带子——那里既不能点也不该给悬停反馈。

### Added

- `ui/skins/hig.spec.json` 注册 `listBand: 24`；`scripts/skin_spec_check.py` 加两项：带子高度必须等于注册值、
  垂直内缩的 `calc((100% - Npx) / 2)` 里的 N 也必须是同一个注册值（防「带子 26、行 32」这种半改）。

## [1.4.6-Alpha2] - 2026-12-21

界面从 ant 单皮肤换成 HIG 单皮肤：拆皮肤、换壳层、面板进档，e2e 几何全部改成读注册值。

### Added

- `ui/skins/hig.spec.json`：皮肤注册值（顶栏、控件高、标签、行、表头行、分段、菜单项、键位行、字段、
  门厅字段、设置栏、树行、状态栏、弹窗头脚等 24 个档位一次登记完），成为 CSS 与 e2e 共同的唯一事实源。
- `scripts/skin_spec_check.py`：复核注册值与 `ui/skins/hig.css` 是否一致（4 个 CSS 令牌 + 16 个选择器，
  能把 `var(--h)` 解析回令牌值；不一致退出码 1），换皮肤时先跑它再排长门禁。
- `docs/ui/hig-skin.md`：kit 取值表与三刀计划；`docs/ui/parity-hig.md`：壳层逐项对稿账（对象 → 选择器 → 稿值 → 机值）。

### Changed

- 壳层：顶栏 52、窗口三钮改成左上 68×14 的三颗 12 圆点（红关 / 黄最小化 / 绿最大化，图形只在悬停出现）、
  标签与标签组 28 胶囊、顶栏图标钮 36×36；终端从铺满改成 r=10 的卡（四边 12 留白，卡底随主题），
  分屏时焦点环落在活动那条卡的外沿。
- 面板与设置进档：`.p-item` / `.q-row` / `.set-nav-item` 一律 32、分段钮 28、菜单项 24、键位行 26、
  输入与下拉 28；设置里的分段不再单开一档小号（原来 28/24 与别处 32/28 并存）。
- 设置左栏四组并三组：「站点」那组只有一个同名子项，读起来是同一句话写两遍，并进「终端与站点」。
- 设置分区带去掉 6% 浅底（暗色里是一条比容器亮的灰杠、亮色里等于隐形），改成「12px/600 标题 + 1px 线」，
  明暗两套同一件事；键位页段头因吸附改取容器色。
- `scripts/alpha3_e2e.py`：25 处几何断言不再写字面量，全部改读注册值；按实跑结果收了两遍红项（19 → 7 → 0），
  其中「左栏选中态」与「左栏分隔线」原本按 ant 口径断言（左侧 3px 实条、217/66 线色），改成 kit 口径；
  暗色选中面的对比度探针改成先按 alpha 叠到下层再算（旧探针把 6% 白当纯白，选中面永远看起来比栏底暗）。
- `scripts/ux_smoke.py`：强调色的期望值按皮肤取（ant 绿 / HIG 绿各一份），换皮肤不用再改断言。
- `scripts/test_rc_webview.py`：样式表缺失那一条断言跟到现行皮肤名 `hig.css`。
- 站点页的两个子页（别名 / 同机）从下划线页签改成 kit 的分段控件（容器 32 / 钮 28），
  跟设置里其它二选一同一个形态；`scripts/skin_spec_check.py` 里 `.site-tab` 的对应档位跟着改到 `segBtn`。
- 面板层收口：比较表去掉每行左侧那条 2px 色条（行一多就是一排悬着的竖线），状态只落在「状态」列文字色；
  比较行的一键上下传、队列行的暂停/继续与单条上限、抽屉里的会话/转发，全部改成无边文本按钮或分段控件；
  命令库左栏选中改成淡主色底 + 主色字，跟设置左栏同一口径；暗色的状态色改用语义色令牌。
- 门禁自身的冷启动问题：`scripts/rc.py` 拉起界面前先清掉上一轮的应用进程与它的 WebView2 子进程
  （单实例会把新进程直接交出去、子进程还握着 EBWebView 目录，只杀前者不够），`scripts/ux_smoke.py`
  点控件前等它真落位而不是试一次就抛；A43 首趟提示条与 G4 限速那一趟按冷启动给足等待、允许重测取最快；
  门禁 A36 读到「DOM 0 字节、标题空」的空壳时清场重起一次再读（整跑红、单跑绿的实测差）——
  判据本身没放宽，重起后还是空壳才判红。
- `scripts/alpha3_e2e.py` 的队列速率判据：4 MB 的活只采到 4 帧，末帧落在收尾突发上（1.56/1.54/1.53 → 2.4），
  丢前两帧后取上中位就取到这个突发；现在末帧也丢掉，只判真正跑着的中段。
- 截图场景补三处：`scripts/shots.py` 把比较目录（`cmp`）、命令库（`cmds`）、抽屉页签（`drawertabs`）写回场景表，
  124 张机侧图覆盖到这几个组件；三条都是造数据摆形态（比较行、演示命令库），拍完在 `close_scene` 里还原，不落盘。

### Notes

- 偏离项登记在 `docs/DEVIATIONS.md`：表格行 32（kit 20）、终端面与文件树（kit 未覆盖）、列表行命中区、
  选中态对比度按 3:1（kit 自身 3.2）、分区带不上底色、输入 28（kit 22）。
- 还欠：列表行「视觉 24 + 命中 32」的双层命中区、暗色稿侧帧、站点页顶部下划线页签改分段，归第三刀。

## [1.4.6-Alpha1] - 2026-12-20

同一台开两个标签，各自起名：名字分「这一格叫什么」与「这台机器默认叫什么」两层。

### Added

- 按格记的名字：`localStorage` 的 `portio.tabidnames.v1`，键是标签栏条目的格子号（`t1`、`t2`…）。同一台开两格时改名只动点的那一格，另一格一个字不变。
- 显示名三层：格名 → 机器默认名（`portio.tabnames.v1`）→ 连接配置里的名字 → `user@host`；待连格（「上次开着」）先给格名，再退机器名。
- 测试口 `__portioAlpha3.tabs` 追加 `idNames()`；`reread()` 多回一个 `idNames` 计数。

### Changed

- 改名（双击标签 / 右键「重命名」）写的是「这一格」；**只有这台在栏上就一格时**（`stripCountOf(t) <= 1`，或演示会话）才顺带写机器默认名——1.4.4 的「关掉再连回来还叫这个」照旧成立。
- 从「上次开着」连回来（`reopenTab` 带 `stripReuse`）时，会话名按格名覆盖：名字跟着格走，不跟机器走。
- 清账：`tabIdNameWrite()` 只留还在 `portio.strip.v1` 上的格；格被关掉 / 被 24 条上限挤掉，名字一起走（`stripDrop()` / `stripWrite()` 各 prune 一次）。
- `scripts/rc.py` A43 判据加固：第二次拉起另用 `BROKEN_REUSE_WAIT = 24s`（原与第一趟共用 8s），并把首次读到提示条的秒数记进 `facts.reuse_toast_at`。**放宽的是等待时间，不是判据**：提示条、副本、改名一个都没少查。
- `scripts/alpha3_e2e.py` 收尾删远端建出来的空目录改用 `rmdir_soon()`（8 次 × 0.4s 重试）：Windows 上 SFTP 端偶尔还握着句柄，一次删不掉不该把整轮判红。
- `scripts/shots.py` 新增 `tabidname` 场景；存还原的键从三把变四把（加 `portio.tabidnames.v1`）。

### Notes

- 两层名字的取舍：格名随格消失（两格时关掉其中一格，它的独立名字一起走）；只剩一格时改名才回落成这台机器的默认名。这样「同一台两格各叫各的」与「关掉重连沿用」不打架。
- A43 那次偶发红不是判据错，是窗口给短了：第二次拉起是 webview2 子进程被 reap 过的冷启动，8s 在忙的时候读不到提示条。

### 验证方式

- `scripts/alpha3_e2e.py` 新增 `tabidname` 组 10 条（480 → 490）：同机两格盘上两条同键不同号；两格时改名只落本格（机器默认名不被写）；第二格另起名、互不带走；关掉一格其名随格消失、另一格不动；只剩一格改名顺带写机器默认名；清空名字两层一起删、标签退回 `user@host`；`restart()` 后按格名摆回；同机再开一格接机器默认名；两格分开后默认名不跟着变；`forget()` 后 `reread()` 两层都回 0。
- `scripts/rc.py` A43 单跑连过 3 次（77.1 / 77.9 / 77.9 s），发版前完整 RC 与发版后完整 RC 各一轮见 `docs/rc-last-run.json`。
- 截图 118 → 120：`tabidname`（同一台 10.0.8.12 两格各叫「生产 DB」/「生产 DB 备用」、另一台仍是机器名「冒烟机」、待连那格带着自己的名字「发布机」）× 两套主题。

## [1.4.5-Alpha1] - 2026-12-20

标签栏能回来：关掉窗口再开，栏上那几台照旧摆着，点一下才连。

### Added

- 标签栏落盘：栏上摆着哪几台（站点、名字、顺序、当前那台）记在 `localStorage` 的 `portio.strip.v1`，一条占一格（`t1`、`t2`… 编号只增不减，删掉的号不复用）；最多 24 条，超出从最旧的丢。**口令一个字都不存**，重开窗口也不自动握手。
- 「上次开着」的标签：重开窗口时它们按原位回来——虚线边 + 空心点 + 斜体名，悬停写明真实 `user@host:port`。点一下才连；没记住口令就问口令。
- 连回来占回原位：从那格连回来的会话接管原条目（`connect` 第 7 参 `stripReuse`），不排到栏尾；从口令框连回来也带着这一格的号。
- 那一格的右键：`连回这台` / `移入「X」` / `移入新组…` / `移出「X」` / `从标签栏拿掉`。
- 测试口 `__portioAlpha3.tabs` 追加 `strip()` / `restart()` / `reopen()` / `pendMenu()` / `forgetTab()`；`bar()` 把「上次开着」的格子单列一项。
- `scripts/merge_a149_artifacts.py`：照上一版形态逐份核 Release digest 与盘上字节，再把这一版四条并进 `docs/artifacts.json`。

### Changed

- 标签栏的顺序权威从「会话插入序」换成 `strip.list` 顺序：同一台开两个标签时 `ckey` 会撞，条目 `id` 才是身份。
- 组芯片的台数与「这个组还在不在栏上」改按落盘条目算（连着的 + 上次开着还没连的）；1.4.4 的「组里最后一台走掉芯片消失、那台再连回来自己回来」语义不变。
- 关标签顺手把那格从盘上拿走：`closeSession()` 里 `stripDrop()`——关了还在，等于没关。
- `ui/skins/ant.css` 新增 `.tab.pend`（虚线边 / `--text-3` / 斜体名）与 `.dot.pend`（空心点，与「断开」的红点 `dot.off` 分开）。

### Notes

- 落盘只有「栏上摆着谁」，不含任何凭据；重开窗口不会替用户去连没让它连的机器。
- 演示会话不落盘：它不是一个真站点，下次开窗不该冒出来。
- 24 条上限是本版的取舍：再多，重开窗口时整条栏自己就挤满了。
- `scripts/merge_a148_artifacts.py` 是上一版在 tag 之后那次资产回填提交里带进来的（`v1.4.4-Alpha1` 的 tag 打在功能提交上），所以它落在本版的改动集里；本版把 `merge_a149_artifacts.py` 提前放进功能提交（tag 之前），下一版就不会再看到这类脚本跨版串位。

### 验证方式

- `scripts/alpha3_e2e.py` 新增 `strip` 组 14 条（466 → 480）：三台开出来盘上三条且键是 `user@host:port`；「当前那台」记的是格子号不是会话 id；自己关掉的那台从盘上被拿走；`restart()` 后两条都成「上次开着」且 `S.size==0`（没自动连）；待连格悬停写真地址；点一下走口令框、问的正是那台；连回来仍两条、占回原位（顺序不变、id 不变）；待连格右键首项「连回这台」末项「从标签栏拿掉」；归组先只数连着的（芯片 1），待连的移进同组后芯片 2；收起后栏上只剩芯片；展开那格摆回原位；「从标签栏拿掉」后盘上也没了。
- 截图 116 → 118：`scripts/shots.py` 新增 `strip`（标签栏重开窗口后：组「生产」两台还连着，另两台以虚线斜体的「上次开着」摆回原位）× 两套主题；该场景会写真 `localStorage`，起跑前存原值、收尾按原样放回（`portio.tabnames.v1` / `tabgroups.v1` / `strip.v1` 三把一起还原）。
- `node --check ui/main.js`、`cargo fmt --check`、`cargo clippy --all-targets -- -D warnings` 全绿。

## [1.4.4-Alpha1] - 2026-12-20

标签栏能自己起名、能分组：同时开七八台时不再是一片 `user@host`。

### Added

- 标签改名：双击标签进入行内输入框（不是弹窗），回车或点到别处提交、Esc 撤销，最长 24 字，空白名回落成 `user@host`。名字按 `user@host:port` 记在 `localStorage` 的 `portio.tabnames.v1`——关掉标签、重连同站点还叫这个；同一台开着的其它标签一起改，不留两个名字。悬停仍给真实 `user@host:port`。
- 工作区标签组：标签右键出「重命名 / 移入「X」/ 移入新组… / 移出「X」」，新建组走已有的改名弹窗（WebView 里没有 `window.prompt`），组名最长 12 字。组与成员记在 `portio.tabgroups.v1`，归属同样按站点记，可跨重连。
- 组芯片：组在标签栏上占一颗虚线边芯片（组名 + 台数，左边一枚 `▾` / `▸` 开合箭头，收起和展开一眼分得开），点一下收起 / 展开，收起时组内标签不画；正在看的那台在收起的组里时，芯片写成「组名 · 标签名」。芯片右键可「展开 / 收起」「解散」。
- 测试口 `__portioAlpha3.tabs`：`list()` / `bar()` / `rename()` / `enter()` / `type()` / `key()` / `menu()` / `run()` / `names()` / `groups()` / `groupOf()` / `assign()` / `collapse()` / `drop()` / `reread()` / `forget()`。
- `scripts/merge_a148_artifacts.py`：照上一版的形态逐份核 Release digest 与盘上字节，再把这一版四条并进 `docs/artifacts.json`（409 → 413）。

### Changed

- `ui/main.js` 的标签渲染拆成 `tabEl()` 与 `groupChip()`；`renderBar()` 的签名多两维（标签名、所属组），组按它第一个成员原来的位子插入——归组只是把同组的挪到一起，不把整条栏重排。
- `ui/main.js` 的 `closeSession()` 关完一台顺手 `tabGroupSweep()`；标签栏只画「这一轮还有活口」的组（`tabGroupNames()` 按活会话过滤）：组里一台不剩，芯片就从标签栏上消失，不白占一格。成员按站点留着，那台再连回来芯片自己回来——消失的只是芯片，不是分组记忆。
- `ui/index.html` 多一个 `#tabmenu`（与文件右键菜单分开：文件菜单认「当前会话 + 行」，标签菜单认 sid）；`ui/skins/ant.css` 新增 `.tab-edit` 与 `.tabgroup`，并把 `.tabgroup` 一并挂进密度与界面字号两档，标签栏高度不变。

### Notes

- 名字与组是「这台机器」的，不是「这个窗口」的：同一台开两个标签，改名两边一起变；分组也按站点落，重连同站点自动回组。会话本身仍然不落盘。
- 名字与组存在 WebView 的 `localStorage` 里，跟会话清单（`portio.sessions.v1`）同一层；换 Windows 用户或清站点数据会一起丢。
- 托盘 / 通知（1.4.3）不受影响；本版没动后端，Rust 侧零改动。

### 验证方式

- `scripts/alpha3_e2e.py` 新增 `tabs` 组 16 条（450 → 466）：三台默认名与「谁都没归组」；双击进的是行内输入框；回车提交后标签与 `portio.tabnames.v1` 同时变；悬停仍给 `user@host:port`；Esc 撤销后一个字节都没写；失焦提交留住名字；关掉标签再连同站点还叫改名后的名字；右键菜单首项是「重命名」且有「移入新组…」；建组走改名弹窗且成员按站点落盘；芯片占第一个成员的位子且组内两台紧跟其后；收起后组内两台从标签栏消失、只剩芯片记台数；收起且当前标签在组内时芯片带出名字；点开回来；`reread()` 从盘上重建名字 / 组 / 收拢态；组里最后一台走掉芯片消失；那台再连回来芯片自己回来。
- 整跑 466/466 通过（exit 0）。
- 截图 114 → 116：`scripts/shots.py` 新增 `tabgroup`（标签栏：改过名的「生产 DB」、展开组「生产」两台、收起组「测试」的芯片、一台没归组的）× 两套主题；该场景会写 `localStorage`，`shots.py` 起跑前存原值、收尾按原样放回，出图不改用户的标签记忆；出图时把会话的命令栏临时收起，不让这台机器留着的命令库抢视线。
- `node --check ui/main.js`、`cargo fmt --check` 与 `cargo clippy --all-targets -- -D warnings` 全绿。

## [1.4.3-Alpha1] - 2026-12-20

事件走出应用：关窗口留在托盘，传完 / 更新就绪 / 重连放弃时说一声。

### Added

- 托盘常驻：`crates/app/src/tray.rs` 用 `TrayIconBuilder` 建一个 `main` 托盘图标（`include_bytes!` 内嵌 `icons/32x32.png`），左键叫回主窗口、右键出菜单「显示 Portio」/「退出 Portio」，左键不弹菜单（`show_menu_on_left_click(false)`）。建不起来只记一行 `warn`，应用照常跑。
- 关窗留托盘：设置里选「留在托盘」后，点叉走 `CloseRequested` → `w.hide()` 并 `prevent_close()`；偏好落在数据目录 `close_to_tray.txt`（`1`/`0`），读不到一律按退出处理——宁可多退一次，也不把窗口藏进一个没有托盘的应用里。
- 桌面通知：`crates/app/src/notify.rs` 的 `notify_show(title, body, tag)` 走 `tauri-plugin-notification` 弹系统通知，发出去的结果（含失败原因）记进 `LastNote`，失败另写一行 `diag` 的 `notify` 记录。
- 三条事件接上通知：队列跑空（「下载完成 / 上传完成」+「N 项已传完 / N 项里 M 项传完，K 项没成」，tag `queue`）、自动重连放弃（「<名> 断开了」+「自动重连试了 5 次都没连回来」，tag `recon`）、更新包下载完（「Portio 更新已就绪」，tag `update`）。
- 设置新增左栏第八项「后台」（`data-sec="bg"`，编在「应用」组、更新与关于之间）：两段带「关窗口」（`#s-tray` 分段：退出程序 / 留在托盘）与「事件通知」（`#s-events` 勾选「传完、更新就绪、重连放弃时说一声」），各配一句说明。
- 测试口 `__portioAlpha3.evt`：`ui()` / `setTray(on)` / `setEvents(on)` / `emit(title,body,tag)` / `last()` / `clear()` / `tray()` / `front()` / `paint()`。

### Changed

- 通知只在窗口不在前面时才发（`visibilityState !== "visible" || !hasFocus()`）：用户正看着界面时界面里已经有落脚句，再弹一条系统通知就是打扰。开关与前台判定是两道独立的闸。
- `ui/main.js` 的 `readUi()` 多两项：`tray`（默认 `false`）与 `events`（默认 `true`）；设置初始化时调 `bgPaint()` + `traySync()`，切到后台页也重画一次。
- `crates/app/Cargo.toml`：`tauri` 的 features 由 `[]` 改为 `["tray-icon", "image-png"]`，新增 `tauri-plugin-notification = "2"`。

### Notes

- 通知是旁路：发不出去只记一行 `warn`，不回错、不打断主流程。系统层面是否真弹 toast 依赖装机时建的开始菜单快捷方式（NSIS 装机有），e2e 只证到「前端叫了、后端发了」。
- 托盘与关窗偏好同批做：没有托盘还把窗口藏起来等于失联，这两件事不能拆开上。
- 用户自己关掉的会话、开关关掉的自动重连，仍然不进通知（`arGiveUp` 只在真放弃时才推）。

### 验证方式

- `scripts/alpha3_e2e.py` 新增 `evt` 组 7 条（442 → 450）：默认「退出 + 通知开」；托盘 `built === true` 且 `closeToTray === false`；后台页形态（shown `["bg"]`、两行、两段带、分段两项状态、通知勾选为真）；切「留在托盘」后本机偏好与后端同时为真且 `.on` 落在 tray；切回后后端为假；`clear → emit → last` 三字段一致；关掉通知后 emit 不产生记录；窗口在前台时 `front()` 为真且不带 `force` 的 `notifEmit` 不产生记录。
- 既有 `setnav` 组跟着改成八项（`secs` 加 `bg`、`items` 7→8、`sn_rows` 加 `bg: 2`）；`layout` 组的「侧栏 7 项」改成 8 项。
- 整跑 450/450 通过（exit 0）。
- 截图 112 → 114：`scripts/shots.py` 新增 `bg`（设置 · 后台页）× 两套主题。
- `scripts/merge_a147_artifacts.py`（本版发版前就位的一次性脚本）：把 `v1.4.3-Alpha1` 的四份 Release 资产按「只增不删、同名换新」并进 `docs/artifacts.json`，每份核 Release digest 与盘上字节后再落行。
- `cargo fmt --check` 与 `cargo clippy --all-targets -- -D warnings` 全绿；安装包静默装机（`portio-app.exe` 20,170,752 字节）。
- 完整 RC 28 项：发版前 26 通过 / 1 失败 / 1 未验（A46 要「新增脚本在更新内容里点名」，补一句后单跑通过；A48 要发版后才有得核），发版后整跑 **28 项 / 28 通过 / 0 失败 / 0 未验**（退出码 0）。
- `scripts/merge_a147_artifacts.py` 回填后 `docs/artifacts.json` 405 → 409 条，`check_artifact_manifest.py` 盘上四份逐份核过 sha256 与 Release 大小；六门禁全绿。

## [1.4.2-Alpha1] - 2026-12-20

掉线不再等人点：断了退避重试自己连回来，连回来队列接着传。

### Added

- 掉线自动重连：会话断开（`closed`）先自己接手，退避 1 / 2 / 4 / 8 / 16 秒最多试 5 次。提示条写「<名> 断了，正在自动重连（第 N/5 次，X 秒后）」，动作钮「停止重连」；试满 5 次转成「<名> 断了，自动重连试了 5 次都没连回来」，动作钮「再试一轮」；连回时 `toast` 一句「<名> 已连回」。
- 设置·传输页顶部新增「掉线重连」带：`#s-recon` 勾选框「断了就自己连回来」（默认开），说明写清只在这一轮里连着过的机器才自动连。
- 测试口 `reconOn` / `reconWaits` / `recon` / `reconStop`：e2e 用它压退避、读进度、点停止。

### Changed

- `ui/main.js` 的 `connect()` 改为返回 `{ok:true}` / `{ok:false, hostkey}`——原来吞掉错误，调用方无从判断这次到底连上没有；`reconnect(s)` 跟着返回结果，并在断开旧连接前置 `s.bye`。
- 传输中途掉线不再判「失败」：会话断了就把这条退回「待续」（`Q_STATE.wait`），连回来接着传。真出错（没有权限、路径不对）仍照旧判失败，不会把真失败吞成待续。
- 掉线与自动重连撞在一起时补一次「谁把它捡回来」：自动重连常在传输请求超时（最长 10 秒）之前就已经连回来了，那个 `connect()` 的时点已经过去，只等下一次连接就永远等不到——现在每代会话补排一次，避免自激。
- `crates/ssh/src/client.rs` 的主机密钥判定收紧：一次握手都没发生（端口关着、网络断了）不再报「主机密钥变了 · 现 未知」，照实说连不上。断网被说成安全事件，还递一颗「就是这台，信任并重连」，而信任一台没应答的机器毫无意义。
- `scripts/rc.py` 的 A13 组覆盖加上 `qresume` + `recon`：这两组断言从此进整跑成绩单，不再只是单跑时绿。

### Notes

- 只在这一轮进程里自动连：口令与私钥只在内存（`creds`），不落盘、不跨重启；`arKick` 的拒绝条件就是「这一轮没连过这台」。
- 用户自己关会话（`closeSession`）不捡回来：`s.bye` 一置，退避循环直接退出。
- 主机密钥真变了（连上了、但指纹不同）不自动连：静默退出自动重连，把「信任并重连」那条提示条留给用户拍板，免得横幅把它顶掉。
- 这版不引托盘、不做桌面通知：「事件出应用」是另一条实现线（三平台构建 + `tauri-plugin-notification`），仍在排期外。

### 验证方式

- `scripts/alpha3_e2e.py` 新增 `recon` 组 7 条（435 → 442）：断了先自己连且提示条写「第 N/5 次」、动作是「停止重连」；真连回来（新会话 id ≠ 旧 id、没有 `.dot.off`、提示条收起、进度清空）；连回后队列把 4 MB 传完且不留 `.portio-part`；用户自己关会话不触发；开关关掉只提示「已断开」+「重连」；内存里没凭据不自动连；服务端整体关掉后退避满 5 次放弃并给「再试一轮」。整跑 442/442 通过（exit 0）。
- `scripts/ssh_e2e.py` 新增 `SshServer.drop_clients()`——只掐已建连接、监听照留：要验「连回来」，对面就得还活着；回环测试口白名单加 2231。
- `portio-ssh` 单测 +2（对面没应答不算密钥变更、真换了密钥照旧报），`cargo test -p portio-ssh --lib` 73 通过。
- 截图 108 → 112：`scripts/shots.py` 新增 `recon`（提示条形态）与 `reconset`（设置·传输顶部那条带）两个场景 × 两套主题。
- `scripts/merge_a146_artifacts.py`（本版发版前就位的一次性脚本）：把 `v1.4.2-Alpha1` 的四份 Release 资产按「只增不删、同名换新」并进 `docs/artifacts.json`，每份核 Release digest 与盘上字节后再落行。
- `scripts/merge_a145_artifacts.py`（上一版发版后的一次性脚本）也在这一版里：把 `v1.4.1-Alpha5` 的四份 Release 资产按「只增不删、同名换新」并进 `docs/artifacts.json`（397 → 401 条），每份都核了 Release digest 与盘上字节。

## [1.4.1-Alpha5] - 2026-12-20

传到一半不丢：队列活过重启，半截文件看得见、也清得掉。

### Added

- 队列落盘 `portio.queue.jobs.v1`：只写「排队 / 传输中 / 已暂停 / 待续」四档，完成、失败、取消一概不写（那是结论）。每行带方向、源、落点、名字、已传字节、单条上限、站点 `host:port:user` 与记住的连接信息，最多 60 条，写入 400 ms 去抖。
- 开机读回 `qRestoreBoot()`：读回一律成「待续」并排在队列最前，同一条只认一次（键是 `方向|站点|源|落点|名字`），形状不对的行直接丢；读回来几条就在通知里说一句「上次有 N 条没传完：连回那台就接着传」。
- 连回即续传 `qResumeSite()`：会话建好、`sftp_home` 拿到之后调用，把这台的待续条目放回队列并派活；「待续」行尾是「续传」——已经连着就立刻排队，没连着就拿记住的站点把连接框填好，**不静默建连接**。
- 队列第五档「待续」：`Q_STATE.wait`、行 `data-s="wait"`、徽标与头部「取消剩余」都把它算进来；副行写「88M / 256M · 上次停在这里」，不拿百分比糊过去，也不再重复一遍半截大小（已传多少就是半截多大）。
- 半截文件在界面里自己说出来：两栏列表里 `.portio-part` 名字后挂「半截」标签，`title` 说明「续传会接着写它，确认不要了再删」；样式用主色底、主色字（`--primary-bg` / `--primary-ink`）。
- 「清半截」：失败或取消、且停在中途的行，行尾给一颗按钮，确认框先报路径再说后果（不可恢复、不进回收站，清掉只能从头传）；本地走 `local_remove`、远端走 `sftp_remove`，文件本来就不在也算清干净。

### Changed

- 「取消剩余」把待续一并取消并立刻落盘（否则重启后那几条永远钉在队列顶上）；「清除已完成」保留待续与排队/传输中，只清结论行。
- 队列徽标与「取消剩余」的可点条件改成「活跃 + 待续」，空队列的判定跟着改。
- 头部不再一律说「空闲」：没有活跃任务但有待续时写「待续 N 项 · 连回那台就接着传」——待续不是空闲，它只是还没开始。
- 一条都不在跑时收起速率列（`.q-list.q-nospd`）：抽屉只有 420，72px 的空速率列会把名字和「上次停在这里」压成省略号；状态列 52 → 44。收列按整列收，不做逐行，避免同一张表里列错位。

### Notes

- 为什么不落「完成 / 失败 / 取消」：那三种是结论，下次开机又冒出来等于把历史当待办。
- 为什么不自动连：口令与私钥不在磁盘上，替用户悄悄连一台机器比丢一条队列危险得多；「续传」只把记住的站点填进连接框。
- 为什么不落暂停/继续与并发档：那是跨进程的运行态闸门，重启后按设置重新取值，不在队列里存第二份。
- 半截文件的命名规则只有一份（`crates/ssh/src/resume.rs`：原名后接 `.portio-part`，本地与远端同规则）；前端 `Q_PART` 只是复述，改规则要两边一起改。
- 恢复后进度按后端读到的半截大小走，落盘里的 `done` 只是"上次看见的位置"，所以副行写「上次停在这里」而不是当权威值。
- `scripts/alpha3_e2e.py` 新增 `qresume` 组 16 条（419 → 435）：落盘只收没传完的、行里带站点与连接信息、读回一律待续且去重丢坏行、待续行的可见形态、连回真的把 4 MB 传完且半截收掉、放完不留落盘、取消后「清半截」的按钮与确认框、点完磁盘上真的没有、列表里的「半截」标签、「取消剩余」清待续、开机读回不建连接。

### 验证方式

- `alpha3_e2e.py` 的 `qresume` 组 16 条全绿，整跑 435/435；本地 SSH 服务端上真跑一次 4 MB 续传，落地字节与半截文件状态都在服务端/磁盘上核对。
- 测试基座这一轮也修了两处自伤：`ssh_e2e.scrub_loopback_hosts()` 开跑前清掉 `known_hosts` 里回环测试口（2223、2225–2230）的残留——上一轮跑挂没走收尾会把 mock 服务器那轮的密钥留下，这一轮换新密钥就被 HOSTKEY_CHANGED 拦在门口；`open_on()` 等不到会话时不再只说「25s 没等到」，把会话表、按钮态、页面异常一起带出来。
- `scripts/merge_a144_artifacts.py` 是上一版（1.4.1-Alpha4）发版后把四份 Release 资产并进 `docs/artifacts.json` 的一次性脚本，按「只增不删、同名换新」的规则回填；这一版照同一范式写 `merge_a145_artifacts.py`，四份资产（setup.exe 4,716,171 / dmg 13,575,492 / deb 8,635,874 / AppImage 86,395,384 字节）逐份核 Release digest 与盘上字节后并入，`docs/artifacts.json` 397 → 401 条。
- 发版后整跑 RC 又暴露一条判据问题（不是产品问题）：`G4-1b` 拿「峰值 ≤ 1.6 MB/s」判速率估值是否贴着限速，而估算是 1.2 秒滑窗差分——起跑两帧窗口没填满、限速器也刚放行一段突发，首帧必然偏高。样本是 `[1.67, 1.58, 1.51, 1.46, …]` 单调收敛到 1.03，产品行为正常却因首帧越界判红；改成按稳态判：丢前两帧，稳态峰值 ≤ 2.2、中位落在 0.6–1.6（真没限速时这里是 20 MB/s 量级，抓得出来）。
- 门禁：`check_versions.py`（7 处一致）、`check_site.py`（版本三处以上、目录一致、无越界承诺）、`check_changelog.py`、`check_changelog_facts.py`、`check_artifact_manifest.py`、`check_rc_record.py`。

## [1.4.1-Alpha4] - 2026-12-20

核对台账不再只能导出：设置·传输 里就能直接看最近几条，没有记录时也说得清。

### Added

- 设置·传输 的「传完核对」带里多一份只读的最近记录：最近 8 条，一行 24 高、四列（时间 / 方向 / 结论 / 文件名），会话与两端全路径放在 `title` 里，长路径不撑行。切到传输页与每次打开设置都会按台账重画一次。
- 空态一句写在列表原来的位置：没有核对记录时说清「勾上核对、传完一个文件，这里就会多一条」；非桌面环境说明台账只在桌面版读得到。
- 测试口 `vfyPaint` / `vfyRows` / `vfyEmpty`：在同一份二进制里重画并回读画出来的行，e2e 用它逐行对台账。

### Notes

- `scripts/fetch_release_assets.py`：上一版（1.4.1-Alpha3）发版后才入库的脚本，本版一并带上——按 tag 用 REST 把四份 Release 资产拉到本地并落 `release.json`（不走 gh：这台机上 gh 会卡在凭据交互）。
- `scripts/merge_a143_artifacts.py`：同样上一版发版后入库——逐份核 Release digest 与盘上字节，再把四条并进 `docs/artifacts.json`。
- `scripts/merge_a144_artifacts.py`：本版发版后的资产回填——按 `v1.4.1-Alpha4` 拉下的 `release.json` 逐份核 digest 与盘上字节，再把四条并进 `docs/artifacts.json`（393 → 397 条）。
- 为什么不再包一层：这一块就是一个列表。包成卡片、翻页或可展开面板，等于给「看一眼上次核对过什么」加一层容器和一次点击；要看全量就用旁边的导出 CSV。
- 为什么固定 8 条：设置页是一屏一组，条数是显示上限不是分页——多出来的部分属于对账场景，CSV 更合适。
- 前端不缓存：列表是台账的投影，每次都是现读现画；删行、改结论这类操作一概没有，台账只由核对追加。
- `scripts/alpha3_e2e.py` 的两条队列判据不再看绝对耗时：限速对照按吞吐判（不限速那趟要真冲过 1.2 MB/s 才算可比，两趟都低于 0.9 MB/s 就写明「这台机量不出对照」），单任务暂停块单独把闸降到 256 KB/s 并在暂停前等第一个分片落地。发版后整跑 RC 由此从 27 通过 / 1 失败回到 28 通过。

### 验证方式

- `alpha3_e2e.py` 新增 `vfyview` 组 5 条：条数与台账最近 8 条一致、末行就是刚才那个文件且结论同一档；每行四列形状（月-日 时:分 / 方向 / 结论 / 文件名）且会话与两端路径都在 `title` 里；行高 24、首列左缘与「核对记录」行名同一条竖线、列表不撑出面板横向滚动、行里没有按钮与输入；列表与空态只显示一个且空态写着怎么才会有一条；连画两次结果一样（前端不另攒状态）。

## [1.4.1-Alpha3] - 2026-12-19

核对结论不只活在队列行上：每次核对都留一条，含两端路径与两份摘要，能导出成一张对账表。

### Added

- `crates/app/src/verify_ledger.rs`：核对台账。一次核对一条 JSONL（时间 / 会话 / 方向 / 两端路径 / 算法 / 三态结论 / 两份摘要 / 备注），追加写、坏行跳过、可读最近 N 条，可整本导成 CSV（RFC 4180 转义，`\r\n` 行尾）。
- `verify_transfer` 收尾自动落一条到 `<数据目录>/logs/verify/verify.jsonl`；写不进去只落一行 `WARN` 诊断，不推翻已经算出来的结论。
- 后端命令 `verify_history(limit)` 与 `verify_export(target)`：前者给界面与测试读最近记录，后者导出 CSV（不给路径才开保存框）。
- 设置·传输 新增「传完核对 · 核对记录（导出 CSV）」一行与一句说明；导出成功用 toast 给出落地路径。

### Changed

- `verify_transfer` 多收一个 `direction`（`upload` / `download`）：同一个文件名既可能被传上去也可能被拉下来，只有方向能分辨那对摘要是哪个动作留下的。
- 会话 `Entry` 存下 `user@host:port`（`who`）：终端之外要交代「是哪台」的地方，连接参数只在那一刻拿得到。

### Notes

- `scripts/merge_a142_artifacts.py`：上一版（1.4.1-Alpha2）发版后才入库的资产回填脚本，本版一并带上——把 CI 出的四份资产并进 `docs/artifacts.json`。
- `scripts/fetch_release_assets.py`：按 tag 把四份 Release 资产拉到 `alpha14-3-assets/` 并落 `release.json`（REST API，不走 gh——这台机上 gh 会卡在凭据交互）。
- `scripts/merge_a143_artifacts.py`：本版发版后的资产回填——逐份核 Release digest 与盘上字节，再把四条并进 `docs/artifacts.json`（389 → 393 条）。
- 台账记的是「核对过什么」，不是「传过什么」：没勾核对就没有条目，这一层不替传输记账。
- 只追加不清理：量级是「一个人一天几十条」，按天切文件与自动清理都没必要，需要瘦身时删文件即可。
- CSV 的结论与方向用中文说法（`一致` / `不一致` / `未核对`、`上传` / `下载`），和界面同一套词，不再另造一套。

### 验证方式

- `cargo test -p portio-app --lib verify_ledger` 5 条：追加后读回、只取最近 N 条、坏行只少一条、文件不在算空、CSV 逗号/引号/中文路径转义。
- `alpha3_e2e.py` 新增 `verifylog` 组 8 条：这次上传多出一条（条数单独一条断言，失败时不会和字段问题混在一起）；这条记录字段齐全——方向、两端路径、会话戳、时间形状、64 位小写摘要、两端摘要一致，会话戳取的是当前标签页真实的 `user@host:port` 而不是写死的端口；前面三次核对的「一致 / 不一致 / 未核对」都在台账里；盘上文件和命令读回条数一致；导出到不存在的目录能建出来且表头列序固定；一条记录一行且方向结论是中文；同一路径再导一次是覆盖不是追加；`limit` 只取最近两条。
- `rc.py` 的 A43 夹具改成每趟种一份带随机尾巴的坏档：急救对「字节完全相同的副本」是复用不再拷，用写死的字节种时，前面哪一趟崩掉留下的那份会让这一趟一份新副本都不冒，门禁会误报急救坏了。
- `alpha3_e2e.py` 拉起应用后多等一手「页面的 JS 真起来了」：RC 整跑时机器更忙，DOM 到了但 `main.js` 还没执行，入口层第一条几何断言会抛 `$ is not defined` 并让整份 e2e 中断（queue / forward 组一条结果都没有）。
- 本轮 RC：27 项 **26 通过 / 0 失败 / 1 未验**（未验的是 A48「交出去的那份就是核的那份」，要等本版资产落地后再核）。

## [1.4.1-Alpha2] - 2026-12-19

传完不再只信「写成功」：可以勾上「传完算一遍 sha256」，单文件传完自动向远端要一份摘要，和本机算的比。

### Added

- 设置·传输 新增「传完核对 · 核对内容（传完算一遍 sha256）」，出厂关；落 `portio` 设置的 `verifyAfter`，改完立刻生效。
- `crates/ssh/src/verify.rs`：摘要探针链 `sha256sum` → `shasum -a 256` → `openssl dgst -sha256 -r`，输出解析只认「整段就是 64 位十六进制」的字段（大写自动归一），路径里长得像摘要的片段不算。
- 后端命令 `verify_transfer`：本机流式算 sha256（256 KB 缓冲，多大文件都不吃内存）+ 远端问一份，回三元结论 `ok: true / false / null`。
- 队列行把结论写在副行尾巴：`已核对` / `内容不一致` / `未核对`，不新开一行；`title` 带算法名与两个摘要前 12 位，鼠标停就能追。不一致那行升成错误色。
- 「没法核对」（远端没有 sha256sum / shasum / openssl、或文件不在）单独成一种结论：不是失败、不改传输状态，只标 `未核对` 并写明原因——三态必须分开，「传坏了」和「量不了」的处置完全不同。

### Changed

- `SshSession::exec_collect` 拆出 `exec_collect_within(command, budget)`：算摘要是「跑得久是正常的」命令，不能吃 30 秒的默认闸（给 180 秒）。
- `SshError` 新增 `Unverifiable(String)`：协议层明确区分「拿不到工具」与「协议出错」，上层不必拆错误字符串猜。

### Notes

- `scripts/merge_a141_artifacts.py`：上一版（1.4.1-Alpha1）发版后才入库的资产回填脚本，本版一并带上——把 CI 出的四份资产并进 `docs/artifacts.json`。
- 只核对单文件：目录传输不核对（一个目录几十个文件逐个算摘要的代价与收益不成比例），这一点写在设置页说明里。
- SCP 回退通道同样能核对：摘要走的是 SSH exec 通道，与文件通道是 SFTP 还是 SCP 无关。

### 验证方式

- `cargo test -p portio-ssh` 71 条：`verify.rs` 新增 5 条（GNU / BSD / openssl -r 三种输出形状、大写归一、63 / 65 位与非十六进制与嵌套字段一律拒收、多文件取第一条）。
- `alpha3_e2e.py` 新增 `verify` 组 8 条，跑在只支持 SCP 的那台假服务端上（那里最需要证据）：勾上开关后 4 KB 上传完成自动判「一致」且用 `sha256sum`、队列行副行写「已核对」且 title 带算法；把远端 4 KB 改成全零后判「不一致」且两个摘要都在；问一个不存在的远端文件只标「未核对」并写明原因。
- 测试服务端的 `sha256sum` 用 `hashlib` 按同一输出形状实现（假服务端没有 shell），真 OpenSSH `sha256sum` 未验——实机测试按用户要求搁置。

## [1.4.1-Alpha1] - 2026-12-19

队列派活改成「小文件先走」：一次点一批十几个文件时，几十 KB 的那几条不再被几个大文件堵在后面。
（1.4.0 的 Alpha 计数到顶 10，按 SemVer 进位到 1.4.1-Alpha1。）

### Changed

- 并发位一空出来，同一方向里挑**已知大小最小**的那条开跑（同大小仍按加入顺序，稳定）；大小未知的任务（目录任务常见）不参与优先，只按原顺序兜底。
- 整批入队改成「先全部入队、再派活」（`qBatch`）：否则前两条大文件当场把并发位占满，排在后面的小文件根本没有被挑中的机会——用户是一次选一批点一下，不是一个个点。
- 防饿：等满 `Q_FAIR_WAIT`（8 秒）的老条目直接按原顺序放行，否则后来的小文件可以一直插队。排队暂停的语义没动，它仍挡在自己那个位置、后面的一律不越过。
- 队列说明补一句「空出来的并发位先给小文件（同大小按加入顺序），大文件等满 8 秒就按原顺序放行」。

### Added

- e2e 新增 G4-10 两条：并发 2、一批 8 MB / 4 MB / 4 KB 时 4 KB 当场占位；把阈值压到 0 后同批最小的那条不再抢位（按加入顺序）。用例数 396 → 398。

### Notes

- `scripts/merge_a10_artifacts.py`：上一版发版后的资产回填脚本，tag 之后才入库，本版一并带上——把 CI 出的四份资产并进 `docs/artifacts.json`。

### 验证方式

- `alpha3_e2e.py` 整跑 398 / 398，G4-10 两条在真链路（本机 SFTP 服务端、8 MB + 4 MB + 4 KB 一批）上全过。
- `cargo test -p portio-ssh` 66 条 + doc 1 条全绿（本轮没动 Rust）。

## [1.4.0-Alpha10] - 2026-12-19

上传方向单独量了一轮句柄池，结论跟下载反着来：**写不并行更快**。上传从此不跟「并发读片」这个档走，固定 2 个句柄。

### Changed

- 上传句柄池与「并发读片」解耦：新增 `UPLOAD_DEPTH = 2`，`upload()` 不再按 `prefetch_depth()` 开池。
  Alpha9 那一档本意只管下载，实现里却顺手把上传池也改了——档位停在出厂 6 时上传比设 1 慢约三成。
- 设置·传输「并发读片」的说明改成「只管下载」，并写明上传固定 2 个句柄、这一档不影响上传。

### Added

- e2e 新增 G4-9 两条：读片设 6 与设 1 时各传一份 4 MB，都要按字节原样落到服务端（用例数 394 → 396）。
- `cargo test` 新增 `upload_pool_does_not_follow_prefetch_depth`：读片调到 8 或 1，上传池都必须是 2（65 → 66 条）。

### Notes

- `scripts/merge_a9_artifacts.py`：上一版发版后的资产回填脚本，tag 之后才入库，本版一并带上——把 CI 出的四份资产并进 `docs/artifacts.json`。

### 验证方式

- 新探针 `up_depth_probe.py`（本机延迟垫片 + paramiko SFTP 服务端 + 真窗口，4 MB 随机文件、256 KB 一片、每格三次取最快，收尾核对远端字节与 sha256）：
  30 ms 下 1 / 2 / 6 个句柄为 7.82 / **11.95（1.53×）** / 7.06（0.90×）MB/s；
  50 ms 为 8.72 / **9.34（1.07×）** / 7.50（0.86×，深度 4）；
  100 ms 为 4.69 / **4.83（1.03×）** / 3.86（0.82×，深度 4）/ 3.23（0.69×，深度 6）。
  2 个句柄是唯一非负档，4 与 6 一律变慢——服务端的 WRITE 本来就要串行处理，句柄一多成了互相插队。
- `cargo test -p portio-ssh` 66 条 + doc 1 条全绿；e2e 整跑 396 / 396，G4-9 两条在真链路（本机 SFTP 服务端、4 MB）上全过。

## [1.4.0-Alpha9] - 2026-12-19

读前取的深度从后端常量交到用户手里：设置·传输 多一行「并发读片」，出厂仍是 6。

### Added

- 设置·传输 新增「读前取 / 并发读片」：逐片 / 4 / 6 / 8 四档，出厂 6，落设置里的 `prefetchDepth`；
  启动与改档都下发到后端（`prefetch_settings_set`），改完下一条任务立刻按新档走、不用重连。
  远端只给一两个句柄的机器可降到「逐片」或 4，句柄不够时后端仍按实际拿到的条数自动降级、不报错。
  夹紧口径统一：传 0 回出厂 6、越界夹 1..8，回读值与实际生效值永远是同一个数。
- e2e 新增 G4-8 六条：默认高亮 6；点「4」后后端与 SSH 层同时是 4 且落进设置；越界夹紧（12→8、0→6）；
  设成逐片后 4 MB 仍完整落盘；收尾回 6（用例数 389 → 394）。

### Changed

- `set_prefetch_depth` 的定位从「测试口」改成「设置面板与 e2e 共用的一个值」，`DEFAULT_PREFETCH` 对外公开；
  传输页从「一段带两行」变成「两段带三行」（断点续传 / 读前取），`setnav` 与传输页结构两条既有断言同步改口径。

### Fixed

- 两条设置左栏对比度断言在同一份 CSS 下会因采样时机变红：切暗色后 Chromium 按 oklab 插值，
  过渡未落地时 `getComputedStyle` 读到 `oklab(…/0.98)` 这类中间值，量出来的对比度是假的。
  现在先等 320 ms 再采样，并补一层 oklab → sRGB 解析。

### Notes

- `scripts/merge_a8_artifacts.py`：上一版（Alpha8）发版后的资产回填脚本，tag 之后才入库，本版一并带上——把 CI 出的四份资产并进 `docs/artifacts.json`；本版的 `merge_a9_artifacts.py` 照它的口径复制。

### 验证方式

- `cargo test -p portio-ssh` 65 条 + doc 1 条全绿；e2e 整跑 394 / 394，G4-8 六条在真链路（本机 SFTP 服务端、4 MB 文件）上全过。
- SCP 方向本轮被实测否掉：4 MB 单流上传 / 下载为 0 ms 5.19/5.22、30 ms 3.67/3.15、50 ms 3.18/3.96、
  100 ms 2.27/2.65、200 ms 1.43/1.77 MB/s，与「SFTP 深度 1」同档（100/200 ms 为 1.77/1.62）；
  瓶颈是 SCP 协议只能单流，不是实现落后。要再快只能切 N 段各开一条 `scp -t`、远端再拼回，三条新失败面，不做。
## [1.4.0-Alpha8] - 2026-12-19

传输走流水线的一版：队列看得见速度、双向各保底一条通道，上传下载都改成多片并行在飞。

### Added

- 传输读前取（流水线）：一条 READ 在飞时吞吐天花板是「分片 / RTT」（256 KB / 100 ms 只有 2.5 MB/s）。
  现在下载把文件切成最多 6 段、每段一条自己的远端句柄顺序读，段内偏移按**实际读回的字节**前推
  （服务端单包只有 262135 B、短读也合法，按固定步长预排会错位），段间用容量 2 的有界管道；
  上传按偏移并行写，进度与限速令牌都在「按文件顺序落定」那侧扣，进度仍是一片一片长。
  默认深度 6，`test_prefetch_set` 是给 e2e 换档的测量口，界面上没有入口。
  本机延迟垫片实测（4 MB / 256 KB / 深度 1 → 6）：100 ms 1.77 → 2.65 MB/s（**1.50×**）、
  200 ms 1.62 → 2.63 MB/s（**1.63×**）；服务端不足 6 个句柄时按拿到的条数跑，不报错。
- 传输队列看得见速度：每条任务右侧新增**速率右栏**（11 号速率 + 10 号剩余时间，两行右对齐、等宽数字），
  传完改成「均 1.1M/s」；队列头在运行态追加「· 合计 1.0M/s」。速率由传输事件推（2 秒窗口两端差 + 0.55 平滑，
  样本不足 0.8 秒就沿用上次估值），另起 500 ms 的轻重绘只改这两处文本——不重建行，免得打断焦点、关掉正开着的小菜单。
- 上传与下载各保底一条通道：新增 `qNext()`，并发位 ≥2 时若「一个方向一条都没在跑、另一个方向在跑」，
  把下一条让给空着方向上最靠前的那条；暂停规则不变（排队时按的暂停仍挡在自己原位、后面不越过它）。
  `qRun()` 补 `j.busy` 重入闸：开跑前要 await（比如现取下载落点）时状态还停在 queue，下一圈可能把同一条再起一遍。

### Changed

- 设置「终端 / 传输 / 更新」三页收口到同一套「分区带 + 全宽行」，设置七页至此一套语法：
  **终端**一段带「字号与配色」三行（字号 / 配色 / 方案文件）——原来字号、四档配色、导入导出、方案名挤一行，
  396 放不下靠 `flex-wrap` 乱折；**传输**一段带「断点续传」两行（策略 / 小于此值重传）——阈值输入只有「自动」档能填，
  却和档位并排，从属关系读不出来，现在拆成两行并补一句 12px 说明；**更新**一段带「更新检查」，「检查更新」挂带右
  （kit 表格头 extra 的 22 高文字钮），带下三行（当前版本 / 渠道 / 检查周期），动作、进度条、说明与「打开项目主页」
  按出现顺序排在全宽块里（左内距 12），一个能点的动作都没有时整排收起（原来五样东西叠在右边一列全部靠右）。
  同时把状态句、`KB`、打开项目主页、关于页打开钮从 `--text-3`（3.0:1）提到 `--text-2`；面板级说明补 12 内距，
  文字与行名同一条竖线。全站七页在 1180 / 1024 / 800 × 紧凑 / 标准 / 宽松三档密度下量过，横向与文档溢出均为 0。
- 设置「站点」两个子页改成与外观页同一套「分区带 + 全宽行」：页签已经说明这页是什么，行里不再重复一个
  「站点别名 / 同机提示」左标签——那个标签白占 68 宽，把内容压到 352，说明句折成 4 行，一行里还并存
  22（芯片）/ 24（按钮）/ 26（输入）三种控件高度。现在内容全宽 396：**已记下的别名 / 添加一组写法**两段带，
  别名一行是 `120px + 1fr` 两列网格（站点键一格、写法芯片自己换行），行最小高 32、1px 实线下边；
  输入与按钮升到 **32**，芯片 22（Tag 档）、字号一律 12 等宽（旧版芯片容器继承 14、文字 12，混着）；
  同机页的「全部恢复」移进带右（kit 表格头 extra 的排法，不再单独占一行）；说明句取 `--text-2`（3.0:1 → 7:1）；
  页签内距 0 10 → 0 12，页签文字与带名落在同一条竖线（458）；输入占位缩到放得下示例（「写法：web-01, 10.0.0.5」）。
- 设置「外观」页接与「键位」页同一套「分区带 + 行」语法：原来五个选项平铺五行，读不出哪几项是一组；
  现在三组带（**配色 / 字号与密度 / 文件面板**）32 高、`--bg-spot`、1px 下边线、12/600，带下 10、带间 20。
  控件升到与行同高：段器 24 → **32**（内钮 28、字 13）——24 是从文件浏览器工具行借来的尺寸，放进 32 的行里矮一截。
  行补 12 内距，带名与行名落在同一条左缘（458）；说明句 11→12px 取 `--text-2`（`--text-3` 只有 3.0:1）；色点间距 8 → 12（选中环外扩 4 会贴邻点）。
  文案去掉重复：带名「主题」→「配色」、行名「文件面板」→「布局」。「关于」页同样分两组带（本机 / 更新与迁移）；
  单组页签（终端 / 传输 / 更新）当时没加带——给一个组再套标题只是多一层阅读成本（这三页后来各自拆出了真的多组内容，第六刀补上了带）。
- 设置左栏选中态改成 kit 垂直菜单的做法：**淡主色底 + 左侧 3px 全高实条 + 主色字，字重不变**（去掉「透明底 + 2px 条 + 加粗」）。
  旧做法把 `inset` 竖条画在 4px 圆角盒上，两端被压成括号状，又没有底色承托，用户判为「很不协调」；加粗还会改字宽、切换时文字抖一下。
  左内距 8 → 12（常态即 12，选中不移动文字），组标题内距同步 12 与项文字同一条左缘；左栏 `border-right` 换 `--border`。
- 设置「键位」页二版：去掉内容区那层「描边 + 圆角 + overflow」的容器（用户判为「设计上很乱」的框套框），
  分组改由 **32 高的浅底带 + 1px 下边线**给（表头语法），段头 `position: sticky`；行高 20 → 24（桌面密度档 24–30），
  列距 24，键位 11px 右对齐。27 条文案与 `docs/ui/shortcuts.md` 一字未改。
- 设置弹窗的三块按 Ant kit `Modal/Basic` 的带子高度重排：头 **56**（16+24+16，标题 **16/600**）、内容内距 **24**、
  脚 **52**（10+32+10）。三块仍是同一底色——kit 本来就不给 Modal 画分隔线，层次由高度、字号与内距给，不靠刷第二层底色。
- 头脚各加一条 1px 分隔线当「滚动区 / 固定区」边界（§8 偏离，kit 无此线）：内容区会滚，只给脚不给头等于半个对称。
  线色取 `--border`（`#d9d9d9` / 暗色 `#424242`）而不是 `--border-2`——后者在白底只有 1.07:1，
  机侧像素采样就是 `240,240,240`，画了也看不见。
- 设置页说明句与键帽提灰度：说明 11px / `--text-4`（1.9:1，读不出来）→ 12px / `--text-2`（7:1）；
  键帽 `--text-3` → `--text-2`；段头 11px / `--text-4` → 12px / 600 / `--text`；左栏组标题 `--text-4` → `--text-3`。
- 设置底注「设置只存本机…」从内容区末尾移到弹窗脚（左侧 `foot-hint`，右侧「完成」）：它对所有页签都成立，
  留在内容区会白占一行、把键位页顶到要滚。
- 暗色左栏选中面从「比栏底更暗」改成「比栏底更亮」：暗色 `--primary-bg` 不再照搬 kit 的 `#111a2c`，
  改成 `color-mix(in srgb, var(--primary) 26%, var(--bg-spot))`，同时把暗色 `--primary-ink` 提到
  `color-mix(in srgb, var(--primary-hover) 78%, #fff)`（≈`#6aadff`）。kit 那个 `#111a2c` 是**在 `#141414` 容器上**
  算出来的选中底，我们的左栏底是更亮的 `#1f1f1f`，照搬就成了一个凹进去的洞；识别也不靠对比度，靠那条 3px 主色实条。
  机侧：选中面对栏底 **1.35:1**、对容器 1.51:1，主色字对选中面 **5.4:1**（原 4.08）。
- 设置「键位」页换成能一屏放下的第三版结构：去掉页顶那句 `.set-note`，改成每段带右端一句 `.sk-scope`
  （任何一屏都生效 / 抽屉打开时 / 该面板打开时）；全局段占满两列（13 项排 7 行、两个 `.wide` 不再各自独占整行），
  「文件抽屉里」「面板里」两段并排各占一列、段内单列。半宽列里 `.sk-item` 允许换行、高 `auto`、行高 22，
  键帽取消 `min-width:76`（那 76 是从整宽两列量出来的，搬进 174 的列后「掩码、权限：应用 + Enter」要 182，超列）；
  文案同步缩一处「会话面板、命令历史：上下选」→「会话/历史：上下选」。改前可用 490 / 实占 578（溢出 88），
  改后 **scrollHeight == clientHeight == 456、溢出 0**，三档宽 × 三档密度全部一致。
- 非设置弹窗（同步 / 权限 / 编辑器 / 新建连接 / 比较 / 掩码 / 命名 / 确认 / hosts / 问句）统一到设置弹窗的骨架：
  `.modal` 变 flex 列 + `max-height: calc(100vh - 48px)`，头 `min-height:57` + 1px `--border` 下线，
  体 `flex:1 1 auto; min-height:0; overflow:auto; padding:16px 24px`，脚 `min-height:53` + `padding:10px 24px` + 1px 上线。
  改前十个弹窗头 41–42 且 `border-bottom 0`、脚无上线、`max-height` 为 none；改后统一 head **57** + 线、foot **53** + 线。
- 抽屉顶部那条行升到 40、里面的分段 24 → **32**（内钮 28、字 13、`padding 0 12`），`.seg-sm` 的内钮 24 → 28，
  `.modal-set .seg button` 写死的 28 改成 `calc(var(--h) - 4px)`（紧凑档 `--h` 28 时按钮比容器还高）。
  此前同一屏里分段控件有 24 和 32 两种高度并存。全站可见 `.seg` 现在只剩一档 [32, 32, 32]。

### Fixed

- 队列行不再把站点名塞进进度那句：抽屉这个宽度（约 590）里副行只放得下「已传 / 总共 · 百分比」，
  站点名一挤，进度整段被省略号吃掉；站点名改挂行 `title`，鼠标停就知道是哪台。
- 队列速率第一版挂在进度句尾巴上，机侧实测到「12%」就被裁掉——`textContent` 里有、眼睛看不见。
  改独立右栏后 e2e 直接量 `scrollWidth ≤ clientWidth`，这类「做了但看不见」不再靠肉眼兜。
- 截图脚本的「设置」场景不再靠"上次停在哪一页"：以前只打开设置就直接拍，键位页存在后这张与「键位」那张
  拍成了同一屏（两张 PNG 字节数完全相等，171572 B），清单里却还写着两种 label。现在显式点「外观」再拍。
- `#conn` / `#ask` / `#namebox` 的体与脚被包在 `<form>` 里，而 form 不是 flex 项：420 高的窗口里体不收缩、
  脚被顶到窗外（实测 footBottom 767 > modalBottom 396）。补 `.modal > form { display:flex; flex-direction:column;
  flex:1 1 auto; min-height:0 }` 后，420 高下体 262、scroll 406（真滚）、头 57 在窗内、脚底正好落在弹窗底。
- 证据图脚本的暗色抽屉那张拍成了键位页（与 `all-fourth-keys-dark.png` 逐字节相同，166324 B）：`shots.set_theme`
  开头会先按 4 次 Esc，把抽屉一起关掉，再从设置面板里点主题。改成直接 `applySettings({theme})`，不关抽屉也不重开面板。

### 验证方式

- kit 取值先解官方资源包：`tools/parity/fig/fig.mjs decode` 解 `Ant Design Open Source (Community).fig`
  （`nodeChanges=77711`），读 `Modal/Basic`（header 56 / title 16 Bold / content 24 / footer 52）、`Modal/Delete`、
  `table/row-base` 的组件状态值；标准本机从 DPP 1.38.5 拉到 **1.41.0（9c18819）**后再开工。
- 机侧读数（1180×690、DPR 2）：头 **57**（56 + 1 线）/ 标题 16 / 脚 **53**（52 + 1 线）/ 内容内距 `16px 24px 12px` /
  `.sk-grid` 边线 0、圆角 0 / 段头 32 / 行 24 / 键帽 11 / 说明 12 + `rgba(0,0,0,0.65)` / 27 条溢出 0、折行 0 / `sticky`；
  两条线的像素采样在浅色下是 `217,217,217`、暗色下 `66,66,66`，横跨内容区宽度不断行。
- 三组全展开 578 vs 可用 490：**有意保留 88px 滚动**，行高不压回 20–22（那是上一版被判「乱」的密度）；
  段头吸附保证滚到哪段都看得见段名。窗口高度 ≥780 时整屏放下。
- e2e 键位页断言改口径：无第二层容器（边线/圆角 0）+ 段头 32 + 行 24 + 无溢出 + 只许小幅滚动（≥ -96）；
  弹窗那条另加「头脚线成对 + 线色必须是 `rgb(217, 217, 217)` / `rgb(66, 66, 66)`」，写回 `--border-2` 会红。
  整跑 **353 / 353 全过**（`--no-shots`）。
- 机侧截图 3 张按新语法重拍（`portio-{light,dark}-{settings,shortcuts}.png`），清单 **98 → 96 张**；
  退役「文件面板」那张独立截图——外观页在 690 高里整页放得下、滚不动，拍出来与「设置」逐字节相同（100077 B），
  一条图配两个 label 是假证据；这一行仍出现在「设置 · 外观」那张里。`shots.py` 现在会连清单行一起退掉已撤场景。

第七刀（暗色选中面 / 键位页不滚 / 弹窗骨架 / 抽屉分段 32）的取证：

- 机侧基线先量后改：`probe4.py before` 在 1180 / 1024 / 800 三档给出完全相同的读数——键位页可用 490、实占 578（溢出 88），
  十个弹窗 head 41–42 且 `border-bottom 0`、foot 无上线、`max-height none`，抽屉 `.crumb-row` 32 / `.seg` 24 / 内钮 20 / 字 12，
  暗色选中面 `#111a2c` 压在 `#1f1f1f` 上（比栏底暗）。改后同脚本 `after` / `after2` 复量：456 / 0、head 57 + 线、
  foot 53 + 线、`overflow-y:auto` + `max-height:642`、row 40 / seg 32 / btn 28 / 13px、选中面 1.35:1 与主色字 5.4:1。
- 短窗另写 `probe_modal.py`（690 与 420 两档）：420 高下体 262、`scrollHeight 406`、头 57 在窗内、`footBottom == modalBottom`。
- 全站重量 `measure_all.py fourth`：七页 × 1180 / 1024 / 800 × 紧凑 / 标准 / 宽松共 **63 组**，横向溢出 0、文档溢出 0，
  `PROBLEMS` 只剩关于页三条 `.about-path` 的设计性省略号。
- e2e 新增七条断言（暗色选中面比栏底亮 ≥1.3:1 且带 3px 条、暗色主色字 ≥4.5:1、十个弹窗骨架一致、420 短窗只滚体、
  抽屉分段 32 且行 40 且全站只剩一档、键位页 `cols == [2,1,1]`、键位页 `fit == 0`），两条旧断言改写
  （键位分组改读 `.sk-group` 文本节点、`noteFs is None`；旧的「crumb 行仍是 32」改 40）。首跑 **375/377**
  （两条红分别是旧 32 断言与 `<form>` 未参与 flex），修完复跑 **377 / 377 全过**。
- 证据图六张（`shots4.py`）：键位明 / 暗、新建连接常规 / 420 短窗滚到底、抽屉明 / 暗；抽屉那张改用 `applySettings` 切主题，
  不再走会先按 4 次 Esc 的 `shots.set_theme`（改前那张与键位暗色逐字节相同）。
- `npm run tauri build -- --bundles nsis` 三次全部 exit 0，每次静默安装后重新量；装机 `portio-app.exe` 18,661,888 B。

队列速率与双向保底（能力线）的取证：

- 三条断言首跑就抓到两个真问题：其一，速率估值按 1.2 秒窗口取两端，事件成串到达时单次估值冲到 **2.62 MB/s**，
  而会话合计限速只有 1 MB/s —— 窗口拉到 2 秒、最短 0.8 秒、叠 0.55 平滑后，三跑峰值落在 **1.05 / 1.08 / 1.25 MB/s**。
  其二，速率挂在进度句尾巴上，抽屉里到「12%」被省略号吃掉：`textContent` 断言全绿、截图里一个数字都看不见。
  于是改成独立右栏（`.q-spd`，72 宽两行）并把站点名从副行移到行 `title`，同时加一条 `scrollWidth ≤ clientWidth` 的断言。
- 机侧读数（`scripts/queue_shots.py`，真 SSH/SFTP 测试台，1180×690、DPR 2）：跑着行内 `490K/s / 剩 7 秒`、头部
  `2 进行 / 0 暂停 / 0 等待 · 合计 490K/s`、同一时刻一行 `c3.bin` 上传 + 一行 `r4.bin` 下载都在「传输中」；
  完成行 `均 495K/s` / `均 619K/s`。
- e2e 整跑 **385 / 385 全过**（基线 377 + 本轮 8 条）。中途两次红都不是本轮代码的问题：
  一次是机器被构建与下载器占满（4 MB 限速跑出 8.2 s），静置后复跑 3.9 s 正常。

读前取（流水线）的取证：

- 先被一个数抓错：首版按固定步长预排偏移，实测下载只落了 **262135 B 一片**就收尾。`russh-sftp` 单次 READ 上限是
  `max_packet_len(262144) - READ_OVERHEAD_LENGTH(9) = 262135`，我拿「读回不足一片」当 EOF 判据、又按 `seq * chunk`
  预排偏移，第一片就误判读完、后续每片还错位 9 字节。改成连续分段、段内偏移按实际读回的字节前推。
- 限速令牌从派活侧挪到落定侧：原来 1 MB 的文件会先睡满 1 秒领光令牌再一次性写完，进度 0 直跳满，
  两条既有门禁（「逐条进度有中间值」「运行中暂停后字节不再增长」）当场红。
- 取消在收片侧也要过一道：2 MB / 256 KB = 8 片、深度 6 时派活循环很快到 EOF 不再转，只在派活侧看取消等于取消不了，
  整份照传完（`up_probe` 实测 2.07 s / 2,097,152 B 全落地）。补上收片侧 checkpoint 后 0.75 s 停在半路、远端不留成品。
- 延迟垫片（4 MB / 256 KB / 深度 1 → 6，3 跑取最快）：100 ms 1.77 → 2.65 MB/s（**1.50×**）、
  200 ms 1.62 → 2.63 MB/s（**1.63×**）、30 ms 5.30 → 7.94 MB/s（1.50×）；管道容量压 1 片只有 1.27×，取 2。
- e2e 整跑 **389 / 389 全过**（基线 385 + G4-7 四条：两档都完整落盘、档位回读 `[1, 6]`、
  6 条并行 ≥ 1.3× 串行（实测 1.50）、收尾回读默认 6）。
- `cargo test -p portio-ssh` 65 条单测全绿（新增 `prefetch_depth_is_clamped_and_reversible`）。
- 发版收尾用的 `scripts/merge_a7_artifacts.py` 与 `scripts/merge_a8_artifacts.py`（后者沿前者同一形态）：把 `v1.4.0-Alpha7` /
  `v1.4.0-Alpha8` 四份 Release 资产连同 tag、字节数、sha256 并进 `docs/artifacts.json`，资产清单门禁从此有据可核。
  `check_artifact_manifest` / `check_changelog` / `check_changelog_facts` / `check_versions` / `check_site` 五个门禁全 OK。

## [1.4.0-Alpha7] - 2026-12-19

不碰传输引擎的一版：收入口层与对外口径的最后一批——设置左栏四组、键位页、抽屉「更多」键位脚注、终端 ⋯ 菜单键位对齐。九轮收口补（补 1～补 9）全部进版，e2e 351 条全绿。

### Added

- 终端 ⋯ 菜单键位写全：「触发规则」补 `Ctrl Shift R`，「命令历史」改成 `Ctrl R / H`；命令历史面板标题也跟一枚 11px 键位。全局 13 个键至此都能在同组入口或面板标题里读到。
- 设置左栏分组由三组拆成四组：界面（外观 / 键位）、终端与传输（终端 / 传输）、站点（站点）、应用（更新 / 关于）。原来「站点与程序」把站点配置和应用自身的更新、关于硬塞在一组，「程序」这个词既盖不住站点、也说不清更新；拆开后一组一件事，七项顺序与控件 id 一个字未动。
- 抽屉「更多」底部补一行键位脚注：`粘贴 Ctrl V` / `全选 Ctrl A` / `改名 F2` / `删除 Delete` / `刷新 F5`，12px 只读一行（`.menu-note`，与菜单行用同一道分隔线）。抽屉里 7 个动作至此 6 个有可见键位，只剩右键菜单那组系统惯例不写。
- 设置左栏「界面」组新增第七项「键位」，独立一页把全应用 27 条键位按「全局 13 / 文件抽屉里 7 / 面板里 7」
  三组两列密排列出，键位走等宽字形；页首一句说明抽屉里与面板里的键只在对应对象打开时才算。键位文本与
  `docs/ui/shortcuts.md` 单源台账一致。
- 设置「文件面板」行补键位提示：段器下面一行 12px 注——`按 Ctrl Shift D 也能切；抽屉「更多」第一行同样是这件事`，
  `Ctrl Shift D` 走等宽字形。三个入口（菜单 / 键位 / 设置段器）的口径至此完全对称，设置不再是那个「不告诉你还有别的路」的入口。

### 验证方式

- e2e 仍 **351**（只改断言口径，不加条）：把「左栏三组标签」改成「四组标签」（`界面 / 终端与传输 / 站点 / 应用`，七项仍各自可点）；站点默认子页仍断言为「别名」（`shown == ['alias']`），这轮只是把口径写进断言，没改切页行为。
- e2e 350 → **351**：新增「抽屉「更多」脚注写出 5 个抽屉内键位」（五个 `.kbd` 依序 `Ctrl V` / `Ctrl A` / `F2` / `Delete` / `F5`、12px、五行字注明、脚注是菜单最后一个孩子、不越出菜单宽度），并在命令历史那组末尾多拍两张终端 ⋯ 机侧图（`portio-light|dark-termmenu.png`，需已连接会话，`shots.py` 拍不到，故由 e2e 出图并自己记账；顺带把两张一直没上账的 e2e 独有图 `portio-light-sync-plan.png` / `portio-light-namebox.png` 补进清单）。
- e2e 349 → **350**：新增「终端 ⋯ 菜单键位写全」——五行 `.kbd` 逐一对齐（`Ctrl R / H`、`Ctrl Shift E`、`Ctrl Shift R`、`Ctrl F`、会话日志无键位）、`#hist-title` 那枚是 `Ctrl R / H` 且 11px。
- e2e 347 → **349**：新增两条——「设置「键位」页」（侧栏 7 项、独立页 27 条、三组题头顺序是
  `全局|文件抽屉里|面板里`、`grid-template-columns` 为两列、`Ctrl N` 字号 12px、`单栏` 那行是 `Ctrl Shift D`、
  `命令历史` 那行是 `Ctrl R / H`）与「27 条一屏放得下」（设置内容区 `clientHeight - scrollHeight >= 0`，
  滚出滚动条就判红）。重编 + 重打包 + 静默安装后整跑。
- 资产回填改走新脚本 `scripts/merge_a7_artifacts.py`：与 `merge_a6_artifacts.py` 同形，唯一差别是
  不调 `gh release view`（这台机会卡在凭据交互），改读 Release 的 REST JSON，再与盘上那份逐份比
  bytes + sha256；四份资产全部核过，`docs/artifacts.json` 365 → **369** 条。

## [1.4.0-Alpha6] - 2026-12-12

不碰传输引擎的一版：只收入口层与对外口径。抽屉「更多」里就能切单 / 双栏（三个入口状态互通），
顶栏可见集合、队列键位、段器联动都进了 e2e；对外站点页的版本表补到当前版本。

### Added

- 抽屉「更多」第一行新增 `并排双栏`：右侧写给键位 `Ctrl Shift D`，行尾 `✓` 只在两栏时亮；
  点一下立即切形态并记进本机（`portio.fmpane.v1`），菜单随即收起。以前只能进「设置 · 外观」改。
- `Ctrl Shift D` 在抽屉内也能切（抽屉关着不抢键）：与菜单、与设置里的 `#s-fmpane` 段器都只调
  `applyDual(on, remember)`，三处状态都回读实际形态，不存在「一个入口改了、另一个还显示旧态」。

### Changed

- 标记不跟书签抢：`.menu button.on .mark::before` 是 `★`（书签「当前目录已收藏」），
  `#d-pane.on` 单独改成 `✓`；`aria-pressed` 跟着形态走。
- 队列脚注与行内上限按钮的 title 从「上面那排」改成「上面「同时 / 限速」那行」——工具行早就是两行，
  旧口径指的是一个已经不存在的位置。
- `docs/site/index.html` 的版本表长期停在 `1.3.0-Alpha9`：补上 `1.3.0-Alpha10`、`1.4.0-Alpha1 / Alpha2 /
  Alpha4 / Alpha5` 五行，页脚那串版本号跟着仓库走。

### 验证方式

- e2e 338 → **346**，八条新断言：连接前 / 连接后顶栏可见集合、分屏门槛（会话数 > 1）、队列 `Ctrl+J` 与 `Esc`、
  抽屉入口（文案 + 键位 + 点一下即 660 且 `saved=dual`、菜单收起）、`✓` 只在两栏亮、
  `Ctrl Shift D` 回 360 且 `saved=single`、设置段器 ↔ 抽屉那行反向联动；旧的「「更多」只剩书签一项」改成「只留两行」。
- 完整 RC 28 项：发版前 28/28、0 未验；发版后同口径复核。

### Notes

- 新增 `scripts/merge_a6_artifacts.py`：本版四资产的 size / sha256 不写死，现问 Release（`gh release view --json assets`），
  再与盘上那份逐份对过后 upsert 进 `docs/artifacts.json`——Release 上换过一次包也不会把错的账记进去。
- 顺带入库上一版用的 `scripts/merge_a5_artifacts.py`（把 Alpha5 四份资产从 357 条回填到 361 条那次用的就是它，
  此前只在本机跑过）。
- 后端零改动：本版没有新命令、没有改传输引擎；取消取回仍是 Alpha5 的任务级闸。

## [1.4.0-Alpha5] - 2026-12-12

取消取回从「一刀切整台会话」改为**只掐那一条任务**。上一版留下的唯一代价——取消一次远端取回会连带
同会话正在传的其它任务停在文件边界——这一版消掉了；取消本身的手感（分片边界停、不硬断通道）没变。

### Added

- 后端 `sftp_cancel_job(job) -> bool`：按队列令牌只拨这一条的取消闸，同会话并发的其它传输不受影响；
  未知 / 空令牌返回 `false`，不会误把整台会话的任务一起掐掉。
- `Registry.stops`（`Arc<Mutex<HashMap<String, Arc<AtomicBool>>>>`）与 `StopLease`：闸门随命令退出回收，
  下次同 key 的任务不会一开跑就被上一次留下的置位标记掐死。

### Changed

- 取回浮条 `#pb-cancel` 改调 `sftp_cancel_job`（job = `media-<站点>-<时间戳>`，收在 `play.job`）；
  取消后的 toast 与按钮 title 从「同会话其它任务也会停在文件边界」改成「只停这一条，同会话其它传输继续」。
- 队列「取消」（`#q-cancel`）从按会话调 `sftp_cancel` 改成逐条 `sftp_cancel_job`：正在传的每条各自停在文件边界，
  不再顺带掐掉同会话里排队取回播放的那一条。
- 会话级 `sftp_cancel` 保留原语义（整台会话一刀切），顶栏单传输条与同步动作仍走它。

### Fixed

- 单文件下载 / 上传、整目录上传 / 下载四个入口都挂上 job 闸：`Sftp::stopped()` 把「会话级 cancel」与
  「任务级 job_cancel」取或，单文件 32 KB 分片、目录传输的文件间检查都会看这两道。

### 验证方式

- 单测 `cargo test -p portio-app --lib cancel_job`：`cancel_job_flips_only_its_own_gate` —— 只拨自己那条、
  另一条闸不动、已结束任务返回 false 且不补建条目、空令牌直接拒。
- e2e `scripts\alpha3_e2e.py` 336 → **338/338**：新增两条（并发两条 4 MB 下载，只掐一条后另一条必须跑完 4,194,304 字节；
  未知 / 空令牌只返回 false）。
- 完整 RC 28 项全过（见 `docs/rc-last-run.json`）。

### Notes

- 上一版发版收口留下的入账脚本 `scripts/merge_a4_artifacts.py`（Release 四资产的 size / sha256 逐份对过再 upsert 进
  `docs/artifacts.json`）随这次提交一并进主线，行为未改，这里补上交代。
- 发版收口的入账脚本 `scripts/merge_a5_artifacts.py`：把 Release 四份资产的 size / sha256 逐份对过再 upsert 进
  `docs/artifacts.json`（357 → 361 条）。四份实际字节：setup 4,615,055 / dmg 13,385,187 / deb 8,535,992 / AppImage 86,292,984。
- 易被忽略：job 闸和暂停门一样「只改已经开跑那条，不在命令里补建」——补建会留下永不回收的死标记。
- SCP 路径没有分片 checkpoint，任务级取消在 SCP 上仍等效于「文件边界停」；SCP 是降级路径，不额外改。

## [1.4.0-Alpha4] - 2026-12-12

文件面板从「一张列表、按来源切换」变成**两栏并置**，并且两侧的媒体文件双击就能直接播放。
这一版动的是抽屉的形态与打开文件的手势，没动传输引擎。

### Added

- 设置 · 外观 · 文件面板：单栏 / 双栏两档（`#s-fmpane`），形态记 `portio.fmpane.v1`，切完立刻重排，不用关掉抽屉。
- 双栏：抽屉 660，本机在左（`#files-l` / `#pane-l`）、远端在右（`#files` / `#pane-r`），每列自己的列头与路径行；
  顶部那行「远端 / 本机」段器与单片路径行在双栏时让位。
- 媒体直放：`MEDIA_RE` 覆盖音视频（`mp4 m4v mkv mov avi webm flv wmv ts mpg mpeg` / `mp3 m4a aac flac wav ogg opus wma`）
  与图片（`png jpg jpeg gif webp bmp`），双击即播放，右键第一项是「播放」（远端非媒体仍「编辑」）。
- 后端两条命令：`file_open`（系统默认程序打开绝对路径的本地文件）、`media_cache_path`（远端媒体的缓存落点，
  键 = 站点 id + 路径 + 大小 + 修改时间，目录 `%TEMP%\portio-media`，72 小时过期，命中直接开、未命中才取回）。
- 远端取回的进度与取消：左下角 `#playbar`（文件名 + 2 高进度 + 百分比 + 取消，36 高、z 40），
  只在未命中缓存时出现，进度取 `transfer` 的 `done/total`，100% 后 400 ms 收起再打开。
- 测试口 `window.__portioAlpha4 = { fetch, state, cancel, reset }`：e2e 不真弹播放器，只验「取回到缓存且字节正确」。

### Changed

- 队列位置按形态分家：单栏（抽屉 360）仍 `beside-drawer` 并排；双栏（660）改 `over-drawer` 贴窗口右缘、盖在抽屉上
  （队列 z 26 > 抽屉 25），终端不再被挤到 100 px。位置只在 `qQueueSit()` 一处算，`applyDual` 切形态即生效。
- 主钮方向按「最后动过那栏」：本机选中→「上传」，远端选中→「下载」，两栏都选中按焦点栏（原来是固定按 `fmode`）。
- 路径行段多时中间折成「…」（头一段 + 末两段），末段整段可见，悬停 `title` 给全路径（原来是容器省略号截断，
  省略号常落在末段中间，如 `…\cha...`）。
- 抽屉宽度单一来源 `--drawer-w`（单栏 360 / 双栏 660），CSS 里不再写死 360。

### Fixed

- 本机那一栏原来是空壳：`lsLocal()` 拿到 `local_list` 的 `items` 只交给 `renderPane("local")`，而渲染读的是
  `localRows`，该变量从没被赋值——本机栏（单栏切「本机」同样）永远只剩一行 `..`，也不报错。现在先写 `localRows` 再画。

### 验证方式

- e2e `scripts\alpha3_e2e.py` 320 → **336/336 全过**（新增 16 条：单栏形态、设置两档、双栏几何、两栏都有真行、
  路径行折段与末段不被裁、双栏队列盖抽屉、单栏队列并排回归、主钮方向、媒体判定、远端 / 本机右键、缓存落点稳定、
  缓存字节命中、`file_open` 只认绝对路径、取回浮条出现、取消后收起）。
- 单测 `cargo test -p portio-app --lib media_cache`：键稳定性与文件名净化。
- 证据图 `docs/shots/portio-light-dualpane.png`（2360×1380）、`portio-light-playbar.png`，manifest 90 张、
  `scripts\shots.py --sync` 报 0 条字节数更新、缺 0 张。

### Notes

- 新入库两个入账脚本：`scripts/merge_alpha4_pane_shots.py` 按文件名把 e2e 拍的双栏与取回浮条两张证据图
  upsert 进 `docs/shots/manifest.json`（缺的补、有的按盘上字节刷新），版本串跟 `package.json` 走；
  `scripts/merge_a4_artifacts.py` 把 Release 四资产的 size / sha256 与盘上那份逐份对过，再 upsert 进
  `docs/artifacts.json`（`platform` 只用 `check_artifact_manifest.py` 认的枚举）。两个脚本都不整份重写账本，
  以免吞掉 e2e 与历史记录。
- 明确不做：两栏同时双向传输、跨栏拖拽上传、远端边下边播——都要动传输引擎，留给后续版本。
- 取消取回走会话级 `sftp_cancel`，`download()` 每读一块都 `checkpoint()`，所以能在当前分片传完后停下；
  副作用是同会话上正在传的其它任务也会停在文件边界，按钮 title 与取消后的 toast 都写明了这一点。

## [1.4.0-Alpha3] - 2026-12-12

入口层两批：顶栏的「更多」从 14 项链式菜单收成 3 项，抽屉头七个图标收成工具行 + 单主钮，
队列从底部浮层改成右侧栏，设置改左栏三组 + 站点两子页。只收入口，不改能力。

### Changed

- 顶栏「更多」14 项 → 3 项（设置 / 已知主机 / 关于），其余入口就近落到它该在的位置；抽屉「更多」5 项 → 1 项。
- 抽屉列表头：书签 / 队列 / 同步 / 比较 / 掩码 / 新建文件夹收成一行工具行 + 一颗主钮（上传 / 下载按 `fmode` 与选中项定），
  关闭只给一颗钮。
- 队列改右侧栏（420 宽、头 40、行内 2 高进度条），不再从底部浮出压住终端。
- 设置改左侧栏分组导航（界面 / 终端与传输 / 站点与程序），站点组拆成「别名」「同机」两个子页（`portio.sitepage.v1`）。
- 会话面板脚部的多种导入收成一组；终端区补「⋯」菜单；文件钮补 `Ctrl+K`。

### 验证方式

- e2e 批次收口 320/320 全过（入口可见性、抽屉工具行、队列侧栏、设置三组与站点两子页、菜单项数）。
- 完整 RC 与新证据图清单见本版 `docs\rc-last-run.json` 与 `docs/shots/manifest.json`。

## [1.4.0-Alpha2] - 2026-12-11

上一版把抽屉头那一排收成三个钮，点开「更多」落到的四个面板（同步 / 比较 / 掩码 / 新建文件夹）内部还是各长各的：
同步的计划清单是**表格**（带列头：徽标 / 路径 / 大小 / 动作），却套了描边 + 圆角 + 底色、表头高 34、行 30 且逐行画线；
比较表行 32 却带 4px 圆角、表头内距 12 与列表 6 对不齐；掩码在 560 宽里把两条输入上下叠着放，标签 12 / 输入 24，
与同步的两条路径（标签 14 / 输入 32）是同一角色两套值；三个弹窗还各有各的头和脚。这一版把四页并进同一套语法，不加功能。

### Changed

- 同步：计划清单按**表格**收——表头 32 只有下边框、不铺底色，行 32、内距 12、方角、行间不画线；外层的描边 + 圆角 +
  `--bg-container` 全部删掉（容器只给间距）。徽标从 18 高 / 11 号 / 2 圆角统一到 20 / 12 / `--r-sm`，与菜单、芯片同一档。
  守护上传从「第二张卡」（描边 + 圆角 + 底色）改成一条分区线 + 设置行，开启态只用主色文字表示。
- 比较：行去 radius（表格行方角），列表横向内距归零让行与表头对到 12；删掉为这一页单写的表单值
  （标签 12 / 输入 24 / `btn-sm` / 勾选 13），一并回到标签 14 / 输入 32 / 勾选 14。
- 掩码：两条掩码改成同一行两列（560 宽不再只占一列），字段标签 14、输入 32；说明整段降为注（12 / 1.5）。
- 新建文件夹：定宽 420（原来吃默认 416），头补说明与关闭钮，正文只留字段。
- 弹窗头统一为「标题 15 + 说明 12 + 关闭 24」，说明单行省略号收窄（`min-width:0` + `text-overflow`）：
  `#sy-who`、`#name-where` 从正文 `<p>` 移到头部当 `.p-count`，`#cmp-who`、`#mask` 的说明同一位置。
- 脚只留会改变状态的动作：删 `#sy-close`（脚「关闭」）、`#mask-close2`（脚「关闭」）、`#name-cancel`（脚「取消」），
  关闭一律交给头部的 ×（`#sy-x` / `#mask-close` / `#name-x`）。`ui/main.js` 的绑定与监听同步替换、删除。
- 稿侧：`design/portio-shell.html` 增三帧（H 亮：同步；I 暗：掩码；J 亮：新建文件夹），F 帧的比较面板按机侧重画
  （两条路径字段 + 选项条 + 5 列表头 + 末段说明，去掉旧版「全部同步」脚）；caption 与页脚版本串改到 1.4.0-Alpha2
  （此前两处仍写 1.3.0-Alpha11 / Alpha9）。数值出处登记在 `docs/ui/parity-alpha12.md`。

### Fixed

- `.mask-hint` / `.mask-sum` / `.mask-scope` 的边距被 `.modal-body > p`（0 2 0 特异性）静默盖成 14：改写成
  `.modal-body > .mask-hint` 等三条同特异性规则。同一个错误在 Alpha11 的 `.crumb` 上已经犯过一次。
- `.sy-item` 曾带 `--r-sm` 圆角，与「表格行方角」的口径冲突，已删。

### Notes

- 本版范围内新入库的入账脚本只有一个：`scripts/merge_alpha11_artifacts.py`。它先把 Release `digest` 与盘上那份
  逐份对过，再 upsert 进 `docs/artifacts.json`；`platform` 一律取 `check_artifact_manifest.py` 接受的枚举
  （`windows-x64` / `macos-universal` / `linux-deb` / `linux-appimage`），手写 `windows-nsis` 会被 A48 判红（DP-109 同一个坑）。
- 截图清单仍由 `docs/shots/manifest.json` 记账（Alpha1 起就有），本版新增两张图按同一规则 upsert。

### Known limitations

- 守护上传下面那段说明仍是 `modal-body` 内距撑宽，没做行宽上限。
- 比较表的状态色只在亮色下验过，`prefers-color-scheme: dark` 两档没进稿侧帧。
- 新建文件夹只有一个字段，420 定宽显空；要不要按内容自适应留到设置左栏分组那一版一起定。

### 验证方式

- `cargo test --workspace`、`scripts/test_*.py`、`scripts/check_changelog.py`
- e2e 312 条（新增 6 条 Alpha12 结构断言：同步头三件 + 表头 32 不铺底色 + 容器无描边 + 脚只有两个动作 + 守护上传是分区线、
  计划行 32 无逐行线方角且徽标 20/12、比较行方角与表头行内距同 12、掩码两列等宽 32/14、新建文件夹 420 且头三件脚只「创建」、
  头部关闭即取消不建目录、只剩一个按钮也真建得出来）
- 对稿：`docs/ui/parity-alpha12.md`「对象 → 稿/机选择器·行号 → 值」

## [1.4.0-Alpha1] - 2026-12-11

上一版收面板内部时留了个反例：文件抽屉顶上七个图标挤成一排（书签 / 同步 / 比较 / 掩码 / 新建文件夹 / 队列 / 关闭），
每个还占 24 宽，路径被压到 48——「像是拼拼凑凑」的观感主要出在这一排。这一版把动作收进一个「更多」菜单，抽屉头只留
三个钮；命令栏原来藏在顶栏「⋯」菜单里，也挪到顶栏上自己的一个按钮。1.3.0 的 Alpha 计数已到上限（10），按 SemVer
规则版本线进位到 1.4.0-Alpha1，内容仍是界面收口，不加功能。

### Changed

- 文件抽屉头：七个图标 → 队列（带未完成角标）+ 更多（⋯）+ 关闭。书签与最近目录、同步本机⇄远端、比较两侧目录、
  掩码、新建文件夹五行进 `#dmenu`。队列留在排上是因为角标是状态而不是动作，收进菜单等于让「有没有传输在跑」消失；
  关闭放菜单里不合常规。路径宽度因此从被压的 48 回到 143（1180 宽窗 + 360 抽屉实测）。
- 「更多」菜单不写死坐标：`.menu.menu-drawer` 只把左侧交给 JS，`placeUnder()` 按按钮矩形右缘对齐、越界夹到窗口内 8px
  （顶栏那个 `.menu` 仍是固定 `top:34/right:96`）。
- 书签行「已收藏」不改伪选中：行保持 `on`，由 `.menu button.on .mark::before` 在行尾点亮星标，和顶栏 `.icon-btn.on`
  同一套词。
- 命令栏入口上顶栏：`#btn-cmdbar` 是文字钮（`btn btn-text`，带 `aria-pressed`），有会话才显示；按下态复用
  `.bar .btn[aria-pressed="true"]`（主色底 + 主色字），没有新增配色。
- 同一事实只留一个 P0 表达位：顶栏「⋯」菜单里原 `data-act="cmdbar"` 那条删除，分发里对应分支同步删掉。
- 稿侧：`design/portio-shell.html` 加第 7 帧 G（文件抽屉 + 更多菜单），顶栏六帧按「该帧有没有命令栏」补按钮
  （B/C 按下态、D/E/F 普通态、A 门厅不给）；数值出处登记在 `docs/ui/parity-alpha11.md`。
- 新增 `scripts/merge_alpha11_shots.py`：按文件名把 `docs/shots/` 里的图 upsert 进 `docs/shots/manifest.json`，
  版本串取 `package.json`，全表按盘上字节刷新（88 张）。
- 新增 `scripts/merge_alpha11_artifacts.py`：先把 Release digest 与盘上那份逐份对过，再 upsert 进
  `docs/artifacts.json`（345 → 349），对不上直接退出，不把不是这一版的包写进记录。

### Fixed

- `d-fav` 的点击不再 `stopPropagation`：旧写法会让这一下既关不掉菜单、又逃过 document 的 click-outside。

### Known limitations

- 菜单里「同步 / 比较 / 掩码 / 新建文件夹」四项落到的是原有面板或输入框，本版只改入口位置，没重排那些面板内部。
- 队列角标仍挂在抽屉头钮上（≤99 显示数字，超过显示 99+），没有独立状态条。

### 验证方式

- `cargo test --workspace`、`scripts/test_*.py`、`scripts/check_changelog.py`
- e2e 301 条（新增 6 条 Alpha11 结构断言：三钮序列、菜单 5 行 32 高且不越窗、点一行即收、路径 ≥140、命令栏只在顶栏、按下态来回）
- 对稿：`docs/ui/parity-alpha11.md`「对象 → 稿/机选择器·行号 → 值」

## [1.3.0-Alpha10] - 2026-12-11

上一版把壳层收成一套语法，面板内部没跟着收，于是打开任何一个抽屉又是老样子：队列自带一圈描边 + 逐行分隔线
（容器套容器）、转发表头靠内边距撑高而隔壁面板头是固定 40、比较表行 30 与列表行 36 差一档、设置栏内距 20 与
列表 8 不是一个量级。这一版只收面板内部，不加功能。

### Changed

- 队列：去掉 `.q-list` 的 1px 描边 + 圆角 + 底色（旧版是面板里再套一层容器），容器内距与 `.p-list` 同一档 2/8/8；
  行 40→36、内距 10→8、逐行分隔线全部删掉、hover 从 `--bg-spot` 改 `--fill`，与 `.p-item` 完全同形。
- 转发：表头改成固定 40 高 + 下分隔线（旧版靠 `padding 8 10 4 14` 撑）；行 40→36、内距 14→8、hover 统一 `--fill`。
- 比较表：表头从「没固定高 + padding-bottom 4」改成 32 高 + 下分隔线；行 30→32；行内上下传按钮 22→24
  （行 32 − 24 = 8，上下各余 4，不再顶边），列宽注释同步改写。
- 设置：左栏导航项内距 12→8，与所有列表行同一档；内容区内距 `14 20 0`→`12 16 0`。
- 字号归一：半像素字号全部并入整数档（11.5 / 12.5 / 10.5 → 12；正文位置 13 → 14）。依据 antd 只有
  `fontSize 14` / `fontSizeSM 12` 两档，11.5 这类值不属于任何一档。`data-ui-size` 的 13/14/16 是选项值，不动；
  终端 `.term` 的 13 是 xterm 字号，不动。
- 稿侧同步：`design/portio-shell.html` 增两帧（E 亮：队列 + 设置；F 暗：转发 + 比较），面板内部数值与
  `ui/skins/ant.css` 逐项同值，出处行号登记在 `docs/ui/parity-alpha10.md`。

### Known limitations

- 命令库、书签、最近目录、已知主机这几个面板的搜索框与分组标题还有两处内距 10，没逐条对表。
- 文件抽屉七个动作仍在（本版只保证不溢出）；比较表列宽 132/92/52 按内容量出，不是令牌。
- 仍按 DPP §1 记 `pending-adopt`，稿侧基准只覆盖壳层 + 面板内部语法，不覆盖每个业务面板的完整内容。

### 验证方式

- `cargo test --workspace`、`scripts/test_*.py`、`scripts/check_changelog.py`
- e2e 295 条（含 §7.4 SP5 命中区 ≥32 与面板几何）
- 对稿：`docs/ui/parity-alpha10.md` 21 行「对象→稿/机选择器·行号→值」

## [1.3.0-Alpha9] - 2026-12-11

一版只做「界面语法」。Alpha1 到 Alpha8 每个版本往上加一块功能，界面就按相加的顺序拼：标签页用下划线、
顶栏动作和窗口钮同权、终端套一层圆角卡片、命令栏里三个芯片三种长相、文件抽屉七个动作挤在 360 里溢出。
这一版不加功能，只把这些收成一套层级：常驻只留一行顶栏、主色只给主操作与焦点、同一角色的控件同形。

### Changed

- 顶栏只剩一行 32。标签页改成 26 高、6 圆角的块，选中用底色 + 文字加深；原先贴窗口顶边的 2px 主色下划线删掉，
  它和顶栏 1px 分隔线撞成双重边框。
- 顶栏文字动作（文件 / 断开）降到 24 高、12.5 字号、4 圆角，不再占主色；断开保留红字但只作次要。
- 主色纪律：主色只出现在主操作按钮、焦点 pane 的 2px 内条、选中行的底色/文字；头像、状态点、普通动作一律不用主色。
- 终端 pane 去掉圆角与描边，分屏只留 1px 分隔线；焦点 pane 打 2px 主色内条，单 pane 同样成立；内距统一 8×10。
- 命令栏芯片统一为同一语法：26 高、6 圆角、1px 描边、图标 14、名 + 命令两段；hover 只换描边与文字色，不换底
  （换底等于「已选中」，会和真正的选中混在一起）。
- 面板骨架统一：头固定 40 + 分隔线、标题 14/600、列表行 36、底栏 44，动作一律靠右。
- 文件抽屉头部：段器 + 路径 + 七个动作收进 360 宽，图标钮 24、间距 4、路径最小 48；Alpha8 在 1180 宽下
  最后两个动作被窗口右缘裁掉。队列入口是这一排里唯一带状态（角标）的，命中区单独撑到 32×32，
  用负外边距把占位还回 24，DPP §7.4 SP5 的「命中区 ≥ 32」不再被缩钮挤掉。
- 按 DPP §7.6 在基础层清 UA 默认外观（`button` 的 2px outset 与 1px 6px 内距），不再逐类零散补。
- 门厅 520 宽，版本串落页脚右对齐，不再与「最近连接」列表混排。

### Known limitations

- 只做壳层与通用骨架；业务面板内部（传输队列行、转发表、目录比较表、设置各组）的间距仍是旧值，下一版继续。
- 本轮没有 Figma 定稿，按 DPP §1 记 `pending-adopt`：稿侧基准是 `design/portio-shell.html`（亮/暗四帧、1180×690），
  只覆盖壳层与通用骨架，不覆盖每个业务面板。
- 命令栏入口仍只在「更多」菜单里，没有上顶栏——两个入口同时给等于重复表达，留到与菜单项一起收敛。

### 验证方式

- `cargo test --workspace`、`scripts/test_*.py`、`scripts/check_changelog.py`
- e2e 295 条真链路（分屏、文件、命令栏、队列、掩码、别名、填值）
- 完整 RC 28 项

这一版同时补了两处门禁自身的问题（都不改产品行为）：截图脚本原先把应用起在默认桌面上，
会盖住你的窗口，现在统一走私有桌面；静默安装结束后 NSIS 会延时把应用拉起来，改由
`scripts/install_quiet.py` 装完盯一段时间收掉并复核无残留。截图清单改由「谁写图谁记账」，
队列这类含活进度的图不再在清单里留旧字节数（A31 的假红来源）。

## [1.3.0-Alpha8] - 2026-12-09

Alpha5 把分片从 32 KB 抬到 128 KB，那是按「一片一次往返」推出来的，没在真链路上量过。
这一版把它量了：手上没有可实测的远端（用户明确说没有机器，云主机也没有公网地址，见台账 DT-647），
于是用一层本机延迟垫片把 SSH 端口包成 30 / 50 / 100 ms，同一份二进制里换 128 KB 与 256 KB 各下 4 MB，
每格跑三次取较快。结果（同一份 exe）：100 ms 时 0.88 → 1.45 MB/s（+65%），50 ms 时 1.99 → 2.65 MB/s（+34%），
30 ms 那档在 0.83×～1.66× 之间跳（垫片每片另有 30–40 ms 固定开销，低 RTT 时占比最大），只能确认「不崩」。
据此把默认分片抬到 **256 KB**——它正好是 `russh-sftp` 单包上限
（262144 B 扣 9 B 头，一次 READ 最多 262135 B），再大也切不上去，只是白占缓冲。

同时把话说清：这不是终点。128 KB 在真链路上的天花板就是「一条 READ 在飞」——50 ms 下 256 KB 也只有
2.65 MB/s，5 MB/s 与 10 MB/s 两档限速照样打不满。要再往上只能让多条 READ 同时在飞（并发读前取），
不是继续加大分片。

### Added

- **本机延迟垫片 `scripts/latency_proxy.py`**：监听一个端口转发到 `127.0.0.1:2225`，
  `--rtt-ms`（两个方向各一半）或 `--delay-ms`（单方向）、`--jitter-ms` 可选，`--stats` 退出时落 JSON。
  按**字节排队到点才交付**，不是按片计价，垫片自己不引入带宽上限；`winmm.timeBeginPeriod(1)`
  把 Windows 的 15.6 ms 定时器粒度提到 1 ms（50 ms 目标实测 52.7 ms）。
- **运行时可变分片（只给 e2e）**：`crates/ssh/src/sftp.rs` 新增 `CHUNK_OVERRIDE` / `chunk_size()` /
  `set_chunk_size()`（0 恢复默认，其余夹在 32 KB..1 MB），下载与上传两处缓冲改走 `chunk_size()`；
  `crates/app/src/testhooks.rs` 出 `test_chunk_set` / `test_chunk_get` 两条命令；
  `ui/main.js` 的 `__portioAlpha3` 加 `chunkSet` / `chunkGet`。同一份 exe 里换档位，重编两次的构建噪声
  不会混进吞吐结果。界面上没有入口，传输也不读它做默认值。
- **e2e 新组 `G4-6`（8 条）**：三档 RTT × 两档分片 + 直连基线，每格三次取较快；断言「八格都完整落盘
  `4 MB`/格」「档位回读 = 设定值」「30 ms 不崩 ≥0.75×」「50 ms ≥1.25×」「100 ms ≥1.40×」
  「RTT 越高越慢（128 KB：30 ms ≥1.4× 100 ms）」「垫片没压带宽（直连 ≥3× 最慢一格）」「收尾恢复默认
  分片 = 256 KB」。数值同时落 `docs/split-bench.json` 供文档引用。
- **单测 `chunk_override_is_clamped_and_reversible`**：默认 = `CHUNK_SIZE`、256 KB 原样生效、
  1 KB 夹到 32 KB、4 MB 夹到 1 MB、0 恢复默认。

### Changed

- **`CHUNK_SIZE` 128 KB → 256 KB**（SFTP 与 SCP 共用同一个常量，两条通道停顿时机仍一致）。
  单测跟着改：`chunk_size_is_bigger_than_alpha4` 增加「不超过单包上限 262144 B」；
  `a_chunk_bigger_than_one_second_of_tokens_still_paces` 改成 200 KB/s 下过 4 片 256 KB，
  断言 4500–8000 ms（实测 6292 ms，原因见下）。

### Known limitations

- **垫片不是真远端**：每片另有约 30–40 ms 的固定开销，RTT 越低占比越大。30 ms 那档的 256 KB 实测在
  2.65–3.18 MB/s 之间（同一天、同一份 exe），比值 0.83–1.00——**这一档的分辨率不足以断言「更快」**，
  门槛因此只拦明显掉速（<0.75×）。真链路在 30 ms 下的实际收益仍待有远端时复测。
- **极慢档下大分片会多睡一截**：`Limits::consume` 是「先算等待睡一次、再由闸自己扣令牌」，分片超过
  「一秒的令牌」（即 `bps < 256 KB/s`）时第二段还要补睡，4 片 256 KB @200 KB/s 实测 6292 ms 而不是
  理想的 4120 ms（约慢 17%）。1 MB/s 以上分片只占 1/4 秒，没有这笔开销。
- **单条 READ 在飞**：绝对天花板仍是 `分片 / RTT`。100 ms 下 128 KB 实测 0.88 MB/s，与理论 0.94 基本吻合。
  要打满 5 / 10 MB/s 两档得做并发读前取，不在这一版。
- **暂停粒度变粗**：分片 256 KB 在 1 / 5 / 10 MB/s 三档下分别约 0.26 / 0.052 / 0.026 s 才停一次。

### 验证方式

- `cargo test -p portio-ssh --lib`：64 passed（含新分片用例）。
- `python scripts/alpha3_e2e.py --no-shots`：**295/295 通过**（新增 G4-6 八条）。
- `docs/split-bench.json`：本轮八格数值与比值（30 ms 1.22 / 50 ms 1.34 / 100 ms 1.65；30 ms 这一档在多次
  重跑里量到过 0.83～1.66，因此门槛只拦明显掉速）。

## [1.3.0-Alpha7] - 2026-12-09

Alpha3 的单条上限只活在当前这轮队列里：关掉应用再传同一份，档位回落到「跟随」。用户要的是
「这条文件我给过 1 MB/s，下次别再挤满带宽」——所以这一版把每条任务的上限写进队列偏好，
跨重启按**方向 + 站点 + 路径**对上同一条，改档即落盘、撤档就删键。

### Added

- **`portio.queue.pref.v1` 加 `caps` 字段**：`{conc, rate, caps}` 三字段并存，`caps` 形如
  `"up|127.0.0.1:22:user||/tmp/c1.bin|c1.bin|f|" → 1048576`。键用方向、站点（`host:port:user`）、
  上传基准目录、远端/本地路径、名字、文件/目录、下载目标拼成，**不含 sid 与 uid**——会话重连、应用重启、
  队列清空都还能对上同一条。
- **`qCapRemember(j, v)`**：改档先删旧键再按「最近用过」重插到末尾，表满 60 条时丢最早一条；
  设回 0（跟随）直接删键，不留空壳。
- **入队自动带回**：`qAdd` 在调用方没显式给 `cap` 时查这张表。队列行、比较面板一键传、拖拽、守护上传
  四条入口都走同一处，不必各自接参数。
- **测试口三个**：`__portioAlpha3.keyOf(uid)` / `remembered()` / `reread()`（后者只从 localStorage 重建内存表，
  用来模拟重启），e2e 靠它们断言落盘与读回。

### Fixed

- **回滚也要回滚记忆**：`qSetJobCap` 后端失败时原来只还原 `j.cap`，现在两处回滚都带
  `qCapRemember(j, was)`，否则界面上写着「跟随」、偏好里还留着 1 MB/s，下次入队又悄悄限速。
- **坏值不致死**：偏好里的 `caps` 逐条校验（必须是四档之一、键为字符串且 ≤ 400 字符、非 0），
  坏条目直接丢弃而不是整表作废；条数超 60 按 `Object.keys` 顺序截断。

### 验证方式

- **e2e 新增 G4-5 一组 6 条**（`scripts/alpha3_e2e.py`）：改档写进 `caps`、键含方向与路径而非 sid/uid、
  `reread` 后档位与条数原样回来、同一份重排自动带回 ≤1M、撤档后该键消失、塞 65 条假键重建后只剩 60 且
  首条是 `fake5`。起测先 `forget()` 清表，免得上一次跑留下的旧临时路径键混进来（首轮完整 RC 正是被它误判）。
  e2e 由 281 增至 **287/287**。

## [1.3.0-Alpha6] - 2026-12-09

Alpha3 给 SFTP 通道接上了两道闸，Alpha4 修了算式，Alpha5 抬了分片——但这条链一直只覆盖稳定通道。
真机上目标没装 `sftp-server` 时会落到 SCP 回退通道，那条路用的是裸 `channel.data()` 与 32 KB 缓冲，
**单条与会话限速全都失效**：队列上写着 1 MB/s，实际能跑满带宽。这一版把 SCP 的四个传输入口也接到同一对
`Limits`，两条通道的分片统一成 128 KB，闸的语义与停顿节奏才对得上。

### Changed

- **SCP 回退通道吃同一套令牌桶**：`crates/ssh/src/scp.rs` 的 `upload_from`（续传 `cat >>`）、
  `download_from`（续传 `tail -c +N`）、`scp_download`（`scp -f`）、`scp_upload`（`scp -t`）四个入口各加
  `limit: Option<&Limits<'_>>`，上传在 `channel.data()` 前、下载在 `write_all()` 前 `consume`。
  `crates/app/src/sessions.rs` 11 处调用照同一函数里 SFTP 分支的既有实参逐处镜像（拖出准备、同步、守护上传
  只受会话合计上限约束；编辑器读写临时文件本来就是 `None`）。
- **下载不再一口吞**：`scp_download` 原先用 `take_bytes(remaining)` 要把剩余量一次凑齐，现在按
  `remaining.min(CHUNK_SIZE)` 一片片取，每片过闸再落盘，1 MB 文件也是 8 次停顿而不是 1 次。
- **分片常量共用**：`sftp::CHUNK_SIZE` 改 `pub(crate)`，SCP 的收发缓冲直接用它，两条通道的分片一致。

### Added

- **单测两条**（61 → **63**）：`scp_chunk_uses_the_shared_chunk_size`（两条通道分片必须同值且 ≥ 64 KB）、
  `scp_shape_paces_four_megabytes_at_one_megabyte_per_second`（1 MB/s 下 4 MB 分 32 片过闸，断言 2.8–6.0 s）。
- **e2e 新增 SCP 组**（`scripts/alpha3_e2e.py`）：第二台假服务器只听 2227、不装 sftp 子系统，逼客户端落到
  `scp -f` / `scp -t`；6 条断言覆盖「家目录来自远端 `pwd`」「文件面板自报回退通道并写明原因」
  「会话合计闸压住 4 MB 上传」「字节原样落盘」「单条闸压住 4 MB 下载且字节一致」「全放开明显更快」。
  实测 1 MB/s 下上传 4.27 s / 下载 4.02 s，全放开 0.65 s；e2e 由 275 条增至 **281/281**。

### Fixed

- **测试台的 exec 命令是 bytes**：paramiko 服务端 `check_channel_exec_request` 递进来的 `command` 是
  `bytes`，直接进 `shlex.split` 会崩在 exec 线程里，客户端只看到通道空转。先 `decode` 再分片派发。
- **通道要等 accept 才算 active**：服务器侧抢在回调里 `sendall` 会撞 `Socket is closed`；而客户端
  `open_session()` 一成功就返回，accept 往往比 exec 请求先到。改成「回调登记、accept 之后按
  `accepted[id]` 认领，再让服务器线程把 SUCCESS 回执发出去」三件事排好序，裸 paramiko 客户端
  `pwd` / `ls -la` / `wc -c` / `scp -f` 四条全部拿到正确字节。

### Notes

- 分片仍定在 128 KB，没往 256 KB 走：本机回环测不出差别，等拿到 RTT 30–100 ms 的远端再量。
- SCP 通道的停顿粒度与 SFTP 一致（1 MB/s 下约 0.13 s 一片），队列面板的 0.1 s 采样看不出跳格。

## [1.3.0-Alpha5] - 2026-12-09

Alpha4 把两道闸的算式修对了，但天花板又冒出来一个：一片只带 32 KB，每片就是一次往返。本机回环 RTT 极低，
1 MB/s 能跑到 0.98 MB/s（那是闸在限）；真机远端点 RTT 30–100 ms 时，32 KB 一片的天然上限只有
0.32–1 MB/s，闸设得再高也打不满。这一版把分片抬到 128 KB，往返次数降到 1/4，令牌桶的语义一点没变。

### Changed

- **SFTP 分片 32 KB → 128 KB**：`crates/ssh/src/sftp.rs` 新增 `CHUNK_SIZE`，`download` 与 `upload` 两处
  `vec![0u8; 32 * 1024]` 都改用它。`russh-sftp` 会按服务器公告的 `max_read_len` 再切小，不需要自己探。
- **测试台改进测台**：`scripts/vdesktop.py`（新增）把被测应用放进 Win32 私有桌面——`CreateDesktopW` +
  直接 `CreateProcessW`（`subprocess.Popen` 的 `lpDesktop` 在这台机器上会被丢掉）；窗口不进用户屏幕、
  不抢焦点，CDP 与截图照旧。`scripts/alpha3_e2e.py`、`scripts/ux_smoke.py`、`scripts/rc.py` 的 popen
  注入点全部改走它，`PORTIO_E2E_DESKTOP=0` 可退回老口径。

### Added

- **单测两条**：`chunk_size_is_bigger_than_alpha4`（分片不得回到 32 KB、须是 32 KB 整数倍）、
  `a_chunk_bigger_than_one_second_of_tokens_still_paces`（256 KB/s 下过 4 片 128 KB 仍按令牌桶走，
  实测约 1 s）。`cargo test -p portio-ssh` 59 → **61 条**全过。

### Fixed

- **A33/A50 数不到私有桌面里的窗口**：`rc.py` 的 `top_windows` 只走 `EnumWindows`，它只看得见调用
  线程所在的桌面；被测应用搬进 `vdesktop` 之后进程起来了、窗口也画了，探针却数到 0，报「14s 内一个窗口
  标题都没拿到」。改成默认桌面 + `vdesktop.desktop_windows(pid)`（`EnumDesktopWindows`，按 pid→桌面的
  登记表找）两遍并起来，A33/A50 复跑 2/2 通过（窗口标题 `Portio`，撑过 14s 没退）。

### Notes

- 本机回环看不出加速——那时是闸在限速；这一版的收益在远端点（RTT 越大越明显）。
- 128 KB 一片让单片的停顿粒度变粗：1 / 5 / 10 MB/s 三档下分别约 0.13 / 0.026 / 0.013 s 一片，
  队列刷新按 0.1 s 采样，看不出跳格。
- SCP 通道仍不吃这两道闸、单条上限仍是内存态（既有口径，本版没改）。

## [1.3.0-Alpha4] - 2026-12-09

上一版末尾写着「两道闸串联，实际速度取更紧的那条」，实测不成立：会话合计 1 MB/s 与单条 1 MB/s 同时开，
4 MB 走了 12.5 s（只开单条时 5.7 s）——两道闸是逐片串行 `consume` 的，两个等待直接相加。另有一处更隐蔽的：
`RateGate` 在 sleep 前把桶清零，Windows 的 sleep 粒度约 15.6 ms，每次多睡的那截全被丢掉，1 MB/s 实测只跑出
0.33 MB/s。这一版把两件一起改：先各算一道闸「这次要等多久」、睡较大值、再各自扣令牌；桶改成记欠账，
多睡的部分下次按经过时间补回来。

### Added

- **`RateGate::delay_for(bytes)`**：只算不扣，返回「这次要过这道闸还得等多久」。有了它，两道闸才能先比再睡，
  而不是各自睡一遍。
- **`Limits::consume` 改成取更紧**：先 `session.delay_for` 与 `job.delay_for` 各算一次，`sleep(max)` 一次，
  睡完两道各 `consume` 一次——更松的那道此时已攒够，不会再睡第二遍；实际速度就是更紧那条，不是两者之和。
- **单测三条**：`two_gates_do_not_add_up`（两道各 64 KB/s 过 16 KB，≥200 ms 且 <400 ms，即不相加）、
  `one_mb_per_second_over_32kb_chunks_takes_about_four_seconds`（128×32 KB 过单道 1 MB/s，3.5–6 s，
  实测 4.01 s）、`two_mbps_gates_do_not_add_up_over_4mb`（两道都 1 MB/s 传 4 MB，实测 4.006 s）。
  `cargo test -p portio-ssh` 57 → **59 条**全过。
- **e2e 双闸对照**：G4-4 在「两条都按原字节落盘」之后补一段——会话 1 MB/s + 单条 1 MB/s 同开、同样 4 MB，
  断言不比只开单道慢（`双闸=4.02 s 参照=4.05 s`）；跑完把会话合计复位，免得后面「在跑改档」被会话闸拖住。
  整份 274 → **275 条**，275/275 exit 0。

### Fixed

- **两道闸相加**：会话与单条同时开时，原来一片要等「会话那道 + 单条那道」，掉到 0.33 MB/s；现在等较大值。
- **sleep 粒度吃速度**：桶不再在 sleep 前清零，改记欠账——多睡的部分下次按经过时间补回，
  1 MB/s 在 32 KB 分片下能跑到 0.98–0.99 MB/s，而不是 0.33 MB/s。

### Changed

- 队列脚注与发布说明的口径改成「两道都开时实际速度取更紧的那条」（上一版写反了）。
- `scripts/alpha3_e2e.py` 拉起应用时把 stdout/stderr 落到 `_app-e2e.log`，不再继承调用方的管道——rc.py
  用 `capture_output` 收输出，管道没人读，WebView2 一写就堵在 64 KB 上，同一份 exe 会从 4.05 s 变成 11.24 s。
- G4-4 的那条绝对耗时断言上限放到 12.5 s，并在 detail 里给出实际速率、最长停顿与采样次数；算式本身由
  `crates/ssh` 的单测钉死——这台机器的系统计时器会合并，同一天实测过 4.05 s 与 11.22 s 两个窗口。

### Notes

- SCP 通道仍不吃这两道闸（既有口径，本版没改）。
- 单条上限仍是内存态，关应用或断会话就没了。

## [1.3.0-Alpha3] - 2026-12-09

队列级限速从 Alpha3 就在，可它管的是「这台会话合计」：一条大文件把整条带宽吃掉时，旁边那条小文件
也跟着慢——想「让这一条慢一点、别的先走」没有入口。这一版给每条任务加了自己的令牌桶：排队时就先记下
这一条的上限（跟随 / ≤1 MB/s / ≤5 MB/s / ≤10 MB/s），开跑时随命令带给后端；正在跑的改档立即生效，
后端没接住（这条已经传完）就把界面上的值退回去。两道闸串联，实际速度取更紧的那条。

### Added

- **单条上限的令牌桶**：`crates/ssh/src/sftp.rs` 新增 `Limits<'a>{session, job}` 与 `consume()`——
  两道闸各过一次，实际速度取更紧的那条；`download`/`upload` 的 `limit` 参数由 `Option<&RateGate>`
  改成 `Option<&Limits<'_>>`，分片循环里的扣令牌位置不变。
- **按任务的闸表与命令**：`crates/app/src/sessions.rs` 的 `Registry` 加 `caps`；`cap_of()` 按 `qJobKey`
  建门（`RateGate::new(0)`，0 = 跟随），`CapLease` 在 Drop 时删表项（跑一天也不会攒死令牌）；
  新命令 `sftp_set_job_rate(job, bps)` 只改已存在的门、不补建，任务已结束返回 false。
- **四个传输命令都带 `bps`**：`sftp_download` / `sftp_upload` / `sftp_upload_dir` / `sftp_download_dir`
  签名加 `bps: Option<u64>`，体内建 `cap` + `CapLease`，逐文件/整目录共用同一个 `Limits`；
  拖出准备（`stage_remote_drag`）没有队列令牌，`job: None` 只受会话合计约束。
- **队列行内的上限按钮**：每行 `q-pct` 与状态之间多一颗 `≤1M / 跟随` 按钮（`min-width 44`、高 24），
  点开小菜单四项（跟随 / ≤1M / ≤5M / ≤10M，当前档带「当前」标记），点外或 Esc 关闭；档位沿用队列那四档，
  不另造数值。`q-sub` 与行高不变，弹窗仍 640 宽不横向溢出。
- **排队记档、开跑带下去**：`qAdd` 多一个 `cap` 字段（0 = 跟随），排队时只记值；`qRun` 把
  `bps: j.cap || 0` 随四条传输命令带给后端。
- **在跑改档即生效**：`qSetJobCap` 对 `run`（含「已开跑但暂停」）立刻调 `sftp_set_job_rate`，
  失败（门已收，这条已传完）就把显示值退回原档并弹提示，与行尾暂停的失败回退同一套风格。
- **真链路 e2e 10 条**：`alpha3_e2e.py` 新增 G4-4 组——四档与「跟随 / ≤N」文案、排队时记档、
  行内按钮显示并高亮、小菜单四项且标出当前档、单条 1 MB/s 真把 4 MB 拖到 ~4 s、
  同会话跟随那条明显更快（0.2 s 对 5.7 s）、两条都按原字节落盘、在跑改档立即生效（改档后剩余 0.5 s 收工）、
  改档后仍按原字节落盘。整份 264 → **274 条**，274/274 exit 0。
- **单测**：`limits_take_the_tighter_of_two_gates`——会话更紧、单条更紧、`job=None` 三段各用一对新闸
  （复用同一对会被上一段攒下的令牌量不出来），`cargo test -p portio-ssh` 56 条全过。

### Changed

- 队列脚注补一句口径：行内管这一条，上面那排是同一会话的合计，两道串联取更紧的那条。
- 证据图：`portio-light-queue.png` / `portio-dark-queue.png` 因行内多了按钮重拍，新增
  `portio-light-queue-cap.png` / `portio-dark-queue-cap.png`（行内 ≤1M + 小菜单同屏）；
  新增 `scripts/merge_queuecap_shots.py` 按盘上字节 upsert 四张，manifest 85 → **87**。
  其余 44 张被 e2e 顺带重拍的图按 `git checkout --` 回退。

### Notes

- SCP 通道（`scp_upload` / `scp_download`）不吃 `Limits`：稳定通道回落到 SCP 时，单条与会话限速都不生效，
  这是既有口径、本版没改（SCP 没有分片循环，只能在文件边界停）。
- 单条上限是内存态：关应用、断会话就没了，不入 `localStorage`（队列偏好只存并发与会话合计）。
- 「跟随」是 0，不是「按会话合计再除几份」：两条都跟随时仍可一起吃满会话合计。

## [1.3.0-Alpha2] - 2026-12-09

关于组从 Alpha4 起就只报三条：版本、装在哪、数据在哪。「设置存哪、换机器怎么带走」有了，可出问题时
最要看的两样东西一直没在界面上：日志写在哪、上次什么时候去查过更新。这一版把这两行补进关于组：
日志给出真路径并带一个「打开日志目录」（真的在资源管理器里选中那个文件，不是只开个目录），
检查更新给出上次检查的本机时间并带「立即检查」当场跑一次、就地刷新——两者都是现取的值，
不是写死的文案。关于组因此从 4 行变 6 行。

### Added

- **运行日志一行**：关于组「数据目录」下面新增「运行日志」，显示后端 `log_file()` 给的
  `<数据目录同级>\logs\portio.log` 真路径（`AppInfo.logPath`，一行高 22、超长省略但 title 给全），
  下面挂「打开日志目录」按钮（≥24 高），点击调 `diag_reveal`，Windows 上走 `explorer.exe` 选中该文件、
  macOS 走 `open -R`、Linux 走 `xdg-open`；日志还没落盘时后端先补一个空文件再打开，失败才弹提示。
- **检查更新一行**：新增「检查更新」，显示上次检查的本机时间（`localStorage["portio.update.lastAttempt"]`
  转 `YYYY-MM-DD HH:MM（本机时间）`，没有记录就说「还没查过」，不是假装查过），下面挂「立即检查」
  按钮，点后当场跑一次更新检查并把时间就刷新；`updCheck` 收尾也刷这一行，用户在「更新」组里查完
  回到关于组看到的是同一次结果。
- **真链路 e2e**：`about` 组新增 4 条（运行日志这行指到 `…\logs\portio.log` / 日志文件此刻真在盘上 /
  上次检查无记录显示「还没查过」、有记录按 `YYYY-MM-DD HH:MM（本机时间）` 显示 / 截图后**真点**
  「打开日志目录」不弹错误提示且日志仍在盘上），`setnav` 与「六行齐」断言同步改成 6 行、
  3 条路径、4 个 about-btn（按钮数由 3 改 4 是因为多了「立即检查」与「打开日志目录」两个）。
- **关于图重记**：关于组多两行，`portio-dark-about.png` / `portio-light-about.png` 必然重拍，
  新增 `scripts/merge_about2_shots.py` 按盘上字节 upsert 这两张并把 `version` 写到 `1.3.0-Alpha2`；
  其余 42 张被 e2e 顺带重拍的图按 `git checkout --` 回退，不留假改动。

### Changed

- 关于组由 4 行变 6 行（版本 / 安装位置 / 数据目录 / 运行日志 / 检查更新 / 设置迁移），弹窗宽度不变、
  仍不横向溢出；`setnav` 的分组行数断言从 `about: 4` 改 `about: 6`，改一处要同时改三处断言，
  否则整组红（已记台账 DT-541）。
- 整份 e2e 从 260 条涨到 **264 条**（首跑 263/264，唯一红是旧断言写死 about-btn 为 3，实为 4，改正后 264/264 exit 0）。

### Notes

- 后端未改：`diag.rs` 的 `log_dir`/`log_file`/`diag_reveal`/`diag_info` 早就齐了，`app_info` 也已经在回
  `logPath`，这一版只是接上界面。
- 「上次检查时间」只存本机 `localStorage`：换机器、清设置就丢（跟随设置迁移走的是白名单里的键，
  这一项不在白名单内，属于产品口径、不是缺陷）。

## [1.3.0-Alpha1] - 2026-12-09

Alpha10 把「同机提示」那处替用户做主拿掉了，可同一张表里还有第二处：站点别名记满 40 条时，第 41 条进来
最早那条无声退场——Alpha5 起一个站点能挂多种写法，别名表因此越来越容易满，满的时候仍然没人被问过。
这一版把别名表也改成先挑后记：满 40 条再记新写法，先弹候选面板（按加入先后列出、首条标「最早」），
点谁谁退场、新写法随即记上，点「先不记」条数与存储一字不动；列表里最早那条同样标出「最早」，
计数文案改成「已满 40 条，再记新写法会先让你挑挤掉哪一条」。1.3 开版的第一件，把「替你做主」清干净。

### Added

- **代号满了先挑谁退场**：站点别名记满 40 条后再记新写法，不再静默挤掉最早加的那条，而是弹出「站点别名
  已满 40 条」面板：正文写清要记哪几条写法、记到哪个站点键，下面是 40 条候选（按加入先后，第一条带
  「最早」徽标），点任意一条它退场、新写法随即记上；点「先不记」或点面板外就原样关闭，条数、存储一字不变。
  一次想记两条但只空出一个位时，面板会再开一次，接着挑下一条。
- **列表标出最早**：满 40 条时最早加的那条芯片加「最早」徽标（`--warning`、11px，与同机提示同一套）；
  撤掉别的条之后徽标仍跟着最早那条走；计数文案改成「已满 40 条，再记新写法会先让你挑挤掉哪一条」。
- **真链路 e2e**：新增 `aliasfull` 5 条（满 40 时计数说「已满」且说会先让人挑、最早那条标「最早」 /
  满后再加一条不落盘先弹面板、40 条全列出、只有首条标最早、写清两个键 / 挑第 5 条退场后新写法记上、
  最早那条原位没动、面板关掉且仍满 40 / 点「先不记」条数与存储一字未变 / 只剩 39 条时照常加、不再弹面板），
  整份 **255 → 260**。
- **证据图**：`portio-light-aliasfull.png`（浅色设置 · 站点：满 40 条，首条标「最早」）、
  `portio-light-aliascount.png`（同一状态下滚到列表下方：计数换成提醒色）、
  `portio-light-aliaspick.png`（候选面板浮在设置之上：40 条可选、首条标最早、底部「先不记」）。

### Changed

- `ui/main.js`：`aliasAdd` 拆成「先算还放不放得下」与「真写」两段——新增 `aliasPutOrPick`（放得下就写，
  放不下开面板）、`aliasPut`（原 `aliasAdd` 的写法表变更）、`aliasPickOpen / aliasPickClose / aliasPickChoose`
  与 `aliasOrder()`（40 条按加入先后）；`aliasPaint` 满 40 时给最早那条挂 `.twin-off-old`「最早」；
  `aliasCountPaint` 文案改成「会先让你挑挤掉哪一条」；测试口补
  `alias.pickOpen / pickCancel / pickChoose / pickShown / oldest / dist`。
- `ui/index.html`：新增 `#aliaspick` 模态（`#aliaspick-why` / `#aliaspick-list` / `#aliaspick-cancel`）；
  别名说明补「记满 40 条时会先让你挑挤掉哪一条」。
- `ui/skins/ant.css`：`#aliaspick { z-index: 70 }`（候选面板要在设置面板之上，与 `#twinpick` 同一处理），
  候选行直接复用 `.twin-pick-list / .twin-pick-row`。
- `scripts/alpha3_e2e.py`：新增 `aliasfull` 组 5 条 + 三张截图；`scripts/rc.py` 的 A14 分组表补 `aliasfull`
  与描述。
- `scripts/merge_aliasfull_shots.py`：把上面三张新图按文件名 upsert 进 `docs/shots/manifest.json`（其余条目
  按盘上字节重记，82 → 85 条）。
- 版本进位：`1.2.10-Alpha10` → **`1.3.0-Alpha1`**（`version.py next` 算出的下一版，补丁位到 10 该向高位进位）。

### Fixed

- 别名表满 40 条后的新增从「静默挤掉最早加的那条」改成「先弹候选让人挑」，与同机提示同一口径。

## [1.2.10-Alpha10] - 2026-12-09

Alpha7 把「这是两台，别再提示」记成一表，Alpha9 让每一对能单独撤、并把 40 对上限写到界面上。可上限一到就
还是它说了算：第 41 对进来，最早那对无声退场，用户既没被问、也不知道被挤掉的是谁。这一版把最后一处「替用户
做主」拿掉——满了先弹候选，40 对按加入先后排好、第一条标「最早」，点谁谁退场；点「先不记」就原样不动。
顺带把 Alpha5 留下的别名表也补上顶层计数：几个站点、几条写法、满了会挤掉谁，一眼可见。

### Added

- **满了先挑谁退场**：同机提示记满 40 对后再点「不是同一台」，不再静默挤掉最早的一条，而是弹出「同机提示已满
  40 对」面板：正文写清要记哪两个键，下面是 40 条候选（按加入先后，第一条带「最早」徽标），点任意一条它退场、
  新的一对随即记上；点「先不记」或点面板外就原样关闭，条数、存储一字不变。
- **列表标出最早**：设置 · 站点里满 40 对时第一条芯片加「最早」徽标（`--warning`、11px），撤掉别的条之后徽标
  仍跟着最早的那条走；计数文案改成「已满，再记一对会先让你挑挤掉哪一条」。
- **别名顶层计数**：站点别名列表下方常驻「已记 N 个站点、M 条写法 / 上限 40 条」，满 40 条改写成提醒色并说明
  「再记新写法会挤掉最早加的那条」；每个站点名后面挂「· N 条」，一拖多的站点一眼看出挂了几种写法。
- **真链路 e2e**：新增 `twinfull` 4 条（满 40 时第一条标「最早」且计数说明会先让人挑 / 满后再记一对弹面板、
  40 条全列出、只有第一条标最早、写清两个键 / 挑第 4 条退场后新对记上、最早那条原位没动、仍是满 40 / 点
  「先不记」条数与存储一字未变）与别名计数 2 条（空表也报 0 / 加两条写法后计数与「· N 条」跟着走），
  整份 **249 → 255**。
- **证据图**：`portio-light-twinfull.png`（浅色设置 · 站点：满 40 对，第一条标「最早」，计数换成提醒色）、
  `portio-light-twinpick.png`（同一状态下的候选面板：40 条可选、第一条标最早、底部「先不记」）。

### Changed

- `ui/main.js`：新增 `twinOffPickOpen / twinOffPickClose / twinOffPickChoose` 与 `twinPick` 上下文；`twinIgnore`
  在「要记的对不在表里且已满 40」时分流到面板（不再落盘）；`renderTwinOff` 用 `forEach` 带下标、满时首条加
  `twin-off-old`；新增 `aliasCountPaint()`，`aliasPaint` 每个站点加 `.alias-n`；测试口补
  `twin.offPickOpen / offPickCancel / offPickChoose / offPickShown / offOld` 与 `alias.count / countFull / nums`。
- `ui/index.html`：别名列表下加 `#alias-count`；新增 `#twinpick` 模态（`#twinpick-why` / `#twinpick-list` /
  `#twinpick-cancel`）；同机提示说明补「记满 40 对时会先让你挑挤掉哪一条」。
- `ui/skins/ant.css`：新增 `.twin-off-old`（11px 提醒色）、`.twin-pick-list`（纵向、最高 300 可滚）、
  `.twin-pick-row`（整行可点、26 高、悬停 `--fill-2`、键盘焦点描边）、`.alias-count(.full)`、`.alias-n`；
  `#twinpick` 抬到 `z-index: 70`（设置面板本身是 60，候选面板多半在设置开着时弹出，不能压在底下）。
- `scripts/merge_twinfull_shots.py`（新）：把三张新图按文件名 upsert 进 `docs/shots/manifest.json`，manifest 79 → 82。
- `scripts/rc.py`：A14 的 e2e 分组表加 `twinfull`，描述补「同机提示满 40 挑一条退场、站点别名与顶层计数」。

### Known limitations

- 候选面板只在「满 40 后再记一对」时出现；日常整理列表仍靠芯片后面的 ×，想批量清空还是「全部恢复提示」。
- 满 40 条的淘汰口径只作用于同机忽略表；别名表满 40 条时仍是「挤掉最早加的」，只在计数行上告知，不给候选。
- 「最早」按加入先后算（重复记同一对会移到末尾），不是按首次写入时间。
- 面板不记忆「上次选了哪条」；同一个站点对再记一次，仍要重新挑一遍。

## [1.2.10-Alpha9] - 2026-12-09

Alpha7 给了「这是两台，别再提示」，可撤销只有「全部恢复提示」一条路：记了十几对、只想撤掉其中一对，
得把全部清掉再一条条重记；40 对的上限也一直是隐性行为——记到第 41 对时最早那对无声消失，界面上看不出
发生过什么。这一版把这两件事都摆到明面上：每一对后面一个 ×，下面一行写清「已记 n / 40 对」，满了明说会挤掉谁。

### Added

- **单对撤销**：设置 · 站点「同机提示」里每一枚 `a ↔ b` 芯片后加一个 18×18 的 ×（标题与 aria 都写明「恢复
  这两个写法之间的同机提示」）；点它只删这一对，别的忽略项照旧，撤完这对按新表重扫、提示重新出现。
- **上限显式化**：芯片下面常驻一行「已记 n / 40 对」；满 40 对时改写成「已记 40 / 40 对：已满，再记一对会
  挤掉最早的一条」，并换成 `--warning` 提醒色，不再让人靠猜。
- **真链路 e2e**：新增 `twinone` 5 条（空态也给上限口径 / 记两对各带 ×、计数 2 / 40 / 点一对的 × 只撤这一对
  且计数回 1 / 40 / 记满 40 对明说已满并换色 / 满后撤一对不再满、全部恢复回 0 / 40），整份 **244 → 249**。
- **证据图**：`portio-light-twinone.png`（浅色设置 · 站点：两对芯片各带 ×，下面「已记 2 / 40 对」）。

### Changed

- `ui/main.js`：新增 `twinOffRemove(a,b)`；`renderTwinOff` 的芯片改成「键 + ×」两段，并渲染 `#twin-off-count`
  （满时加 `full`）；测试口补 `twin.offRemove / offMax / offCount / offFull`，`offShown` 补 `dels / count / full`
  且 `chips` 只取键文本（不再把 × 拼进去）。
- `ui/index.html`：同机提示行加 `#twin-off-count`，说明补一句「要撤掉其中一对，点这一对后面的 ×」。
- `ui/skins/ant.css`：`.twin-off-chip` 改 flex（键可省略、× 不缩），新增 `.twin-off-k` / `.twin-off-del` /
  `.twin-off-count`（满时 `--warning`）。
- `scripts/merge_twinone_shots.py`（新）：把 `portio-light-twinone.png` 按文件名 upsert 进
  `docs/shots/manifest.json`，manifest 78 → 79。
- `scripts/rc.py`：A14 的 e2e 分组表加 `twinone`，描述补「同机提示单对撤销与上限显式」。

### Known limitations

- 满 40 对后新增仍然是「挤掉最早的一条」，界面上只告知、不让人选淘汰哪一条；要保住某一对得先把别的撤掉。
- 撤销只作用于这一对「写法」，别名表与值桶不动；撤完如果两个写法本来就是同一台，提示会如常回来。
- 计数按本地偏好里的实际条数算；导入别人的设置后计数跟着变，但不会自动去重跨机器留下的同一对写法。

## [1.2.10-Alpha8] - 2026-12-09

`site:` 从 Alpha6 起只有一条：`site:a site:b` 里第二个被当成普通文字，搜出来自然是一条都没有；想按分组收窄
也只能靠记住分组 id，或者干脆滚列表。查跨两台同一套服务、或「重启这一类里只看 web 组」这种日常问法，搜一次
得来回改两次查询。这一版把 `site:` 放开成多个（站内是「或」），并补一个 `group:`。

### Added

- **多个 `site:`**：`site:web-01 site:web-02` 与 `site:web-01,web-02` 等价，站点之间是「或」——命中任意一台
  配的分组都收；每段都先过别名表，`site:web-01` 与它的别名写法算同一台，同一个站点写两遍只算一次。
- **`group:分组`**：按分组名收窄（子串、大小写不敏感，中英文冒号都收，`分组:` 同样认），不用记分组 id；
  与 `site:` 是「与」——先按站点收，再按分组收，最后才是文字子串。
- **标题写清范围**：单个站点仍是 `站点 web-02 · 全库浏览`（旧口径没变）；多个写 `站点 web-01、web-02 · 全库浏览`；
  带分组时在站点段后接 ` · 分组 重启类`。
- **空态分场景说话**：多个站点搜空提示「去掉一个 site: 或少一个 group:」；只给 `group:` 搜空提示
  「换个 group: 分组名」；单个站点那句保持原话。
- **真链路 e2e**：`libmulti` 4 条（解析：多 site: / 逗号写法 / group: 与文字各归位；两个站点一起搜；站点与分组
  是「与」；只给 group: 也能收窄），整份 **240 → 244**。

### Changed

- `ui/main.js`：`libQueryParse` 返回 `{sites,group,text}`（不再返回单个 `site`）；`libSearchMatches` 按
  「或」筛站点、按子串筛分组，返回 `{rows,total,sites,group,text}`；`renderLib` 的标题 / 空态按范围改写；
  测试口补 `cmdbar.parse(q)`。
- `ui/index.html`：搜索框占位改「（site:a site:b · group:分组）」，`maxlength` 40 → 60（两个站点加分组名放得下）。

- `scripts/merge_libmulti_shots.py`（新）：把 `portio-light-libmulti.png` 按文件名 upsert 进
  `docs/shots/manifest.json`，顺带按盘上字节重记全表，manifest 77 → 78。

### Known limitations

- 站点之间只有「或」，没有「与」：`site:a site:b` 永远不可能是同一台，跨站点求交集没有意义，故意不提供。
- `group:` 只按分组名匹配，不吃分组 id；同名分组（两个站点各有一个「重启类」）会一起收进来，要分开就再加 `site:`。
- 三段条件仍共用同一个 40 条展示上限：范围放得越宽，尾巴越可能写「还有 N 条没列出来」。

## [1.2.10-Alpha7] - 2026-12-09

「同机 · 另一个键」从 Alpha2 起就是一条只能接受的路：指纹一样就提示，点一下并桶，永远没有「不，这是两台」
的说法。同镜像的机器、从同一块盘克隆出来的两台、同一个容器镜像起的两个环境，指纹天然一样——每连一次就多一句
提示，忽略不掉，要么忍着要么把本不该合并的两个桶并掉。这一版给一句话：不是同一台，别再提示。

### Added

- **运行面板的「×」**：同机提示旁边多一枚 16 宽的小按钮，标题写清后果（「以后 X 与 Y 之间不再提示」）；
  点一下只记一对忽略，不动别名表、不搬值桶。
- **成对记录**：忽略按「两个站点键」成对存进 `portio.twin.off.v1`（两份写法都先过别名表归一，存的空格分隔
  一对），最多 40 对；同一对是对称的，另一台会话身上的提示会一起退场。
- **设置 · 站点里的可见入口**：新增「同机提示」一行，列出被忽略的每一对（`a ↔ b` 芯片，22 高），
  下面一个「全部恢复提示」；恢复后按新表重扫，提示重新出现。
- **随设置导出导入走**：`portio.twin.off.v1` 进白名单，换机搬偏好时忽略项也一起搬。
- **真链路 e2e**：新增 `twinoff` 6 条（先确认这场景真会提示 / 行尾有「×」且说清后果 / 点一下只记一对
  且别名与值桶都没动 / 重扫不再冒出来且别的对照不受影响 / 设置里看得见 / 全部恢复后提示回来），
  整份 **234 → 240**；`setnav` 的站点组行数 1 → 2 跟着改。

### Changed

- `ui/main.js`：新增 `TWIN_OFF_KEY` / `twinOffKey` / `twinOffRead` / `twinOffWrite` / `twinOffHas` /
  `twinOffAdd` / `twinOffClear` / `twinOffList` / `renderTwinOff` / `twinIgnore`；`siteTwin` 过滤已忽略的
  那一对；运行面板行尾加 `.run-tag-off`；测试口补 `twin.offList/offHas/offAdd/offClear/ignore/offShown/offBtns`。
- `ui/index.html`：站点组新增「同机提示」行（`#twin-off-list` / `#twin-off-clear`）。
- `ui/skins/ant.css`：新增 `.run-tag-off`（16×16、悬停 `--fill-2`）与 `.twin-off-list` / `.twin-off-chip`（22 高芯片）。
- `scripts/merge_twinoff_shots.py`（新）：把 `portio-light-twinoff.png` 按文件名 upsert 进
  `docs/shots/manifest.json`，顺带按盘上字节重记全表，manifest 76 → 77。

### Known limitations

- 忽略按站点键成对记忆，不跟指纹绑定：换了主机指纹、或把两个键用别名并成一个，这条记录就自然失效（并成一个后
  也不再需要提示）。
- 40 对封顶，最早的先被挤掉；没有「按指纹清空」之外的批量管理。
- 只影响「同机」提示，不影响命令行「发到哪几台」里正常的多选。

## [1.2.10-Alpha6] - 2026-12-09

全库搜索从 Alpha9 起就能搜名字 / 命令 / 分组 / 站点，但只有一条含子串的路：想「只看 web-01 那台配的命令」得记住
分组名，想在几十条里挑一条只能往下滚；命中超过 40 条时又被悄悄截断，计数还写「40 条」，看着像库里就这么多。
这一版补上 `site:` 前缀与截断说明。

### Added

- **`site:站点` 检索词**：查询里任意位置写 `site:web-01`（中英文冒号都收，大小写不敏感），先按站点分组过滤、
  再按剩下的文字搜；单独一个 `site:x` 就是「这台配的都有哪些」。站点写成别名也认——`site:` 里的写法会先过
  别名表解析，和列表里那个站点是同一台就命中。
- **截断不再静默**：命中超过 40 条时计数写 `40/50 条 · 已截断`，列表尾巴补一行「还有 10 条没列出来：再加一个词，
  或加 site:站点 缩小范围」，计数那格悬停也有同一句。
- **Alpha16 真链路门禁**：`libsearch` 组补 4 条（site 过滤只留这台 / site 与文字同时用 / site 认别名写法 /
  超 40 条写明截断与总数），整份 **230 → 234** 条。

### Changed

- `ui/main.js`：新增 `libQueryParse` / `libSiteSame`；`libSearchMatches` 返回 `{rows,total,site,text}`，
  截断只截展示、总数照数；`renderLib` 的标题 / 计数 / 空态 / 尾巴按站点与截断分开写。
- `ui/index.html`：搜索框占位补「（site:站点）」。
- `ui/skins/ant.css`：新增 `.lib-cmd-list .lib-more`（30 高、虚线上边、单行省略，360 宽不顶破）。
- `scripts/merge_libsite_shots.py`（新）：把 `portio-light-libsearch.png` / `portio-light-libsite.png` 按文件名
  upsert 进 `docs/shots/manifest.json`，顺带按盘上字节重记全表，manifest 75 → 76。

### Known limitations

- `site:` 一次只认一个站点，写两个只有第一个生效；`site:` 后面接空格会被当成空站点（等于没写这个条件）。
- 站点过滤按分组标签走，没标站点的「通用」分组一律筛掉——即使那条命令其实也是给这台用的。
- 40 条上限没改（命令库本身 120 条），超过就只列前 40，顺序仍是库里的存储顺序，不是相关度。

## [1.2.10-Alpha5] - 2026-12-09

别名表一直是「写法 → 站点」但只当一对一顺链用：一台机器先按主机名连、再按 IP 连、再按跳板别名连，就得加
A→B、B→C 两条，链一长既难读又 4 跳封顶。这一版把语义改成**一个站点键挂多个写法**：加完即拍平，盘上只有一层，
界面按站点分组显示。

### Added

- **一拖多**：写法的输入框一次可填多个（逗号、顿号、分号、空白都算分隔），全部挂到同一个站点键；桌面上加了
  三条记录的提示报「N 种写法都指到…（跳过 M 条）」。
- **按站点分组的别名列表**：一个站点一行（`.alias-group`），行首是站点键、行里是它的几种写法芯片；海量写法
  不再一行一条地铺。
- **加完即拍平**：`alpha→beta`、`beta→站点` 加完写成 `alpha→站点`、`beta→站点`，不再留多层链；老版本存下的
  `A→B→C` 在**重读时**就地拍平并写回盘，用户不用重新加。
- **Alpha15 真链路门禁**：`sitalias` 组补 5 条（一次加三个写法 / 后加站点把前一层拍平 / 旧链式表重读即拍平 /
  面板按站点一组且输入框一次加两个 / 多写法里环的那条跳过其余照加），整份 **225 → 230** 条。

### Changed

- `ui/main.js`：`aliasRead` 重读拍平并回写；`aliasGroups` / `aliasFlatten` / `aliasTokens`；`aliasAdd` 收多个写法、
  返回 `added` / `skipped`；`aliasPaint` 按站点分组渲染；测试口补 `alias.groups()`。
- `ui/index.html`：写法输入框占位改「可多个」，说明改成「一个站点键可以挂多种写法」。
- `ui/skins/ant.css`：新增 `.alias-group` / `.alias-site`（一行一站点、芯片换行、360 宽内不横向溢出）。
- `scripts/alpha3_e2e.py`：`sitalias` 组补 5 条，成环用例先重置成单条别名再验。
- `scripts/merge_alias5_shots.py`：把三张证据图（浅色 / 深色设置里的分组别名表、深色命令库的站点分组）
  按文件名 upsert 进 `docs/shots/manifest.json`，版本标记跟进 1.2.10-Alpha5（74 → 75 条）。

### Known limitations

- 一次加的多个写法里只要有一条真加上，整次就算成功，被跳过的只在提示里报数，不逐条说明为什么跳过。
- 拍平是「指向旧站点键的写法一起改指新根」，不重写用户已经按旧键存下的桶内容；桶只在加别名那一次搬迁。
- 一个站点键挂多少写法只受 40 条总上限约束，没有单站点上限；40 条满后仍按最早写入淘汰。

## [1.2.10-Alpha4] - 2026-12-08

Alpha3 把设置分成了五组，可「这东西到底是哪一版、装在哪、数据在哪、换台机器怎么带走」这几件事仍散在菜单和
日志里：想核版本得看门厅那串字，想找数据目录得翻日志面板，想搬设置只能整机重配。这一版加第六组「关于」，
把这四件事收进同一页，并给设置补上可核验的导出 / 导入。

### Added

- **设置第六组「关于」**：版本（与门厅、安装包同源，取包信息里的那份）、安装位置（当前 exe 现取）、数据目录
  （当前进程实际在用的那个），两条路径都只占一行、末尾省略、悬停看全，旁边各给一个「打开所在文件夹 / 打开数据目录」。
- **设置导出 / 导入**：导出写一份 JSON（`{app,kind,v,version,exportedAt,pref}`），导入按**白名单**只认
  `portio.settings.v1`、`portio.setsec.v1`、`portio.sitalias.v1`、`portio.termScheme`、`portio.mask.v1`、
  `portio.queue.pref.v1`、`portio.lib.here.v1` 与更新通道 / 周期 / 跳过 / 静音四个键；白名单外的键、非字符串值、
  别的 JSON 一律跳过并在状态行报数，不半懂不懂地灌一半。明确不带密码（在后端凭据库）、已知主机、命令库正文、
  历史 / 书签 / 草稿、上次填过的占位值。
- **Alpha14 真链路门禁**：`alpha3_e2e.py` 新增 `about` 组 9 条（版本与门厅同源 / 两个路径都是现取真路径 /
  四行齐与路径 22、按钮 24 起 / 拉长路径不撑宽 600 / 快照键全在白名单且不含历史命令库凭据 / 快照不带历史与凭据 /
  往返后外观回到导出时那份 / 白名单外的键一个字不写 / 不是设置文件整份拒绝），整份 **216 → 225** 条。

### Changed

- `crates/app/src/diag.rs`：新增 `app_info`（版本 / exe / 数据目录 / 配置目录 / 日志路径）、`pref_pick`、
  `pref_save`（1 MiB 上限、默认名带版本、扩展名锁 `.json`）；`crates/app/src/lib.rs` 注册三个命令。
- `ui/index.html`：左栏加第六项「关于」，右侧四行（版本 / 安装位置 / 数据目录 / 设置迁移），行内沿用
  `.setting-row` 与既有按钮尺寸；末尾说明改成「换机器用『关于 · 导出设置』带走」。
- `ui/main.js`：新增 `PREF_KEYS` 白名单、`prefSnapshot` / `prefApply` / `prefExport` / `prefImport` 与
  `aboutPaint`（版本、安装位、数据目录现取，安装版 / 开发构建按 exe 路径判）；切到「关于」或打开设置时补一次
  现取；测试口加 `about.{info,paint,snap,apply,keys,note,shown}`。
- `ui/skins/ant.css`：新增 `.about-row` / `.about-box`（宽 360，与别名表同口径）/ `.about-path`（22 高、等宽字、
  单行省略）/ `.about-btn`（24）/ `.about-btns`；颜色全走既有令牌。
- `scripts/rc.py` A14 **两处**同步加组名 `about`；`scripts/merge_about_shots.py`（新增）把两张「关于」证据图
  upsert 进 `docs/shots/manifest.json`（72 → 74 条）。

### Known limitations

- 迁移只覆盖偏好这一层：凭据、已知主机、命令库正文、历史与上次填过的值都不随文件走（理由见上）。
- 导入是同键覆盖、不是逐项合并：文件里没有的键保留本机现值，文件里有的键整值替换（不是深合并 JSON 内部）。
- 「关于」里的路径在打开面板那一刻取一次：装完覆盖安装后不重启，显示的仍是当前进程的 exe，不追着磁盘变。

## [1.2.10-Alpha3] - 2026-12-08

Alpha2 让指纹认得出「同一台机器的另一种写法」，可它只在**连上的那一刻**扫一次：之后加了别名、删了别名、
又信任了一台新主机，已经开着的会话都不回头，提示要么一直挂着旧结论，要么干脆没有。另一边，设置面板是
十行平铺一页，再来几项功能就只能往下堆，越堆越找不到。这一版就两件事：设置改成左栏分组，同机提示改成
「证据一变就重扫」。

### Added

- **设置左栏分组导航**：五组——外观（主题 / 界面字号 / 界面密度 / 强调色）、终端（终端字号 / 终端配色与
  `.xcs` 导入导出）、传输（断点续传）、站点（站点别名）、更新（软件更新与通道）；一次只露一组，左栏
  每项 32 高、整行可点（DPP 可点行 ≥32 的下限），选中态用 `colorPrimaryBg` + `colorPrimaryText`。
- **记着上次停在哪**：分组写在本机 `portio.setsec.v1`，下次打开设置还停在那一组，不用每次从「外观」翻起。
- **同机提示重扫**：`twinRescan()` 丢掉 30 秒缓存、按当前 `known_hosts` 重算每个活会话的对照键，结论有变化
  才重画。挂到四个「证据刚变过」的时刻：打开命令面板、加站点别名、删站点别名、信任新主机 / 忘记某台主机。
- **Alpha13 真链路门禁**：`alpha3_e2e.py` 新增 `setnav` 组 8 条（五组齐 / 只露一组 / 原行没丢 / 切组不留空白 /
  分组里的别名表照常加删 / 上次分组记得 / 弹窗 600 与左栏 132 的实测 / 内容不横向溢出）、`twinrescan` 组 5 条
  （起点有提示 / 加别名当场消失 / 删别名自己回来 / 面板重开补回来 / 再扫一遍幂等），整份 **203 → 216** 条。

### Changed

- `ui/index.html`：设置面板由十行平铺改成 `.set-nav` + `.set-panes` 两栏结构；每行原来的 id、控件与顺序一字未动，
  只按组归位，取值与存盘逻辑照旧。
- `ui/main.js`：新增 `SET_SECS` / `setSecGo`（切组 + 记忆）与 `twinRescan`；`openSettings` 先落分组再显示；
  `aliasAdd` / `aliasDel` / 信任新主机 / 忘记主机四处挂上重扫；测试口加 `setnav.{secs,cur,pick,shown,saved}` 与
  `twin.rescan`。
- `ui/skins/ant.css`：新增 `.modal-set`（600）/ `.set-body`（132 + 1fr，结构层）/ `.set-nav` / `.set-nav-item` /
  `.set-panes` / `.set-note`；颜色全走既有令牌，暗色由 darkAlgorithm 那套值接管，不新增字号与圆角。
- `scripts/rc.py` A14 **两处**同步加组名（计划表描述 + `ui_group` 名单里的 `setnav` / `twinrescan`）。
- `scripts/merge_setnav_shots.py`（新增）：两张设置证据图 upsert 进 `docs/shots/manifest.json`（70 → 72 条），
  同轮重拍的老图按盘上字节重记，版本串写 `1.2.10-Alpha3`。

### Known limitations

- 分组只换「看得见哪几行」，不动存储：设置仍是一份 `portio.settings.v1`，分组名另记 `portio.setsec.v1`。
- 重扫只认**活会话**：会话关掉之后再改别名，等下次连上时的那一次扫描才算数。
- 两级之外没有第三级：分组里再长（比如别名表上千条）仍靠右侧单栏滚动，不做组内二级页。

## [1.2.10-Alpha2] - 2026-12-08

Alpha1 让多台下发各记各的站点桶，可「站点」这件事仍然认写法：同一台机器先用主机名连过、又拿 IP 连一次，
就是两个键、两个桶，值看着像丢了。别名表能修，但得用户自己先发现自己在两种写法之间来回。
这一版不再靠写法猜——用 known_hosts 里的指纹认「同一台机器」，认出来只提示，不替你改键。

### Added

- **同机提示：指纹当证据，不靠写法猜**：连接成功后扫一次 known_hosts，本会话那条记录的指纹若与另一条
  （host 或端口不同、归一后又不是同一个站点键）相同，就认定是同一台机器的另一种写法；多个候选时优先挑
  **真存过值**的那个键——提示说「值也记在那儿」，那就得真在那儿。
- **行尾一句可点的提示**：运行面板该行标「同机 · <另一个键>」，点一下走 `aliasAdd` 并过去
  （它自带 `aliasMigrate`，值桶与掩码一起搬），并完提示消失、状态栏说清并到了哪个键。
- **Alpha12 真链路门禁**：`alpha3_e2e.py` 新增 `sitetwin` 组 7 条（两种写法指纹确实相同 / 新会话认出对照键 /
  认出来也不自动改键 / 行尾那句提示写清对照哪个键 / 点一下就并过去且提示消失 / 并完预填拿到原来那份值并标「上次用过」 /
  并过之后不再提示），整份 **196 → 203** 条。

### Changed

- `ui/main.js`：新增 `hostRecords` / `hostRecOf` / `siteTwin` / `twinPaint` / `twinDrop` / `twinAdopt`
  （紧跟 `sessionSiteKey` 之后）；`connect` 成功后异步扫一次并写 `s.twin`；`renderRunTargets` 追加提示徽标
  （点击 `stopPropagation`，不然会连带勾选）；测试口加 `twin.{hosts,of,scan,adopt}`。
- `ui/skins/ant.css`：新增 `.run-target .run-tag.twin` 修饰类（用 `--text-3`，点状下划线，不新增字号）。
- `scripts/rc.py` A14 **两处**同步加组名（计划表描述 + `ui_group` 名单里的 `sitetwin`）。
- `scripts/merge_sitetwin_shots.py`（新增）：两张证据图 upsert 进 `docs/shots/manifest.json`（68 → 70 条），
  同轮重拍的老图按盘上字节重记，版本串写 `1.2.10-Alpha2`。

### Known limitations

- 只认 known_hosts 里**已经记下**的写法：没连过的那一边没有记录，自然也没有提示。
- 指纹只证明「同一台机器的同一把主机密钥」，不证明「同一个站点」：同一台机器上两个账号、或经跳板连到的同一台，
  也会被提示；点下去就把两个桶并成一个，这一步由用户决定。
- 刻意**不自动改键**：自动合并会把用户刻意分开的两个桶悄悄合掉，也会撞坏「两个键各算一份」的既有用例。

## [1.2.10-Alpha1] - 2026-12-08

Alpha9 让「上次填过的值」按站点分桶，Alpha10 又把两种写法归一成一个键，可自己那半边一直没写完：
运行面板勾多台一次下发，值只记进**当前活动会话**那一台，其它台下次预填还是老值——等于「发到了，但没记住」。
这一版把记的地方从「当前这台」改成「这次真发到的每一台」。

### Added

- **发到哪台就记哪台**：`sendRun` 下发时收集每台目标会话的站点键（走 `sessionSiteKey`，所以 IP 与主机名、
  刚加过的别名都归一），下发成功几台就记几份；同一站点键在一次下发里只写一遍。
- **`saveVals(values, sites)` 多站点写入**：不传 `sites` 仍是老口径（只写当前站点），单台发送、测试口写值、
  老调用点全都不用改；传了就按站点循环，每个桶各自按名字去重、各自 60 个名字上限，最后统一按站点总数上限淘汰。
- **发完那句话跟着变**：有占位符且发到 2 台以上时 toast 写「已发到 N 台会话，值按各自站点记」，
  单台仍是原来那句，免得每次都多一句。
- **Alpha11 真链路门禁**：`alpha3_e2e.py` 新增 `valsfan` 组 7 条（只勾一台还是老口径 / 勾两台两台各记一份且通用桶不掺和 /
  发完提示说清按各自站点记 / 只勾另一台只改那一台 / 切到那台预填自己那份并标「上次用过」 / 切回原来那台预填自己那份 /
  同一次下发里重复站点键只写一遍），整份 **189 → 196** 条。

### Changed

- `ui/main.js`：`saveVals` 增加第二参数 `sites`；`sendRun` 收集目标站点并传进去，toast 文案按台数分叉；
  测试口 `vals.writeFor(values, sites)` 直接喂站点键（e2e 不必真发一遍）。
- 本版不改界面样式——只在运行面板的行为与提示文案上。
- `scripts/rc.py` A14 **两处**同步加组名（计划表描述 + `ui_group` 名单里的 `valsfan`）。
- `scripts/merge_valsfan_shots.py`（新增）：两张证据图 upsert 进 `docs/shots/manifest.json`（66 → 68 条），
  同轮重拍的老图按盘上字节重记，版本串写 `1.2.10-Alpha1`。

### Known limitations

- 记的是**这次真正发到的那些站点键**：某台下发后重连、host 换了另一种写法又没加别名，新值会落到新键上，
  旧键那份不会跟着搬（要搬就加一条站点别名）。
- 没有站点的会话（假 shell、没填 host 的会话）落在通用桶；多台里只要有一台是这种，通用桶也会被写一份。
- 只记「发出去的值」，不记「被谁收下」：`ssh_input` 失败那台（toast 报「有一台没发出去」）仍算发过，
  因为值确实按下发填了；要分清得等后端回执。

### 验证方式

- `scripts/alpha3_e2e.py` 整份 **196/196** 通过（新增 `valsfan` 7 条）。
- 证据图两张（`portio-dark-valsfan.png` / `portio-light-valsfan.png`），manifest **68** 条。

## [1.2.9-Alpha10] - 2026-12-08

Alpha9 把掩码、上次值、命令库「只看本站」全按站点分了桶，但「站点」抽的是会话里那个字符串：
同一台机器写成 `web-01` 与 `10.0.0.5`，就认成两台，桶各存一份——家里那台按 IP 连、按主机名连，
掩码得设两遍，填过的值互相看不见。这一版加一张**站点别名表**：告诉它这两个写法是同一台，三处判定一起改口径。

### Added

- **站点别名表**（设置面板「站点别名」一行）：左边写一种写法（`web-01`），右边写站点键（`10.0.0.5`），
  按「添加」即生效；已在表里的同一对，再按就是「改指」。别名存 `portio.sitalias.v1`，本机、上限 40 条。
- **归一规则**：写法两侧统一做空白折叠、去首尾、转小写、截 60 字（`aliasNorm`），`web-01`、
  `WEB-01 ` 与 `Web-01` 是同一条；解析时顺链最多走 4 跳（`aliasResolve`），断链就停在能走到的那一步。
- **自指与成环当场拒**：写同一对（`a → a`）拒；把 `b` 改指 `a` 而 `a` 本来就指到 `b`（`aliasResolve(b) === a`）也拒，
  提示写「这样两台会绕成环」，不会留下一条自己咬自己的链。
- **加别名时旧桶并到新键**（`aliasMigrate`）：两种写法以前各存过的掩码并进站点键那一份（两侧各取有的那份），
  「填过的值」按名字补齐（新键已有的优先、不覆盖）。并完立刻写回 `localStorage`，**不用重新连一次**——
  加之前按 `web-01` 设的 `*.log`、加之后按 `10.0.0.5` 连照样看得到。
- **三处判定自动认别名**：`sessionSiteKey` 与 `siteIsHere` 都过一遍 `aliasResolve`，于是掩码、占位符
  「上次填过的值」、命令库分组「本站 / 别站」全都跟着认；存储里原有的桶**不改写**，只是读的时候归到同一个键。
- **表就是设置面板里那几枚芯片**：`a → b` 一行一条，右端 × 删掉这一条（删别名不删已并过来的值，
  桶仍留在站点键上），空表给一句「还没有别名：同一台机器的两种写法，加一条就归一了」。
- **Alpha10 真链路门禁**：`alpha3_e2e.py` 新增 `sitalias` 组 7 条（没别名时两种写法各一桶 / 加别名后旧桶并到同一键 /
  掩码跟着搬 / 别名表落盘且 `resolve` 不区分大小写 / 命令库分组按别名标「本站」 / 自指与成环都拒 /
  删别名后站点判定回到原样而值不裂开），整份 **182 → 189** 条。

### Changed

- `ui/main.js`：新增 `ALIAS_PREF`/`ALIAS_MAX`/`aliasMap` 与 `aliasNorm`/`aliasRead`/`aliasWrite`/`aliasResolve`/
  `aliasRows`/`aliasMigrate`/`aliasAdd`/`aliasDel`/`aliasTouch`/`aliasPaint`；`sessionSiteKey`、`siteIsHere`
  接别名；`openSettings` 先画表；测试口加 `__portioAlpha10.alias = { list, add, del, resolve, saved, reload }`。
- `ui/index.html`：设置面板「断点续传」与「软件更新」之间新增 `.setting-row.alias-row`（列表 + 两个输入框 + 添加钮 + 一句说明）。
- `ui/skins/ant.css`：新增 `.alias-box`/`.alias-chip`/`.alias-pair`/`.alias-del`/`.alias-add input`/`.alias-arrow`
  （22 px 芯片、26 px 输入框、`--r-sm`、`--border-2` 描边，全部取 antd 5 token）；同时修 `.setting-row > .label`
  为 `flex: 0 0 auto; white-space: nowrap`——上一版那张设置面板截图里「终端配色」被挤成两行，就是这里。
- `scripts/rc.py` A14 **两处**同步加组名（计划表描述 + `ui_group` 名单里的 `sitalias`）。
- `scripts/merge_sitalias_shots.py`（新增）：按文件名把两张别名图 upsert 进 `docs/shots/manifest.json`（64 → 66 条），
  同轮重拍的老图按盘上字节重记，版本串写 `1.2.9-Alpha10`。

### Known limitations

- 别名只做「一个写法指向一个站点键」，不做「一拖多」的组：一台机器有三个写法，就要加三条。
- 顺链 4 跳封顶：链更长时停在能走到的那一步，界面不提示折了几跳。
- 上限 40 条按写入顺序截断，满了不会提示「再加会掉最旧的」；删掉一条不会把被挤掉的补回来。
- 别名只并**已有的桶**；没连接过的站点，得等它第一次连上、值落进站点键，才谈得上共用。

### 验证方式

- `scripts/alpha3_e2e.py` 整份 **189/189** 通过（新增 `sitalias` 7 条）。
- 证据图两张（`portio-light-aliaslist.png` / `portio-dark-aliasgroup.png`），manifest **66** 条。
- 发版后完整 RC **28 项 28 通过 / 0 失败 / 0 未验**（264.4 s，退出码 0）；四资产本地 sha256 与 Release digest
  逐条一致，`docs/artifacts.json` 261 → **265**。

## [1.2.8-Alpha9] - 2026-12-08

Alpha8 给了命令库一颗漏斗，但它是「藏」不是「找」：筛掉别站以后，想跑一条只在那台用过的命令，
还得先把筛子关掉、再按分组翻。这一版把两个上一版留下的口子一起收了——**搜索查全库**，不再受筛子影响；
占位符的「上次填过的值」**按站点分桶**，生产的 `{{svc}}` 不再被家里那台覆盖。

### Added

- **命令库全库搜索**：命令库右侧顶部一条搜索框（`#lib-search`，上限 40 字），在**名字 / 命令 / 分组名 / 站点**
  四个字段里做小写子串匹配。搜索走的是整库，**不受「只看本站」影响**——筛子收起的别站分组，命令照样搜得到。
- **命中行标出处**（`.lib-where`）：搜索结果每行尾部挂一枚小徽标，写「分组 · 站点」或「分组 · 通用」，
  悬停给完整说法（「这条属于「别站组」，为 web-02 备的」）。普通分组浏览不挂这枚徽标。
- **搜索态与浏览态分开写**：标题从分组名换成「全库搜「q」」，计数从「N 条」换成「N 条 · 搜全库」；
  无命中时给一句「全库里没有匹配的命令：名字、命令、分组名、站点都能搜」，不是空白列表。
- **一次只查 40 条**（`LIB_SEARCH_MAX`）：命令库本身上限 120 条，截断只为不让列表长到没法点。
- **搜索框的退路**：输入即筛；`Esc` 清空并 `stopPropagation`（不被外层 Esc 链顺手关掉面板）；
  有查询时右侧出现 ×（`#lib-search-clear`）一键清空并回焦；关面板时查询、输入框、标题、计数一起复位，
  下次打开仍是分组浏览。
- **「填过的值」按站点分桶**：`portio.cmds.vals.v1` 从 `{名字: 值}` 改成 `{"<站点>": {名字: 值}, "": {…}}`。
  站点键抽成 `sessionSiteKey`（`host` 优先、其次 `name`，小写归一、截 60 字），与掩码、书签同一套口径；
  没连会话时落在 `""` 通用桶。
- **读时回落、写时归本站**（`valPick` → `{value, scope, key}`）：本站桶有就用本站（`scope: "site"`），
  没有回落通用（`scope: "generic"`，**只回落显示，不替人写进本站桶**）；都没有就是 `none`，
  预填再退到命令里写的默认值。
- **标签说清值从哪来**：运行面板里本站桶命中写「上次用过」，回落通用且当前有站点时写「上次·通用」，
  悬停补一句「这台还没填过，预填的是通用那条「…」；改一下就单存这台」。
- **老格式自动迁移**：读到 Alpha7 的平铺 `{名字: 值}` 时整份搬进通用桶并立刻写回，迁移只做一次。
- **两级上限**：单桶 60 个名字（`LIB_VALS_MAX`，最久没用的先掉）、最多 60 个站点桶（`VAL_SITE_MAX`，
  淘汰最早建的非通用桶）。
- **Alpha9 真链路门禁**：`alpha3_e2e.py` 新增 `libsearch` 6 条（收起状态仍能全库搜到 / 命中标分组与站点 /
  通用组标「通用」 / 无匹配给说明 / 清空回分组浏览 / 关面板收干净）、`valssite` 6 条（本站写只落本站桶 /
  别站不借用 / 两台互不覆盖 / 切回按自己那份 / 平铺格式搬进通用桶 / 运行面板预填并标「上次·通用」），
  整份 **170 → 182** 条。
- **Alpha9 证据图**：`portio-light-libsearch.png`（浅色、搜索「重启」、两条命中各带「分组 · 站点」）、
  `portio-dark-valssite.png`（深色、运行面板两个占位符分别标「上次·通用」与「上次用过」）；
  `scripts/merge_alpha9_shots.py` 按文件名 upsert（62 → 64 条），同轮重拍的老图按盘上字节重记。

### Changed

- `ui/main.js`：新增 `LIB_SEARCH_MAX`、`sessionSiteKey`、`libSearchMatches`、`libCmdRow`；`valBySite` 整段替换
  原来的 `readVals / lastVal / saveVals`；`renderLib` 增加搜索分支；`openRun` 预填改走 `valPick`；
  `closeQuick` 连渲染一起复位；测试口扩 `cmdbar.search/query/hits/title/n` 与顶层 `vals`。
- `ui/index.html`：`.lib-cmds` 标题行下新增 `.lib-search`（放大镜 svg + 输入框 + × 清空钮）。
- `ui/skins/ant.css`：`.lib-search`（26 px 高、圆角 4、聚焦时主色描边）与 `.lib-where`（10.5 px / 15 px 行高、
  `--border` 描边、单行省略，接在命令尾巴上）。
- `scripts/rc.py` A14 **两处**同步加组名：计划表描述与 `ui_group` 的 `["libsearch", "valssite"]`（DP-91 的坑，
  只改一处会静默漏组）。
- `scripts/alpha3_e2e.py` 的 `cmdscope` 用例跟着桶模型改判据：不再读平铺字典，改读 `vals.pick` 并核
  `scope == "site"` 与桶键。

### Known limitations

- 搜索只做子串匹配：不认 `site:web-02` 这类语法、不做正则、不排优先级（名字命中与命令命中同权）；
  超过 40 条直接截断，界面上不提示「还有更多」。
- 同一台机器两种写法（`10.0.0.5` 与 `web-01`）仍认成两个站点，值各自一份——别名表还没定。
- 「上次填过的值」写的是**当前活动会话**那个站点桶：运行面板勾了多台一次下发时，其它台的桶不会跟着更新。
- 站点桶淘汰只看建桶顺序，界面上不播报；通用桶永远保留。

### 验证方式

- `scripts/alpha3_e2e.py` 整份 **182/182** 通过（新增 `libsearch` 6 条 + `valssite` 6 条）。
- 证据图两张（`portio-light-libsearch.png` / `portio-dark-valssite.png`），manifest **64** 条。

## [1.2.7-Alpha8] - 2026-12-08

Alpha7 把站点标在了分组上，但库里堆到十几个组以后，别站那些「灰着显示」的组仍然占着位置：
看一眼名单要先分辨哪些灰的，点开还得读徽标。这一版给分组列加一个筛子。同一版还收了 Alpha4 留的尾巴——
掩码只有全机一份，家里那台按 `*.log` 看、生产那台想看全部，就得每次进面板改回去；现在按站点各存一份。

### Added

- **命令库「只看本站」**：分组头一颗漏斗钮（`#lib-here-only`），开了只列「通用 + 当前这台」的分组，
  别的机器那些整组不渲染。开着的钮用主色背景（`.icon-btn.on`），跟分组徽标「本站」是同一套视觉语言。
- **收起数量写在分组头**（`#lib-hidden`）：`藏 N`，完整说法放 `title`（「已藏起 N 个非本站分组（通用分组仍在）」）。
  176px 的分组列放不下一句话，所以只写数，不做长句。
- **选中组被藏就换组**：`renderLib` 里选中的组不在可见集合时，回落到第一个可见组，右边标题跟着换，
  不会停在一个看不见的分组上继续显示它的命令。
- **开关状态记本机**：`portio.lib.here.v1`（`"1"` / `"0"`），默认关——不偷偷藏东西，用户按了才算。
- **掩码按站点持久化**：`portio.mask.v1` 从平铺的 `{local, remote}` 改成按站点分桶
  `{ "<site>": {local, remote}, "": {local, remote} }`，键取当前会话 `host` 优先、其次 `name`，小写归一
  （与命令库站点同一套口径），没连会话时落在 `""` 通用桶。上限 60 个桶（通用桶不淘汰）。
- **没设过的站点回落通用**：读时本站桶有就按本站，没有就回落通用桶——只回落显示，不替人往本站桶里写。
- **老格式自动迁移**：读到平铺的 `{local, remote}` 时整份搬进通用桶并立刻写回，迁移只做一次。
- **清空即退回**：本站桶被改成两侧都空时整份摘掉（不留空桶），生效值当场回落通用，面板与列表不会各说一套。
- **面板写明按哪台记**（`#mask-scope`）：三种文案——没连会话在用通用那条 / 这台单独一份 / 这台还没单独设过、
  现在显示的是通用那条（改一下就单存这台）。
- **切会话重算**：`setActive`、`closeSession` 落回门厅、`reconnect` 三处都调 `mkReload`，掩码跟着站点走；
  库面板开着时同时重画分组列，徽标与可见集合都跟着换台。
- **Alpha8 真链路门禁**：`alpha3_e2e.py` 新增 `libhere` 5 条（默认不筛 / 开了只列通用+本站 / 收起数落库且按钮态正确 /
  选中被藏自动换组 / 关掉全回来）、`masksite` 7 条（本站桶独立 / 切到没设过的站点回落通用且不按上一台筛 /
  面板写明站点 / 两台互不覆盖 / 切回原站点重新筛 / 平铺格式迁进通用桶 / 清空回落通用），整份 **158 → 170** 条。
- **Alpha8 证据图**：`portio-light-libhere.png`（筛选开着、分组头写「藏 1」）、
  `portio-dark-masksite.png`（本站一份 + 通用一份、面板写明按 127.0.0.1 记）；
  `scripts/merge_alpha8_shots.py` 按文件名 upsert（60 → 62 条），同轮重拍的老图按盘上字节重记。

### Changed

- `ui/main.js`：新增 `LIB_HERE_KEY`、`libHereOnlyRead/libSetHereOnly/libVisibleGroups`；`renderLib` 改成遍历可见集合；
  掩码段重写为桶模型（`mkBySite`/`mkSiteKey`/`mkRead`/`mkPick`/`mkReload`/`mkSave`），`msk` 变成「当前生效值」而不是存储本体。
- `ui/index.html`：分组头加漏斗钮与 `#lib-hidden`；掩码面板加 `#mask-scope` 一行说明。
- `ui/skins/ant.css`：`.lib-sub-btns .icon-btn.on`（主色 + `--fill` 底）、`.lib-sub #lib-hidden`（11px / `--text-4`）。
- `scripts/rc.py` A14 **两处**同步加组名：计划表描述与 `ui_group` 的 `["libhere", "masksite"]`（DP-91 的坑，只改一处会静默漏组）。
- 掩码的语义边界没动：仍在后端 `sftp_list` / `local_list` 参筛、回报 `hidden`，前端不藏行。

### Known limitations

- 同一台机器两种写法（`10.0.0.5` 与 `web-01`）认不出来，各自记一份掩码；要不要别名表还没定。
- 「只看本站」不提供跨站点搜索：筛掉之后要按名字找别站的命令，仍得关掉筛子按分组翻。
- 掩码桶按会话站点归一，不跟配置文件走：同一台机器换端口或换用户，只要 `host` 一样还是同一桶。
- 桶上限 60 个，超了淘汰最早建的那个（通用桶除外），界面上不播报。

### 验证方式

- `scripts/alpha3_e2e.py` 整份 **170/170** 通过（新增 `libhere` 5 条 + `masksite` 7 条）。
- `python -m unittest discover -s scripts` 625 条通过（skipped=1）。
- 证据图两张（`portio-light-libhere.png` 112,332 B / `portio-dark-masksite.png` 115,236 B），manifest **62** 条。
- 发版后完整 RC（用已安装的官方包）**28 项 / 28 通过 / 0 失败 / 0 未验**，249.5 s、退出码 0。
- Release 四资产按 size + sha256 逐条核过（setup 4,556,309 / dmg 13,257,479 / deb 8,476,956 / AppImage 86,227,448），
  `docs/artifacts.json` **253 → 257** 条。

## [1.2.7-Alpha7] - 2026-12-08

Alpha5 把命令库做出来了，但一条库在全机器共用：生产、测试、家宽三处的部署命令混在一列里，
名字又都叫「重启服务」，点之前得先想「这是哪台的」。这一版给**分组**加站点标签——命令按机器分组才是人的直觉，
标在每条命令上只会变成一堆重复。另一头是参数：`{{svc}}` 每次都得手填，同一台机器上填的八成都一样，
于是命令里可以写默认值 `{{svc=api}}`，发过一次之后本机记住最后真正发出去的那个值，下次直接预填。

### Added

- **分组站点标签**：`groups[]` 里多一个 `site` 字段（自由文本，主机名或会话名都行，≤24 字，空白压成一个，
  留空 = 通用）。分组头两个图标按钮——「标站点」与「新建」；分组行显示站点徽标，本站的分组徽标实心，
  别站的徽标淡。判定「本站」用当前会话的 `host` 或 `name` 任一命中（都转小写比对）。
- **别站分组灰显但不藏**：当前会话不是那一台时，那一组整体降到 55% 透明度，标题写明「为 `<site>` 备的分组
  （当前会话不是这台，灰着显示）」，照样能点开、能跑。藏起来会让人以为命令丢了。
- **占位符默认值**：`{{名字=默认}}`，在名字后**第一个** `=` 处切，默认值里再带 `=` 不被切
  （`{{a=b=c}}` 读成名字 `a`、默认 `b=c`）；名字 ≤24 字、默认值 ≤40 字。占位符内层上限从 40 放宽到 64 以容纳默认值。
- **上次填过的值**：本机 `portio.cmds.vals.v1`，按占位符名字记最后一次**真正发出去**的值（≤60 键，
  先删再插末尾做 LRU，超限从最久没用的那个掉）。预填次序「上次值 > 命令里写的默认值 > 空」，
  运行面板标签后面加「上次用过」/「默认」小标，值从哪来一眼看得出。
- **Alpha7 真链路门禁**：`scripts/alpha3_e2e.py` 新增 `cmdscope` 组 15 条——站点标签落库、标当前这台不灰、
  标别台灰显且仍可点开、空白归一与 24 字截断、留空退回通用、老库无 `site` 读成通用、`{{svc=api}}` 解析、
  默认值里带等号不被切、带默认值仍弹面板并预填、上次值优先于默认值且标签写明来路、发送后记下值、
  清空必填值仍拦下（通道零字节）、值上限 60 且最久没用的先掉、命令正文原样显示默认值；整份从 142 条扩到 158 条。
  同组顺手把 Alpha5 那条「占位符没填就不发」改成先清空再发——有了「上次值」预填，不清就发等于把旧值当成新填。
- **Alpha7 证据图**：命令库面板带站点徽标一张（浅色）、运行面板带「上次用过」一张（暗色）；
  `scripts/merge_alpha7_cmdscope_shots.py` 按文件名 upsert 进 `docs/shots/manifest.json`（58 → 60 条），
  同轮 e2e 重拍过的老条目按盘上实际字节刷新（A31 逐张对字节，只 upsert 新图会留成假绿）。

### Changed

- 库是全局一份这条**没变**：站点标在分组上，不是把一份库切成 N 份；同一组换机器只改一次标签，
  不用把命令复制来复制去。
- `ui/index.html` 分组头从一颗「+」改成两颗图标按钮（「标站点」`#lib-group-site` /「新建」`#lib-group-add`），
  另加 `#lib-site-form`（`#lib-site-name` `maxlength="24"` +「定」）；脚注补一句「分组可标站点（别站的分组灰着显示）」。
- `ui/skins/ant.css` 追加 `.lib-sub-btns` / `.lib-site`（`max-width:64px`，本站用 primary 描边）/ `.lib-group.offsite`
  / `.run-params .run-last` 四段，尺寸仍取 antd 5 token。
- 「空值不发」的语义没动：`{{svc=api}}` 被清空后照样不发、面板不关、通道零字节；默认值只负责预填，不负责代填。

### Known limitations

- 站点标签是自由文本，不做主机名校验：写错字只会连不上「本站」，不会报错。
- 只比对 `host` 与 `name`，同一台机器换了写法（`10.0.0.5` 与 `web-01`）就认不出来，得手填成同一个字面量。
- 上次值是**按占位符名字**记的，不分站点：`{{svc}}` 在 A 机填 `api`、到 B 机也预填 `api`。要分站点得等占位符带作用域。
- 默认值只写一段文本，不做下拉候选：枚举型参数（prod/staging）还是手打。
- 值上限 60 个排放不到的错误提示：写满就静默淘汰最久没用的那个，界面上不播报。

### 验证方式

- `scripts/alpha3_e2e.py` 整份 **158/158** 通过（其中 `cmdscope` 组 15 条），`python -m unittest discover -s scripts` 625 条通过。
- 证据图两张（`portio-light-cmdscope.png` 111,361 B / `portio-dark-cmdscope-run.png` 77,488 B），manifest 60 条。
- 完整 RC 结果落在 `docs/rc-last-run.json`，逐项状态见 `docs/rc-checklist.md`；发版前 **27 项 / 26 通过 / 1 未验**（A48 等 Release）。
- 发版后复核：Release 上四个资产（Windows setup 4,556,230 / dmg 13,253,673 / deb 8,473,804 / AppImage 86,239,736）全下来算 sha256，
  与 Release 给的摘要逐条一致，记进 `docs/artifacts.json`（249 → **253** 条）；A48 由「未验」转通过，完整 RC 复跑 **28/28**（263.1 s，退出码 0）。

## [1.2.7-Alpha6] - 2026-12-08

Alpha3 的比较面板把「哪边新」摆出来了，但看完还得回左右两栏各点一遍同一个文件名才动得了手。
这一版把判断直接接到动作上：行尾能判方向的就给一颗按钮，点下去先看确认，传完自动重扫。
难点不在「传」，在传完那一下：传输会把目标文件的 mtime 刷成当前时刻，按「大小 + 时间」重扫时
刚传完的那一行会被判成反方向，按钮从「上传」翻成「下载」，连点就成了拉锯——所以传完先把目标时间对齐到源文件。

### Added

- **差异行一键上传 / 下载**：`#cmp` 面板加第五列「操作」。方向只按状态给——本机较新 / 仅本机 = 上传，
  远端较新 / 仅远端 = 下载；相同 / 目录 / 大小不同 / 类型冲突一律不给按钮（后两类从数据里判不出谁对，
  猜错就是拿旧盖新），脚注写明「整棵树要比就走同步」。
- **覆盖前二次确认**：复用既有确认框。标题「上传 / 下载 <文件名>」，正文给两边全路径与大小
  （目录写「整目录，含子目录」），目标已有同名文件时按钮字改成「覆盖并上传 / 覆盖并下载」，
  提要写「整份会被覆盖（目录里多出来的条目不动）」，尾巴统一「传完自动重新比较。按取消，两边都不动」。
- **传完自动重扫**：传完立刻按当前口径重跑一次比较，行状态与汇总计数跟着变，不留在旧结论上。
- **时间对齐**（`cmp_align_mtime`）：传完把目标文件 mtime 对齐到源文件——上传后远端时间等于源文件时间，
  下载后本机时间等于远端时间；SFTP 走 `set_metadata` 只写 mtime 一个字段（同 `chmod` 的道理：整份 attrs 覆盖
  可能被服务端整条拒绝）。服务端拒改时间（只读挂载 / 配额 / SCP 通道）会 toast 说明「时间没对齐，改看只比大小」，
  不假装成功。
- **整目录也能一键**：远端没有、本机有整棵的目录行给「上传」，复用既有 `sftp_upload_dir`。
- **Alpha6 真链路门禁**：`scripts/alpha3_e2e.py` 新增 `cmpact` 组 15 条——八种状态的方向映射（四类给按钮、
  四类不给）、脚注文案、确认框标题 / 正文 / 提要 / 按钮字、取消后远端零变动、覆盖文案、传输一开始行按钮置灰、
  上传真换字节并把远端时间对齐、下载落到面板填的本机目录并把本机时间对齐、传完自动重扫翻成「相同」、
  整目录上传后服务端长出 `lonlydir/inner.txt`；整份从 127 条扩到 142 条，全部通过。
- **Alpha6 证据图**：比较面板行上传 / 下载浅色一张、暗色确认框一张；`scripts/merge_alpha6_cmpact_shots.py`
  按文件名 upsert 进 `docs/shots/manifest.json`，同轮 e2e 重拍过的老条目按盘上实际字节刷新
  （A31 逐张对字节，只 upsert 新图会留成假绿）。

### Changed

- 传输仍走既有队列（并发 / 限速 / 暂停 / 取消 / 续传策略全部复用），只是下载落点由面板填的那一侧决定
  （`qAdd` 新增 `to`），不再写死会话默认下载目录。
- `qRun` 的收尾改成 `doneHook`，早退分支（会话已断开 / 没有下载落点）也会调用——否则那一行会永久停在
  「正在传」的置灰态，按钮再也点不动。
- `scripts/files_e2e.py` 的假 SFTP 服务端 `chattr` 现在认 `FLAG_MTIME`：真 openSSH 的 sftp-server 认这一位，
  假服务端不写盘就验不出「时间对齐」，测试会假绿。
- `scripts/rc.py` 的 A14 分组加上 `cmpact`（兜底沿用 420 s）。

### Known limitations

- 一键只做单层：两侧都是目录的行只标「目录」，不比里面内容，要比整棵树用同步面板。
- 时间对齐靠服务端 setstat。只读挂载、禁止改时间的服务器会失败，界面会提示「时间没对齐，改看只比大小」；
  这时按「大小 + 时间」重扫仍可能显示对方较新（内容其实已一致）。
- SCP 后路（没装 sftp-server 的主机）没有改时间的能力，一键传完时间对不上，比较里会一直显示差异。

### 验证方式

- `scripts/alpha3_e2e.py` 整份 **142/142** 通过（其中 `cmpact` 组 15 条），`python -m unittest discover -s scripts` 625 条通过。
- 完整 RC 结果落在 `docs/rc-last-run.json`，逐项状态见 `docs/rc-checklist.md`；发版前 **27 项 / 26 通过 / 1 未验**（A48 等 Release）。
- 发版后复核：Release 上四个资产（Windows setup / dmg / deb / AppImage）全下来算 sha256，与 Release 给的摘要逐条一致，
  记进 `docs/artifacts.json`（245 → **249** 条）；A48 由「未验」转通过，完整 RC 复跑 **28/28**（264.8 s，退出码 0）。

## [1.2.7-Alpha5] - 2026-12-08

Xshell 有一格「快速命令」，WinSCP 没有；两家合一以后，那一格得能装下部署、巡检这类**要复用、还要带参数**的命令。
上一版的命令栏只能存 20 条、点一下就原样敲出去；这一版把它拆成「库」和「命令栏」两层：库负责存与分组，
命令栏只剩星标那几条。

### Added

- **自定义命令库**：本机 `localStorage` 的 `portio.cmds.v1`，一份库分若干组（≤12 组），每组若干命令（全库 ≤120 条）。
  面板左侧分组（带条数）、右侧该组命令；命令行「名字 + 命令」两段，行尾三钮：星标（进 / 出命令栏）、运行、删除；
  点行本身等于运行。名称可留空（≤16 字），留空时列表与芯片只印命令本身，不重复印两遍。
- **命令栏 = 星标那几条**：芯片仍是最多 20 条，仍是点一下发 `命令 + \r`；带占位符的不直发，改为弹运行面板。
  「清空命令栏」只摘星标，不删库里的命令——库里一条一条写进去的东西，不能被一次点击抹掉。
- **分组增删**：分组名 ≤16 字；删分组时这一组的命令整体挪到另一组（脚部 toast 报挪了几条），不跟着分组一起消失。
- **占位符 `{{名字}}`**：一条命令最多 6 个占位符（按出现顺序去重），运行前在面板里就地填，只替换填了的那几个；
  **空值不发**——宁可拦下，也不把 `{{x}}` 原样敲给远端。命令文本去换行、截到 300 字（多行会被远端逐行执行）。
- **运行面板**：列出当前所有连着的会话（当前那台默认勾上），可勾多台一次下发，每台各补一个 `\r`；
  回车即发，Esc 先关这一层，再往下才是命令库、触发规则这些。
- **旧命令栏迁移**：首次读到新版时，把旧 `portio.quick` 里那批芯片整组搬进「默认」分组、全部保留星标，
  迁完不再写旧键——界面上看起来与升级前一样，库后面才多出来。
- **菜单入口**：「自定义命令…」放在会话菜单里，与命令栏的 + 都指向同一张面板。
- **Alpha5 真链路门禁**：`scripts/alpha3_e2e.py` 新增 `cmds` 组 14 条——空命令 / 重复命令不入库、分组新建后命令落组、
  删分组把命令挪回默认、星标才上命令栏、第 21 个星标被拒、清空只摘星标、占位符去重与上限、空值拦下且通道零字节、
  两台会话各收到同一串 `echo CMDS-MULTI\r`、旧命令栏整批迁移且写新键；整份从 113 条扩到 127 条，全部通过。
- **Alpha5 证据图**：命令库浅 / 暗各一张、运行面板（两台会话勾选）浅色一张；由
  `scripts/merge_alpha5_cmds_shots.py` 按文件名 upsert 进 `docs/shots/manifest.json`，
  同轮 e2e 重拍过的老条目按盘上实际字节刷新（A31 逐张对字节，只 upsert 新图会留成假绿）。

### Changed

- 命令栏的数据源从 `portio.quick` 的裸数组改成命令库的星标派生（`readQuick`）；`quickAdd` 先入库再上星标，
  同一条命令重复添加只补星标与分组、不重复占库；20 条上限仍在，满了给「先取消一条星标」。
- `ui/index.html` 的 `#quick` 面板整块重写成两栏库 + 添加行 + 脚部操作，另加 `#cmdrun` 运行面板；
  两处弹窗关闭图标重画（原来那道笔画超出 16×16）。`ui/skins/ant.css` 末尾追加这一段的样式，
  尺寸全部取 antd 5 token（面板 680、命令行 38、分组行 30、星标钮 24、运行目标行 32）。
- `scripts/rc.py` 的 A14 分组加上 `cmds`；`alpha3_e2e.py` 单轮变长，A14 的兜底从 300 s 放宽到 420 s（只放宽这一份脚本）。
- 完整 RC 结果落在 `docs/rc-last-run.json`，逐项状态见 `docs/rc-checklist.md`。
- 发版后复核：Release 上四个资产（Windows setup / dmg / deb / AppImage）全下来算 sha256，与
  Release 给的摘要逐条一致，记进 `docs/artifacts.json`；A48 由「未验」转通过，完整 RC 复跑 **28/28**
  （261 s，退出码 0）。

### Known limitations

- 库是全局一份，不跟站点 / 会话走：部署与巡检命令天然跨机器复用，按站点切会把一份库碎成 N 份；
  要按机器区分，现在只能靠分组自己分。
- 占位符只能就地填，不支持默认值、环境变量或从远端取值的来源。
- 命令文本去换行、上限 300 字，多行脚本请写成一行或用远端脚本文件。

## [1.2.7-Alpha4] - 2026-12-08

Xshell 没有这一项，WinSCP 有：**掩码**——在一堆日志、临时文件、`node_modules` 里只看想看的名字。
掩码在本机、远端各存一条，同一套语法，落在**后端**筛，不靠前端藏行。

### Added

- **掩码内核**：`crates/ssh/src/mask.rs`（纯匹配，不碰 IO）。语法照 WinSCP 的 file mask：
  `*` 任意个字符（含零个）、`?` 恰好一个、`[abc]` 字符集、`[a-z]` 区间；多条用 `;` 或 `,` 分隔
  （分隔符连写表示字面字符）；`|` 之前为「包含」、之后为「排除」，两侧都可留空（包含空＝全部、排除空＝不排除）。
  非法写法一律当字面量处理，不弹错：`[` 没闭合就按字面 `[` 收，头尾 `-` 也是字面，反着写的区间按字面收。
- **后端参筛**：`sftp_list` / `local_list` 都收 `mask`，返回 `{items, hidden}`。面板、同步、整目录上传
  都从同一份结果出发——前端自己藏行会让「看得见的」和「能操作的」变成两个集合。
- **掩码面板**：文件抽屉工具栏新增掩码钮，弹窗两栏（本机 / 远端）、WinSCP 语法说明一行、「两侧都清空」、
  「应用」；回车即应用，Esc 先关这一层。应用后只重列当前那一侧，另一侧切栏时自然按新掩码重列。
  掩码存 `localStorage` 的 `portio.mask.v1`，重启还在。
- **隐藏数就地报**：抽屉脚多一枚状态芯片「已按掩码隐藏 N 项」，点它直接开掩码面板；没隐藏时芯片不占位。
- **Alpha4 真链路门禁**：`scripts/alpha3_e2e.py` 新增 `mask` 组 8 条——开面板、`*.txt` 只留 txt 且隐藏数对得上、
  `*|*.txt` 反向排除、非法写法不弹错、两侧各存一份、Esc 分层、清空后回到全量、掩码落 localStorage。
- **Alpha4 证据图**：掩码面板浅 / 暗各一张（抽屉脚芯片与两侧输入同框），由 `scripts/merge_alpha4_mask_shots.py`
  按文件名 upsert 进 `docs/shots/manifest.json`，并把 e2e 重拍过的老条目按盘上实际字节刷新——
  只 upsert 新图会把旧条目的字节数留成假绿（A31 逐张对字节）。

### Changed

- `sftp_list` 返回值从 `Vec<FileItem>` 改成 `MaskedFiles { items, hidden }`、`local_list` 从 `(dir, items)`
  改成 `LocalFiles { path, items, hidden }`；`ui/main.js` 里两处「只取主目录」的调用改读 `.path`。
- `ui/index.html` 加 `#d-mask` / `#mask` / `#mask-chip`；`ui/skins/ant.css` 加 `.modal-mask` / `.mask-grid` /
  `.mask-chip`（控件 24、圆角 4、间距 8/10，全部取 antd 5 token）。
- `scripts/rc.py` 的 A14 分组加上 `mask`。

### Fixed

- **面板标题行**：`.modal-head` 一直没有 `display: flex`，标题、计数、关闭钮是**竖着叠**的三行（Alpha3 的
  比较面板起就这样，截图里关闭钮只剩半截）。改成 flex 一行，关闭钮固定 24×24 靠右。
- **关闭图标 path 出框**：`M4.2 4.2l7.6 7.6M11.8 4.2l7.6 7.6` 第二笔画到 19.4，16×16 里被裁成一道斜杠；
  改成 `M4.5 4.5l7 7M11.5 4.5l-7 7`。
- **`set_version.py` 改说明页会改坏别的数字**：`VER_TOKEN` 的边界原来只挡数字，`127.0.0.1` 里的 `127.0.0`
  被当成版本号换成 `1.2.7-Alpha4.1`；而且整页替换会把「版本与进度」历史表里每一行都抹成当前版。
  现在前后都不许贴数字或点号，且「版本与进度」那一节原样保留（节前署名/首屏/安装包名、节后页脚照换）。
  补两条单测锁住这两件事。

### Known limitations

- 掩码**不区分大小写**（本机与远端一致），`*.TXT` 与 `*.txt` 等价；要区分大小写得另开一档。
- 目录也按名字参筛（`|node_modules` 直接把它藏掉）。WinSCP 只筛文件、目录要写 `node_modules/`，
  这里是有意从简——藏掉整棵 `node_modules` 比「藏文件不藏目录」更常用。
- `*.*` 按字面规则要求名字里有个点，不做 DOS 的「全部」特例；要全部就是 `*`，面板里已经写明。
- 掩码是全局两份（本机 / 远端），**不跟站点或会话走**：换台机器还是同一条掩码。
- 掩码只改「看见什么」，不改任何文件，也不影响同步 / 比较（那两处有自己的口径）。

### 验证方式

- `python scripts\alpha3_e2e.py`：113/113，含 `alpha4`/`mask` 组 8 条。
- `cargo test -p portio-ssh --offline --lib` 55 条通过（新增 `mask` 模块 9 条，含空掩码、`*.*` 字面规则、
  `?` 单字符、字符集与区间、包含+排除、只有排除、连写分隔符、两侧大小写、未闭合方括号）。
- `cargo test -p portio-app --offline --lib` 53 条通过（新增 `mask_hides_rows_and_reports_how_many`）。
- 完整 RC 结果落在 `docs/rc-last-run.json`，逐项状态见 `docs/rc-checklist.md`。
- 发版后复核：Release 上四个资产（Windows setup / dmg / deb / AppImage）全下来算 sha256，与
  Release 给的摘要逐条一致，记进 `docs/artifacts.json`；A48 由「未验」转通过，完整 RC 复跑 **28/28**
  （270 s，退出码 0）。

## [1.2.7-Alpha3] - 2026-12-08

Alpha2 把「续不续」做成了可配。这一版补**目录比较**：Xshell 有会话日志、WinSCP 有「比较目录」，
Portio 把两件事放在同一块面板里——左边本机、右边远端，八种状态直接标出来，不下载也能先看差在哪。
顺带把 Alpha1 遗留的「连接前询问日志保存位置」并进本版：同属日志设置，分两次改成本更高。

### Added

- **比较内核**：`crates/ssh/src/compare.rs`（纯函数，不碰 IO）。`MTIME_SLACK = 2` 秒，与 WinSCP 的
  默认口径一致——FAT32、归档解压会把秒级时间抹平，卡死等值必然整屏误报「都不同」。口径三档
  `By{SizeTime,Size,Time}`，空值或老前端不传一律回落 `SizeTime`。同名配对后判八种状态：
  `same / dir / local-only / remote-only / local-newer / remote-newer / size-differ / type-mismatch`；
  两边大小不同但时间在容差内只报 `size-differ`，不编「谁新」。
- **`dir_compare` 命令**：本地只读一层（跳过符号链接），远端走 SFTP `list`；SCP 后路直接说明
  「目录比较需要 SFTP」而不静默返回空表。返回 `DirCompareView`（total/same/dirs/各差异计数 + rows），
  `onlyDiff` 只过滤列表，汇总仍按全量算——否则「只看差异」会把 8 项说成 5 项，数就对不上了。
- **比较面板**：文件抽屉工具栏新增比较钮，弹窗里本机路径可改、远端只读、口径三档、
  「只看差异」、重新比较；每行四列（名称 / 本机大小·时间 / 远端大小·时间 / 状态），状态靠左侧 2 px 色条 +
  文字，不铺底色（暗色下底色一铺时间列就看不清）。比过一次就记住本机那一侧，下次打开不用重填。
- **连接前询问日志保存位置**：连接弹窗日志分组多一个勾选；勾了就在连之前弹系统保存对话框
  （`log_pick_path`，默认目录取日志目录、默认文件名按模板展开），挑中的整条路径压过「目录 + 模板」。
  取消对话框＝本次不记日志但连接照走，并给一条说明——不静默改成别的路径。勾选随连接存进清单。
- **Alpha3 真链路门禁**：`scripts/alpha3_e2e.py` 新增 `alpha3` 组 18 条。比较用例在盘上真造八种状态
  （含 1 秒时间差落进容差、大小差 10 字节、目录 vs 文件、子目录里各放不同文件），核对状态映射与汇总数；
  再验三档口径、`onlyDiff`、面板 UI 汇总与列表行数、口径切换重算、行状态 class、再次打开沿用本机路径；
  日志侧验「询问」勾选存清单与回填、挑中的路径压过模板并逐字写进该文件。整份 e2e 从 88 条扩到 106 条，
  本轮 106/106 通过。
- **Alpha3 证据图**：比较面板浅 / 暗各一张，并入 `docs/shots/manifest.json`。

### Changed

- `crates/app/src/session_log.rs`：`LogSpec` 多 `file` 字段（显式整条路径）；非空时不再展开目录 + 模板，
  父目录自动建，`new` 档仍按序号另起。新增两条单测锁住「覆盖模板」与「new 档找下一个序号」。
- `crates/app/src/sessions.rs`：`LogInput` 透传 `path`；新增 `log_pick_path`（rfd 保存对话框，
  默认名过滤非法字符、无扩展名补 `.log`）；`local_pick_dir` 之外的第二处系统对话框用法统一走
  `spawn_blocking`。
- `crates/core/src/store.rs`：`LogRecord` 多 `ask`（serde default，老清单读进来就是 false）。
- `ui/main.js`：`connect()` 在连接前处理询问（挑到路径就塞进这次 payload，取消就清空本次日志配置），
  `logPayload` 带上 `path`；比较面板的「只看差异」以勾选框为准而非缓存字段——程序改 `checked` 不派发
  `change` 时两处状态会打架。
- `ui/index.html` 加 `#d-compare` 与 `#cmp` 弹窗、日志分组加询问勾选；`ui/skins/ant.css` 加 `.cmp-*`
  与 `.crumb-row .icon-btn { flex: none }`——多一个按钮后图标被挤到 29.2 px，32×32 命中区必须先保。
- `scripts/rc.py` 的 A14 分组加上 `alpha3`。
- 版本进位到 `1.2.7-Alpha3`，`docs/feature-gaps.md`、`docs/site/index.html` 的基线跟到本版。

### Known limitations

- 比较只比一层，不递归子目录；两侧都是目录的只标「目录」，要比整棵树用同步面板。
- 只出清单，不动数据：差异行还不能一键上传 / 下载（下一步再补动作列）。
- SCP 后路没有目录列举，比较直接报错要求 SFTP——OpenWrt 这类只有 dropbear 的机器用不了这项。
- 时间容差固定 2 秒，没有做成可调；遇到 NFS 这类秒级时间本身就抖的环境可能仍会误报「较新」。
- 挑日志路径只记住勾选，不记住上次挑的那条路径——每次连接都重新问，符合「连接前询问」的本意。

### 验证方式

- `python scripts\alpha3_e2e.py`：106/106，含 `alpha3` 组 18 条；`cargo test -p portio-ssh` 46 条通过
  （新增 `identical_files_are_same_within_slack`、`slack_boundary_is_inclusive`、
  `newer_side_is_reported_by_time`、`same_time_different_size_has_no_direction`、
  `size_only_and_time_only_modes`、`only_one_side_and_type_mismatch`、
  `only_diff_keeps_totals_intact`、`dirs_sort_before_files_and_mode_parses`），
  `cargo test -p portio-app` 52 条通过（新增 `explicit_file_beats_dir_and_template`、
  `explicit_file_with_new_mode_finds_next_number`）。
- 完整 RC 结果落在 `docs/rc-last-run.json`，逐项状态见 `docs/rc-checklist.md`。

## [1.2.7-Alpha2] - 2026-12-07

Alpha1 把日志补上了，接着补**续传阈值**。续传本身早就有（半截文件比目标小就接），但「接不接」是一条写死的
规则：用户既不能关掉，也不能规定「小于多少就别费劲续」。这一版把这条规则做成三档 + 一个阈值，
默认口径与 WinSCP 的 100 KB 对齐——没动过设置的人，行为与 WinSCP 一致。

### Added

- **续传策略**：`crates/ssh/src/resume.rs` 新增 `Resume{Off/Auto/Always + min_bytes}` 与 `plan()`。
  先过尺寸关（没有半截、目标大小未知、半截不比目标小 → 整份重来并清掉残留），再按档位判：关档一律不续；
  自动档要求半截 ≥ 阈值（默认 102,400 B，边界含等号）；总是档不看大小。旧的 `resume_offset` 保留为
  「只看尺寸」的薄封装，已有调用与单测不受影响。
- **设置面板「断点续传」**：三档（关 / 自动 / 总是）+ 最小续传大小（KB，默认 100，上限 1 GiB），阈值输入
  只在「自动」档可填；改完立刻下发后端，下一次传输就生效，不用重连。
- **Alpha2 真链路门禁**：`scripts/alpha3_e2e.py` 新增 `alpha2` 组 11 条。判据不看面板，看盘上字节：
  在目标旁故意放一段垃圾半截，续了垃圾就留在成品开头，没续则成品必须与远端一字不差。覆盖 60 KB 不续、
  正好 100 KB 续、99 KB 不续、关档 150 KB 不续、总是档 20 KB 续、上传方向「150 KB 续 / 20 KB 重传」两个对称检查、
  面板默认值与阈值输入锁定、阈值上限夹到 1 GiB。整份 e2e 从 77 条扩到 88 条，本轮 88/88 通过。
- **Alpha2 证据图**：设置面板「断点续传」一行浅 / 暗各一张，并入 `docs/shots/manifest.json`；
  新增 `scripts/merge_alpha2_shots.py` 按文件名 upsert，并按盘上字节刷新被 e2e 重拍过的老条目。

### Changed

- `crates/ssh/src/sftp.rs` 与 `crates/ssh/src/scp.rs` 的下载 / 上传多了 `resume: Resume` 参数，
  半截处置统一走 `plan()` 的 `offset` 与 `discard_part`，SFTP 与 SCP 两条后路口径一致。
- `crates/app/src/sessions.rs`：`Registry` 多一份全局续传策略，新增 `resume_settings` / `resume_settings_set`
  两个命令；单文件、整目录、同步、拖出、编辑器回写的 22 处（11 组 SFTP / SCP 分支）传输调用统一取 `resume_of(&reg)`。
  守护上传在开任务时拿策略快照——长任务中途改设置，不会让同一份文件忽续忽不续。
- `crates/app/src/lib.rs` 注册两个新命令；`ui/index.html` 设置面板加「断点续传」行，`ui/skins/ant.css`
  给阈值输入补样式（同高同圆角，隐藏 number 输入的上下箭头）。
- `ui/main.js` 新增 `resumePref()`（坏值回落自动 / 100 KB），`applySettings` 负责把档位与阈值同步到后端。
- `scripts/rc.py` 的 A14 分组加上 `alpha2`，标签写明「断点续传阈值 / 档位」。
- 版本进位到 `1.2.7-Alpha2`，`docs/feature-gaps.md`、`docs/site/index.html` 的基线跟到本版。

### Known limitations

- 策略是全局一份，不能按站点或单条任务覆盖（WinSCP 是站点级）；要分站点得等设置层做出站点配置。
- 续传只比对长度，不校验已传字节的完整性。半截文件被外部改写过（字节错位）长度对得上也会接着传，
  成品会坏——这是从旧实现继承来的限制，没在这一版动。
- 「关」档只在遇到半截文件时才清残留；已经传到一半的任务被取消后，残留要等下一次同名传输才被丢掉。
- 远端半截文件 `.portio-part` 仍没有独立清理入口（G18 未动），在列表里和普通文件一样。

### 验证方式

- `python scripts\alpha3_e2e.py`：88/88，含 `alpha2` 组 11 条；`cargo test -p portio-ssh` 38 条通过
  （新增 `auto_mode_honours_threshold`、`off_mode_never_resumes_and_always_mode_ignores_threshold`、
  `impossible_sizes_never_resume_but_flag_stale_part`、`mode_parsing_falls_back_to_auto`）。
- 完整 RC 结果落在 `docs/rc-last-run.json`，逐项状态见 `docs/rc-checklist.md`。

## [1.2.7-Alpha1] - 2026-12-07

Alpha10 之后回到「Xshell / WinSCP 已经有、Portio 还没做深」的那一列。这一版先补**会话日志**：
日志由后端落盘，不挂 xterm 的写回调——隐藏或最小化时 xterm 的解析会被节流，前端记日志就会漏字。

### Added

- **会话日志（后端落盘）**：新增 `crates/app/src/session_log.rs`。连接时按设置打开文件，终端输出先写盘再
  发给界面，因此登录横幅、motd 这类「还没画出第一屏」的输出也在日志里。文件名模板支持
  `{name} {host} {user} {port} {date} {time}`，未知占位符原样保留，拼错能在文件名里直接看见；
  `<>:"/\|?*` 与控制字符换成 `_`，超长按字符截到 120。
- **两个记录范围**：「仅文本」用跨块 ANSI 状态机滤掉 CSI / OSC 等转义序列，换行与制表保留，转义被切成两半
  也不会漏；「含控制码」按远端字节原样落盘，适合要回放的场景。
- **同名策略**：「追加」接着上一份写（重连不丢前文）；「新建」在同一目录另起 `-2`、`-3`（最多 100 个，
  再撞就带日期时间），不会把上一份盖掉。目录为空时落 `%LOCALAPPDATA%\io.portio.desktop\logs\sessions`，
  相对路径当场报错，不猜。
- **连接表单「记录会话日志（可选）」**：开关、日志目录、文件名模板、记录范围、同名文件五项，收在连接弹窗的
  折叠块里，不新增常驻区域；每台机器的设置随会话清单保存（`SessionRecord.log`），再打开时原样回填。
- **更多菜单「会话日志…」**：当前会话有日志就在资源管理器里定位到文件；没开会话说清楚去哪儿开，
  不假装成功。
- **Alpha1 真链路门禁**：`alpha3_e2e.py` 新增 `alpha1` 组 11 条，核模板落盘、中文逐字（UTF-8）、
  仅文本模式零转义字节、登录横幅入日志、断线重连追加不覆盖、`{user}-{host}-{port}-{date}` 展开、
  同名新建另起序号、不勾日志不建文件、菜单入口、日志设置存进清单并回填。整份 e2e 从 66 条扩到 77 条，
  本轮 77/77 通过。
- **Alpha1 证据图**：连接弹窗日志分组浅 / 暗各一张，并入 `docs/shots/manifest.json`；新增
  `scripts/merge_alpha1_shots.py` 按文件名 upsert，并按盘上字节刷新被 e2e 重拍过的老条目。

### Changed

- `crates/core/src/store.rs`：`SessionRecord` 新增 `log: Option<LogRecord>`。此前清单的类型化读写会把
  不认识的字段直接丢掉，日志设置存进去就读不回来；补了「存取往返不丢」的单测。
- `scripts/rc.py` 的 A14 分组加上 `alpha1`，标签写明「会话日志落盘 / 追加 / 模板」。
- 版本进位到 `1.2.7-Alpha1`，`docs/feature-gaps.md`、`docs/site/index.html` 的基线跟到本版。

### Known limitations

- 只记远端输出，不记本地按键；口令提示不回显，因此也不会出现在日志里。
- 日志文件在会话存续期间一直被占用，改名 / 移动要等断开；Windows 同步盘可能提示占用。
- 没有 Xshell 的「连接前询问保存位置」，当前是连接设置里的固定目录 + 模板。
- 「仅文本」会丢掉除 `\r \n \t` 与可打印字符外的字节，不适合当二进制抓包用。

### Fixed

- 更正上一轮审计的结论：「断点续传缺失、是被重写删掉的」是误判。`crates/ssh` 下的续传模块一直存在，`scp` / `sftp`
  都在用它（下载先写 `.portio-part` 再改名，上传对齐远端半截文件）。错因是 `Select-String -SimpleMatch`
  把含竖线的模式当字面量，得到 0 命中。续传不是缺口，本轮不重复做。

## [1.2.6-Alpha10] - 2026-12-07

Alpha9 把 G8 收了命令历史这一半。这一版收另一半：命令栏、撰写窗格、触发规则。三项都按 `docs/decisions.md`
的 D-21 / D-23 重做，不搬 2026-12-05 之前那套 DOM；控件只复用既有 Ant 5 令牌。

### Added

- **命令栏**：会话底部一条 40 高的芯片轨，点芯片发 `cmd + "\r"`；「+」展开表单可命名、可填整条命令，
  空命令不存、同一条命令再存一次就前插去重；上限 20 条，右侧计数写明 `N/20`，一条都没有时留空态提示。
  数据存本机 `portio.quick`，可展开收起，收起后只留一行芯片。`Ctrl+Shift+K` 或菜单「命令栏」开关。
- **撰写窗格**：pane 内贴底常驻抽屉，`Enter` 换行、`Ctrl+Enter` 发送；发送时把换行统一成 `\r` 并补一个尾回车，
  远端按多条命令依次执行。草稿按站点存本机 `portio.draft`，切会话 / 关窗口都不丢。抽屉里的「录制」打开后
  只把终端里敲的可打印字符记进草稿（不记时序、不记方向键与粘贴），再点一次停。`Ctrl+Shift+E` 或菜单开关。
- **触发规则**：最多 40 条、只存本机 `portio.rules`；匹配支持文本与正则两种，动作分标色 / 提示 / 发送。
  标色用 xterm decoration 只覆盖可见行，色取四档（红 / 黄 / 蓝 / 绿），滚出视口就不再贴；提示走条内 toast；
  发送按规则里的命令直发，同一条规则 3 秒冷却、默认不补回车。规则只对已连接会话的新输出生效，
  半行分几次到齐也只在整行凑齐时算一次。`Ctrl+Shift+R` 或菜单开关。
- **Alpha10 真链路门禁**：`alpha3_e2e.py` 新增 `alpha10` 组 17 条，核芯片增删与上限、渲染、点发到后端 input 通道、
  草稿留存与 `\r` 换行、录制字符、规则三种动作、3 秒冷却只发一次、半行拼接只触发一次、40 条上限。
  整份 e2e 从 49 条扩到 66 条，本轮 66/66 通过。
- **Alpha10 证据图**：命令栏、撰写窗格、触发规则浅 / 暗各一张，共 6 张；新增
  `scripts/merge_alpha10_shots.py` 按文件名并入 `docs/shots/manifest.json`，顺带按盘上实际字节刷新被 e2e
  重拍过的老条目（清单从 39 条到 45 条）。

### Changed

- `ui/skins/ant.css`：`.view` 由固定高度改成纵向弹性（`.view.active{display:flex}`，两个 pane 与
  `.term-holder` 都按 `flex` 分高度），终端仍是 `flex:1 1 auto; min-height:0`，命令栏与撰写窗格才贴得住底。
  新增的组件样式全部放在文件末尾一段，间距 8、圆角 4 / 8、控件高 24 / 32，没有新增皮肤专属数值。
- `scripts/rc.py` 的 A14 分组加上 `alpha10`，标签写明「命令栏 / 撰写窗格 / 触发规则」。
- `docs/feature-gaps.md` 的 G8 改为「已落地（1.2.6-Alpha10 收齐）」，基线行数改为 `ui/main.js` 4,645 行、
  `ui/index.html` 596 行；`docs/site/index.html` 的版本串与功能行跟到 Alpha10。

### Known limitations

- 触发规则的标色只覆盖当前可见行：滚出去的命中行不回贴底色，换回来看不到那条颜色。
- 规则匹配在隐藏 / 最小化窗口里不等 xterm 的写回调（实验证实那时解析会被节流到数秒），
  改成按输出文本自己扫行、标色到缓冲里反查最近一行并重试；极端情况下（一秒内滚过上千行）
  标色可能落到最后一条同名行上。
- 录制只收可打印字符，粘贴与方向键不进草稿；这是为了让录制结果能直接当多行命令重放。

## [1.2.6-Alpha9] - 2026-12-07

Alpha8 把终端键位补回后，`docs/site/index.html` 的下一版写的是「命令历史、书签 / 最近目录、配色导入导出」。
这一版按 2026-12-05 之后的新界面重做这三项，不搬旧 DOM，只沿用旧版的行为与数据口径。

### Added

- **命令历史**：每个会话维护独立命令行缓冲，回车时按 `portio.hist` 记最近 80 条，去重且最近在队头；
  `Ctrl+R` / `Ctrl+H` 或菜单「命令历史」打开浮层，支持过滤、↑↓ 选择、Enter 发送、单击只填入。
  写入前先核终端当前行是否真的回显了这段输入，口令提示这类不回显的内容不会进历史。
- **书签 / 最近目录**：文件抽屉 crumb 行新增星标入口，按站点 `${user}@${host}:${port}` 分桶保存在
  `portio.bookmarks`；每站最多 6 个书签、5 个最近目录，远端列目录成功后自动把绝对路径推到最近队头。
  浮层分「书签 / 最近目录」两段，可跳转、取消收藏、清空最近；收藏当前目录时星标点亮。
- **终端配色 `.xcs`**：设置里的终端配色增加到「跟随 / 暗 / 亮 / 自定义」四档，新增「导入 .xcs」「导出 .xcs」。
  解析认 `text`、`background`、`xxx(bold)` 与 `[Names]` 名称；导入后把 16 个 ANSI 色挂到 xterm 的
  `options.theme`，自定义配色不随界面深浅变化。导入 / 导出接回已有的 `scheme_pick` / `scheme_save` 原生文件框。
- **Alpha9 真链路门禁**：`alpha3_e2e.py` 新增 `alpha9` 组 10 条，核真实命令落库、口令不回显、历史过滤、
  书签分桶与跳转、星标点亮、`.xcs` 解析与主题生效、界面深浅不带动终端。整份 e2e 从 39 条扩到 49 条。
- **Alpha9 证据图**：命令历史、书签 / 最近目录、终端配色浅/暗各一张，共 6 张，随 `docs/shots/manifest.json` 记字节。

### Changed

- 设置面板终端配色一行改为四档分段 + 导入 / 导出按钮 + 当前方案名；新增控件只复用既有 Ant 5 令牌
  （8 间距、4 / 8 圆角、32 控件高），没有新增皮肤专属数值。
- `scripts/merge_alpha6_shots.py` 的 A6 清单加入 Alpha9 六张图，`docs/shots/manifest.json` 随 e2e 重拍更新。
- `docs/feature-gaps.md` 的 G8 / G9 / G10 从「无实现」改为「已落地（1.2.6-Alpha9）」；G8 只恢复命令历史，
  命令栏与触发规则仍不在本版范围。

### Known limitations

- 系统原生文件框不能在无头门禁里点确定，`.xcs` 的自动化只覆盖解析、导出文本、主题挂载与按钮接线；
  真文件框的导入 / 导出仍需人工点一次。
- 命令历史只在终端回显后落库，极端情况下「输入后立刻回车、回显还没到」会漏记；这是为了不把口令写进本机历史。
- 命令栏、撰写窗格与触发规则没有恢复，G8 只收了命令历史这一半。

## [1.2.6-Alpha8] - 2026-12-07

Alpha7 收完自检后，又核了一遍「RC8 还没搬回来的终端能力」：查找、分屏、已知主机面板其实都在，
真正缺的是终端复制 / 粘贴键位——这套能力在 `a997e5d` 有过，2026-12-05 界面重写后丢了。
这一版把它补回，并把查找的跨会话状态、已知主机的过滤与复制一起收口。

### Added

- **终端复制 / 粘贴键位**：`Ctrl+Shift+C` / `Ctrl+Insert` 复制选中，`Ctrl+V` / `Ctrl+Shift+V` /
  `Shift+Insert` 粘贴；`Ctrl+C` 有选中时复制、没选中时照发 `^C`。含 `Alt` 的组合不拦，
  `Ctrl+Shift+D/W` 等应用快捷键不被抢。粘贴走 xterm 的 bracketed paste，再经 `onData` 发给远端。
- **剪贴板兜底**：`navigator.clipboard` 被 WebView2 权限策略挡掉时退回 `execCommand("copy")`，
  终端选中、已知主机指纹、路径复制共用同一条路径。
- **已知主机过滤与复制**：面板新增「过滤主机 / 指纹」输入框，可按主机名、端口或指纹片段收窄；
  每条主机增加「复制」按钮，直接复制完整指纹。
- **终端交互真链路门禁**：`alpha3_e2e.py` 新增 `term` 组，实测查找命中与选中、换会话后查找跟随活动栏、
  第二栏按自己的缓冲重算、分屏两栏各占一半且列数回传、剪贴板键位映射 10 条。
- **Alpha8 证据图**：查找浅/暗、分屏浅/暗四张，随 `docs/shots/manifest.json` 记字节。

### Fixed

- **查找不再拿上一栏的命中集选新终端**：查找条记录 `findSid` 与 `findQuery`，切换活动会话时清空命中集
  并按新终端缓冲重跑当前查询；关闭查找时一并清掉选中与查询状态。
- **已知主机过滤空态不再是「还没有记过任何主机」**：有记录但过滤无命中时明确写「没有匹配的主机」；
  删除一条后按当前过滤条件重绘，不再留下已删行。

### Changed

- `scripts/rc.py` 的 A14 从「权限与布局真链路」扩为「终端交互、权限与布局真链路」，
  `ui_group` 读 `term + perm + layout` 三组；`alpha3_e2e.py` 的 `--json` 结果随之多出 `term` 组。
- `scripts/ux_smoke.py` 的已知主机组新增过滤框、无匹配空态、收窄结果、复制指纹四条检查。

### Known limitations

- 自动化只测键位映射与真实鼠标点击复制，不在 e2e 里模拟真实键盘事件进 xterm；
  真键盘手感仍需人工点一次（Ctrl+C 无选中应中断、有选中应复制）。

## [1.2.6-Alpha7] - 2026-12-07

Alpha6 之后，RC 里还挂着 27 条旧界面 `#*-test` 自检：2026-12-05 界面重写后钩子已整体移除，
它们每轮都只能记「未验」，整跑因此永远收不了绿。这一版把这批占位收敛成 6 条现行界面综合检查，
并把两处陈旧门禁文案修掉。

### Added

- **现行界面 6 条综合自检（A7–A14）**：不再逐控件追旧 hash 钩子，改跑两份现成脚本并按 `group`
  字段分组——`scripts/ux_smoke.py` 的 23 条覆盖门厅命中、最近连接、新建表单、设置面板、已知主机、
  导入反馈、提示条、会话面板与 Ctrl+N；`scripts/alpha3_e2e.py` 的 36 条覆盖 G4 队列并发/限速/暂停/取消、
  G5 转发 LAN/local/dynamic/remote、G11 chmod 与布局量测。六组分别对应外壳、设置与快捷键、
  已知主机与提示条、会话面板、队列与转发、权限与布局。
- **一次真跑、多组共用**：`ux_smoke.py` 与 `alpha3_e2e.py` 都新增 `--json`，`rc.py` 每份脚本只拉起一次，
  A7/A8/A9/A12 共用同一轮 23 条结果，A13/A14 共用同一轮 36 条结果；同一条界面不会在不同分组里被量出两个样。
- **设置用后写回**：`ux_smoke.py` 在切主题/强调色前先读 `readSettings()`，跑完用原对象写回，
  回归不再把用户偏好留在暗色或绿色强调色上。

### Fixed

- **`--fast` 文案不再冒充所有跳过项的原因（DT-412）**：`scripts/rc.py` 只有真带了 `--fast` 才写
  「本轮用 --fast 跳过」；计划表里标了不跑的项改为「计划表里标了不跑（不是本轮 --fast 跳的）」，
  控制台后缀也分 `--fast` 与「计划表关闭」两种。
- **说明页黑名单不再拦现有能力（DT-417）**：`scripts/check_site.py` 的 `FORBIDDEN` 去掉「设置里」
  「会话栏」「传输队列」「快捷键一览」「双击会话」「导入会话」「分屏一格」——这些能力都已回到界面；
  只保留确实不存在的入口/路径（设置 → 已知主机/文件面板/运行日志/快捷键、传输台账），顶部 docstring 同步改口径。
- **RC 清单首部不再残留上一轮「没核到的还有」**：`scripts/check_rc_record.py` 同步首部时把旧的未验句一起清掉，
  未验归零的那一轮不会再出现「28 通过 / 0 未验」却还写着 A48 没核的纸面矛盾；补了对应单测。
- **限速对照不再被前一实例退出的抖动误判**：`scripts/alpha3_e2e.py` 的「关掉限速后更快」最多量两次取最快，
  仍要求快于限速轮的 60%，但不会因为上一个 WebView2 实例还在退就把不限速轮拖慢成失败。
- **旧自检单测改为钉「已移除」**：`scripts/test_rc_selftests.py` 的计划表/分发链用例从「必须有那条旧自检」
  改为「不许再有那条例外」，旧 hash 判据的 Verdict/Run/Settings 用例保留，继续钉当年踩过的坑。

### Changed

- `scripts/rc.py` 计划表移除 27 条旧界面占位（跨门厅、会话、设置、查找、分屏等旧自检），
  换入 6 条现行界面组；整跑从「23 通过 / 0 失败 / 27 未验」变为可收绿的 28 项。
- `scripts/ux_smoke.py` 的 `check()` 增加 `group` 字段并随 JSON 落盘；`scripts/alpha3_e2e.py`
  同样按 queue / forward / perm / layout 四段打组，末尾 `--json` 输出与屏幕汇总同源。
- `scripts/rc.py` 顶部仍保留旧 hash 自检的历史判据说明，但计划表与分发链不再调用那批函数；
  新增注释说明它们只作为单测对象存在。

### Known limitations

- A13/A14 共用一次真链路 e2e，需要 2225/2226 与 9415 端口空闲；端口被占时整组判失败，不会退化成「未验」。
- `ux_smoke.py` 的导入检查只验证「有反馈」，不验证真的导入了多少条主机；导入内容的逐条对账仍由手工验收覆盖。

## [1.2.6-Alpha6] - 2026-12-07

Alpha5 收掉了转发页最后一个「只能本机」，这一版只动传输队列：此前的「暂停」是队列级——
只拦新任务，正在跑的那一条会一路跑到文件结束。现在队列每一行都能单独冻住，同一会话的其它任务不受影响。

### Added

- **单任务暂停 / 继续（G4 补强）**：队列行尾新增「暂停 / 继续」按钮。运行中的任务暂停后，
  SFTP 在 32 KB 分片边界停住，进度条与字节数一起冻结；暂停中的任务仍占着它那条通道与并发位，
  不会被后加的任务顶掉。排队中的任务也能先暂停：轮到它时不启动，恢复后按原顺序继续，后面的任务不插队。
  队列汇总改为「N 进行 / N 暂停 / N 等待」。
- **后端按任务令牌挂暂停门**：`sftp_pause_job(job, paused)` 只冻住指定 `job`；四个传输命令统一带上
  `q-<sid>-<uid>` 令牌。暂停门在传输开始前先建好，「刚点开始就点暂停」那一拍不会丢；
  `PauseGate` 每 250ms 醒一次，暂停期间点「取消剩余」也能在 250ms 内生效，不会等到恢复。
- **真链路 e2e 扩到 36 项**：`scripts/alpha3_e2e.py` 的 G4 段新增「运行中暂停后字节不再增长」
  「暂停只冻住选中的一条」「暂停的排队任务没有抢先开跑」「恢复一条后仍暂停的排队任务不启动」
  「两条都恢复后三份都传完」；原队列级暂停保留为 G4-2b。队列亮暗两张证据图按单任务暂停画面重拍。

### Fixed

- **目录下载继承上传取消位**：`sftp_upload_dir` 现在把会话取消位挂到共享 `Files::Sftp` 上，
  取消后同一通道紧接着做目录下载会立刻报「已取消」。`sftp_download_dir` 开跑时重置并把同一个取消位
  挂回共享通道，两类目录传输不再互相污染。
- **暂停门按命令生命周期回收**：改成 `PauseLease` RAII，命令正常结束、取消、远端 mkdir / 单文件
  传输出错都统一删表项；不再依赖每个 `?` 前手写清理，长跑不会攒死令牌。

### Changed

- `ui/index.html` 队列脚注改为「队列暂停只停新任务；要冻住正在传的这一条，用行尾『暂停』——SFTP 会在
  32 KB 分片边界停住。」
- `ui/skins/ant.css` 新增 `.q-act` 40×24 小按钮与 `.q-state[data-s="paused"]` 警告色，只套既有令牌。
- 新增 `scripts/merge_alpha6_shots.py`：把本轮 e2e 重拍的队列 / 转发 / 权限 8 张图按文件名 upsert 进
  `docs/shots/manifest.json`，`shots.py` 整份重写时不会把这批写丢。

### Known limitations

- SCP 会话没有中途暂停能力，行尾「暂停」只在当前文件传完后生效；SFTP 才在分片边界停。
- 整目录传输暂停时占着会话的 `Files` 锁，同会话的文件列表要等恢复或取消后才能继续。

## [1.2.6-Alpha5] - 2026-12-07

Alpha4 把同步与分屏接回界面，这一版只收一个安全口子：转发页此前把绑定地址写死 `127.0.0.1`，
需要给同网段设备用时只能绕开界面。现在把它做成默认关闭的显式开关，默认行为一个字没变。

### Added

- **转发绑定地址显式开关（G5 补强）**：转发页分段控件右侧新增「高级 · 局域网」勾选（远程类型下文案变
  「高级 · 服务器对外」）。不勾仍走 `127.0.0.1`；勾选后才把 `bind_host` 传成 `0.0.0.0`，并在列表里如实回显。
  远程类型额外提示：能否从外部连入还取决于服务器防火墙与安全组。开始成功后勾选自动复位，下一条规则回到只绑本机。
- **真链路 e2e 扩到 32 项**：`scripts/alpha3_e2e.py` 转发段新增五项判据——默认不对外、远程文案切换、
  勾选后返回 `0.0.0.0`、`netstat` 里真有 `0.0.0.0:<port>` 监听、开始后开关复位；回环字节仍走真 `direct-tcpip`。
  新增 `portio-light-forward-lan.png` / `portio-dark-forward-lan.png` 两张勾选态证据图，转发页原有亮暗两张按新布局重拍。
  清单用 `scripts/merge_alpha5_shots.py` 按文件名 upsert，`shots.py` 整份重写时不会把这批写丢。

### Changed

- `docs/shots/manifest.json` 按文件名 upsert 两张新图并更新转发页两张的字节数，清单版本随本版进位。
- `docs/feature-gaps.md` 的 G5 行补上「绑定地址默认关闭、按需显式开启」，不再写「固定 127.0.0.1」。

## [1.2.6-Alpha4] - 2026-12-07

Alpha3 把传输、转发、权限补齐，这一版补的是**「两台机器对着看、一个目录跟着改」**。按
`docs/feature-gaps.md` 的排期落地 Alpha4 范围：G6 + G7。同步后端（计划 / 应用 / 取消 / 守护）
一直在注册、前端一次没调；分屏在界面重写时整段丢失。这一版把两件事接回界面，判据仍落在真链路。

### Added

- **同步面板（G6）**：文件抽屉 crumb 行新增 `#d-sync` 图标按钮，「更多」菜单新增「同步…」。
  面板按会话给方向（上传 / 下载 / 双向合并）、本机与远端两个根目录、逐项计划：
  `新增 / 更新 / 覆盖 / 建目录 / 冲突 / 类型冲突` 各带色标，右侧汇总「要动 N 项 · 文件数 · 大小 · 目录数」
  与「N 个冲突跳过」。默认不碰目标端较新的文件，只在勾选「目标端较新也覆盖」时替换；覆盖是**这一次**的强制执行，
  跑完自动收回，避免下一轮又列同一批。进度按 `sync-progress` 的字节数走，文件边界不跳；「取消同步」在当前文件传完停，
  文案如实说「已取消，传完的保留」。
- **守护上传（G6）**：同一面板里的常驻卡片。开启后每 1.5 秒扫一次本机根目录，只传**开之后新改**的文件；
  删除不同步、远端改动不覆盖，首次全量仍走「开始同步」。状态挂在会话上，面板关了也继续跑，抽屉图标亮起并带 tooltip；
  前端每 2 秒轮询 `sync_watch_status`（后端无推送），显示已传条数 / 字节 / 最近一次文件名，停止按钮在 `stopping`
  期间禁用并显示「停止中…」。
- **会话分屏（G7）**：顶栏 `#btn-split`（第二台会话起出现）与 `Ctrl+\` 切换。两个会话同屏各占一半，
  活动栏顶部有 2px 主色线；点另一栏终端即切活动会话，标签、抽屉目录、键盘一起跟过去。分屏开着时点第三台标签，
  替换的是**当前聚焦栏的对面栏**；关掉分屏中的一栏会先退出分屏、另一栏占满。分屏后每栏重新 `fit()`，
  真实 `cols / rows` 通过 `ssh_resize` 回传（实测 163 → 81 / 81），远端 shell 不会按整窗宽度折行。
- **真链路 e2e**：`scripts/alpha4_e2e.py` —— 复用 alpha3 的真 SSH/SFTP 服务端（2235）+ 真 echo 端口（2236），
  通过界面自身函数跑完 G6 / G7：计划状态与服务端文件时间对照、跑完按磁盘字节核对、限速下取消后远端文件不足整份、
  守护上传只传新改文件、分屏宽度与 `cols` 实测。28 项全过，落 4 张证据图（分屏 / 同步计划 / 守护上传各亮暗一套）。
  清单用 `scripts/merge_alpha4_shots.py` 按文件名 upsert 进 `docs/shots/manifest.json`，`shots.py` 整份重写时不会把这批写丢。

### Fixed

- **取消过同步的会话，此后守护上传永远失败**：两者共用会话级 `AtomicBool` cancel 位，`sync_cancel` 置 true 后
  `sync_watch` 上传不重置，每次都在第一个文件上报「协议错误：已取消」，远端只剩 `.portio-part`。
  现在 `sync_watch_start` 先清位并把同一个 `cancel` 交给守护循环，每次上传前再清一次；
  用户正在传的那一份仍由它自己的循环看着，取消语义不变。
- **同步面板标题下的会话名挤在标题行**：`#sy-who` 从 `modal-head` 移到 body 顶部单起一行，长主机名不再和「同步」抢宽度。

## [1.2.6-Alpha3] - 2026-12-07

Alpha2 把文件栏补成能干活，这一版补的是**「传得动、转得通、改得了权限」**。按 `docs/feature-gaps.md`
的排期落地 Alpha3 范围：G4 + G5 + G11，都是后端早就注册、界面一次没调的能力。

### Added

- **传输队列（G4）**：`#d-queue` 图标按钮（沿用 crumb 行 32×32 命中区）+ 未完成计数徽标；`Ctrl+J` 开关。
  面板里并发 1 / 2 / 4、总限速 0 / 1 / 5 / 10 MB/s、暂停 / 继续、取消剩余、清空已完成；每条一行：
  方向、文件名、会话名、已传 / 总量、进度条、百分比、状态。单条、多选、整目录、拖放上传全部先入队再按序放行。
  偏好（并发 / 限速）落 `localStorage["portio.queue.pref.v1"]`，重开还在。
- **端口转发页（G5）**：会话面板拆成「会话 / 转发」两页。转发页能建 local / remote / dynamic（SOCKS5）三类规则，
  绑定地址固定 `127.0.0.1`（不放开 `0.0.0.0`）；端口填 0 由系统分配，列表回显**实际**端口；可在列表里停止；
  建不起来时把后端原话就地写在 `#fwd-hint`，不弹到别处。
- **远端权限（G11）**：文件右键菜单新增「权限…」，弹窗里 3×3 rwx 勾选与三位八进制双向联动，
  预设 755 / 644 / 600，多选可批量应用；八进制按 `parseInt(x, 8)` 换算，越界（>777）由后端原话拒绝。
- **真链路 e2e**：`scripts/alpha3_e2e.py` —— 本机起真 SSH 服务端（2225）+ 真 SFTP + 真 echo 端口（2226），
  通过界面自身函数跑完 G4 / G5 / G11，再站到服务端磁盘与事件流核对；25 项全过，
  落 6 张证据图（队列 / 转发 / 权限，各亮暗一套）。

### Fixed

- **SOCKS5 域名请求（ATYP=3）会一直卡住**：`serve_socks` 读完域名长度字节后，把 1 字节长度留在缓冲里，
  又把整段（长度 + 域名 + 端口）重读了一遍，多等一个字节永远等不到，客户端表现为「连上了但没回包」。
  改成长度字节单独保存、只补读域名与端口。浏览器/系统代理默认都发域名，这条不修，动态转发等于不可用。
- **并发开 SFTP 子系统偶发失败**：个别服务端（paramiko 模拟端、部分 NAS）在两条传输同时开子系统时会漏答一次
  版本协商，8 秒超时后整条任务失败。传输路径改用 `open_sftp_for_transfer()`：只对「没有响应 SFTP 子系统」
  重开一次，真没装 sftp-server 的主机仍按原逻辑一次失败后转 SCP，不会白等两遍。
- **e2e 默认测的是安装目录那份旧包**：`ux_smoke.EXE` 在没给 `PORTIO_EXE` 时取 `%LOCALAPPDATA%\Portio`，
  版本串对不上，验的其实是上一版。`alpha3_e2e.py` 改为默认取仓库 `target/release/portio-app.exe`。
  同轮还修掉证据图清单：`scripts/merge_alpha3_shots.py` 按文件名 upsert，`shots.py` 整份重写不会再把它写丢。
- **A49 重写清单首部会漏掉这轮才变成未验的编号**：`check_rc_record.py` 的 `compose_header` 只跟着数字走，
  人手写的那段没点到的编号（本轮 A36 / A43 从「已验」翻成「exe 不是本版构建」）就漏在纸面外，
  整跑每轮都红在同一处。现在按成绩单把没点到的补一句「没核到的还有 Axx」，两条单测钉住。

## [1.2.6-Alpha2] - 2026-12-07

Alpha1 补的是更新链路的解析，这一版补的是**文件栏的手**。界面重写时把文件操作整段丢了，后端的
`sftp_remove / sftp_rename / sftp_mkdir / local_* / sftp_read_text / sftp_write_text` 一直在注册、前端 0 次调用，
文件面板只能看不能改。这一版按 `docs/feature-gaps.md` 的排期落地 Alpha2 范围：G1 + G2 + G3 + G12。

### Added

- **远端 / 本机同一套文件操作**：新建文件夹、重命名、删除。入口三条——行尾「更多」按钮、右键菜单、
  键盘（`F2` 改名、`Del` 删除、`F5` 刷新、`Ctrl+Shift+N` 新建、`ContextMenu` / `Shift+F10` 开菜单）；
  抽屉里新增一颗 `#d-mkdir` 图标按钮。多选删除串行执行，失败项汇总进提示。
- **删除确认**：`#confirm` 弹窗写明「删除后不可恢复，不进回收站」；目录按「整个目录连内容」提示。
- **远端文本就地编辑**：双击远端文件按 WinSCP 口径进编辑（本地文件双击仍是上传），`Ctrl+S` 写回原路径并刷新；
  二进制或超 4 MiB 拒绝打开并给「下载」出路；有改动关闭先问「放弃改动」。
- **更新通道预发布提示（G12）**：装的是预发布版时，「稳定版」按钮置灰并写明「稳定通道暂无正式版，检查已走预览通道」，
  启动时把遗留的 `stable` 偏好改写为 `preview`。
- **真链路 e2e**：`scripts/files_e2e.py` 在本机起真 SSH/SFTP 服务端，通过界面自身函数跑完 G1/G2/G3，
  站在服务端磁盘核对结果，兼验 G12；11 项全过，并落 5 张证据图。

### Fixed

- **删除参数名对不上，整条删除必失败**：前端写 `is_dir`，Tauri 2 按 `isDir` 匹配 Rust 的 `is_dir`，
  后端直接判 `missing required key isDir`。改成 `isDir` 后远端与本机删除才真的走通。
- **SFTP 删目录不递归**：`Sftp::remove` 对目录只发一次 `remove_dir`，非空目录必被服务端顶回 Failure，
  而界面文案与 SCP 回退路径（`rm -rf`）都是递归口径。改成先摊平整棵树、再自底向上删。
- 右键菜单位置按点击点计算并夹在视口内（`.menu` 自带 `right:96px`，不改 `right:auto` 会被拉宽）。
- 截图证据并入 `docs/shots/manifest.json`：新增 `scripts/merge_e2e_shots.py`，因为 `shots.py` 每次整份重写清单、
  只知道自己那 12 张，e2e 拍的 5 张会被写丢；这个脚本按文件名 upsert。

## [1.2.6-Alpha1] - 2026-12-06

功能缺口还大，这一轮不转正：版本号按 patch 进位到 `1.2.6`，预发布阶段回到 `Alpha`，不再继续攒 RC。
同时补掉一处会让「换回 Alpha」当场变成故障的解析漏洞——更新面板原来只认 `-RC<数字>`。

### Fixed

- **更新面板只认 RC**：`updParse` 的正则写死 `-RC(\d+)`，换成 `1.2.6-Alpha1` 之后解析返回 null，
  界面会把「查到新版本」显示成「版本串读不出来」，或者干脆判不出新旧。改成同时认 `Alpha / Beta / RC`，
  同基数排序 `Alpha < Beta < RC < 正式版`、同阶段比编号；`updChannel` 的默认通道也改成「装的是预发布就看预览」，
  不再只匹配 `-RC`。

### Changed

- **Alpha 也发包了**：`scripts/release_gate.py` 原来按「Alpha 只打 tag、RC 起才发包」判定，这一版改成
  Alpha 与 RC 都发预发布包（正式版才进 Latest）。否则退回 Alpha 之后，装着的版本收不到任何新包——刚接回来的
  更新链路等于白接。判定与 17 个单测（`scripts/test_release_gate.py`）一起改，`release.yml`、README、
  `docs/decisions.md`（D-28）、`docs/press-kit.md` 与发布清单同步。
- 七处版本号统一为 `1.2.6-Alpha1`（`Cargo.toml`、`Cargo.lock` 三个 workspace crate、`package.json`、
  `crates/app/tauri.conf.json`、`ui/index.html`、`docs/site/index.html`），由 `scripts/version.py` 推算、
  `scripts/set_version.py` 落盘，`scripts/check_versions.py` 报 7 处一致。

## [1.2.5-RC6] - 2026-12-06

RC5 把更新链路接回来之后，第一次真机更新（RC4 → RC5）跑通了全流程：检查到 `v1.2.5-RC5`、
四个镜像下载、边下边比大小、下完核 SHA256、静默安装、装完自己起来，注册表与进程都是 RC5。
这一版只收 RC5 的两处排版问题，并把那次真机结果写进记录。

### Fixed

- **「软件更新」把按钮挤成两行**：这一块以前按 320 宽排，`稳定版 / 预览版` 段选 + 检查周期下拉 +
  「检查更新」本来就超了，检查按钮单独掉到第二行。放到 400（弹窗内容宽 472，标签 60 + 间距 12 之后还剩 400），
  一行排得下。
- **标签跟着整块垂直居中**：`软件更新` 这个词以前对齐到这块的中线，比第一行「当前版本」低半截；
  改成这一行顶部对齐，标签补 7px 内距，和状态行同一基线。

## [1.2.5-RC5] - 2026-12-06

「更新」这件事在 1.2.4-RC9 的界面重写里被整段删掉了：后端 `updater.rs` 一直在，前端一次都没调过，
`ui/app.js` 连同检查 / 下载 / 安装的状态机一起删，新界面只剩一个设置面板——于是装着的 RC4 永远查不到 RC5。
这一版把链路按「检查 → 下载 → 安装 → 重启」接回来，并补掉两处会让它「看起来还是坏的」的坑。

### Added

- **设置面板的「软件更新」**：当前版本行、稳定 / 预览通道段选、检查更新、下载并安装、打开安装包、
  进度条与说明行、查不到时的 Release 页兜底。七处版本号仍只认一个来源（页脚 `.ver`），
  装的是 RC 就默认看预览通道，不会一开就「查不到」。
- **更新模块（`ui/main.js`）**：`parseVer / cmpVer`（正式版高于同基数 RC）、按平台选包
  （Windows `x64-setup.exe`、macOS `universal.dmg`、Linux `.AppImage`/`.deb`）、
  `releases?per_page=30` 双通道挑最高版、`api.github.com` 直连失败再走 `gh-proxy.com` 同一份 JSON、
  四个镜像「国内优先、直连兜底」。只接受带 `sha256:` digest 的包——没法校验的不下载。
- **端到端测试口** `window.__portioUpdate`（state / check / start），截图脚本与门禁从这里发起真实检查。

### Fixed

- **稳定通道在「只有预览版」的仓库上必然失败**：`releases/latest` 对全 prerelease 的仓库不给结果，
  现在稳定通道走列表过滤，过滤后为空就给中文说明「稳定通道还没有正式版，切到预览版再查」，
  不再把「查不到」当成「已是最新」。
- **静默安装后不再指望 NSIS 的 `/R` 拉起新版**：`/S` 没有结束页，`/R` 全看安装器心情。
  改成启动安装器后由独立 PowerShell 看门进程 `Wait-Process` 等它退出，再按原路径 `Start-Process`；
  十分钟还没退（卡在报错框）就不拉，避免和安装器抢同一个 exe。

## [1.2.5-RC4] - 2026-12-05

RC3 之后补 A31 时发现：出发布截图的 `scripts/shots.py` 早在 2026-12-05 的前端重写（`2d53fa2`）
里就随旧界面一起删了，而 `docs/shots/manifest.json` 还停在 `1.2.4-RC4`，press-kit 一直拿旧界面当本版物料，
A31 每轮只能报未验。这一版把出图脚本按新界面重写、十二张重出到本版；出图过程里又撞到一条 Win 上肉眼可见的
横向滚动条，一并修掉。

### Fixed

- **已知主机面板常驻一条横向滚动条**：`.list li` 用 `margin: 0 -8px` 把 hover 底色吃到面板两边，
  列表一旦 `overflow: auto`，这 16px 负外边距就成了横向溢出——Win 上常驻一条横向滚动条，空态也躲不掉
  （实测 `scrollWidth 488 / clientWidth 480`）。给 `.hosts` 补 `overflow-x: hidden`（`ui/skins/ant.css`）。

### Added

- `scripts/shots.py`：发布截图生成器，六场景（门厅 / 新建连接 / 更多菜单 / 设置 / 已知主机 / 会话面板）×
  深浅两套，走真安装版的 WebView2 调试口出图，顺手写 `docs/shots/manifest.json`（版本号 + 每张字节数）。
  跑前把 `theme.txt` / `sessions.json` / `known_hosts` 按字节存下，跑完收进程再原样收回。
  不截焦点框、不截 hover 底色：截前先 `blur()`、把鼠标移到空白处。

### Changed

- **A36 不再把「文档还没换过来」判成界面空壳**：target 的 url 已经是 `tauri.localhost`、文档却还是上一份
  `about:blank` 的那个相位（`readyState=complete`、`bodyLen=0`、`title=''`），整跑里刚收完 A33/A50 的进程就
  撞上过，第 5 秒读到空壳直接判红。改成「空壳不算读完」，接着等到达上限（`scripts/rc.py`）。
- **A48 不再一条 tag 问一次 Release**：`gh release view <tag>` 一条四五秒，记录里二十来条 tag 就是一百多秒，
  把 `rc.py` 给的 180 秒上限顶穿（实测单项 103 秒，整跑直接超时崩在 A48）。改成两问：仓库 slug 一次、
  `releases?per_page=100` 一次，之后按 tag 查表；问不到就退回逐条问（问不到不等于没有）。
  同一条 tag 的 git 事实也只问一次，判红那句照样逐条写（它带「第 i 条」），NOTE 每 tag 只说一遍。
  实测 159 秒 → 35 秒。
- **发布截图重出到 1.2.5-RC4**：`docs/shots/` 里十张首发图替换为 1180×690 @2x 的当前界面（12 张：六场景 × 深浅），
  清单版本戳跟着走到本版，A31 从「这套图是 1.2.4-RC4 那一版的」变成逐张核字节。

## [1.2.5-RC3] - 2026-12-05

RC2 之前所有「能连上」的证据都来自界面断言：点一下、看提示条变了、看 DOM 里有没有话。
一次真握手都没发生过。这一版把假服务端换成真的 SSH 服务端（真主机密钥、真口令与公钥认证、
真 PTY + shell、真 SFTP 子系统），让产品照原路径去连，一路把三个真缺陷连出来了。

### Fixed

- **勾了「记住口令」，重启照样弹补全框**：`SessionRecord` 里根本没有 `remember` 这个字段，
  前端写了、Serde 读进来就丢，写回清单时静默消失。现在补上 `remember: bool` 与
  `jump: Option<JumpRecord>`（跳板机的 host / port / user / keyfile，**口令不进清单**），
  旧清单没有这两个字段也照常解析（`crates/core/src/store.rs`，附两条单测）。
- **跳板机口令被明文写进会话清单**：后端开始保留 `jump` 之后，原先整段写进清单的 `jump`
  就成了明文泄漏。改成清单只存四段连接信息，口令走凭据库单独一键；取不到跳板机口令时
  打开编辑表单而不是静默直连，取消「记住口令」两条凭据一起忘掉（`ui/main.js`）。
- **主机密钥变更提示条的动作钮点了没反应**：`clearFacts()` 把「复制新指纹」按钮连同那行
  `<dd>` 一起删掉，`hideAlert()` 再 `$("alert-copy").hidden = true` 就抛 null，中断在
  「指纹清完、条还没收」的中间态，表现为条关不掉、按钮点了没反应、`hosts_trust` 一次都没发出去。
  改为收起前先把按钮挪回 `#alert-more`，隐藏时对空节点加判（`ui/main.js`）。

### Added

- `scripts/ssh_e2e.py`：真协议端到端——用 paramiko 在本机起真的 SSH 服务端（口令 + 公钥、
  PTY + shell、SFTP 子系统），产品按原路径连，服务端实录每一次 auth / pty / shell / sftp。
  四段 15 条断言：口令登录 + 会话归零、记住口令后重启直接连、私钥认证、指纹变更 → 信任 → 重连。
  跑前把 `sessions.json` / `credentials.json` / `known_hosts` 按字节存档，跑完原样收回。

### Changed

- **A49 不再需要人手抄数字**：以前它在整跑循环里就比对清单首部，可成绩单要等所有项跑完才落盘，
  所以读到的永远是上一轮，每轮必红一条、还得手工改一遍首部再单项复跑。现在整跑把 A49 摘出来：
  其余项跑完 → 落成绩单 → 按成绩单重写 `docs/rc-checklist.md` 首部（只改日期、版本、项数、三个数、
  耗时、退出码，后面人手写的未验说明原样留着）→ 再跑 A49 → 把 A49 自己并进成绩单与首部。
  同步器是 `scripts/check_rc_record.py --sync`，格式化口径只有一份。

## [1.2.5-RC2] - 2026-12-05

### Added

- **会话管理**：顶栏常驻「会话」（`Ctrl+P`）打开命令行式面板，分「已打开 / 已保存」两组。已打开的切标签；已保存的按记录直接连（私钥直连、记住过口令的自动取，否则就地补全），行尾 hover 出编辑/删除，删除仍是两步确认。搜索按名字、用户名、主机过滤，长名字省略号收口。终端里换机器不用退回门厅。
- `scripts/ux_smoke.py` 增 6 条：搜索框可见且占满宽、面板能开、搜不到有空态、长名字不撑宽、Esc 关面板、面板内提示条展开后高度自洽。

### Changed

- **指纹变更提示条改成「一行结论 + 可展开详情」**：默认一行说完（旧 x · 现 y），点「核对指纹」在当前条内展开地址/旧/新三行完整值，行尾「复制新指纹」直接复制，不必切到「已知主机」面板另找一遍；展开后条高实测回写 `--alert-h`，抽屉与终端跟着让位。
- 提示条不再把两个完整 SHA256 塞进一行说明，动作钮与关闭钮各就各位。

## [1.2.5-RC1] - 2026-12-05

### Fixed

- **主机密钥变更那条提示条是坏的**：说明文字里塞了两个完整 SHA256，一行放不下；动作钮没有 `flex:none`、没有 `nowrap`，被压成「信任并／重连」两行，撑出 32px 的条外，还和右上关闭钮叠在一起。改为：说明只留前 8 后 6（完整指纹挂 `title`，悬停可看），条高随内容走（`min-height` + 实测高度回写 `--alert-h`，抽屉定位跟着变），动作钮 `flex:none` + `white-space:nowrap` 单行贴右、与关闭钮互不重叠。
- 断线重连这类短提示共用同一条，动作钮同样单行；`showAlert` 支持 `title`，重置时清空，避免上一条的指纹残留。

### Added

- `scripts/ux_smoke.py` 增第 16 条：注入一条与指纹变更等长的说明，断言动作钮单行、完整留在条内、不与关闭钮重叠、条本身不横向溢出。

## [1.2.4-RC10] - 2026-12-05

RC9 装上去"根本没法操作"不是手感问题：整块会话容器 `.views` 是 `position:absolute;inset:0`
的空 div，叠在门厅之上接管了鼠标，输入框只有自动聚焦还能敲字，其余点哪儿都没反应。
这一版先把这条修掉，再把 RC9 一次性撤掉的能力补回主路径。

### Fixed

- **门厅点不动**：`.views` 空容器压住整个门厅，鼠标命中落在它身上，连接钮、最近连接、文件入口全部失效。改为容器 `pointer-events:none`、会话本身 `auto`（`ui/skins/ant.css`）。
- **装完一台机器都没有**：清单只写成功了 `sessions.json.tmp`，读路径只认正式文件，于是开局就是空态。读不到正式文件时先把可解析的 tmp 扶正（rename，失败退 copy），坏 tmp 原地不动、不改名不删（`crates/app/src/session_store.rs`，附单测）。
- 没设名字的连接把地址印两遍（`root@10.0.0.9  root@10.0.0.9`）：名字为空时地址只出一次。
- 主机指纹变了只有一行红字、没有出路：给「就是这台，信任并重连」，信任后自动重连（`hosts_trust`）。

### Added

- 新建 / 编辑 / 删除连接的完整表单：名称、地址、端口、用户、口令或私钥、跳板机四段、记住口令；口令留空转成连上再问，不硬连报错。删除要二次确认。
- 设置面板回来了：主题（跟随系统 / 亮 / 暗）、界面字号、密度、强调色（蓝青绿橙紫，默认蓝）、终端字号与终端配色；改动即时落到已开终端。
- 已知主机面板：直接看 `known_hosts` 路径与条目，可单条移除。
- 三种导入入口：`~/.ssh/config`、Xshell 会话目录、WinSCP 配置，结果一行汇总（导入几条 / 跳过几条），失败给出具体原因而不是沉默。
- 终端查找：Ctrl+F，命中数、上/下一个、回车走下一个。
- 快捷键：Ctrl+N 新建、Ctrl+, 设置、Ctrl+F 查找；Esc 按 查找→菜单→表单→设置→主机→凭据→抽屉→提示 的层次逐层关。
- `scripts/ux_smoke.py`：真窗口点一遍的可用性走查，第一条就是命中测试（控件中心点 `elementFromPoint` 必须落在自己或子节点上），"看得见点不着"当场红。当前 15/15。

### Changed

- RC9「界面设置面板随重写移除」的决定作废：主题、字号、密度、强调色、终端配色全部恢复，取值仍走 Ant Design 5 令牌。

## [1.2.4-RC9] - 2026-12-05

### Changed

- 界面推倒重写：从「四套皮肤共用一套骨架」改成单一 Ant Design 5 语汇的门厅式界面——提示符就是入口（`ssh root@host -p 22`），连上之后终端原地接管，文件变成浮层抽屉。前端由 14,244 行收缩到 `ui/main.js` 978 行 + `ui/skins/ant.css` 423 行，四皮肤体系与令牌层整体移出仓库。
- 界面常驻部分压到 32px 一行，会话与文件域绑定：一个标签就是一台机器，传输进度归到标签上，不再单独占一条状态栏。
- 文件抽屉可在远端 / 本机之间切换，两侧同一套列表与行高；上传不再绕对话框。
- 下载默认落到会话记忆目录，本机栏起手就停在同一处。
- 门厅页脚新增版本串，装的是哪一版能直接看见。

### Added

- 文件栏多选与批量传输：Ctrl / Shift 多选、Ctrl+A 全选、目录整棵上传与下载；串行排队，单项失败不中断其余项，底部一行汇总「下载 3 项」。
- 系统拖入即上传：从资源管理器拖文件进窗口，整窗虚线覆盖层写明落点，松手即传到当前远端目录。
- 远端文件可拖出到资源管理器，拖到桌面或文件夹即落地。
- Ctrl+L 把面包屑变成路径输入框，回车直达、Esc 退回。
- 断线后界面上给「重连」按钮，复用内存里的凭据，不必重敲口令。
- 传输过程中可取消：文件栏与标签页都有入口。

### Fixed

- 空闲 SSH 会话被 30 秒判死：改用 keepalive 探活，只有真断线才报，并给出可读原因（`crates/ssh/src/client.rs`）。
- 假在线：russh 读循环里 `read_half` 返回 `None` 时没有补发 `Closed`，界面显示仍在线、其实已经断了。现在补发事件（`crates/ssh/src/client.rs`）。
- 单文件传输取消无效：取消标志只在文件边界检查，单个大文件会一路跑完。`Sftp` 挂 `AtomicBool`，32 KB 分块循环内检查（`crates/ssh/src/sftp.rs`）。
- 每次进度刷新都重建整条标签栏，固定位置点「取消」点不动：`renderBar` 改为按签名增量更新，签名不变就不重排（`ui/main.js`）。
- 目录传输多传一层父目录：改为只传所选目录本身（`crates/ssh/src/sftp.rs`）。
- 连接成功后旧的错误条不消失；本机栏起手落在错误目录（`ui/main.js`）。
- 首窗尺寸按主显示器逻辑可用区收口，小屏与高缩放下窗口不再顶出屏幕。
- 门厅在会话清单为空时会铺出三台示例机器（本来是截图态用的种子），首启点下去只能连到不存在的主机：现在只有带 `?demo=1` 的截图态才铺，真实空态如实写「还没有连过任何机器」。
- 重写后会话清单读坏时没人急救：新前端只调 `sessions_read`，而这条读路径不做另存，坏档下一步就会被存盘整份盖掉。改为读不懂先 `salvage_broken` 另存成 `sessions.json.broken-<毫秒>` 再回空清单，并把副本名交回界面，门厅提示条写明「已另存为 …，这次从空清单开始」（`crates/app/src/session_store.rs`、`ui/main.js`）。
- 回归判据跟着新界面对齐：A28 从「逐项比对设置面板」改成核说明页（版本串三处以上、目录与章节双向对齐、越界承诺与点名的文档路径）；A36 从旧骨架的 `findScan` 与终端对象改成门厅的真信号（版本串、样式表令牌、`#gate`/`#go`、DOM ≥ 3000）；`rc.py` 里 A2 实际跑的还是重写前那个前端文件名（早已不存在），改为 `ui/main.js`。

### Removed

- 四皮肤（HIG / Fluent 2 / M3 / Ant）并行体系、令牌层与设计物料目录整体移出仓库，界面只剩一套。
- 界面设置面板（主题 / 密度 / 字号 / 强调色 / 终端配色）随重写一并移除，亮暗改为跟随系统。

## [1.2.4-RC8] - 2026-12-04

### Added

- M3 皮肤的文件栏收起点不再是一条空栅格：收起态留 48px 竖把手条（文件夹图标 + 「文件」+ 展开箭头），点它或聚焦后按 Enter / Space 即展开。把手条就是那块面板本身收窄，不是另起一个按钮——展开后是同一元素变宽，与「折叠态就是图标轨本身」的口径一致。
- 新增令牌 `--files-rail-w`：`:root` 0px、M3 48px、其余皮肤 0，收起宽只从令牌读。48 的来由是把手内容实测占 40px（32 图标块 + 两侧 4 内距），且与左轨 `--panel-rail` 同尺、高于 HIG 44 的命中下限。

### Fixed

- 收起态终端右缘少算一份中缝的门禁口径：收起宽为 0 时右栏整条消失、中缝不存在，期望值改为「右边距 + 收起宽 + （左轨存在时）中缝」。`scripts/check_panels.py` 断言 460 → 496 条。
## [1.2.4-RC7] - 2026-12-03

### Fixed

- 主窗口四角是直角：窗口用 `decorations(false)` 自绘标题栏，但从没向 DWM 要过圆角。无装饰窗口（WS_POPUP）的 `DWMWA_WINDOW_CORNER_PREFERENCE` 默认是 `DWMWCP_DEFAULT`，Windows 11 不会替它圆，于是整窗画成方角。窗口建好后显式设 `DWMWCP_ROUND`（2），半径跟随系统（Windows 11 上是 8px），最大化时由 DWM 自动取消；真机读回属性值 2。
- 界面字比同类软件小：默认档正文 13px、次级文字 11px、文件行 10–11.5px，在 1080p 屏上偏细。默认档整体上移一档（正文 14、表头 13、次级 12、文件行 12.5），设置里的「大一号」跟着顺移到 15 / 13 / 16 / 20 / 24，两档都保留。

## [1.2.4-RC6] - 2026-12-03

### Fixed

- 文件面板固定后拖不动、宽度调不了：`--files-w` 改了，但列宽是同步那一刻写进内联的 `grid-template-columns` 快照，拖动回调只改变量、没有人重写快照，把手有反馈、面板宽度纹丝不动。改为所有改宽度的路径都经 `applyFilesCols()`（变量是唯一来源，列宽是它的投影），拖动即时生效并钳在 300–480。
- 点「互换」/ Ctrl+Shift+X 之后文件面板宽度错位：内联列宽固定按「终端在前」的列序写，换边后面板落到 `1fr` 那一列上。现在按 `flip` 重写列序，换边后宽度仍是被拖出来的值。

### Added

- 文件面板宽度会被记住：松手落盘 `portio.filesW`，重启按上次的宽度打开；手拖过的宽度不再被切换皮肤盖回规范值（与会话栏同一套 `WManual` 口径）。

## [1.2.4-RC5] - 2026-12-02

### Fixed

- 会话列到 30 条时行被压到 16px、第二行 `host:port` 整条消失：`.sess-row` 作为 `.sess-main` 的 flex 子项默认 `flex-shrink:1`。改为 `min-height:var(--panel-row)` + `flex:0 0 auto`，行保持原高，由容器滚动承担溢出。
- 文件面板路径 / 大小 / 时间、会话副标题、折叠轨「+N」在四皮肤两主题下对比度只有 2.4–4.4：`--text-3` 原按 `--surface` 校到 4.70，但这些字实际落在更亮的次级实底上。改为按各皮肤**最不利实底**反解（hig `#a0a0a7`/`#616d7c`、fluent `#9e9e9e`/`#6b6b6b`、m3 `#8c9794`/`#606c68`、ant `#989898`/`#6b6b6b`），并去掉 `.sess-row .meta` 的 `opacity:.9`。
- 主操作按钮上的字（HIG/Fluent/Ant 白字 4.30、M3 深 4.04 / 浅 3.07）不足 4.5：新增 `--accent-solid` / `--accent-solid-fg` 两支「实心按钮专用」令牌，实底压到 `#128376` 配白字（4.63）；`--accent` 不动，文字、描边、选中底观感不变。M3 保留 tonal 淡底、按钮文字改走正文色（深色 7.75 / 浅色 12.5）。复测 8 皮肤主题 0 违例。

### Added

- 新建连接可命名：表单首位加「名称（可选）」，留空则用 `用户名@主机` 作为默认名。
- 会话可在列表里直接改名：右键「重命名」，或双击名称就地编辑；Esc 放弃、Enter / 失焦落盘，清空回退默认名。改名不刷新最近使用时间，不打断排序。
- 折叠轨缩略格首字与列表名同源，自定义名后缩略格随之变化。

### Changed

- 列表里的默认名拆分显示：宽度不足时先缩用户名、保住 `@主机`，不再从尾部省略把 IP 切掉。

## [1.2.4-RC4] - 2026-12-01

### Changed

- 间距不再"哪块看着不对就补哪块"，改成按规范的刻度重建：令牌表原本是 1px 连续档的别名表（`--gsp-1` 到 `--gsp-28` 每个整数都有），等于没有刻度，各区块各挑一个相邻值，拼在一起就没有节奏。这一版把刻度收敛成 `1 / 2 / 4 / 6 / 8 / 10 / 12 / 16 / 20 / 24`：面板内距走 4 的倍数，控件内部保留 2 的倍数；`3 / 5 / 7 / 9 / 14 / 18 / 28` 全部按最近刻度改写并从令牌表下线，306 处引用无一遗漏。
- 面板层只引用 5 个语义令牌，不再各区块自选：`--inset-panel` 12（面板左右内距）、`--inset-row` 6（行内左右，文字线 = 12 + 6 = 18）、`--gap-block` 12（块之间）、`--gap-inline` 8（块内）、`--gap-icon` 6（图标↔文字）。
- 会话栏拆掉"第二套真值"：删除 v3.3 的整段覆盖规则（19 条），合并进唯一的会话面板真值块；基础规则里 `.sess-actions` / `.sess-quick` / `.sess-search` / `.sess-group` / `.sess-row` / `.rail-head` 的数值声明归零，只留结构与悬停。原来同一文件里 42 处选择器被定义 2–4 次，本版剪掉 92 条被后续同选择器覆盖的死声明。
- 逐区块对齐：状态栏 `padding 14→12`、`gap 16→8`、右组 `16→6`；工具组按钮之间 `6→8`；终端/文件卡头图标↔文字 `4→6`；分段控件图标↔文字 `5→6`；设置页字段之间 `12/14/16 混用→12 一律`。
- 审计过程与实测表写进 `docs/audit-spacing.md`（含修前/修后对照与三皮肤实测），偏离登记在 `docs/DEVIATIONS.md`。

### Fixed

- 终端设置页字体字段有一处 2px 位移、输入框还横向溢出 2px：`input[type=range]` 没重置浏览器默认的 `margin:2px`，滑块把字段撑歪；同页 `.font-custom` 上还留着手写的 `margin-top:4px`，把字段内的 8px 节奏顶成 12px。两处都删掉，终端页四个字段的子元素左缘一律 0、字段内间隙一律 8。
- 设置页字段之间的 12/14/10 三种间隙：`.set-group` 用 `margin:2px 0 -2px` 做视觉微调（负外边距，DPP §7 明确不允许），去掉后回到统一的 12。

### 验证方式

- `check_panels.py` 141 条断言 PASS / 0 FAIL（期望值全部从 `ui/tokens.css` 读，没有手写），`check_design_tokens` / `check_ui_scale` / `check_versions` / `node --check ui/app.js` 全 OK。
- 1180×742 无头实测、动画关闭，HIG / Fluent 2 / M3 三套各跑一遍：会话栏内容盒 12/251、文字左缘 18 一律、纵向 12/8/8/8/12；全区域间隙集合只剩 0 / 6 / 8 / 12 / 16。
- 剪枝前后 4 张基准图（深浅主界面 + 设置两页）逐像素回归：差异 38–47 px，全在 1px 边缘抗锯齿，无布局位移。

## [1.2.4-RC3] - 2026-12-01

### Changed

- 设置·系统「更新通道」：在这里手动检查到新版本，结果与动作就留在这里。原来那一排按钮**原位换装**——有新版时变成「立即更新 / 仅下载 / 跳过此版本 / 检查更新」，「打开主页」让位；没有新版恢复「检查更新 / 打开主页」。不用再关掉设置回主界面点浮条，也没有多出第二排按钮，区块高度与垂直节奏不动。
- 主界面浮条退回它该管的事：只承接**不是从设置里发起**的通知（启动自检、后台周期检查）。设置打开时浮条不再压在主界面上；关掉设置后，只有还没被处理过的版本才交回浮条，跳过或设了「永不提示」的不再重复弹出。
- `docs/shots/` 与 `docs/shots/panels/` 两组截图随本版重出，说明页与发行说明的版本串同步到本版。

### Fixed

- 设置页每段说明文字下方多出一截空白：浏览器给 `p` 的默认外边距是 `1em`，说明字号 11px 时正好 11px，叠在 8px 网格缝上就成了 19px，更新通道这段（三行说明）最显眼。现在归零，全页说明文字回到 8px；更新通道块高 221.1 → 199.5（HIG 皮肤，1440×900 实测）。
- 设置页按钮的 `hidden` 失效：`.btn` 是 `inline-flex`，会盖掉 `[hidden]` 的 `display:none`，藏起来的更新按钮仍占位。补 `.set .acts .btn[hidden]{display:none}`，换装时不再留空档。

### 验证方式

- `#update-test` 扩了断言：设置里发起时浮条必须收起、动作行出现且「打开主页」让位、立即更新走自动安装、跳过后动作收起且「打开主页」回归、关设置后已跳过的不再弹。
- 三皮肤（HIG / Fluent / M3）× 深浅实测：更新通道块内 5 处间隙均为 7.88px、诊断块 3 处均为 7.88px，四键同排不换行（总宽 275.8，容器 496.4）。

## [1.2.4-RC2] - 2026-12-01

### Fixed

- `#drag-test` 在面板 v5 之后一直红：文件栏默认折叠成 0 宽，自检造出来的行贴在窗口右缘（实测行宽 14px、x≈1412），第一次 `pointermove` 就被「拖到窗口边缘交给系统拖源」那条捷径接管，`#drag-ghost` 根本没建出来，A37 报 `Cannot read properties of null (reading 'style')`。修法：自检跑之前按真实用法临时展开文件栏（`setFilesFoldUI(false)`，只改内存态、不写偏好），并临时注入 `transition:none` 让宽度立刻落定，跑完按原折叠态还原。
- 自检异常现在把前两行调用栈一起写进标题，下次坏了自己带着线索来，不必再改代码复现。
- `ui/index.html` 标题栏版本串与 `docs/site/index.html` 说明页版本串同步到本版，A5 与 A28 转绿。

### Changed

- 面板 v5（Edge Peek）的界面正文见 `[1.2.4-RC1]`；本版只收自检与版本串同步，界面行为不变。
- `docs/shots/` 与 `docs/shots/panels/` 两组截图随本版重出（标题栏版本串跟着变），`docs/release-notes.md` 的当前状态与本段对齐。

## [1.2.4-RC1] - 2026-12-01

### Changed

- 会话面板交互按 Edge Peek 落地：折叠态那一列图标**就是**面板本身，鼠标压到整条图标轨即浮出（不再只认 8px 贴边热区），浮出是同一块从窗口左缘变宽到 264 并盖住整条轨，不再是"轨 56 + 面板 264"并排；按下即撤回，不影响正常点选。两侧的汉堡/收起图标全部删除，开合只靠轨、提示线与 pin。
- 提示线改为单侧外发光：3px 线芯贴面板外缘、7px 光晕只往内容侧衰减，整块 10px 落在面板之外、且停在终端卡片边线之前；常态不显示，指针压在轨上 0.95、面板展开 0.8 且展开后保留。右侧文件面板贴边热区收到 12px，旧的 2px 硬线退役。
- 终端卡片补外框线（`--panel-edge` + `outline:1px solid` / `outline-offset:-1px`，不用 border 以免破坏"终端贴边"对齐）。
- 面板与图标轨共用上沿令牌 `--panel-top`（都从工具栏下沿起），浮出期间轨本体隐去，避免图标透过玻璃面板。玻璃材质的高光/压暗收成 `--rim-*` / `--sheen-*` / `--shade-*` 令牌，`ui/index.html` 里 16 处裸 `#fff` / `#000` / `rgba()` 清零。

### Added

- 新门禁 `scripts/check_panels.py`：三皮肤 × 六态 141 条断言，期望值全部从 `ui/tokens.css` 现算（不写死数值）；配套 `#panels-demo?state=…&measure=1` 新增 `armed` / `armed-files` 两态量测。面板截图扩到 24 张、统一 1440×900@2x，与设计稿同视口。

## [1.2.3-RC1] - 2026-11-30

### Changed

- 会话栏与文件面板按 v3 设计稿重做：折叠时真正占 0 —— 会话栏只留一条 56px 图标轨（放服务器图标，超长可纵向滚动），文件面板整块推出右边界，右侧不再有那条 48px 竖排「文件」条；鼠标移到贴边热区（8px）浮层展开、覆盖在终端上（终端宽度不动），移开 200ms 收回。pin 固定后才占列、终端让位，pin 状态按会话 / 文件分别持久化（`portio.sidebarFolded` / `portio.filesFolded`）；窄窗按 1100 / 900 自动折叠但不动记忆态。三个皮肤共用一套面板令牌，新增 Material 3 皮肤（轨道 80、圆角 16、HarmonyOS Sans SC），`Ctrl+Shift+S` / `Ctrl+Shift+P` 分别切两块面板。有传输在跑时文件面板强制浮层可见，不写回记忆态。
- macOS 应用图标按 Apple 网格重出：`crates/app/icons/icon.icns` 换成 1024 画布、824 主体居中、四周各留 100px 透明安全边，主体形状改为超椭圆（n=4.6 连续曲率圆角），不再是把画稿铺满整张画布。档位补齐 16/32/64/128/256/512/1024 七档，Dock、访达列表、关于窗口不再去缩放别档。画稿本身一字未改，只按超椭圆裁形状；Windows 的 `icon.ico` 与安装器按版本命名的那套（1.2.1-RC1）不动，Linux 仍按桌面环境惯例用铺满的画稿。

### Fixed

- 本地文件栏的目录回包加了序号：只有最后一次导航的结果才回写，启动时恢复上次本地路径的慢请求晚到也不会把用户刚点进去的目录盖回去。此前在真窗口里能复现「面包屑跳回主目录」，`#files-test` 的真窗口复跑因此变红（A37）。
- A47 产物体检收窄判据：同一个 crate 另有完好 `.rlib` / 非空 `.rmeta` / 同名 `.exe`（集成测试目标）时，`cargo check`、`cargo clippy` 留下的 0 字节 `.rmeta` 只记 NOTE、不再按假绿判红；该 crate 名下一份非空产物都没有、或 0 字节的是 `.rlib` / `.o`，才照旧判红。此前这台机器上每跑一次 clippy，`session` / `target` 两个集成测试目标就会留下这种检查态占位（真产物是 1.0 MiB 的 exe），A47 于是在每轮开跑前都红。

### Added

- 新增门禁 A52「macOS 图标按 Apple 网格重出」，脚本 `scripts/check_mac_icon.py`：自己按 824/1024 量每档主体尺寸与居中，核四角透明、四边留白、顶边中点不虚、icns 长度字段自洽；不读生成脚本的常量，改网格就当场红。重出工具 `scripts/make_mac_icon.py`（需 Pillow）同时写出母版 `crates/app/icons/icon-macos-1024.png` 便于目检。
- `docs/design-spec.md` 新增 §11a「应用图标（macOS / Windows）」，验收清单加第 17 条，写明 macOS 网格、超椭圆与七档口径。
- 新增 `scripts/shots_panels.py`：按「三皮肤 × 四态（完全折叠 / 会话浮层 / 文件浮层 / 双 pin）× 深浅」出 15 张 2360×1380 截图到 `docs/shots/panels/` 并写 `manifest.json`，供面板 v3 逐张目检；无头必须用 `--headless`（`--headless=new` 在本机会报 Multiple targets）。
- 新增 `docs/design/panels-v3/`：`tokens.json` 单一源、`build_tokens.py` 生成令牌、`spec.md` 结构规范、`mapping.md` 设计值到实现的映射、`audit.py` 用同一份令牌验收原型，另附 27 张原型图。
- 说明页「外观」补 Material 3 档位，与设置面板三档对齐。

### 验证方式

- `python scripts\check_mac_icon.py` → `OK`（7 档齐，主体 824/1024 居中，四角透出、四边留白）；对旧 `icon.icns` 反向跑一遍须红（缺三档、主体 1024 满幅顶到画布边）。
- `python scripts\rc.py A52` 单独复跑；整跑时 A52 与 A31/A45/A46 一起收口，十张发布截图与清单同步到 1.2.3-RC1。
- macOS 侧本机无真机，安装后 Dock 观感仍未实测（`icon.icns` 只由 CI 的 dmg 携带）。

## [1.2.2-RC1] - 2026-11-30

### Changed

- 传输抽屉的进度条换成包边胶囊：外轨 6px 高、1px 边框、全圆角，横跨文件名与右侧百分比两列；内部填充 4px 高、同圆角，并压一圈 `--accent-line` 内描边，43% 时仍落在胶囊内。行高保持 `--row`（标准档 28px）不变；传一半失败仍停在原百分比，取消后填充转灰且去掉主色描边，重试时恢复。

### 验证方式

- `#transfer-test` 新增材质与几何断言：行高不因胶囊变大、外轨 6px / 1px 实线边 / 全圆角、胶囊宽度至少占行宽 70%、内填充 4px、43% 填充比例误差不超过 2%。
- `python scripts/rc.py A29` 与真窗口 A37 的 `transfer-test` 一起复核；十张发布截图重出到 1.2.2-RC1。

## [1.2.1-RC1] - 2026-11-30

### Changed

- Windows 快捷方式图标改为按版本命名：安装器把 `icon.ico` 装到安装目录后，用 NSIS 安装后钩子复制成 `%LOCALAPPDATA%\Portio\icons\portio-<版本>.ico`，并重写已存在的桌面 / 开始菜单快捷方式，让 `IconLocation` 指向这个新路径。换版时缓存键随之改变，不必重启资源管理器；全新安装仍由完成页决定要不要建桌面快捷方式，安装器不会擅自补。旧版本 ico 保留，避免任务栏固定项指着上一版路径时图标变空白；卸载时随 `icons` 目录一起收掉。

### Added

- 新增门禁 A51「快捷方式指向按版本命名的图标」：只认装完那份，核注册表版本、本版 ico 存在且非空、桌面 / 开始菜单已有快捷方式的 `IconLocation` 指向它、`Target` 仍是当前 `portio-app.exe`；没有快捷方式按未验走。纯判据在 `scripts/rc.py` 的 `shortcut_icon_verdict`，读 `.lnk` 走 `read_shortcut_links`，单测在 `scripts/test_rc_shortcut_icon.py`。
- 安装器钩子落在 `crates/app/windows/installer-hooks.nsh`，`crates/app/tauri.conf.json` 通过 `bundle.resources` 带入 `icons/icon.ico`，并挂 `nsis.installerHooks`。

### 验证方式

- `python -m unittest scripts.test_rc_shortcut_icon`：10 条纯逻辑用例通过（版本 / ico 缺失 / 空文件 / 无快捷方式 / 正常 / 图标指回 exe / 目标不对 / 大小写）。
- `python scripts/rc.py A51`：真机安装 1.2.1-RC1 后，桌面与开始菜单两个快捷方式都指向 `portio-1.2.1-RC1.ico`（28,388 字节）。

## [1.2.0-RC1] - 2026-11-30

### Added

- 终端查找全量高亮：所有命中都铺一层 16% 主色底（用 xterm 公开的 marker + decoration，不引 search addon），滚进滚动缓冲仍跟着行，跨折行按行切段。当前一条仍由选区指出（选区在最上层），`Enter` / `Shift+Enter` 只在序号上走。关查找、清空查询或换格时装饰一起收掉；换主题 / 强调色按新主色重铺。
- `#find-test` 增加装饰断言：铺的段数等于命中按折行切出的段数、marker 与 decoration 数量一致、无命中与关闭后都为 0。

### 验证方式

- `python scripts/rc.py A2 A3 A4`：语法与令牌门禁通过（8 位十六进制在运行时拼，不写死色值）。
- `python scripts/rc.py A37`：`#find-test` 在真窗口里跑过，含新增的全量高亮断言。

## [1.1.10-RC1] - 2026-11-30

### Added

- 终端分屏格可以拖宽窄：两格并排（或上下）时，格间那道 1px 结构线上多了一根 9px 命中区的把手。静止不画线，hover 时浮出 2px 强调色，按住拖动显示 3px 与外发光；左右 / 上下位置按拖动实时写进 `--pane-col` / `--pane-row`，单格按 25%–75% 夹取，双击回 50/50。三格「左高右两格」时横向把手只盖右列，不会划到左边那格中间。比例只属于当前标签，重开标签回等分、不落盘。把手可 `Tab` 聚焦，方向键每次 2%、`Enter` / 空格回等分。
- 新增自检 `#pane-split-test`：核单格不出把手、两格按方向出对应那根、拖动与键盘写比例、双击 / 回车回等分、三格横向把手起点在列边界；A37 真窗口自检由十二条扩到十三条。

### 验证方式

- `node --check ui/app.js` 与 `python scripts/check_design_tokens.py`：语法无误、无裸色值。
- `python scripts/rc.py A37`：pane-split-test 与其余十二条在真窗口里跑完，偏好原样写回。
- `python scripts/rc.py A3 A4`：格间把手样式走 `--gw-*` / `--gh-*` / `--accent`，未引入新裸值。

## [1.1.9-RC1] - 2026-11-30

### Changed

- 终端画布四角收圆 8px：`ui/index.html` 的 `.term-host` 改走 `--r-8` 令牌，画布内容随外框一起裁切，深浅两套主题与三档密度不动。

### Added

- 新增门禁 A50「装完之后真能起来」：只认已安装的 `%LOCALAPPDATA%\Portio\portio-app.exe`，核安装目录存在、注册表 `DisplayVersion` 是当前这一版，再真拉起等窗口、核标题带 Portio、守住首帧不崩，用完收干净；没安装就按未验走。纯判据落在 `scripts/rc.py` 的 `installed_launch_verdict`，单测在 `scripts/test_rc_install.py`。

### 验证方式

- `python scripts/rc.py A3 A4`：终端外框圆角走 `--r-8`，无裸色值与裸尺度。
- `python -m unittest scripts.test_rc_install`：安装目录、注册表版本、拉起结论三条判据各自过。
- `python scripts/rc.py A50`：1.1.8 安装版实测拉起、窗口标题 Portio、守到 14s 未退后收净（进位 1.1.9 后再核安装版）。

## [1.1.8-RC1] - 2026-11-30

### Added

- 会话行支持拖拽分组：拖到分组标题即换组，拖回「未分组」/「最近使用」/「更早」即清空标签；落点高亮，拖拽后不触发单击编辑，分组结果照旧写 `portio.groups`。

### 验证方式

- 新增 `#drag-test`：三条临时会话拖进 A 组、再拖回未分组，核行可拖、落点高亮、标签写入与清空、落点后重渲染，跑完把会话与分组原样收回。
- `scripts/rc.py` A37 真窗口自检由十一条扩到十二条，drag-test 与其余十一条在真偏好里跑完、偏好一字不差写回。

## [1.1.7-RC1] - 2026-11-30

### Changed

- 界面密度真正落到行列高度：会话栏标题、面板标题条、文件栏工具条、文件表头与数据行都改用 `--row`，标准 / 紧凑 / 宽松三档 28 / 24 / 32px 逐处对齐。
- 深色 HIG 分隔线从 `#313136` 提到 `#37373d`，与面板底对比度 1.20 → 1.31，越过 1.25 门限。
- 窄窗折叠与主题自检按现行设计校正：文件面板折叠为 48px 竖条、终端吃满其余宽度、把手收走；抽屉收起与主题钮隐藏时不再误报 0 尺寸。

### 验证方式

- 复跑 A12 / A13 / A14 / A16 / A37 / A38 / A40 全部转绿：九处右键菜单、两档窄窗几何、深浅主题几何与对比度、密度三档、真窗口十一条自检、一次性 profile 九条、真窗口窄窗两档。

## [1.1.6-RC1] - 2026-11-30

### Added

- 文件面板过滤支持 `*` / `?` 掩码：`*.log`、`deploy-??.sh` 按文件名整名匹配，不含通配符时仍是名字子串匹配；`#files-test` 增加掩码断言。
- 文件面板增加同名项对照：两栏同名、但类型 / 大小 / 修改时间（容 2 秒）不一致的行标琥珀色 `≠`，鼠标悬停给出具体差异；只提示，不自动改边。`#files-test` 覆盖大小差异与容差内一致两种情况。

### 验证方式

- `node --check ui/app.js` 通过；无头跑 `#files-test` 得 `FILES-SELFTEST-OK`，掩码与差异断言全过。

## [1.1.5-RC1] - 2026-11-30

### Added

- 同步面板新增「守护上传」：开启时先记下本地目录基线，之后每 1.5 秒复查，只把新增或修改时间 / 大小变过的文件传到远端；新建子目录会在远端补建，远端多余项不删。首次全量仍走「开始同步」，守护只接管开启后的变化。
- 守护任务按会话只留一条，共用当前传输限速；状态行给已传文件数、字节、失败次数与最近一次动作，可随时停止，断开会话时自动停。关闭同步面板后任务继续跑，文件栏同步按钮保留守护中标记，重新打开面板可看到状态并停止。
- `#sync-test` 增加守护开关、状态行与文件栏标记断言；新增 `#sync-demo-guard` 定格供截图核对。

### 验证方式

- Rust 单测新增 `watch_changes_only_reports_new_or_modified_files` 与 `local_watch_scan_sees_new_files_and_directories`，覆盖新增、内容变化、新建目录、删除不回传与真实临时目录扫描；`cargo test --workspace` 125 passed / 1 ignored，`cargo clippy -p portio-app --all-targets -- -D warnings` 干净，`cargo fmt --all -- --check` 干净。
- 无头 `#sync-test` 返回 `SYNC-SELFTEST-OK`：守护开启带当前本地目录、开关勾上、状态行出现「守护中」、文件栏按钮带 `guarding`，停止后写「已停止」。
- 安装包静默覆盖安装后 `DisplayVersion=1.1.5-RC1`，安装版 exe ProductVersion / FileVersion 均 `1.1.5-RC1`；安装版内复跑 `#sync-test` 通过。
- CI 出的 Windows 包 4,579,768 B 下载后同样 `/S /UPDATE` 覆盖安装，注册表 / 产品版本 / 文件版本一致，安装版复跑 `#sync-test` 仍通过；四平台 Release 四资产已逐份复核字节与 SHA256。
- 本地临时 SFTP 服务（paramiko，127.0.0.1:2222，不是真机）上跑了一轮端到端：连接后先在基线里放 `base.txt`，启动守护再改它并新建 `sub/new.txt`；4 秒后 `uploaded=2`、`failed=0`，`sftp_list` 看到 `/e2e/sub` 与 `base.txt`，两文件内容与本地一致。
- 1180×690 无头截图核对守护开关、状态行、双向统计与底部按钮，无横向溢出与遮挡。

### Known limitations

- 守护上传只做本地 → 远端，不回拉远端变化，也不删除远端多余项；轮询间隔 1.5 秒，保存后最多一个周期才上传。
- 守护任务不跨应用重启保留；本地临时 SFTP 端到端已过，但还没在真实远端的长时间、大目录、断网重连场景里跑过。

## [1.1.4-RC1] - 2026-11-29

### Added

- 同步面板新增「双向合并」：只在一边存在的文件/目录各走一边；两边都有且修改时间差超过 2 秒时，较新的一侧覆盖另一侧；修改时间相近又对不上大小时默认标冲突并跳过，勾「冲突时本地优先」才按本地覆盖远端。计划行用 `↑` / `↓` 标出每项方向，统计分别给出上行与下行文件数；执行时按每项自己的方向走。
- `#sync-test` 增加双向计划与方向箭头断言；`#sync-demo` 改成双向合并定格，供截图核对。

### 验证方式

- Rust 单测 `sync_plan_both_merges_newer_and_keeps_ties_visible` 覆盖单边新增、双向较新覆盖、平手冲突、类型冲突、目录创建与「本地优先」覆盖；`cargo test -p portio-app` 38 passed / 1 ignored，`cargo clippy -p portio-app --all-targets -- -D warnings` 干净。
- 无头 `#sync-test` 返回 `SYNC-SELFTEST-OK`：双向计划带 `direction=both`，统计分开写 `↑ 2 · ↓ 1 个文件`，远端独有项标 `↓ 新增`，本地较新项标 `↑ 更新`，切双向时冲突选项改为「冲突时本地优先」。
- 1180×760 无头截图核对「双向合并」三段方向、上下行箭头、冲突提示与底部按钮无横向溢出。

### Known limitations

- 守护上传（本地保存后自动上传 / 变更监听）仍未做；双向合并不删除目标端多余项。

## [1.1.3-RC1] - 2026-11-29

### Added

- 远端目录与任意大小的远端文件现在可以从远端栏直接拖出到资源管理器：`stage_remote_drag` 会递归拉整棵目录、按原始文件名落盘，大小不再受 8 MiB 限制。
- 拖出准备过程通过右下角常驻提示显示百分比与字节进度；下载没赶上用户松手时，自动在资源管理器中选中已落地的临时项，用户可直接从那里继续拖。

### Fixed

- 拖出临时文件不再带 `0-` / `1-` 序号前缀；同批重名时保留原名并用 `name (2).ext` 区分。
- 临时目录回退窗口改为在父目录中选中该项，单个目录能直接拖走，多个项目时兄弟文件也可一起看到。
- 更新检查直连 `api.github.com` 返回 403 / 429 / 5xx 时，自动改走 `gh-proxy.com` 转发的同一份 Release JSON，不再把限流直接报成检查失败；代理也失败才显示错误原因。

## [1.1.2-RC10] - 2026-11-29

### Added

- 更新通道从「只检查 + 跳发布页」升级成完整更新器：设置「系统」页保留「检查更新」与「打开主页」（指向 `https://github.com/yunyu697/portio`，不另造入口）；新增检查周期五档（每次启动 / 每天 / 每周 / 每月 / 关闭，默认每次启动）。
- 更新通道增加「稳定版 / 预览版」双档：稳定版只收正式 Release（`/releases/latest`），预览版可提前看到 RC（`/releases?per_page=20`）；默认按当前版本推导（RC 包进预览版、正式包进稳定版），手动切换后落盘并立即重查。稳定版 latest 404 时回退列表只挑正式版；没有正式版会直说「稳定通道暂无正式版」，不冒充已最新。
- 发现新版本时提示条给出四个动作：「更新」自动下载、校验、安装并重启；「仅下载」只把安装包存到系统下载目录；「跳过此版本」只对当前 tag 静默；「永不提示」只抑制提示、不阻止静默检查。设置页可一键恢复被跳过 / 永不提示。
- 更新包按 `gh-proxy.com`、`ghproxy.net`、`ghfast.top` 与 GitHub 直连顺序尝试；每个通道先比对 GitHub Release 资产的字节数，下载完再算 SHA256 与 `digest` 比对，不一致就删掉 `.part` 换下一个通道；已存在同大小同哈希的包直接复用。
- 下载弹窗显示当前通道、已下载 / 总量、速度与百分比；完成后提供「安装」与「打开下载目录」，安装包路径始终落在系统下载目录内。
- Windows「更新」走 NSIS 静默安装 `/S /R /UPDATE` 后退出当前进程；「安装」只拉起安装界面，由用户手动完成。macOS / Linux 目前打开安装包，不代跑安装流程。
- 下载主机白名单只允许 HTTPS 的 GitHub 与已知加速镜像；文件名拒绝路径分隔符与控制字符，并按平台只接受 `.exe` / `.dmg` / `.AppImage` / `.deb`。

### Changed

- 更新提示条由 98 降到 70，不再压住设置浮层；提示条按整窗居中，900px 窄窗仍完整显示 526px 内容，不再因 `left:50%` 被截成半宽。
- 下载弹窗打开时先收起提示条，关闭后按「跳过 / 永不提示」状态恢复；Esc 可关已完成 / 失败态，下载中仍禁止关闭。

### 验证方式

- `#update-test` 覆盖版本比较、稳定版 / 预览版双通道、latest 404 回退、四动作提示条、4 个镜像 URL、digest / size 透传、进度 100%、手动安装、reveal、自动安装、跳过 / 永不提示、周期落盘、无资产禁用与网络失败。
- 真实网络测试按 `gh-proxy.com → ghproxy.net → GitHub 直连` 下载 RC9 Windows 安装包，大小 3,820,931 B、SHA256 与 Release `digest` 一致，6.97s；临时文件测试后删除。
- 无头实测：1180×690 设置页字段 504×225（含双通道）、版本通道分段 122×28、周期分段 260×28，深 / 浅色无横向溢出；900×620 提示条 526×46 完整可见；下载态弹窗 520×220、完成态 520×277，无内部溢出。
- 文档同步：`docs/release-notes.md`、`docs/site/index.html`、`docs/ux-gap.md`、`docs/design-spec.md`（v2.16 / #49）与 `docs/decisions.md`（D-27）均已补双通道；`docs/shots` 标准 10 张按 RC10 重出，`portio-dark-hosts.png` / `portio-light-hosts.png` 已显示双通道字段。Python 单测 617 通过 / 1 跳过。

## [1.1.2-RC9] - 2026-11-29

### Fixed

- 终端配色预设（Dracula / Solarized / Nord）此前被深浅主题的 `html[data-skin][data-theme]` 选择器压住，选中后只换了名字、终端九色没动；补上 `[data-skin]` 权重后预设真正生效，界面切深浅也不再带动。
- Linux 构建补上 `rfd` 的 `async-std` 特性：`rfd` 关掉默认特性后，`ashpd` 到 `zbus` 的运行时特性一并丢失，CI 上 Linux 侧 `cargo clippy` 编译 `zbus` 报「Either async-io or tokio must be enabled」；同时给拖出模块里只有 Windows / macOS 分支用到的 `mpsc` 与 `Duration` 加 `cfg`，避免 Linux `-D warnings` 报未使用导入。

### Added

- 更新通道在设置「系统」页显性化：固定显示当前版本、公开最新、渠道（RC 预发布 / 正式版）、上次检查时间与失败原因；「有新版本 / 已是最新 / 本机领先公开版本 / 标签无法识别 / 网络失败」分开说，不再把查不到一律报成「已是最新」。新增「打开发布页」常驻入口；查询 12 秒超时，HTTP 403 / 404 / 5xx 与 DNS / 连接失败各给原因。新增 `#update-test` 无头自检覆盖版本比较、RC / 正式渠道、提示条、稍后再弹、失败态与发布页跳转。
- 终端目录跟踪：跟踪 OSC 7、窗口标题与提示符三种来源解析交互 shell 的 cwd（不往终端注入 `pwd`），点击后远端栏直接切到该目录；未连接或终端未报告目录时按钮禁用 / 明确提示。
- 文件栏的本地与远端「选目录」改为应用内自绘选择器：顶部「远端 / 本地」分段切换，同一套路径输入、上一级、目录列表与键盘（↑↓ / Enter / Backspace / Esc）；只列目录，不再拉起 Windows 原生选文件夹对话框。
- 设置改成左侧 4 类目录（外观 / 终端 / 文件与传输 / 系统）+ 右侧设置项，固定 720px 宽、面板高度不随分类跳动；右栏独立滚动，支持 ↑ / ↓ / Home / End 切分类、Tab 循环、Esc 关闭，并记住上次分类。
- 终端栏新增「撰写」窗格：多行草稿只存本机，关闭再开自动恢复，Ctrl+Enter 发到当前已连接会话；可录制终端输入生成脚本（回车断行、退格删格、方向键与控制序列跳过），不存时序与远端输出。
- 终端栏新增「高亮 / 触发规则」：文本或正则命中后给可见行标色；可设标色 / 提示 / 自动发送，只对已连接会话的新输出触发，同一规则同一行一次、发送 3 秒冷却且默认不补回车；最多 40 条、只存本机，非法正则拒绝保存。
- 终端配色调色板新增「自定义」：桌面端通过原生文件框导入 Xshell `.xcs`（识别 `text` / `background` / 八色与亮色、`[Names]` 名字，兼容大小写键名与 UTF-16 BOM），导入即替换当前自定义方案；已选预设或自定义方案都可导出成 `.xcs`。
- 设置里新增 ASCII 字体 / 非 ASCII 字体两栏：终端按 CSS 字体族回退，英文优先用第一项等宽字体，缺字时回退第二项中文；非 ASCII 留空时沿用系统中文。终端字号、主题切换与自定义配色互不串联。
- 文件栏新增「同步」面板：先比较当前左右目录，按新增 / 更新 / 冲突 / 建目录列出计划；支持本地→远端、远端→本地单向执行，目标端较新的文件默认跳过，勾「覆盖」才按源端覆盖；进度按文件数与字节数回显，可停止。双向合并、删除目标端多余项、守护上传仍未做。

## [1.1.2-RC8] - 2026-11-28

### Changed

- 会话栏 / 文件坞的动态展开只在折叠态生效：点栏身 / 坞身是临时 peek，点栏外、失焦、Esc 收回；手动点展开按钮则持久展开，不再被点外面或失焦收走。
- 标题栏右侧重新露出设置入口，齿轮直接开设置浮层；底部状态栏那颗仍保留。
- 文件路径栏按设计稿收回到「路径 + 过滤 + 计数」，不再放任何动作按钮；上一级 / 刷新 / 新建目录 / 选目录 / 列表设置走右键菜单。双栏在窗口 ≤1200px 或文件面板窄于 540px 时改为上远程、下本地。
- 文件区、列表、路径等右键菜单支持纯键盘：打开落到第一项，↑ / ↓ 换项，Enter 执行，Esc 关闭并把焦点还给触发位置。
- HIG 深色改用设计稿的中性灰阶（窗体 `#1b1b1d`、会话栏 `#202024`、面板 `#242428`），不再用蓝黑底；终端/文件默认各半，面板改成 12px 圆角卡片，中间留 10px 分隔槽。
- 标题栏按 HIG 设计稿回到 52px，品牌、页签、连接状态和窗口按钮居中。
- 新建连接保留在会话栏顶部作为常驻主操作，不放标题栏右上；标题栏只留连接状态、设置和窗口控制。
- 双栏面板不加阴影，沿用设计稿的 1px 边框 + 12px 圆角，中间是 10px 分隔槽；面板底色用 `--surface`，避免圆角处露出窗体底色像一圈暗影。
- 终端正文按稿回到 11.5px / 1.65 行高，左内边距 12px；文件表头回到 26px / 10px，行网格 34/48/60，目录和文件分别用文件夹、文档图标，不再用展开箭头代替类型。
- 分段控件按 HIG 稿统一：外框 7px / 内钮 5px、2px 间隙，24px 高；选中态去掉主色下弦与绿色底，改为 10% 中性底，无阴影。设置里的分段与「双栏 / 终端 / 文件」同一套。
- 单终端 / 单文件把顶栏「同步输入 / 命令栏 / 历史」收成纯图标，和设计稿一致，不再用三行文字挤占内容宽度；悬停提示仍保留快捷键。

## [1.1.2-RC7] - 2026-11-28

### Changed

- 会话栏也改成动态折叠：56px 图标坞点一下临时拉开，点会话选中后收回；点栏外、焦点离开、按 Esc 都收回，不再只有“点按钮永久展开”。
- 折叠 / 展开会话栏带 0.18s 宽度过渡；终端列数等过渡落定后再重算。

### Fixed

- 双栏里收起文件面板后切「终端」会在右侧留一条 48px 空列、切「文件」会把整块压成 48px 坞；单终端 / 单文件现在不再继承双栏折叠状态，各自整块铺满。
- 单文件模式隐藏折叠按钮和 48px 坞，避免把唯一的内容区收没。
- 传输队列为空时整块收起，不再在文件面板底部占 96px 空白；第一行传输进来时自动出现。
- 空文件列表不再用「未连接」「空」装成一行文件名，表头下面留空。
- 旧版留下的 Windows 8.3 短路径（`TYLERZ~1`）会被丢弃，路径栏回到主目录长路径。

### 验证方式

- 新增 `#mode-test`：先在双栏收起文件，再切终端、文件、双栏，三段快照全过，单态无空列、单文件无 48px 坞。
- 新增 `#rail-test`：56px 坞点开、点栏外、失焦、Esc 四处收回全过。
- `#fold-test` 仍为 `FOLD-SELFTEST-OK`。

## [1.1.2-RC6] - 2026-11-28

### Changed

- 文件面板改成动态折叠：折叠态点左侧 48px 坞临时拉开，拉到栏外、焦点离开或按 Esc 自动收回；拖分隔条时不收，拖完仍可继续用。
- 折叠 / 展开这一下带 0.18s 栅格过渡；拖动分隔条仍关过渡，手感不受影响。收起后留 48px 坞，不再整块消失。
- 终端列数等过渡落定后再重算，不会按中间宽度停在旧列数上。
- 互换后文件面板在左时，折叠态也按 48px 坞放左边，不会跑回右侧。

### 验证方式

- `#fold-test` 按新几何更新判据：折叠态 `files=48`、`term=split-48`、`gutter=0`，三条快照全过。
- 实机 CDP 逐项点过：坞展开后焦点落在本地列表；点栏外、移走焦点、按 Esc 三种路径都能收回；展开后拖分隔条不会被误收。

## [1.1.2-RC5] - 2026-11-28

### Changed

- 真界面按设计稿换壳，不再只换颜色令牌：顶栏改为品牌 / 会话页签 / 连接状态，会话栏加「会话」标题与收起入口，终端与文件面板各给独立面板头。
- 新建连接从顶栏右上移到会话栏顶部，作为常驻主操作；会话栏收起时收成 38px 图标按钮。
- 终端与文件面板上方新增「双栏 / 终端 / 文件」三态分段、会话标题、互换、同步输入、命令栏与历史；三态和互换都能用 `Ctrl+1/2/3`、`Ctrl+Shift+X` 走键盘。
- 文件面板改为远端 / 本机左右双列，传输进度移入文件面板底部；窄到放不下双列时先收权限列，再窄才上下排。
- 去掉常驻快捷键脚注与操作指路文案（会话栏底注、终端底注、传输区说明）；快捷键只留在按钮悬停提示和快捷键一览里。

### Added

- 终端面板头带实时尺寸与清屏 / 运行日志入口；文件面板头带折叠 / 刷新入口与 48px 侧边坞。
- `#split-test`、`#layout-test`、`#skin-test`、`#find-test` 在换壳后仍全绿；新增 CDP 实机核对：三态切换、互换、会话栏 56px 收起、文件 48px 坞、文件双列均可在真实 WebView 里点通。

## [1.1.2-RC4] - 2026-11-28

### Added

- 设置里新增「外观」：HIG 与 Fluent 2 两套可即时切换，并与「主题」的深色 / 浅色完全正交——四种组合都成立。外观定圆角档、控件高、行高基线、字体族、控件形态与这套外观的中性表面；亮暗只决定深浅。选择分别落盘 `portio.skin` / `portio.theme`，首帧前由内联脚本挂好，切一套不会把另一套带走。
- `#skin-test` 自检：四种组合的 `data-skin` / `data-theme` / 本地存储逐个核对，同一外观切亮暗的几何位移必须为 0；两套的 `--r-4` 与 `--uifont` 必须不同；四组中性色的正文、次级文字、边线对比度一并卡住。

### Fixed

- 1040 以下双栏不再保 360 / 340 的最小宽：先前 900 宽时两栏按最小宽撑开，右栏横向溢到窗口外、最右的列表设置钮被裁掉。现在窄窗按比例分栏，文件栏改为路径一行、操作一行，五个控件都留在框内。

### 验证方式

- 无头 Chrome 1360×860 跑 `#skin-test` → `SKIN-SELFTEST-OK`，`higShift` / `fluentShift` 均为 0；`#theme-test`、`#layout-test`、`#panes-test`、`#density-test`、`#files-test`、`#transfer-test`、`#accent-test`、`#boot-test`、`#find-test` 全绿。
- 900×760 复核两套外观：文件栏无横向溢出，路径与全部操作钮可见。
- `python scripts/check_design_tokens.py`、`python scripts/check_ui_scale.py` 通过。

## [1.1.2-RC3] - 2026-11-28

### Changed

- 主机密钥变了不再把人赶去「设置 → 已知主机」里翻记录：连接当场停手，界面弹出处理窗，把上次记录与本次拿到的两枚 SHA256 指纹并排摆出来，写明是哪台机器，两个按钮——「先不连」「就是这台，信任并重连」。点信任即写库并自动再连一次，中间不用离开这个窗口。
- 终端里那行提示同步改口径：从"去设置删掉记录再连"改成"指纹对不上，我先没连，弹窗里可以当场确认"，不再给指路不给按钮。

### Added

- 后端 `hosts_trust(host, port, fingerprint)` 命令：用本次指纹覆盖旧记录，`KnownHosts::trust` 自己落盘；指纹为空直接拒绝，避免把空串写进 known_hosts。
- `#hostkey-test` 自检：弹窗默认关着、报变更即弹出、两枚指纹与主机写对、焦点落在信任钮、「先不连」不触发信任、「信任」回调一次即收起、`hosts_trust` 参数逐个核对、写盘失败明确返回 false。

### 验证方式

- 无头 Chrome 跑 `#hostkey-test` → `HOSTKEY-SELFTEST-OK {"calls":1}`；`#boot-test` 仍 `BOOT-SELFTEST-OK`（浮层断言已扩到 `hk`）。
- `cargo check -p portio-app` 通过。

## [1.1.2-RC2] - 2026-11-28

### Added

- 断点续传两条路都补上了。SCP 回退路径原来每次从头传，现在：下载先落到 `<文件名>.portio-part`，重传时用远端 `wc -c` 核对剩余字节、`tail -c +N` 接着拉；上传同样先写 `<远端>.portio-part`，重传时用 `cat >>` 从断点追加，传完才改名成目标文件。SFTP 路径上一版已有，这次一并核过。
- 传输队列断了的行不再把进度清零：写「失败 · 已传 43%，点这条接着传」，进度条停在断点位置，点一下就从那里续，不是从头再来。

### Changed

- 上传不再直接写目标文件：一律先写半截文件再改名，中断时不会留下半个文件冒充成品。

### 验证方式

- 真机 10.0.0.2（OpenWrt + dropbear，SCP 回退）：300 B 与 8 MiB 两轮，上传/下载各预置前 30% 的半截文件，首个进度分别从 120/3000000 起，回读逐字节一致；无半截文件时仍从 0 起。

## [1.1.2-RC1] - 2026-11-28

### Fixed

- 启动时顶着「快捷命令」弹窗、命令条也跟着露出来：`.qc` / `.hist` / `.cmdbar` 自己写了 `display:flex`，把 `hidden` 属性压掉了。现在全局 `[hidden]{display:none!important}`，启动态由 `#boot-test` 断言「浮层必须全关」（`qc:hist:cmdbar:ed` 四个都是 `none`）。

### Changed

- `#boot-test` 加第 ⓪ 段：启动态浮层可见性检查，挡住同类回归。

## [1.1.1-RC10] - 2026-11-28

### Added

- 内置编辑器（编辑即回传）：双击远端文本文件（conf/cfg/ini/sh/json/yaml/log 等）就地打开，改完 Ctrl+S 直接写回原路径并刷新列表，不再走下载-本地改-再上传三趟；上限 4 MiB，含 NUL 的二进制拒绝打开，关闭前有未保存改动会先问一句。
- 右键菜单加「编辑（改完直接回传）」，目录与二进制项置灰并写明原因。
- 终端「同步输入」（Ctrl+Shift+B）：一次输入发到所有已连会话，按钮亮起时状态栏写清发到几格；只连一格时点它会被挡下并说明原因。
- 终端「快捷命令栏」（Ctrl+Shift+K）：常驻一条可折叠的命令条，点一下就发；可增删改，存全局一份（`portio.quick`）。
- 终端「命令历史」（Ctrl+R / Ctrl+H）：敲过的整行命令落 `portio.hist`（保留最近 80 条、去重），弹层里就地过滤、↑↓ 选、回车重发；Shift 点只插入不回车。

### Changed

- A37 自检从八条扩到十条：新增 `#editor-test`（打开 / 改 / 保存 / 关闭 / 双击路由五段）与 `#term-test`（快捷命令一下就发 / 同步输入发到多格 / 历史入栈与重发）。

## [1.1.1-RC9] - 2026-11-28

### Added

- 路径改成可点的面包屑：点中间任意一段就跳过去，点空白处才切成输入框（回车同样生效，Esc 退回面包屑）；段太多时只显示末尾六段，完整路径挂在整条的 title 上。
- 本地栏加「浏览…」：调系统原生的选文件夹对话框（rfd），选完直接跳过去，不用再手打一遍 Windows 路径。
- 整目录递归传输：选中或拖入目录不再被挡，上传时按本地树在远端照样建目录、逐文件传，下载时按远端树在本地建目录再逐个拉；进度按整棵的字节总量聚合，完成文案写「N 个文件」而不是把它当成字节数。
- 传输队列加「取消剩余」：点了之后当前这个文件传完就停，已传完的保留；后端 sftp_cancel 让递归循环在文件与文件之间退出。

### Changed

- 选中动作条不再写「N 个目录不参与」，改成「下载/上传 N 项（含 D 个目录）」；右键菜单里目录也不再禁用，提示改成「整棵递归」。

### Known limitations

- 单个大文件传到一半没法中断（协议层没有 abort），取消只在文件之间生效。
- 整目录传输的总量要先走一遍目录树算出来，几千个文件的目录在开跑前会有一小段静默。

## [1.1.1-RC8] - 2026-11-28

### Added

- 文件面板补上列头：名称 / 权限 / 大小 / 修改时间，列头与行共用同一套网格轨道，点列名即按该列排序。
- 两栏各加一个过滤框：就地按名字收窄列表（不发请求），Esc 清空还原。
- 本地栏补上「新建文件夹」与「删除」：原来只有远端能做，本地栏等于只能看；右键菜单与 Delete 键两栏都认。
- 新增 local_mkdir / local_remove 两个后端命令。

### Changed

- 多选删除不再写死远端：本地栏选中多项后也能一次删掉。
- #files-test 自检扩到九段（列头网格、过滤收窄与还原、本地新建 / 删除）。

### Fixed

- 删除命令的参数名写成了 `is_dir`，Tauri 要的是 `isDir`，命令直接以
  `missing required key isDir` 拒绝——远端与本地两栏的删除其实一直没生效（界面只是没报错）。
- 列头搬进滚动容器，跟行共用同一套网格轨道；滚动条出现时列头也不会再跟数据行错位。

## [1.1.1-RC7] - 2026-11-27

### Fixed

- **把文件从资源管理器拖进窗口，现在真的会上传。** 上一版装上去「连是连上了，但拖文件并没什么用」——原因不在传输，而在窗口里根本没有拖放监听：系统把文件交给 WebView 之后，界面收不到任何事件，什么都不发生。这一版整块远端栏就是投放区，拖进来时盖一层「松开即上传到 `/路径`」，落下后逐条问后端是文件还是目录，文件按当前远端目录排进上传队列，目录先跳过并说明要先打包；一次拖多个也可以。
- **文件面板不再「一次只能传一个」。** 支持 Ctrl / Shift 多选，选中后本块底部出现动作条：远端栏给「下载到本地 N 项」，本地栏给「上传到远端 N 项」，混着目录时会写清「N 个目录不参与」。同名先问一句覆盖，别默默把远端或本地那份盖了。
- **传输失败的行点一下就能重传。** 以前失败只落一条红条，用户只能自己去猜要不要重来；现在失败行写着「失败 · 点这条重试」，点它重跑同一次传输。
- **右上角那个标签不再写死「SFTP」。** 已经退到 SCP 的主机上还写着 SFTP，用户会以为传输走的是另一条路。现在按真实后端显示 `SFTP` / `SCP`，SCP 用 warn 色，完整的降级原因挂在标签的 title 上；每个会话首次连上弹一句短提示，不铺满状态栏。

### Changed

- **文件列表能排序、能收起点文件。** 点列表设置可以在名称 / 大小 / 修改时间之间切换（目录恒在文件前面），也可以把以点开头的项收起来——`/etc` 那种几十项、一半是点文件的目录，终于能一眼找到要找的东西。
- **这一栏能用键盘走完。** `Ctrl+A` 全选、`Esc` 取消、`Enter` 进目录或传、`Delete` 删选中的项、`F2` 改名、`F5` 刷新；双击目录进入、双击文件直接传，行为与右键菜单一致。

### Known limitations

- 整目录传输仍未做：拖进来的目录会被跳过（SCP 与 SFTP 两条路上都只传单个文件），要传目录先压成包。
- 栏与栏之间还不支持「拖一行过去」：Tauri 在 Windows 上会把内部 HTML5 拖拽一起接管，这一版用多选动作条 + 双击代替，跨栏拖拽留到下一版单独做。
- SCP 回退仍只做单文件、整条会话一次只走一个 exec 通道（大文件时 UI 是「一条传完再传下一条」）。

## [1.1.1-RC6] - 2026-11-27

### Fixed

- **没有 `sftp-server` 的主机上，文件面板不再是一片空白——它退到 SCP。** 我拿真实设备验了一遍：OpenWrt 25.12.6 + dropbear 的机器，SSH 建连、主机密钥、口令登录、PTY、resize 全部正常，可 SFTP 子系统请求丢过去对方一声不响，于是文件面板连目录都列不出来；同一台机器上 WinSCP 却能传文件，因为它连不上 SFTP 就退到 SCP。Portio 原来只做 SFTP，于是「WinSCP 能连、Portio 连不上」——这正是当初要把 Xshell 与 WinSCP 合成一个应用要消掉的那段落差。这一版在协议层补了 SCP 通道：列目录走 `ls -la` 解析（权限位、大小、月份/日/时刻或年份、名字里带空格、软链去掉 `->` 尾巴都处理了，时刻按 ls 的老规矩判今年还是去年），上传走 `scp -t`、下载走 `scp -f`，一条 ACK 一条地走完整套握手，落盘先写 `.part` 再改名；新建目录、删除、改名走 `mkdir -p` / `rm -f|-rf` / `mv`，路径一律单引号转义。app 层把原来的「SFTP 槽位」升级成 `Sftp | Scp` 两种后端，SFTP 建不起来就换 SCP，七个 `sftp_*` 命令的名字和载荷一个没动。真机实测：home `/root`、`/root` 8 项、`/etc` 74 项、`/usr` 6 项、上传 200000 B、下载回来逐字节一致、建目录 / 改名 / 删除全部成功。
- **SFTP 建不起来不再连坐整条连接。** 以前 connect 里 SFTP 一失败就把整条会话判死，用户看到的是「SSH 连不上」，其实终端早就通了。现在 SFTP 失败只记下原因、继续开终端，原因里带上该怎么修（OpenWrt：`apk add openssh-sftp-server`；Debian/Ubuntu：`apt install openssh-sftp-server`），并明说终端不受影响。

### Changed

- **图标把 macOS 那圈圆角烘进了母版，Windows 和 Linux 不再是方角。** 上一版只做到「满幅、无底板、无投影、无边框」，圆角是 macOS 自己用系统 squircle 蒙版切的；Windows 和 Linux 没有这层蒙版，同一份母版到了任务栏就是一个四角直角的大方块，四平台看起来根本不是一套。这一版在 `scripts/app_icon.py` 里加了一道 `squircle_mask()`：超椭圆（指数 5）、4× 超采样后缩回、四角透明带抗锯齿，圆角直接写进 alpha 通道。macOS 的系统蒙版只是在外面再裁一刀，形状与 Windows / Linux 看到的完全一致。六件图标（`icon.png`、`32x32.png`、`128x128.png`、`128x128@2x.png`、`icon.ico` 16–256 七帧、`icon.icns` ic07–ic14 八档）一次重出，png 仍是 RGBA。

### Known limitations

- SCP 回退只做单文件：整目录递归传输、断点续传仍只在 SFTP 那条路上有，SCP 分支是「传一个文件、报一次进度」。
- 服务器有 `sftp-server` 时仍然优先走 SFTP（行为与上一版一致），SCP 只是兜底。
- macOS 的系统圆角蒙版去不掉也不该去掉，本次去的是「各平台形状不一致」这件事本身。
- 已发布的 v1.1.1-RC5 安装包里仍是方角图标、且文件面板在 OpenWrt 这类主机上不可用，要看这一版的两处修复得装 RC6。
- 更新检查只到「跳转到 Release 页」为止，自动增量下载与原位安装尚未做。

## [1.1.1-RC5] - 2026-11-27

### Changed

- **应用图标改成图形铺满整张画布，底板、投影、边框线全部去掉。** 之前那版母版四周留了约 8% 的透明边、贴着一圈柔和投影、外圈还是圆角卡片，Windows 不给图标补内边距，桌面和任务栏上看着就像图标背后垫了一块底板；macOS 那边系统还会给只带 icns 的应用自动垫一层浅色圆角板。这一版把图形直接铺到 1024 画布的四边——四边不透明、无投影、无圆角、无描边，顶部那条标题栏带与它下面的分隔线也一并去掉，留下的只有两块面板、`>_` 和右侧三条行。Windows 用 `crates/app/icons/icon.ico`（16/24/32/48/64/128/256 七帧），macOS 用 `crates/app/icons/icon.icns`（八档），Linux 与窗口图标用 `crates/app/icons/32x32.png`、`crates/app/icons/128x128.png`、`crates/app/icons/128x128@2x.png`，四平台同一份母版 `crates/app/icons/icon.png`。

### Added

- **`scripts/app_icon.py`：改一次母版，一次出齐全平台六件图标。** 上一版只有 macOS 的 icns 被单独重排，Windows 的 ico 还是拿带留白的旧母版缩出来的，两平台根本不是同一版。现在这个脚本读 `crates/app/icons/icon.png`（母版若还带不透明留白，先内收裁到主体再拉满），逐行夹取补平四角，然后同版生成 ico、icns 和三档 png；`--preview` 只出预览、不动仓库。**png 一律交 RGBA**：`tauri::generate_context!` 只认这一种，退回 RGB 会在编译期直接 panic（`icon … is not RGBA`），而 Windows 本地构建不查这一项——第一版就是这么绿的本地、红的 CI，Linux 与 macOS 才当场炸出来。

### Known limitations

- 已发布的 v1.1.1-RC4 安装包里仍是旧图标，要看新图标得装这一版。
- macOS 的包含圆角由系统施加：只带传统 CFBundleIconFile 的应用会被系统按 squircle 蒙版裁一次，这一层去不掉也不该去掉，本次去掉的是外层底板和内嵌边框。
- 真实 SSH 登录、PTY 交互、resize、tmux / vim 全屏、真 SFTP 上传下载与续传仍缺测试服务器与凭据：SFTP 子系统修复只在协议层单测与对真实服务器的握手上验证过，端到端登录会话未验；若目标服务端本身没装 `sftp-server`，文件面板仍会报错。
- 更新检查只到「跳转到 Release 页」为止，自动增量下载与原位安装尚未做。

## [1.1.1-RC4] - 2026-11-25

### Fixed

- **查找自检的计数口径与折行对齐。** find-test 自检里独立重扫 buffer 的 recount 原先逐行计数；窄终端下种子词被折行拆成两半时，跨折的那一处逐行扫看不到，自检会少算一处、跟查找条的分组扫描对不上。这一版把 recount 也按 `isWrapped` 把连续折行拼成一条逻辑行再数，口径与 `findScan` 对齐；查找条的跨折命中计数本身是对的，这一版不改查找行为。

### Known limitations

- 真实 SSH 登录、PTY 交互、resize、tmux / vim 全屏、真 SFTP 上传下载与续传仍缺测试服务器与凭据：SFTP 子系统修复只在协议层单测与对真实服务器的握手上验证过，端到端登录会话未验；若目标服务端本身没装 `sftp-server`，文件面板仍会报错。
- 更新检查只到「跳转到 Release 页」为止，自动增量下载与原位安装尚未做。

## [1.1.1-RC3] - 2026-11-25

### Added

- **启动检查更新并跳转 Release 页面。** 启动缓一拍（1.5 秒）后静默查询 GitHub Release：当前是 RC 包就走预发布渠道，列出最近 20 条按版本号取最新（草稿排除）；正式包只看正式版。发现更新时在状态栏上方出提示条，「前往下载」交给系统默认浏览器打开 Release 页——外链只放行 https 且必须带主机名，拒绝 `file://`、`javascript:` 与空主机；「稍后」按这个版本记一次，同一版不再每次启动都弹。离线或查询失败只写诊断日志、不打扰；设置面板日志区另加「检查更新」手动入口，手动检查会提示「已是最新版本」或「网络不可用」。这条通道只做版本检查与跳转，不下载、不原位安装。

### Known limitations

- 真实 SSH 登录、PTY 交互、resize、tmux / vim 全屏、真 SFTP 上传下载与续传仍缺测试服务器与凭据：SFTP 子系统修复只在协议层单测与对真实服务器的握手上验证过，端到端登录会话未验；若目标服务端本身没装 `sftp-server`，文件面板仍会报错。
- A36 / A37 的初始导航抖动根因仍未定性：隔离单跑复现不出来，整跑成绩单继续如实跟踪。
- 更新检查只到「跳转到 Release 页」为止，自动增量下载与原位安装尚未做。

## [1.1.1-RC2] - 2026-11-25

### Changed

- **全量本地整跑复核与发布物料刷新。** 49 项本地整跑在本机完整跑过一遍：工作区单测、fmt / clippy、真窗口自检、拆包对字节、坏档急救等逐项过；成绩单、清单首部与十张发布截图随之刷新。本版不改变连接、传输与界面的任何行为。

### Known limitations

- 真实 SSH 登录、PTY 交互、resize、tmux / vim 全屏、真 SFTP 上传下载与续传仍缺测试服务器与凭据：SFTP 子系统修复只在协议层单测与对真实服务器的握手上验证过，端到端登录会话未验；若目标服务端本身没装 `sftp-server`，文件面板仍会报错。
- A36 / A37 的初始导航抖动根因仍未定性：隔离单跑复现不出来，整跑成绩单继续如实跟踪。

## [1.1.1-RC1] - 2026-11-25

### Changed

- **全量本地整跑复核与发布物料刷新。** 49 项本地整跑在本机完整跑过一遍：工作区单测、fmt / clippy、真窗口自检、拆包对字节、坏档急救等逐项过；成绩单、清单首部与十张发布截图随之刷新。本版不改变连接、传输与界面的任何行为。

### Known limitations

- 真实 SSH 登录、PTY 交互、resize、tmux / vim 全屏、真 SFTP 上传下载与续传仍缺测试服务器与凭据：SFTP 子系统修复只在协议层单测与对真实服务器的握手上验证过，端到端登录会话未验；若目标服务端本身没装 `sftp-server`，文件面板仍会报错。
- A36 / A37 的初始导航抖动根因仍未定性：隔离单跑复现不出来，整跑成绩单继续如实跟踪。

## [1.1.0-RC10] - 2026-11-25

### Changed

- **全量本地整跑复核与发布物料刷新。** 49 项本地整跑在本机完整跑过一遍：工作区单测、fmt / clippy、真窗口自检、拆包对字节、坏档急救等逐项过；成绩单、清单首部与十张发布截图随之刷新。本版不改变连接、传输与界面的任何行为。

### Known limitations

- 真实 SSH 登录、PTY 交互、resize、tmux / vim 全屏、真 SFTP 上传下载与续传仍缺测试服务器与凭据：SFTP 子系统修复只在协议层单测与对真实服务器的握手上验证过，端到端登录会话未验；若目标服务端本身没装 `sftp-server`，文件面板仍会报错。
- A36 / A37 的初始导航抖动根因仍未定性：隔离单跑复现不出来，整跑成绩单继续如实跟踪。

## [1.1.0-RC9] - 2026-11-25

### Changed

- **全量本地整跑复核与发布物料刷新。** 49 项本地整跑在本机完整跑过一遍：工作区单测、fmt / clippy、真窗口自检、拆包对字节、坏档急救等逐项过；成绩单、清单首部与十张发布截图随之刷新。本版不改变连接、传输与界面的任何行为。

### Known limitations

- 真实 SSH 登录、PTY 交互、resize、tmux / vim 全屏、真 SFTP 上传下载与续传仍缺测试服务器与凭据：SFTP 子系统修复只在协议层单测与对真实服务器的握手上验证过，端到端登录会话未验；若目标服务端本身没装 `sftp-server`，文件面板仍会报错。
- A36 / A37 的初始导航抖动根因仍未定性：隔离单跑复现不出来，整跑成绩单继续如实跟踪。

## [1.1.0-RC8] - 2026-11-25

### Changed

- **全量本地整跑复核与发布物料刷新。** 49 项本地整跑在本机完整跑过一遍：工作区单测、fmt / clippy、真窗口自检、拆包对字节、坏档急救等逐项过；成绩单、清单首部与十张发布截图随之刷新。本版不改变连接、传输与界面的任何行为。

### Known limitations

- 真实 SSH 登录、PTY 交互、resize、tmux / vim 全屏、真 SFTP 上传下载与续传仍缺测试服务器与凭据：SFTP 子系统修复只在协议层单测与对真实服务器的握手上验证过，端到端登录会话未验；若目标服务端本身没装 `sftp-server`，文件面板仍会报错。
- A36 / A37 的初始导航抖动根因仍未定性：隔离单跑复现不出来，整跑成绩单继续如实跟踪。

## [1.1.0-RC7] - 2026-11-25

### Changed

- **全量本地整跑复核与发布物料刷新。** 49 项本地整跑在本机完整跑过一遍：工作区单测、fmt / clippy、真窗口自检、拆包对字节、坏档急救等逐项过；成绩单、清单首部与十张发布截图随之刷新。本版不改变连接、传输与界面的任何行为。

### Known limitations

- 真实 SSH 登录、PTY 交互、resize、tmux / vim 全屏、真 SFTP 上传下载与续传仍缺测试服务器与凭据：SFTP 子系统修复只在协议层单测与对真实服务器的握手上验证过，端到端登录会话未验；若目标服务端本身没装 `sftp-server`，文件面板仍会报错。
- A36 / A37 的初始导航抖动根因仍未定性：隔离单跑复现不出来，整跑成绩单继续如实跟踪。

## [1.1.0-RC6] - 2026-11-25

### Changed

- **全量本地整跑复核与发布物料刷新。** 49 项本地整跑在本机完整跑过一遍：工作区单测、fmt / clippy、真窗口自检、拆包对字节、坏档急救等逐项过；成绩单、清单首部与十张发布截图随之刷新。本版不改变连接、传输与界面的任何行为。

### Known limitations

- 真实 SSH 登录、PTY 交互、resize、tmux / vim 全屏、真 SFTP 上传下载与续传仍缺测试服务器与凭据：SFTP 子系统修复只在协议层单测与对真实服务器的握手上验证过，端到端登录会话未验；若目标服务端本身没装 `sftp-server`，文件面板仍会报错。
- A36 / A37 的初始导航抖动根因仍未定性：隔离单跑复现不出来，整跑成绩单继续如实跟踪。

## [1.1.0-RC5] - 2026-11-25

### Changed

- **全量本地整跑复核与发布物料刷新。** 49 项本地整跑在本机完整跑过一遍：工作区单测、fmt / clippy、真窗口自检、拆包对字节、坏档急救等逐项过；成绩单、清单首部与十张发布截图随之刷新。本版不改变连接、传输与界面的任何行为。

### Known limitations

- 真实 SSH 登录、PTY 交互、resize、tmux / vim 全屏、真 SFTP 上传下载与续传仍缺测试服务器与凭据：SFTP 子系统修复只在协议层单测与对真实服务器的握手上验证过，端到端登录会话未验；若目标服务端本身没装 `sftp-server`，文件面板仍会报错。
- A36 / A37 的初始导航抖动根因仍未定性：隔离单跑复现不出来，整跑成绩单继续如实跟踪。

## [1.1.0-RC4] - 2026-11-25

### Changed

- **整理源码注释与仓库内文档。** 终端按键、标签焦点等注释里原先带的外部产品类比改成中性表述；一份未随包发布的内部调研笔记不留在公开仓库。本版不改变连接、传输与界面的任何行为。

### Known limitations

- 真实 SSH 登录、PTY 交互、resize、tmux / vim 全屏、真 SFTP 上传下载与续传仍缺测试服务器与凭据：SFTP 子系统修复只在协议层单测与对真实服务器的握手上验证过，端到端登录会话未验；若目标服务端本身没装 `sftp-server`，文件面板仍会报错。
- A36 / A37 的初始导航抖动根因仍未定性：隔离单跑复现不出来，整跑成绩单继续如实跟踪。

## [1.1.0-RC3] - 2026-11-24

### Fixed

- **SFTP 打开流程补齐子系统请求，连接不再被误报成网络不可达。** 以前握手、认证都在毫秒级完成，卡在打开文件这一段：会话通道打开后没有按 RFC 4254 先请求 `sftp` 子系统，服务端不会拉起 `sftp-server`，也就不回版本包，客户端干等到请求超时；前端再把那条超时统一翻成「连接失败：网络不可达或服务端限流」。现在先请求子系统再初始化 SFTP 会话，子系统请求失败会给出明确的协议报错，不再混进连接超时那一档。

### Changed

- **传输抽屉标题条去掉常驻「收起 / 展开」文案。** 收放入口与会话栏、文件面板对齐：双击横向把手收起、收起后单击贴边把手还原、`Ctrl+Alt+D`、标题条右键菜单；标题条不再留文字尾巴，也不响应点击折叠。

### Known limitations

- 真实 SSH 登录、PTY 交互、resize、tmux / vim 全屏、真 SFTP 上传下载与续传仍缺测试服务器与凭据：本版 SFTP 修复只在协议层单测与对真实服务器的握手上验证过，端到端登录会话未验；若目标服务端本身没装 `sftp-server`，文件面板仍会报错。
- A36 / A37 的初始导航抖动根因仍未定性：隔离单跑复现不出来，整跑成绩单继续如实跟踪。

## [1.1.0-RC2] - 2026-11-24

### Changed

- **界面控件状态按平台规范补齐。** 按钮、图标钮、分段选择、下拉条目、输入框都补上按压态（`:active`）与键盘焦点环（`:focus-visible`）；侧栏搜索与快速连接输入框补 hover 与焦点态，文件栏图标钮 hover 出浅底，与查找条同一套。
- **破坏性操作在右键菜单里用系统红标出。** 删除会话、删除远端文件、解散分组三条不再只靠颜色传达危险；菜单图标列固定宽度，有无图标文字起始对齐。
- **传输队列抽屉的折叠手势与会话栏、文件面板统一。** 双击把手收起、单击贴边把手还原，新增 `Ctrl+Alt+D` 快捷键；右键菜单提示同步到新键位。
- **圆角档位对齐规范。** 会话行、会话搜索框、提示条三处错档改正，按控件 / 输入标签 / 面板 / 浮层四档令牌归位；门禁 A4 现在机器校验圆角档位与状态族是否齐备。

### Known limitations

- 真实 SSH 登录、PTY 交互、resize、tmux / vim 全屏、真 SFTP 上传下载仍缺测试服务器与凭据：本版只在协议层单测和对真实服务器的握手上验证过（github.com:22 的 KEX 与主机密钥校验通过），端到端登录会话未验。
- A36 / A37 的初始导航抖动根因仍未定性：隔离单跑复现不出来，整跑成绩单继续如实跟踪。

## 各版本的更新内容（GitHub Release 文案直接取自本节）

> 规则：**先写更新内容，再打包**。每个版本一个 `## [版本] - 日期` 小节，发布时整段复制到 GitHub Release 即可。
> 只写用户能感知的变化；内部重构放 `### Changed`，未验证的能力写进 `### Known limitations`。
> 口吻：站在用这个软件的人这一侧说话（"我把 X 改成 Y"），不写成第三方播报。

## [1.1.0-RC1] - 2026-11-23

### Changed

- **分屏格子重连不再被参数校验挡掉。** 以前分屏开的格子在重连时把握手回调
  Channel 传成了 `null`；Tauri 的 Channel 参数按通道 ID 反序列化，`null` 会让整条
  `ssh_connect` 命令在参数校验阶段就被拒，这一格必然连不上。现在给一个留空回调的
  真 Channel，主路径与分屏路径走同一条连接链路。
- **文件面板的折叠手势与会话栏统一。** 以前会话栏双击分隔线就能收起，文件面板只能
  靠标题栏按钮收，双击右缘把手只是把比例重置到 50%。现在两条把手是同一套手势：
  双击把手收起这一侧，收起后单击贴边把手还原；标题栏按钮和 `Ctrl+Alt+F` 照旧保留。

### Known limitations

- 真实 SSH 登录、PTY 交互、resize、tmux / vim 全屏、真 SFTP 上传下载仍缺测试服务器
  与凭据：本版只在协议层单测和对真实服务器的握手上验证过（github.com:22 的 KEX 与
  主机密钥校验通过），端到端登录会话未验。
- A36 / A37 的初始导航抖动根因仍未定性：隔离单跑复现不出来，整跑成绩单继续如实跟踪。

## [1.0.10-RC10] - 2026-11-23

### Changed

- **建窗 / WebView2 失败时，整条错误链落进应用日志。** 以前 setup 里建窗失败只把 Tauri
  错误往上抛，探针的 stderr 被丢进 DEVNULL，日志尾巴只剩一句"启动失败"，根因（占用 /
  HRESULT）跟着丢了。现在失败先把顶层消息到根因的整条来源链写进 `logs/portio.log` 的
  setup 行，再照常往上抛；探针早退归因从日志尾巴就能认出这一类，不再只丢一个退出码。
- **A36 读到空版本串时，失败结论带上现场信号。** 以前只说"span.ver 空着"，分不清是
  导航到了旧骨架还是 app.js 中途炸了；现在结论里带上 readyState、标题、DOM 字节数、
  xterm 个数、findScan 类型，下次翻红不用重跑一轮才分得清是哪一种。

### Known limitations

- A36 / A37 的初始导航抖动根因仍未定性：隔离单跑复现不出来，这两条在整跑成绩单里继续
  如实跟踪，不降门禁标准。
- 建窗失败的错误链只落在本机日志，不出网；真实 SSH 登录 / PTY / 真 SFTP 上传下载仍缺
  测试服务器与凭据，只有协议层与本地回环验证。

## [1.0.10-RC9] - 2026-11-23

### Changed

- **真窗口探针拉起前先收掉自家残留，收尾后等树退净。** 整跑里 A37 撞过一次 WebView2
  `0x800700AA 请求的资源在使用中`（进程码 101）：上一个探针没退净的浏览器进程占着
  EBWebView 目录，下一个探针一拉起就炸。现在 A33 / A36 / A37 三条探针在拉起前按命令行
  扫一遍只属于本应用的进程（主进程名 + webview 的 `io.portio.desktop` 用户目录 /
  `webview-exe-name` 标记；别家 webview2 不碰），残留先收掉、再等它们真退；收尾同样
  等树退净，没收净的 PID 写进结论。
- **进程早退不再只丢一个退出码。** 探针从应用日志尾部认 WebView2 目录占用 / Rust panic，
  把原因翻成人话写进失败结论；认不出就照旧只报退出码，不猜原因。

### Known limitations

- A36 / A37 的初始导航不稳在隔离单跑里复现不出来：本机连发多轮 A33→A36 全绿、无残留；
  根因仍未最终定性，这两条在整跑成绩单里继续如实记失败，不降门禁标准。
- 这一版只动回归脚本，产品界面与协议层没有改动；安装包仍由 CI 三平台构建。

## [1.0.10-RC8] - 2026-11-23

### Added

- **交付记录从只钉 Windows 一份，扩到四个平台各记一条。** 以前 `docs/artifacts.json` 里只有
  x64 安装包一条；macOS universal dmg、Linux deb、Linux AppImage 交出去了却没留凭据。现在每一版
  四个平台各记一条：来源、tag、平台、文件名、字节、sha256、交付日期，同一版同一平台只留一条。
- **A48 再加一组 Release 资产大小核对。** 非 Windows 的包不在本机盘上，字节与 sha256 没法逐字节核；
  退一步拿 `gh release view --json assets` 对大小——记录里那个文件名得真挂在这一版 tag 的 Release 上、
  大小一字不差，对不上就判红。平台只认 `windows-x64` / `macos-universal` / `linux-deb` /
  `linux-appimage` 四条；gh 用不了这一组报未验，不报绿。

### Known limitations

- dmg / deb / AppImage 不在本机盘上，这一轮只核到 Release 资产大小那一层；它们的 sha256 是上一版
  记录下来的，没在这台机器上逐字节复核（AppImage 83 MB 这轮下载卡住，没拉下来）。
- Release 大小核对依赖 gh 能连上 api.github.com；连不上时这一组留 NOTE 报未验，不拿「没查到问题」
  冒充核过。
- 这一版安装包仍由 CI 三平台构建，本地没重新打包；Windows 那份从 Release 上原样下载，「装出来能不能跑」
  仍未验。

## [1.0.10-RC7] - 2026-11-21

### Added

- **整跑从此有一份成绩单，清单首部那串数字得跟我真跑出来的那一份对得上。** 每一轮整跑最后打印的
  「34 通过 / 0 失败 / 12 未验，124.8s，退出码 3」以前只活在屏幕上；抄进 `docs/rc-checklist.md` 首部的
  那一串，是我一个字一个字打进去的——打错一个数字，读的人没有任何办法发现，下一轮再打一遍，错的就被
  对的盖过去。现在 `python scripts\rc.py --record docs\rc-last-run.json` 会让这一跑自己落一份成绩单：
  逐项状态、耗时、理由都在里面，**汇总是从逐项数出来的**，不是另写一遍数字。
- **新门禁 A49（`scripts/check_rc_record.py`）** 拿成绩单去对清单：纸面自洽（有失败就必须退 1、有未验就
  必须退 3，一条 FAIL 底下写着「0 失败」就判红）；版本只许当前这一版或紧挨着的上一版（攒着几版之前那份
  不动，说明这一轮没整跑就抄了数字；也不许写比当前更新的版本）；编号得真在计划表里且不许记两遍；清单
  首部的项数 / 通过 / 失败 / 未验 / 耗时 / 退出码与成绩单**一字不差**；每一条未验都得在首部点到名；首部
  说「跳过 A1 / A32」的，成绩单里就不能记着这两项跑过了。
- **只跑几项时不许落成绩单**：`--record` 跟 `rc.py A5` 这种部分选择一起用会被当场拒掉（退 2），
  免得拿一份「就跑了一项」的纸去冒充整跑。

### Known limitations

- A49 核的是「纸面上的数字与机器那一跑对不对得上」，核不了那一跑本身对不对——判据对不对，还得看各条
  门禁自己的单测与反向验证。
- 成绩单版本滞后一轮是设计好的：这一跑写下的是它自己，A49 读的是上一份，所以清单首部得在整跑之后
  同步改；忘了改，下一轮就红。
- 这一版安装包仍由 CI 三平台构建，本地没重新打包；Windows 那份从 Release 上原样下载，「装出来能不能跑」
  仍未验。

## [1.0.10-RC6] - 2026-11-21

### Fixed

- **记录里那个 tag，以前只是我写下的一个名字。** 上一版 A48 记下了「这份包来自 v1.0.10-RC5」，可它从没问过
  仓库：这个 tag 到底在不在、指向哪次提交、那次提交里写的是哪个版本。tag 打错一个提交——或者干脆打在旧提交
  上——记录照样自洽，字节与 sha256 也照样对得上，因为那两栏算的是盘上那份文件。这一版让 A48 多问四句：tag
  得真在仓库里；它指向的那次提交里根 `Cargo.toml` 的版本必须等于记录写的版本；不是附注标签（没有「这一版做了
  什么」那段话）只留一句 NOTE；那次提交不在当前 HEAD 的历史线上（可能从别的分支发的版）也只留 NOTE。
- **git 用不了，这一组报未验。** 目录不是 git 工作区、或者这台机器上找不到 git，A48 就退 4，整跑把它折成
  「未验」——不拿「没查到问题」冒充「核过了」。
- **单测从 28 条加到 38 条**，tag 那一组占 10 条；反向验证改用真 git 建临时小仓库跑六档：全对得上退 0；
  tag 打到 RC4 那次提交上退 1 并点名「tag 打到了别的提交上」；仓库里没有这个 tag 退 1；轻量标签只留 NOTE
  仍退 0；不是 git 工作区退 4；把 git 从 PATH 里拿掉也退 4。

### Known limitations

- 这一组核的是「tag 指向的提交里版本对不对」，核不了「那次提交就是这只包」。包的字节只钉得住盘上那一份，
  「构建产物 ↔ 提交」这一步仍靠 CI 的日志。
- 本机这一轮仍打不出安装包（页面文件不够），这一版的 Windows 包从 Release 上原样下载；「装出来能不能跑」
  仍未验。
- 真实 SSH / PTY / tmux 全屏 / 真 SFTP：仍无测试服务器与凭据。

## [1.0.10-RC5] - 2026-11-21

### Fixed

- **「核的和交的是同一份」这句话，之前只活在我自己抄的日志里。** 上一版我在日志里写「本地交付的就是 Release 上
  那份，3384941 字节、sha256 是 ff080346 开头」——这一整句话没有一个字是机械核过的。换一版那天，盘上那份到底是
  什么、包体内写的是哪个版本，谁也说不清；更要紧的是**一份 RC3 的包只要改个文件名，字节与大小全对得上，装出来
  还是 RC3**。这一版新增门禁 **A48**，脚本是 `scripts/check_artifact_manifest.py`，配套一份 `docs/artifacts.json`：
  每交付一版记一条（来源、tag、文件名、字节、sha256、交付日期）。三条判据——记录自己得自洽（同一版同一平台只留
  一条、不许记比当前版本还大的版本、说 CI 就得写清 tag 且 tag 与版本一致、文件名里得带版本串、说本机构建就得写清
  是怎么打出来的）；盘上那份的字节与 sha256 都得跟记录对得上；Windows exe 的 PE 版本资源里那个串（FileVersion /
  ProductVersion）得是当前版本——文件名和字节都改得动，包体内这个串改不动。
- **没得核的时候它报未验，不报绿。** 这一版还没交过包（一条记录都没有），或者记着的那一份不在盘上（交付文件放在
  仓库外，换台机器就找不着），它都退 4；整跑把这一条折成「未验」记下来，不拿「没查到问题」冒充「核过了」。
- **顺带把一处看不清的话改清楚**：sha256 打印成「前 8 位…后 4 位」两段。之前截到前 12 位，改动落在末尾时两边看
  着一模一样，等于没说。

### Known limitations

- 这条门禁钉住的是「这一版那一份 Windows 安装包」；macOS 的 dmg、Linux 的 deb 与 AppImage 还没有各自记一条。
- 包体内的版本串只有 Windows 的 PE 资源读得到；读不出来时只留一句 NOTE，不当判红。
- 本机这一轮仍然打不出本地安装包（页面文件所在的盘紧），这一版的包由 CI 三平台构建，本地只到「CI 构建通过」。
- 真实 SSH / SFTP 会话仍缺测试服务器与凭据，未验证。

## [1.0.10-RC4] - 2026-11-21

### Fixed

- **编译报「找不到 crate」，可能不是代码坏了，是我盘上那份产物本身就是空壳。** 上一轮 rustc 被机器提交额度
  顶崩时，在 `deps` 里留下一个 **0 字节**的 `.rmeta`，而 `.fingerprint` 里那一格的 `invoked.timestamp` 还在——
  cargo 认为这一格「编过了」，于是永远不重编，`portio-app` 每次编译都报 `E0463: can't find crate`。
  报出来的话长得像代码问题，其实是产物问题，查起来比一次 OOM 难得多。这一版新增门禁 **A47**，脚本是
  `scripts/check_stale_artifacts.py`，三条判据：`deps` 里 0 字节的 `.rmeta` / `.rlib` / `.o`（这三种是编译与
  链接真读进去的东西，不一样长就必然炸）；其中指纹还挂着的那几份判红，并直接给出 `cargo clean -p <包>`；
  还挂着超过一小时的 rustc 进程（上一轮被打断没退干净的孤儿，白占着提交额度）。
- **它排在 A1 前面。** 这道闸的用处就是「别让这一轮白编一遍」，排在编译之后就没意义了，所以它在整跑里是
  第一项，不是最后一项。一个 target 目录都没有时（首次编译）它报「未验」，不拿「没查到问题」冒充「核过了」。

### Known limitations

- 这条门禁认得的是「空壳产物」这一种假绿；别种产物问题（比如 `.d` 写坏、增量缓存对不上源文件时间）它不管。
- 本机这轮打不出本地安装包：页面文件所在的 C 盘只剩 0.15 GB，`rustc` 直接报 `os error 1455 页面文件太小`。
  这一版的包由 CI 三平台构建，本地只到「CI 构建通过」。
- 真实 SSH / SFTP 会话仍缺测试服务器，未验证。

## [1.0.10-RC3] - 2026-11-21

### Fixed

- **更新内容里说我改了什么，得跟这一版真改过的东西对上。** 上一版那道门禁只管形状：顺序、日期、排版、
  子标题，一段话写成七截碎段它会红。可它管不了内容——我完全能把一句「我把 X 修了」写得漂漂亮亮，
  而这一版的代码里压根没动过 X，读的人看不出，我事后也看不出。这一版补上另一半，新增门禁 A46，
  脚本是 `scripts/check_changelog_facts.py`：小节里点到的仓库路径得真在仓库里（写成 `check_sites.py`
  这种笔误，读的人点开是空）；写了「改 / 修 / 加了某个代码文件」，那个文件得真在这一版的改动集里；
  提到门禁编号时 `scripts/rc.py` 的计划表里得真有这一项；反过来，这一版新冒出来的编号必须写进更新内容
  （加了道闸不吭声，读的人根本不知道多了这道闸）；这一版新增的脚本（单测除外）得点名，或者它上场的那道
  门禁被点名；计划表里写「会跑」的，分发处就得有对应分支——列出会跑、跑起来没这一支，绿的就不是真绿。
- **「这一版」按 tag 算，不按我记忆算。** 对照的是「版本号严格小于当前版本的那个最大的 `v*` tag」到工作区，
  未提交的改动也算在内，所以提交前跑、提交后跑、打完 tag 再跑，三种时候都对得上。本地没有更早的 tag
  （浅克隆、或者还没打过 tag）时它报「未验」，整跑也跟着记一条未验，不拿「没查到问题」冒充「核过了」。

### Known limitations

- 这条门禁核的是「说法与改动集对不对得上」，核不了「改得对不对」——功能正确与否仍靠前面那四十来条。
- 真实 SSH / SFTP 会话仍缺测试服务器，未验证。

## [1.0.10-RC2] - 2026-11-21

### Fixed

- **「这一版改了什么」那一段，不再被我自己写成七截碎段。** GitHub Release 的正文只有一句
  「看仓库里的 CHANGELOG.md」，所以那一段就是产品说明本身。上一版它被写成「每一行之间夹一个空行、
  续行再缩进两格」——在页面上一段话变成七个互不相连的段落，读起来像断句坏了，而且事后没人分得清
  这是排版事故还是我本来就想分行写。这一版把 `1.0.10-RC1` 那节改回单倍行距，并加了一道门禁 A45：
  `## [Unreleased]` 得排在最前、每个版本标题都带日期且版本串能解析、**当前版本必须有自己那一节
  且排在最前**（先写更新内容再打包，不许空着就发）、那一节里不许连着两个空行 / 不许空行后跟缩进续行 /
  行尾不许留空白、每节都得有白名单里的 `### ` 子标题。历史小节只查硬伤，不重排。

### Known limitations

- 门禁只管「当前版本那一节」的排版，历史十几段没有回头重排；它们当年就长那样。
- 真实 SSH / SFTP 会话仍缺测试服务器，未验证。

## [1.0.10-RC1] - 2026-11-21

### Fixed

- **回归脚本留在盘上的临时目录，现在自己删干净了。** 前几版每个「进真窗口」的门禁都会建一份一次性的
  浏览器配置目录（约 9 MB），收尾时一句「删不掉也别吭声」——库文件还没松手的那些就留在临时目录里。
  上个月这台机器 C 盘被顶到 0 字节，翻出来是我自己攒下的 113 个目录、1.3 GB，每跑一轮多一份。
  现在四件事都补上了：开跑之前先看目标盘还剩多少（不够就停下并说清差多少）、建出来登记在册、
  收的时候重试几次真删不掉就点名（整跑按失败算，不许绿着把垃圾留下）、跑前顺手清掉上一轮留下的
  ——只清自己的前缀，只清超过 6 小时的（刚建的那份可能是另一轮正在用的）。
  新增门禁 A44：把建 / 收 / 拦 / 点名叫停 / 陈旧清理各走一遍；两处反向验证（把「删不掉也当删掉了」
  装回去、把「够旧」这道闸拿掉）都各自翻红。

### Known limitations

- 仍只核「程序自己那一路」，安装包还没在真机上装过；真实 SSH / SFTP 缺测试服务器，未验证。
- 这条门禁只管 `rc.py` 自己建的临时目录；机器上别的应用留下的临时文件不在它清的范围里。

## [1.0.9-RC10] - 2026-11-21

### Fixed

- **同一份坏掉的会话清单，不会再「每启动一次就多拷一份」了。** 上一版起，清单读不懂时会先把原文件另存成
  `sessions.json.broken-<毫秒>`。可只要我不去动那份坏文件，**每启动一次应用就又拷一份**（毫秒不同，名字也就不同），
  十几次下来应用数据目录里就躺着一堆内容一模一样的副本。现在急救前先看一眼目录里有没有内容逐字节相同的副本：
  有就沿用那份、提示条报的名字也还是它，不再拷新的；内容变了才另存一份。
  顺带给自己加了一条门禁：同一份坏档连拉两次，第二次不许再冒新副本。

### Known limitations

- 仍只核「程序自己那一路」，安装包还没在真机上装过；真实 SSH / SFTP 缺测试服务器，未验证。
- mac / linux 没有 WebView2 那套调试口，这条门禁在那里只报未验。

## [1.0.9-RC9] - 2026-11-21

### Changed

- **「坏档先另存」这条，现在是每轮自动真跑一遍了。** 上一版（RC8）它只在无头页里核过——
  后端是自检自己扮的替身，`fs::copy` 一次真文件都没走。这一版把那次手活写成门禁：
  把真应用数据目录里的会话清单先按字节存下、种一截「断电写到一半」的 JSON、拉起 release 那份 exe，
  看真后端有没有另存出 `sessions.json.broken-<毫秒>`、副本跟种下去的一字不差、种下去那份有没有被反手
  改写成空清单，再拿「还没有这份清单」跑一趟对照（好档一个副本都不许冒），跑完按原字节收回、独立复量。
  九秒多一项，跑完我的盘跟跑前一模一样。

### Known limitations

- 这一项核的是「程序自己那一路」，不是「装到机器上那份」：安装包还没在真机上装过。
- 仍是「没装到机器上跑过」；真实 SSH / SFTP 缺测试服务器，未验证；mac / linux 没有那套调试口，这一项只报未验。

## [1.0.9-RC8] - 2026-11-21

### Fixed

- **会话清单读坏了，不再悄悄变成空清单。** `sessions.json` 要是被断电写成半截、或者版本串写着比程序还新的号，
  以前的做法是弹一句「读不出来」就从空清单开始。问题在下一步：我随手存一条会话，整份文件就被盖成「一条」，
  原来那些记录再也找不回来，也说不上丢在哪。现在读不懂时先把原文件按字节另存成
  `sessions.json.broken-<毫秒时间戳>`，再让界面从空清单起步——那条提示会直接写清另存成了什么名字。

### Changed

- **「读不出来」和「读坏了」现在分开说话。** 前者是文件系统或权限的问题（文件多半还在，先别存新会话），
  后者是文件本身的内容坏了（已经另存好了，可以继续用）。这两种情形以前共用一句含糊的报错，
  照着它做下一步只会做错。
- **「另存也没成」单独拦一句。** 万一应用数据目录写不进去，提示会明确说「先别存新会话，去应用数据目录把
  `sessions.json` 拷出来」，不让人以为已经救回来了。

### Known limitations

- 这条修复的自检（`#broken-store-test`）目前跑在无头页 + 后端替身上；真 exe 里那一路我在本轮亲手拉起来验过一次
  （坏文件另存、好文件不另存、原文件不动），但没做成每轮自动跑的项——留到下一轮搬进真窗口。
- 仍是「没装到机器上跑过」；真实 SSH / SFTP 缺测试服务器，未验证。

## [1.0.9-RC7] - 2026-11-21

### Changed

- **发布说明终于跟上版本号了。** `docs/release-notes.md` 的「当前状态」「一句话」和安装包名字一直停在
  `1.0.9-RC3`，而 1.0.9 已经走到 RC6——这段话是要整段复制到 GitHub Release 和群里用的，停在旧版本
  就是让人照旧名字去找包。现在版本串、包名与六版口径一次对齐。
- **1.0.9-RC1 的叙述原先挂着 RC3 的名。** 那一段讲的是「窗口起来了，不等于界面画出来了」，
  实际是 RC1 做的（A36）；已按真实版本号把 RC1–RC6 的次序排好，免得读的人以为 1.0.9-RC3 才做这件事。
- **「装到机器上跑过没」这句说得更准。** 原文写「界面改动都是在无头 Chromium 里量的」，可 21 条自检
  这六版已经在真 webview 里跑过了——只是跑的是我本地构建那份、不是安装包装出来的。两件事分开写，
  不拿一件替另一件担保。

### Known limitations

- 这一版只改文档，界面一行没动，没有新功能。
- 仍是「没装到机器上跑过」；真实 SSH / SFTP 缺测试服务器，未验证。

## [1.0.9-RC6] - 2026-11-21

### Fixed

- **最后两条只会在无头里跑的自检，现在也在真窗口里跑了。** `#net-fail-test` 核的是「后端出事时界面有没有话说」
  （列目录失败要留一句、传输失败要落成红条而不是永远排队、错因翻成人话）；`#connect-entry-test` 把新建连接 /
  快速连接回车 / 双击会话三条入口逐个点一遍，还钉住「新建连接必须从空白起」。这两条一直只在 `file://` 上跑——
  那儿没有真后端，偏好也是一个临时目录。

### Changed

- **判据的重心不在「收得回来」，而在「是不是真在我的偏好里跑的」。** 从 1.0.9-RC3 起，凡要改设置的自检都换一份
  一次性偏好目录去跑；这套法子用错地方，这两条会在一份空偏好里照样绿得漂亮，却跟我的会话清单一句都没说上。
  所以先证现场：页面里真有 Tauri 桥、`localStorage` 里真有我的主题偏好、界面底色跟应用数据目录里的 `theme.txt`
  对得上，再让后端真回一次 `sessions_read`。对不上就判红。
- **`#connect-entry-test` 起手就把内存里的会话清单清空**（它要核「新建连接从空白起」）。盘上那份因此先按字节存下，
  跑完按跑前状态收回，再独立读一遍逐份对——不信还原函数自己的返回值（这个坑 1.0.9-RC4 已经栽过一次）。
- **结论里不夸口。** 实测这两条自检根本不写盘，所以绿的那句写的是「跑完一个字节没动」，并明说收回这套是护栏、
  不替它们担保。

### Known limitations

- 只在 Windows 上核（mac / linux 没有这套 WebView2 调试口，报未验）。
- 仍是「没装到机器上跑过」；真实 SSH / PTY / SFTP 缺测试服务器，未验证。

## [1.0.9-RC5] - 2026-11-21

### Fixed

- **窄窗布局那条门禁，现在也在真窗口里跑了。** 它量的是真实几何（导入下拉有没有溢出侧栏、
  传输队列收起后还剩不剩半截空白、文件面板折叠后终端是不是真吃满），可一直只在无头浏览器里
  按 `--window-size` 跑两档——那里没有真窗口的排版与主题。
- 真窗口只有一个宽度（启动就固定 1180×690）。要它能窄，不用改程序：调试口本身就带着换视口的命令，
  把布局视口改成 1024 / 900，界面跟着重排，量的还是真实几何。

### Changed

- **换视口这条命令是「会话级」的：连接一断就回原样。** 第一版想省事，设视口走一条连接、
  读结果走另一条——读到的会是退回 1180 的那份。现在两档都跑在同一根连接上：
  换宽度 → 导航 → 读它自己写的结果 → 再换 → 再导航。
- **判据第一层是「它到底在多宽的窗口里量的」。** 拿界面自报的宽度跟我要求的那档对：对不上就判红。
  这条不是形式——反向验证把「换视口」做成空转，两档自检照样全绿，判据照样点名
  「自检说自己在 1180 宽里量的，它不是 1024」。
- **第二层是「两档真是两个宽度」。** 两档几何一模一样，说明界面对着同一个宽度量的，只算核了一档；
  现在折叠态终端宽度必须按档收窄（本轮实测 1024 宽 834px、900 宽 710px）。
- 隔离照旧：这两档跑在一份一次性偏好目录里，跑完连目录一起删，再核我自己那份偏好库文件数 /
  字节 / 时间戳一个没动、窗口底色文件写回原样。

### Known limitations

- 还有两条界自检没进真窗口：`#net-fail-test` 与 `#connect-entry-test`（会摸到真后端，得先确认不落盘）。
- 只在 Windows 上核；mac / linux 没有 WebView2 调试口，那两处报未验。
- 仍是「没装到机器上跑过」；真实 SSH / SFTP 仍缺测试服务器。

## [1.0.9-RC4] - 2026-11-21

### Fixed

- **最后两条自检也进了真窗口：会话增删改与已知主机面板。** 上一版把「会改设置」的九条搬进去之后，
  `#sessions-test` / `#hosts-test` 还只在无头浏览器里跑——那里没有后端，`sessions.json` 一个字节也没被写过。
  它们不敢搬，是因为在真后端上起手就会把会话清单清空。

### Changed

- 想给后端也换一份一次性目录，行不通：实测给子进程改 `APPDATA` 完全没用，应用取的是 Known Folder API，
  不认进程环境变量，新目录里什么都没长出来、我自己的目录照样被启动改写。所以改成**先存、跑完收回、再读一遍核对**：
  跑前把 `theme.txt` / `sessions.json` / `known_hosts` 按字节存下，跑完先收进程（后端落盘是「先写 .tmp 再改名」，
  得等它落稳），再按原字节写回；原本就没有的那份（测试自己造出来的）收走。
- **收得干净不干净，不由还原函数自己说了算。** 反向验证时撞到过一次：把还原函数换成「什么都不做、直接回空清单」，
  判据照样报绿——而我的会话清单其实已经被换成测试那 45 条了。现在收完再独立读一遍，逐份跟跑前存的字节对，
  对不上的直接点名报红；那一遍要是没读到，也算没收干净。
- **还得证明它真的写了。** 跑完 `sessions.json` 没冒出来也没变化，说明这两条根本没走真后端，那还是「没核」，
  直接判红——而不是因为「两条自检都绿」就收下。

### Known limitations

- 窄窗那条（`#narrow-test`）仍没搬：真窗口只有一个宽度，量不出两档。
- 只在 Windows 上核；mac / linux 没有 WebView2 调试口，那两处报未验。
- 仍是「没装到机器上跑过」；真实 SSH / SFTP 仍缺测试服务器。

## [1.0.9-RC3] - 2026-11-20

### Fixed

- **要改设置的那批自检，也终于在真窗口里跑过了。** 上一版只把「不动设置」的七条搬进应用窗口；
  主题 / 界面字号 / 密度 / 强调色 / 终端配色 / 启动布局 / 权限列 / 开局格数 / 面板宽度 这九条
  还只在无头浏览器里跑。它们要改的正是我自己的偏好，靠「跑完写回去」不可靠——
  中途崩了、超时被杀，就写不回去。现在只给这个子进程一份**一次性**的偏好目录，
  它的设置是空的、首启默认，全不心疼；跑完连目录一起删。

### Changed

- 隔离成没成不靠嘴说：跑前跑后量一遍我真偏好目录里的库（文件数 / 总字节 / 最新时间），
  一个都不能变；变了就判红。
- 启动时它会按新偏好的主题把窗口底色文件 `theme.txt` 重写一遍，而这份文件落在我自己的目录里——
  跑完按原字节写回，写完再读一遍核对，对不上就判红。
- 空偏好首启那一帧 `about:blank` 也是 `readyState=complete`，光等「加载完」会读到空白页；
  改成等标题栏那个版本串真出现，才认这是本应用的界面。

### Known limitations

- 会话与已知主机这两条（`#sessions-test` / `#hosts-test`）没搬：它们在真后端上起手就把会话清单清空。
- 窄窗那条（`#narrow-test`）没搬：真窗口只有一个宽度，量不出两档。
- 只在 Windows 上核；mac / linux 没有 WebView2 调试口，那两处报未验。
- 仍是「没装到机器上跑过」；真实 SSH / SFTP 仍缺测试服务器。

## [1.0.9-RC2] - 2026-11-20

### Fixed

- **自检只在无头里跑过，等于没在真窗口里跑过。** 那 21 条界面自检一直是开个 Chrome 无头、
  带 `file://` 地址跑的：那里没有真后端，`localStorage` 还是临时目录。真窗口是另一回事。
  现在会把其中只动内存的七条（分屏 / 复制粘贴键位 / 折叠 / 右键菜单 / 查找 / 分屏查找 / 传输队列）
  真在应用窗口里跑一遍，七条都得报出**它自己的**结果才算过。

### Changed

- 跑自检之前先把我的偏好存一份、跑完原样写回去——实测自检会把 `portio.drawer` 从 28 改成 172，
  那是我的设置，不该被回归测试顺手挪走。写回之后还要再读一遍核对，对不上就判红。
- 会改设置的那几条（主题 / 字号 / 密度 / 强调色 / 终端配色 / 启动布局 / 权限列 / 开局格数 /
  面板宽度 / 会话 / 已知主机 / 窄窗）**不在真窗口里跑**：它们动的是真偏好，有的还会落到真文件。
- 探针不再相信「浏览器报的标题」：翻到某个自检时，浏览器那份标题会比页面慢一拍，
  会把上一条的结果读成本条的。现在标题从页面自己嘴里读，而且只在地址 hash 对上之后才认。

### Known limitations

- 只核这七条「跑得动、结果对」，剩下十几条仍只在无头里跑。
- 只在 Windows 上核：mac / linux 没有 WebView2 这一套调试口，那两处仍报未验。
- 这一项不核界面长什么样（视觉靠 `docs/shots` 的十张图与无头截图）。
- 真实 SSH 登录、PTY 交互、真 SFTP 传输仍未验证（缺测试服务器）。

## [1.0.9-RC1] - 2026-11-20

### Fixed

- **窗口起来了，不代表界面画出来了。** 上一版会拉起 `portio-app.exe`、确认进程没退、标题带 `Portio`
  ——可那个标题是配置文件里写死的，窗口一开就挂着。`WebView2` 起不来、资源路径错、`app.js` 语法炸，
  窗口照样在、标题照样对，这一整类失败以前一条都拦不住。现在这一项会走 WebView2 自己的调试口
  （只对这一个子进程开，改了机器上的任何设置都没有），进真 webview 读四件事：页面有没有从
  `about:blank` 导航到界面、`readyState` 是不是 `complete`、标题栏里那个版本串是不是**这一版**的、
  `app.js` 里的函数在不在、终端对象建没建、DOM 有没有肉（九万多字节，不是一副骨架）。

### Changed

- 判定分档更诚实：**「手上这份 exe 不是本版构建」报未验，不报红。** 红的意思是这件事坏了；
  「我拿一份 1.0.7-RC3 的 exe 去核 1.0.9 的界面」只是这轮没核到——它会点名两个版本号，并提醒先构建。
- 探针不再抢在页面解析完之前下判：导航到了只是 `interactive`，等 `readyState` 变 `complete`（最多 10s）
  再读，免得把「正在加载」误判成「加载坏了」。

### Known limitations

- 这一项只核界面**加载出来了**，不核长什么样（视觉靠 `docs/shots` 的十张图与无头截图）。
- 只在 Windows 上核：mac / linux 没有 WebView2 这一套调试口，那两处仍报未验。
- 界面里那些自检（`#find-test` 等）仍是在 Chrome 无头里跑的，不是在真窗口里跑的。
- 真实 SSH 登录、PTY 交互、真 SFTP 传输仍未验证（缺测试服务器）。

## [1.0.8-RC10] - 2026-11-20

### Fixed

- **CI 里跑的那 154 条单测，我本地整跑一条都没跑过。** `scripts/test_*.py` 这一批核的是回归脚本自己
  （「A34 有没有真接进计划表」「编号写错会不会装作跑过」「截图清单的版本串对不对」……），
  它只在 CI 的 `ci.yml` 里被跑：`python -m unittest discover -s scripts -p "test_*.py"`。
  而我在本地跑 `python scripts\rc.py`，A1 是 `cargo test`、A32 是 fmt/clippy，**这一批从来没进过整跑**。
  于是「改完 `rc.py` 忘了跑对应的 `test_rc_*.py`」这种情况，本地三十几项全绿、推上去 CI 才红——
  正好和 RC3 定下的「本地的绿要等于 CI 的绿」相反。现在 A35 把这一批纳入整跑，口径与 CI 那条命令一模一样。

### Changed

- 判定上不留「没查到问题就算过」的口子：`Ran 0 tests`、或者压根没解析到「Ran N tests」，
  都直接判红——那正是「discover 一条都没找到，却装作跑过」的样子。按平台跳过的条数会单独写明，
  免得「163 条通过」被读成「所有条都跑过」。
- 单测新增 `scripts/test_rc_scripts.py` 9 条（六种判定，外加「A35 真接进计划表与分派链」
  「本地这条 discover 命令与 CI 那条一致」）。

### Known limitations

- A35 跑的是**脚本层的测试**，不覆盖 Rust 与界面本身（那两块分别由 A1 与各项 `#xxx-test` 管）。
- 装到机器上之后跑起来的那份仍未验证（见 RC9 的 Known limitations）。

## [1.0.8-RC9] - 2026-11-20

### Fixed

- **「包没问题」这句话，我一直核的是包外面的名字，没核包里装的是什么。** A11 只认文件名对不对、
  体积像不像话；A33 拉起的是构建产物 `release/portio-app.exe`。可这两件事之间那一步——**安装包里面
  到底放了哪份 exe**——一直没人看。上一轮留下的、名字刚好的旧包，或者打包时拿错了二进制，
  这两项都会照旧报绿。现在 A34 把包装拆开核：用 7-Zip 把 A11 认的那份包拆到临时目录（只拆不装，
  不写注册表、不进开始菜单、拆完删掉），拿里面的 `portio-app.exe` 跟构建产物逐字节对。

### Changed

- 判据不是「差几个字节就算了」。实测拆 RC8 的包：两边都是 13709312 字节，SHA-256 却不同——差的 3 个字节
  在 `__TAURI_BUNDLE_TYPE_VAR_UNK` 与 `__TAURI_BUNDLE_TYPE_VAR_NSS` 这串上，是打包器把「还不知道打成什么包」
  的 `UNK` 改写成包型 `NSS`。所以 A34 精确抹掉这几位标记之后逐字节比：别处差一个字节就是红，
  包里那份还写着 `UNK` 也是红（说明打包器根本没改写它，装上去的是打包前那份）。
- 认包口径收成一处：`versioned_bundle()` 同时给 A11 与 A34 用，两项认的必然是同一个文件。
- 单测新增 `scripts/test_rc_installer.py` 13 条（标记读取/抹平、五种判定、拆不出时的原因、两项共用一个认包函数）。

### Known limitations

- A34 核的是**安装包里的 exe**，不是装到机器上之后跑起来的那份——安装后启动仍未验证（装一次要写注册表与开始菜单，
  属于「不动用户机器」的范围）。
- 没装 7-Zip 的机器上这一项报「未验」，不算通过。

## [1.0.8-RC8] - 2026-11-20

### Fixed

- **我核的那份 exe，一直不是用户装的那份。** A33 昨天真把程序拉起来了，可它拉的是 `target/debug`
  里的 debug 版；A11 认的安装包也是 `--debug` 打出来的那个（4591521 字节），而我从 Releases 下到、
  交给你的包是 release 构建的（3380393 字节）。也就是说「核过了」只核到了我手上那份。
  现在构建、核验、交付统一走 release：`app_exe_dirs()` 先 release 后 debug，`find_app_exe()`
  把「哪一档构建」一起返回，A33 的结论末尾必须写着 `（release 构建）`；A11 认包也只认跟 A33
  同一档的目录——核 release 就只认 release 打出来的包，debug 包不再能顶上去。

### Changed

- `bundle_dirs(kind)` 取代原来的 `BUNDLE_DIR` 常量：要哪一档就只给哪一档，档不明才两档都看。
- 单测从 25 条加到 30 条（`test_rc_artifacts` 13 → 18、`test_rc_launch` 12）：新增「档要跟着实际那份走」
  「档必须写进结论」「未知档才回退两档」「CARGO_TARGET_DIR 也算进候选」等。
- 本地交付物从此是 release 安装包，体积与 Release 页上的 Windows 包同一个量级。

## [1.0.8-RC7] - 2026-11-20

### Fixed

- **「子系统是 GUI」不等于「这份程序起得来」。** A10 一直只读 PE 头里那个 `Subsystem` 字段——
  它能说明这份 exe 被标记成窗口程序，说明不了它跑起来会不会当场退出、WebView2 起不起来、
  窗口标题对不对。现在加了一项 A33：真把它拉起来，等窗口、核标题里带 `Portio`、再盯几秒确认
  没当场崩，最后连子进程一起收掉，不在桌面上留窗口。进程自己退了、进程在但一个窗都没画出来、
  标题不对、标题里出现 `ERR:`——四种都是红。

### Changed

- A33 在 mac / linux 上报「未验」，在 Windows 上真跑；`rc.py` 的项从 32 变 33，
  退出码口径不变（0 全核过 / 1 有失败 / 2 编号错 / 3 有未验）。
- 新增 `scripts/test_rc_launch.py` 12 条：五种判定各钉一条、多窗口里有一个带 `ERR:` 就必须红、
  「拉起过就必须收掉」、以及「判定写好了没接进计划表也算白写」。

## [1.0.8-RC6] - 2026-11-20

### Fixed

- **「回归全绿」里，不再藏着一项从来没核过的东西。** 以前 `rc.py` 只要没有 FAIL 就退出 0，
  于是那些**没跑**的项（这一版还没打包、截图清单还没出、机器上没有 Chrome、`--fast` 跳过了
  `cargo test`）跟真跑过的项混在同一句「通过 / 跳过」里，看上去是一片绿。现在没核过的单列成
  **未验**：屏幕上打 `[未验]`，汇总写成「N 通过 / N 失败 / N 未验」，并且给一个自己的退出码
  **3**——脚本再也没法把它当全绿收下。
- **未验的每一项都写明「为什么没跑」。** 汇总之后逐条列出，长原因截断、空原因写「没说原因」，
  末尾再给一句怎么补（缺包先打包、缺图先 `python scripts\shots.py`、只改了前端就重跑全量）。

### Changed

- 退出码从三种变四种：0 每项都真跑过且过 / 1 有失败 / 2 编号写错 / 3 没有失败但有未验项。
  失败优先：两样都有时先把失败项与修法说完，未验的留到失败修完再补。
- 新增 `scripts/test_rc_summary.py` 11 条，钉住四种退出码、失败优先、逐项原因、长原因截断。

## [1.0.8-RC5] - 2026-11-20

### Fixed

- **标题栏那个版本号，现在有人核对了。** 以前它跟清单文件是两回事：进位脚本会去改它，
  核对脚本却不看它——手改一次、或者改动漏了一半，界面就会自己撒谎，说自己不是一个版本。
  现在进位一次写全七处（`Cargo.toml` / `package.json` / `tauri.conf.json` / 标题栏 /
  `Cargo.lock` 里三个 crate），核对一次也核对七处，哪一处跟别人不一样就点名那一处。
- **`Cargo.lock` 跟着版本号一起走。** 它原本要等下一次构建才刷新，所以「进位之后没构建就提交」
  会把锁文件停在上一个版本；平时看不出来，等谁跑 `cargo build --locked` 才当场红。现在进位
  直接写它，不再依赖「先跑一遍 cargo」。

### Changed

- 回归 A5 的判据从「三处一致」扩到「七处一致」，新增 `scripts/test_check_versions.py`
  9 条、`test_set_version.py` 4 条锁文件用例（反证：单独把标题栏或 lock 里一个 crate
  写回上一版，都会被点名）。

## [1.0.8-RC4] - 2026-11-20

### Fixed

- **折成两行的长命令，现在搜得出来了。** 以前 `Ctrl+F` 是逐行扫 buffer 的：一条命令被终端
  折成两行、查询词恰好骑在折点上时，两行各自都凑不出完整的那串，结果就是「明明终端里有，
  就是搜不到」。现在先按折行关系把连续几行拼成一条逻辑行再扫，命中再映射回真实的
  （行, 格）；跨折行的命中按格累加长度，`select()` 会自己绕过折行把整串选中，复制出来
  也是完整的一串，不会被截成半截。
- **不越过硬换行乱拼。** 只有「上一行是自动折行」才允许拼；两行各自回车结尾（比如
  `abc` 一行、`def` 一行），拼起来正好是 `abcdef` 也不张嘴，不会凭空多出命中。

### Known limitations

- 命中仍然只高亮当前那一条（`select()` 一次只能选一处），不是编辑器那种全量标色。
- 端到端只在本地回环与自检页里验过，没有真服务器上跑长命令回显。

## [1.0.8-RC3] - 2026-11-20

### Changed

- **本地全绿不再等于推上去才发现红。** 回归脚本多一项 A32：`cargo fmt --all --check` 与
  `cargo clippy --workspace --all-targets -- -D warnings`，跟 CI 那关同一个口径。
  A1 一直只跑 `cargo test`，而 CI 是 `fmt → clippy → test` 三道——2026-11-19 就出过一次
  「本机全过、推上去红在 clippy」，回头补一遍 `cargo fmt --all` 才平掉。现在两条都过，
  「回归全过」这句话才配得上。
- **报错说到点子上。** 格式没过报 `crates\core\src\lib.rs:36` 这样的位置（同一个文件的两个 hunk
  折成一条，不重复也不虚高）；clippy 报 `文件:行:列`；两道同时没过时一次说清，不用你自己翻日志。

### Known limitations

- A32 在本机增量约 7–45 秒，全量首跑要几分钟（CI 上走 rust-cache，与本机耗时不是一回事）。

## [1.0.8-RC2] - 2026-11-20

### Changed

- **回归脚本能只跑其中一项了。** 以前想核一条，只能整跑 A1–A30；写 `python scripts/rc.py A11`
  还会被当成不认识的参数直接退出——改一处、核一处这条最常用的动作反而最贵。
  现在 `python scripts/rc.py A11`、`python scripts/rc.py A10 A11`、`python scripts/rc.py A10,A11`
  三种写法都认（全角逗号也认），只跑选中的那几项，报告顺序仍按清单走。
- **编号写错会直接说错在哪，不会装作跑过。** 写 `A99` 会回一句「不认识的编号：A99」并以退出码 2 结束，
  不静悄悄地跑 0 项然后报「汇总：0 通过」。

### Known limitations

- 只跑几项时看到的「通过」只覆盖那几项，别当成整套回归的结论；整套仍得整跑一次。

## [1.0.8-RC1] - 2026-11-20

### Changed

- **回归里「安装包」那一项不再拿旧包充数。** 它以前取「打包目录里 mtime 最新的那个 `.exe`」，
  于是我仓库根上留着一个两个版本前的包，它也能判过——这一项等于在问「我本地有没有留下过安装包」，
  而不是「这一版的包在不在、体积像不像话」。现在它读界面里的版本号去找
  `Portio_<当前版本>_x64-setup.exe`（bundle/nsis、仓库根、`CARGO_TARGET_DIR` 三处都看），
  **找不到就 SKIP 并点名眼前的旧包**，让我自己知道还得打一次包。

### Known limitations

- 这条只证明「包在、名字对、体积在 2–30 MiB」，不证明包能启动，也不证明里面的界面是这一版；
  真机装一遍仍得自己动手（桌面锁屏期间没做）。

## [1.0.7-RC10] - 2026-11-20

### Fixed

- **列目录失败时，界面不再一声不响。** 远端 / 本地两块文件列表以前绕过统一的错误口子直接调后端：
  路径打错、目录被删、权限不够，回包一抛错就只剩一条没人看见的拒绝——面板还停在旧目录，一句话都没有。
  现在两处都过同一个口子：块里留一句「列目录失败，原因见右下角提示」，错因弹成一句人话。
- **上传 / 下载失败时，那一行不会再永远停在「排队」。** 以前后端一抛错，收尾那一步就被跳过，
  行既不说失败也不说完成，进度条一直空着。现在失败落成红条 +「失败」，标题条计数照算。
- **错误翻译不再只认小写。** 系统与协议栈的回包常写 `Permission denied`、`No such file or directory`，
  以前按小写比对，首字母大写的一律掉进「xxx 失败：原文」的兜底；现在比对用全小写副本，展示仍是原文。

### Changed

- 回归清单加第 30 项（`#net-fail-test`）：塞一个会抛错的后端替身，核「出错也要有话说」这一路。

### Known limitations

- 这轮核的是「界面有没有话说」，不是「文件真的传过去了」：仍无可用 SSH 测试服务器，
  真实的磁盘满 / 断线 / 权限不足端到端没验。

## [1.0.7-RC9] - 2026-11-20

### Fixed

- **传输队列里那句「空。上传、下载、同步的进度都会在这里」不会再赖着不走。** 抽屉的空态以前是
  `.drawer-body` 里的一段裸文本，而第一行传输出现时要删的是 `.hint`——两个名字对不上，于是三条传输都在
  跑了，抽屉顶上还挂着一句「空」。现在空态是个真元素（`.drawer-empty`），第一行一出现就把它摘掉。
- **标题条的队列计数改成跟着实际行数走。** 以前只有「完成」那一刻才更新一次计数，所以刚开始传的时候
  数字还是旧的（开三条、结束一条，数字从 0 跳到 1）。现在每加一行就同步一次，一眼就能看出还有几条在跑。

### Changed

- 首发物料重出一套图：设置面板从「自定义」做进来之后长到十六项，一屏放不下，
  所以拆成「自定义」（面板顶部）与「已知主机」（滚到底）两张，四场景 × 深浅的八张变成五场景 × 深浅的十张；
  主界面与分屏两张也把传输队列填上了三条（演示数据），不再是空抽屉。
- 物料页的能力表对齐到现在：密度三档 24/28/32、终端字号 9–24、强调色六套、终端配色四档、
  两块面板的启动显隐、权限列、开局格数、面板宽度两层——以前那行还写着「密度两档、字号 11–18」。

### Known limitations

- 这两条修的都是界面状态与计数，**真实上传 / 下载（含断点续传）仍然没有可连的服务器，端到端未验证**；
  A29 用演示数据在无头页里核的是「空态消失 / 计数 / 百分比 / 完成与排队文案 / 行不出抽屉」。
- 设置面板那两张图是同一扇面板的上下两截，图与图之间靠面板边框分隔；在真窗口里滚动的手感未验。

## [1.0.7-RC8] - 2026-11-20

### Added

- **面板宽度终于分了两层**。以前只有一层：拖过就记住，开机照上次的来；想"每次开机都是同一个宽度"的人没得选，
  而上一次拖出来的宽窄，常常只是临时为某台机器、某个文件面板调的。设置里现在有两行——
  「面板宽度 · 打开时」选 `记住上次` / `用默认`，「默认会话栏宽度」挑 `窄`(200) / `标准`(264) / `宽`(328)。
  选「用默认」，每次打开三处尺寸都回到一个干净的开局：侧栏用你挑的那档，终端与文件面板回 50/50，传输队列回一行高。

### Changed

- 拖拽尺寸这件事改成了两半：`setSidebarUI` / `setSplitUI` / `setDrawerUI` 只改界面，
  `applySidebar` / `applySplit` / `applyDrawer` 才写记忆层。只有你手拖、双击把手、点抽屉标题条这些动作才动记忆；
  开机按偏好落尺寸时一个字都不写盘。顺带修掉一个老毛病：会话栏折叠 / 展开（包括开机那一下）会顺手把宽度写回盘里，
  跟"只改界面不落盘"的口径对不上。

### Known limitations

- 「用默认」只覆盖三处尺寸，不管两块面板的收放（那是「启动时」那两行的活），也不管分屏格数。
- 默认宽度只有三档，不能填任意像素；分栏与抽屉的默认值钉在 50/50 与一行高，暂时不可调。
- 仍是预发布；macOS / Linux 包只在 CI 里构建通过，我没在真机上装过。

## [1.0.7-RC7] - 2026-11-20

前两版管的是面板开着还是收着、里面摆哪几列；这一版管**开局摆几格终端**。

### Added

- 设置里多一行「终端 · 开局格数」：`单屏` / `2×2 四格`，默认单屏（和以前一样）。
  选了四格，下次打开 Portio 第一个标签就直接摊成四格——左边跑日志、右边盯 `top` 那种用法，
  不用每次开机先把分屏快捷键按两遍。
- 新开的标签仍然是一格。这一档只管**打开应用那一刻**，不接管你手上的动作。

### Changed

- 跟「启动时」那两行同一套口径：点了只落盘，眼前这个标签不会当场被摊开。
- 四格就是普通分屏叠两次，焦点、`Ctrl+F` 只认当前格、关一格补洞这些既有规则一个都没另写。

### Known limitations

- 只有单屏与 2×2 两档，没有「记住上次」——分屏是每个标签自己的状态，目前还没有按标签记忆。
- 四格在窄窗里每格会很窄（这是这个档位本来的代价）；真机上四格的实际手感还没在真实窗口里点过。

## [1.0.7-RC6] - 2026-11-20

上一版管的是"开局时面板开着还是收着"，这一版管**面板里面摆哪几列**。
远端文件行比本地多一列权限（`drwxr-xr-x`），它有用，也真占地方：窄窗里那 68 像素常常
是从文件名那儿抢来的。所以给一个开关——嫌挤就藏起来。

### Added

- **文件面板 · 权限列**可以在设置里选「显示 / 隐藏」，默认显示（和以前一样）。
  藏起来之后，那 68px 会**整条还给文件名**，而不是留一块空位——文件名能多看见四五个字。
- 这一档是**点了立刻生效**的，不用等下次打开（跟「启动时」那两行不一样）。

### Changed

- 隐藏的做法是把这个网格轨道真正收走（5 列减到 4 列），不是把单元格设成 `display:none` 了事。
  行高、行宽、大小与时间两列的右缘都不动——右对齐的列要是跟着挪位，整张表就歪了。

### Known limitations

- 本地行本来就没有权限列，这个开关只管远端那一栏。
- 只做了"显示 / 隐藏"两档，没有做成"列管理器"（暂时也不打算让人自由挑列序）。

## [1.0.7-RC5] - 2026-11-20

颜色和字号都能调了，这一版调**开局的样子**。原来"会话栏收起来、文件面板也收起来"
只能一次一次点，重开还得再点一次；现在两处各有一层「启动时」的偏好：
记住上次 / 总是展开 / 总是收起。

### Added

- **会话栏 · 启动时**、**文件面板 · 启动时**各三档：记住上次（默认，和以前一样）、总是展开、总是收起。
  想每次开机都是干净的全屏终端，就把两处都设「总是收起」；想一进来就看见两侧面板就都设「总是展开」。
- 设置面板里这两行就摆在等宽字体下面，`.hint` 写明了「只管下次打开，眼前这一下不动手」。

### Changed

- 折叠逻辑拆成两半：**只改界面**与**改界面 + 落盘**。启动时按「启动时」偏好强行收放，
  不会把「记住上次」那份记忆改掉——否则你选了「总是展开」之后想换回「记住上次」，
  上一次手动收起的事实已经没了。
- 会话栏 / 文件面板的宽度、分栏比例照旧记你拖出来的值，启动偏好只管显隐，不管宽度。

### Known limitations

- 这一版只做"启动时显隐"。启动时默认几格屏（单屏 / 2×2）、文件面板哪些列可关，还在后面。
- 「总是收起」只在启动那一刻生效；启动之后再手动展开，本次会话就保持展开（下次启动仍按偏好收起）。

## [1.0.7-RC4] - 2026-11-19

前两版都在改颜色，这一版改的是**看得清不清**。字号原来是"一条滑杆管终端、界面字号写死在令牌里"，
现在拆成两套各自管各自的；密度补到第三档；终端字体能换。

### Added

- **界面字号两档**：标准 / 大一号。它只抬界面文字（会话名、按钮、路径、提示），
整块刻度一起抬——只放大正文会让标题跟正文脱档。
- **终端字号放开到 9–24**（原来 11–18）。大屏上 9 号能多塞好几列，离得远就用 24。
- **等宽字体四选**：自动 / JetBrains / Cascadia / Consolas。每个族名串末尾都留了 `monospace` 兜底——
回落到比例字体等于让终端每一列都错位，这个不行。
- **密度第三档「宽松」**：紧凑 24 / 标准 28 / 宽松 32，相邻两档正好差 4px。标题栏那颗钮改成三档循环。

### Changed

- **界面字号与终端字号互不带动**：调界面字号不会把终端里的字挤小，调终端字号也不会把界面撑大。
这两件事本来就不是一个方向的需求，绑在一起只会让人两头都调不到位。
- xterm 不认 CSS 变量，所以换字体不是"改个 CSS 就完事"：换完当场把真终端对象的 `fontFamily`
改掉再重量一次格子——否则你会看到字变了、但列宽还是旧字体算的。

### Known limitations

- 字体只给四档，不能填任意字体名。
- 换字体依赖机器上装没装；没装就按族名串里的顺序回落，观感可能与名字不完全一致。

## [1.0.7-RC3] - 2026-11-19

上一版能换主色了，但终端那套色还跟界面主题绑在一起——界面切浅色，终端也得跟着变白。
这一版把终端配色单独拎出来：**换终端主题，界面纹丝不动；换界面深浅，终端纹丝不动。**

### Added

- 终端配色四档：跟界面（默认，还是原来那套）/ Dracula / Solarized / Nord。设置里一行四个按钮，选完关掉也记得。
- 每套是**成套换**的：背景、前景、选区、ANSI 八色一起走。只换底不换字那种事没干——
浅底配浅字等于让人瞎。

### Changed

- 规则收进设计规范：终端预设档里**不许放光标色**。光标永远跟主色走，它是主色的一份投影；
要是被配色预设接管，用户会以为"我换了个终端配色，光标颜色怎么也变了"。
- 「跟界面」这一档是**删掉 `data-term` 属性**，不是写成 `data-term="auto"`。
写成 auto 的话属性一直在，浅色档就永远回不去——这个坑我自己踩了一版才看见。

### Known limitations

- 三套外来配色只做深色版（它们本身就是深色主题）；没有 Solarized Light 这类浅色变体。
- 只有这四档，不能自己填任意十六色。

## [1.0.7-RC2] - 2026-11-19

自定义从这一版开始做。以前我能调的只有三样：主题（深/浅/跟随系统）、密度（标准/紧凑）、终端字号（11–18），
其余全钉死。你说"自定义程度太低"，那就从最扎眼的那一处开始——**主色**。

### Added

- 强调色六套预置：青（默认）/ 蓝 / 紫 / 琥珀 / 玫瑰 / 青柠。设置面板里一排色片，点一下即时生效、关掉也记得。
  换的不只是按钮：当前标签、选中行、拖拽中的把手、终端光标都跟着走。
- 深色与浅色各一套值——同一批色相在浅色下压暗一档，白底上才看得清。
- 自检 `#accent-test`（回归清单 A21）：验的是"主色真的走到该去的地方、且没走到不该去的地方"，
  包括"压在主色上的文字不许跟主色同色"（否则按钮上的字直接消失）与"主按钮底色确实跟着主色"。

### Changed

- 配色规则写进设计规范：**只换跟主色一起走的四个令牌**（主色、压在主色上的字、标题栏标记描线、终端光标）。
  终端里红绿黄蓝的语义色**不跟着换**——那是 `git diff`、`ls` 上色的意思，跟着主色走就没法读了。

### Known limitations

- 现在还只有预置六套，不能自己填任意色值（要填得先进规范，另开一轮）。
- 界面字号、等宽字体、终端配色方案、面板布局仍未开放，排期见 `docs/backlog.md`。

## [1.0.7-RC1] - 2026-11-19

日志满 1 MiB 会轮转成 `portio.log.1`。轮转刚发生那一下，`portio.log` 是空的——
而这时候我按「看日志」和「复制诊断信息」，看到的是**空**。偏偏就是这种时候我最需要它。

### Fixed

- 读日志改成：当前文件有内容就读它；当前文件不存在、或者是个空文件，就回落到 `portio.log.1`。
  当前文件一旦有了新的一条，就只读它，旧内容不混进来；两份都没有时仍然是空（不弹错）。

### Added

- 一条单测走四个状态：① 当前文件已被改走、只剩 `.1` → 读到旧的两行；② 当前文件是 0 字节的空文件
  → 还是读到旧的两行；③ 当前文件写进新的一条 → 只读新的，旧内容不许出现；④ 两份都删掉 → 空串。

### Known limitations

- 只回落到一份 `.1`（轮转只保留一代）。如果连续两次轮转之间还夹着空窗，拿到的是更早一份。
- 「定位日志文件」仍然定位 `portio.log` 本身（当前文件），不会跳到 `.1`。

## [1.0.6-RC10] - 2026-11-19

设置里那个「定位日志文件」，在我这台机器上按下去一直没反应。原因不在按钮，
在它交给资源管理器的那条命令行：我的用户目录叫 `C:\Users\Tyler Zhang\`，中间有个空格。

### Fixed

- 「定位日志文件」在路径含空格的机器上会失灵：旧写法把 `/select,<路径>` 当成一个普通参数
  交给 `Command::arg`，一遇空格，**整个参数（连开关一起）**被括进引号，资源管理器拿到的开关名
  成了 `/select,C:\Users\Tyler`，于是去选一个不存在的路径。现在按它要的形态给 `/select,"<路径>"`
  （引号只包路径），并用 `raw_arg` 逐字送过去，不让系统再改一遍。中文目录名同理。

### Added

- 一条单测覆盖三种写法：含空格的英文路径、含空格的中文路径（都只在引号里），
  以及"旧写法确实把开关括进引号、新写法没有"——这条断言在改回旧写法时会直接失败，并打印出真实的命令行。

### Known limitations

- 资源管理器窗口本身没法在自动化里验证（跑测试的这台机器桌面是锁着的）；
  "命令行构造对了"是测试证明的，"窗口里真的选中了那个文件"要靠实机点一次。
- 日志刚轮转、只剩 `portio.log.1` 时，「看日志」读不到内容（既有行为，这一版没动）。

## [1.0.6-RC9] - 2026-11-19

「复制诊断信息」这个按钮，本来就是给我在出事的时候按的。可它读日志的方式是
"整份文件一次性当成 UTF-8 读进来"——文件里只要有一个坏字节，我按下去拿到的就是**空**。
日志坏掉的时候，恰恰是我最需要把它交出去的时候。

### Fixed

- 「复制诊断信息」改成按行切、逐行容错解码：坏字节就地变成一个 `�`，坏字节**前面与后面**
  完好的行都照样拿得到；`\r\n` 的行尾会被去掉。文件不存在/读不动仍然当作没有内容（不弹错）。

### Added

- 三条单测：故意往日志里塞半截写入与一组非 UTF-8 字节（`0xFF`、孤立续字节、`NUL`）→
  前面五行与后面那一条必须都在、坏行变成 `�`、行数对得上且不留 `\r`；只取最后 N 行与各种边界
  （空文件、全是换行、单行无换行、CRLF）；文件不存在读成空串。

### Known limitations

- 只按 `\n` 切行；一份用老式 `\r` 单独换行（经典 Mac）的文件会被当成一整行。
- 坏字节落在行首时，那一行前半段仍然是 `�`，看不出原来的内容（原文本来就已经丢了）。

## [1.0.6-RC8] - 2026-11-19

我最需要的其实是崩溃那一行日志；而它有可能在我最需要的时候被静默丢掉。

### Fixed

- 写日志的互斥原来是**进程级**的一个开关：只要有一条正在写，其它线程的整条日志就被直接扔掉。
  界面这边一次抛一串错误、几个后台任务同时报错，或者一个任务正写日志时另一个任务崩了，
  后面的行就消失了（最要命的是崩溃那条）。现在改成"同线程重入直接放过、跨线程排队等一等"：
  该写的都写，也不会把两条日志的字插到同一行里。
- 同一线程重入的判定改成按线程算并带自动复位——写日志自己炸了、崩溃钩子又写一遍时，
  不会无限递归，也不会把闸卡死（卡死的后果是从此所有日志都静默消失）。

### Added

- 两条单测：八个线程各写 120 条 → 磁盘上必须正好 960 条、每一条都完整落在自己那一行、
  内容一条不差；同线程重入被放过且闸能复位（复位后才写的那条必须真的落盘）。

### Known limitations

- 并发下"不丢行"是在本机单测里证明的（回环文件、八个线程）；真实机器上磁盘写慢、
  日志目录被占用这类情形没模拟。
- 日志目录里如果只剩 `portio.log.1`（刚轮转完、新文件还没建），「看日志」读的是新文件，
  这属于既有行为，未改。

## [1.0.6-RC7] - 2026-11-19

服务器换了钥匙、你连上去被拒了，终端里只有一行"主机密钥校验失败"，却没告诉你该去哪儿删记录。

### Fixed

- 前端一直在等 `HOSTKEY_CHANGED` 这个标记（收到它就写"主机密钥变了！记录是哪个、这次是哪个，
  确认重装过就去「设置 → 已知主机」删掉这台机器的记录再连"），但后端从来没发过它：
  握手阶段指纹对不上就已经断开，那半段"发现变了"的代码根本走不到。
  现在协议层把变更做成一个明确的方法（`SshError::hostkey_changed_tag`），app 层在建连失败时转成
  `HOSTKEY_CHANGED|记录|本次` 交给界面——那句怎么处理的提示终于能到人眼前了。
- 顺带说明：删记录只是让这台主机重新走一次首次信任，校验标准没降低。删完再换第三把钥匙来，
  照样报"变了"（这条也写进了单测）。

### Added

- 已知主机面板的回归 A20 `#hosts-test`：三条记录画三行、计数写「3 条」；长指纹只露前 10 位加省略号、
  全文挂 `title`；`h.example.com:2222` 删掉之后同一台机器的 `:22` 还在（端口是键的一部分）；
  删完有回执；IPv6 主机整串显示也能删；删空之后没有行、计数写「无」、空态解释在；再喂一批能正常长回来。
- Rust 侧补四条单测：密钥变更的标记格式（三段式、只有变更才带）、其它连接错误不许被当成变更、
  删记录之后重连回到首次信任（且重新信任之后仍能报警）、删一台机器的某个端口不影响它的别的端口。
- `scripts/rc.py` 收到 A20（20 项）。

### Known limitations

- 主机密钥真正"变了"这条路只在单测里走过：没有可用的 SSH 服务器，没法真的换一把钥匙让它在中途报警。
- "删记录 → 重连"这一整条要真机和真服务器一起才完整；这里只到协议层与面板层。
- macOS / Linux 包仍只到 CI 构建通过，未在真机装过。

## [1.0.6-RC6] - 2026-11-19

关掉 Portio 再打开，会话栏里的「最近使用」空了，三台机器全挤在「更早」底下。

### Fixed

- 前后端把"这台机器上次什么时候用过"叫成了两个名字：界面写 `last`，磁盘那边按 `last_used` 读。
  于是每存一次清单，那个时间戳就被抹成 0——重开之后没有一台算"最近用过"，
  「最近使用」一组空着，用过十几次的机器也埋进「更早」里。
  现在两边统一叫 `last_used`，读的时候老文件里的 `last` 也认，不至于把旧清单读坏。
- 「会话清单」的落盘逻辑抽成单独一步（先写 `.json.tmp` 再改名），并补了两条单测：目录不在时自己建、
  写完不留临时文件、整份覆盖不叠加旧行；坏 JSON 在校验那步就被拒，磁盘上原来那份好文件原封不动。

### Added

- 回归里新增 A19 `#sessions-test`：加三条、改一台（不新增且排到最前）、封顶 40 条、清单里没有口令字段、
  分到分组后组头与计数对、折叠状态记进本地、移出分组落回「未分组」、解散最后一组回到「最近使用」、
  删一条同时从清单和列表消失、搜索只留命中且计数写成「命中/总数」，
  最后再钉一条"磁盘上写着 `last_used` 的清单读回来要认得出最近使用"。
  把字段换回 `last` 跑，正是这一条 FAIL。

### Known limitations

- 会话的增删改与分组只在无头里跑过；真机上点着做一遍（含双击连上、右键菜单）仍未做，桌面锁着时截不到窗口。
- 拖拽分到分组一直没做（`docs/backlog.md` 有记），这一版只覆盖右键分到分组。
- 无 SSH 服务器，真实登录 / PTY / 传输仍未验证。

## [1.0.6-RC5] - 2026-11-19

点「新建连接」时，框里还留着上一台机器的参数——端口、认证方式、私钥路径都没回位。

### Fixed

- 「新建连接」现在真的从空白起：主机清空、端口回 22、认证回口令、私钥路径清空，私钥框收起、口令框露出。
  以前只清主机和口令两项，改过一台密钥登录（还带非 22 端口）的会话之后再点新建，
  框里仍是那台机器的端口与私钥路径——一不小心就带着别人的私钥路径去连新主机。
- 顺手把面板赋值改成"每次六项一律重写"，以后加字段也不会漏清。

### Added

- 回归里新增 A18 `#connect-entry-test`：按入口一条条点——新建连接、快速连接一行回车、
  双击会话（口令认证那台），把面板六个字段读出来比对；另带两条：`ssh://ops@[fe80::1]:2200`
  要解析成主机 `fe80::1` + 端口 `2200`，空输入只提示不开面板。
  把老写法换回去跑，`新建连接`那组 5 条断言全 FAIL 并逐条点名（端口 `2222`、认证 `key`、私钥路径还在、
  两个字段框显示也没换回来），修完之后整跑 18 项全 PASS（`cargo test` 82 passed 也在里面）。

### Known limitations

- 这套入口检查只在无头里跑过，真实窗口里点着看的那一遍仍未做（截屏时桌面锁着）。
- 这一版跟着打三平台包（`Portio 1.0.6-RC5`），macOS 与 Linux 的包照旧只到"CI 构建通过"，没在真机装过。

## [1.0.6-RC4] - 2026-11-19

分屏用一个真 Bug 报了回来：查找条记住的是"上一格的行号"。

### Fixed

- 分屏之后 Ctrl+F 搜的是上一格。点一下别的格换焦点，查找条上的计数还是旧格的（比如 `1/3`），
  Enter 跳过去却在**这一格**的错行上高亮——计数有、地方不对，不会报错，只会让人觉得"搜索不准"。
  现在换格会重扫：计数、命中、选区跟着当前格走，上一格的高亮顺手收掉。
- 换标签本来就会收起查找条（行号属于上一个标签的 buffer），同一条 lane 上换格却没管，这一版补齐。

### Added

- 回归里新增 A17 `#find-pane-test`：四格各写自己的标记词（3 / 1 / 2 / 1 处），走一遍
  "A 格查到 3 处 → 切 C 格计数归零转红 → C 格查自己的词逐条跳 → 切回 B 格 → 关掉后四格不留高亮"。
  修之前这 10 条断言全 FAIL（正是这个 Bug），修之后全 PASS。

### Known limitations

- 分屏 + 查找只在无头里跑过，真实窗口里点着看的那一遍没做（这台机器常被占用，截屏时桌面锁着）。
- 三平台包已出（`Portio 1.0.6-RC4`，预发布，Windows / macOS universal / Linux 各一份），但 macOS 与 Linux 的包没在真机装过。

## [1.0.6-RC3] - 2026-11-19

上一轮留下的尾巴：对外三处（README / 发布说明 / 文档站）跟到了 RC1，但物料页还指着 RC8、版本写 RC10，
而且进位后这三处又落后了一版。这一版把对外文字一次性对齐到同一个版本。

### Changed

- `docs/press-kit.md` 的「现在可以下载什么」段：标题版本改成当前版本，表格补全 Linux 两个真实产物名
  （`Portio_1.0.5-RC8_amd64.deb` / `.AppImage`），加一句 Release 页入口；"未签名""未在真机装过"一处没删。
- README / `docs/release-notes.md` / `docs/site/index.html` / `docs/press-kit.md` 的版本串统一到当前版本；
  "只改物料没重新打包"那句把 RC1、RC2、RC3 也算进去，不再只写 RC9 / RC10。
- `docs/release-notes.md`「版本号怎么读」原来写"第 1 个候选版"，进位后对不上，改成按轮次读：
  1.0.6 这轮的第 N 个候选版。

### Known limitations

- 仍然只有 `v1.0.5-RC8` 一份可下载的包；RC9 起这几版二进制没变，所以对外只能引导到 RC8。
- 文档站只在本机 Chrome 无头里验过，没有线上地址。

## [1.0.6-RC2] - 2026-11-19

「Alpha 只打 tag、RC 才发包」这条规则以前只活在 `release.yml` 里的一段内联 bash 里：本地跑不了、
没有测试、改错了要等真打 tag 才炸。这一版把它搬出来，顺手补掉了兜底分支的一个真问题。

### Fixed

- `release.yml` 的 gate 用 `case` 的 `*` 兜底，把所有不认识的后缀都当正式版处理——`v1.0.6-Beta1`
  会被当成正式版挂进 Latest。现在未登记的后缀直接判失败，不会静默发包。
- tag 与仓库版本不一致、tag 缺 `v` 前缀，两种情况都会在 gate 里明确报错退出（以前是 `echo ::error`，
  行为一样但没有测试保证）。

### Changed

- 判定逻辑抽到 `scripts/release_gate.py`，workflow 只负责调用（`--github-output` 写回 `$GITHUB_OUTPUT`）。
- 新增 `scripts/test_release_gate.py`：17 个用例覆盖 Alpha / RC / 正式版三条分流、版本不一致、
  `-Beta1` 这种未知后缀、PATCH 越界（`1.0.11`）、tag 缺前缀、真实仓库版本能被解析、CLI 写输出文件。
  CI 的 `version` 作业本来就在跑 `unittest discover -s scripts`，这 17 个跟着一起跑。

### Known limitations

- 仍然没有真推过 Alpha tag：分流逻辑现在有单测，但「推一个 Alpha tag → 只产生 tag、不产生 Release」
  这件事本身还没在 GitHub 上实测过一次。

## [1.0.6-RC1] - 2026-11-19

这一版没动程序，动的是"对外说法里已经过期的那几处"——同一件事三个页面三种说法，用户读到会以为装错了版本。

### Fixed

- `docs/site/index.html`：标题旁的版本号、页脚的版本号、安装段的文件名、版本规则段，全都还停在
  `1.0.5-Alpha1` / `Portio_1.0.5-Alpha1_x64-setup.exe`，改成 `1.0.6-RC1` 与真实产物名
  `Portio_1.0.5-RC8_x64-setup.exe`。
- `docs/release-notes.md`：一句话、安装步骤、版本号怎么读三段里的 `Alpha2` 换成当前版本；
  「这是内测版、用的是调试构建」这句过期了——包现在是发布构建（`tauri build` 的默认 profile），
  照实改成「候选版（RC）、发布构建、功能冻结只修 Bug」。
- `README.md`：版本号那段只写了 Alpha 规则，补上 RC 与"当前在哪个版本、最新包是哪个"。

### Known limitations

- 三处文案现在都指向 `1.0.5-RC8` 那批包；`1.0.6-RC1` 只是仓库里的开发版本号，没有对应产物。
- macOS / Linux 的包仍然只到「CI 构建通过」，没在真机装过。

## [1.0.5-RC10] - 2026-11-19

这一版仍然没有改程序，做的是"对外说的话"——把中文和英文两份介绍收进一页，配上一批图用。

### Added

- `docs/press-kit.md`：中文与英文各一份一句话 / 两句话简介、一张"能力 vs 现状"对照表（中英并列）、
  八张截图的说明与文件名对应、以及一栏"不要这么说"的红线。
- 事实先核过再写：字号是 11–18（不是 1–32）；口令是密文落盘 + 本机主密钥，**不是系统钥匙串**；
  这几条都按代码现状写，不按印象写。

### Known limitations

- 英文版只是文案，界面本身还是中文（界面多语言不在 RC 阶段范围）。
- 对照表里"真实服务器端到端""代码签名"两行仍标着未验证 / 未签名，没有为了好看抹平。

## [1.0.5-RC9] - 2026-11-19

这一版没有新功能，先把"对外说话用的图"定成一套规格。凡是拿这台机器去讲 Portio 的地方——
README、发布页、商店描述——用的都是同一批图：1180×690 逻辑尺寸、2 倍像素密度、深浅各一套，
四个场景分别是主界面、终端分屏、导入下拉、设置面板。

### Changed

- 新增 `scripts/shots.py`：一次跑完八张图，每张出图前先查标题里有没有 `ERR:`，
  出完再校验 PNG 必须正好 2360×1380，对不上就判失败——图歪了不会被悄悄交付出去。
- 前端新增 `?theme=light|dark` 这种钩子参数（写在 hash 后面），用来指定截图主题；
  图和界面用的都是应用自己的渲染，没有另画一份假界面，会话与已知主机是演示数据。

### Known limitations

- 无头浏览器里没有 Tauri 后端，所以两张文件栏显示"连上主机后显示远端目录"、传输队列是空的。
  这是如实的一张图，没有 P 图补内容；带真实文件列表的素材要等有可连的测试机再补。

## [1.0.5-RC8] - 2026-11-19

设置里能切"标准"与"紧凑"两档，差别只在行高（28 → 24）。这条我以前只是点两下看一眼，
没有量过——"看着没歪"和"每一处都严丝合缝"是两件事。这一天把两档量成了数字。

### Added
- 新增无头自检 `#density-test`：九处行高元素（会话栏标题 / 终端标题条 / 文件标题条 / 两路文件栏 /
  两条文件行 / 传输标题条 / 传输行）在两档里各自量高度与位置，判五件事：
  ① 每档 `--row` 读出来就是 28 / 24，两档只差 4px；
  ② 每处高度严丝合缝等于本档 `--row`（容差 0.6px）；
  ③ 两档高度差正好 4px——差多了说明某处偷偷用了别的数；
  ④ 切档只许改高度，左右位置与宽度一动不动（容差 1px）：横向重排是这类 bug 最常见的样子；
  ⑤ 切完窗口不横向溢出、导入那排不溢出会话栏。
  另外还验设置里的分段控件两档都选中对应项、切回原档位能回去；量完把临时塞进去的两条行拿掉。

### Changed
- 回归清单 §1 新增 A16；`scripts/rc.py` 的 plan 与分派同步（A15 的分支由兜底 `else` 改成显式 `elif`）。
- **改准一处不实描述**：清单 §2 的 M10 原写"设置里密度三档"，实际只有标准与紧凑两档。
  已改成"两档（标准 / 紧凑）"，并把"宽松档"这个想法记进 `docs/backlog.md`（功能扩张，留到 v0.4 之后）。

### 验证方式
- 无头 `#density-test`（900×620 与默认窗宽）→ `DENSITY-SELFTEST-OK`：
  标准 `--row 28px`、紧凑 `24px`、`delta 4`；九处元素两档高度分别 28 / 24 全部对上，
  左右位置与宽度两档完全一致（`sessHead 0/264`、`termHead 264/360`、`filesHead 624/340`…）；
  `compactOverflow 0`、`actionsOverflow 0`；切回标准档 `back {density standard, row 28}`。
- **反向验证一**（把文件行写死成 30px）：FAIL 六条——「remoteRow 标准档高 30px，应等于 --row 28px」
  「remoteRow 两档高度差 0px，应正好 4px」及 localRow 同样两条。
- **反向验证二**（只在紧凑档把本地文件栏右移 6px）：FAIL 四条——
  「localBar 切档后左右动了 624 → 630」「localBar 切档后宽度变了 340 → 334」及 localRow 同样两条。
  两例跑完都从备份还原（`restored: True`）。
- `python scripts/rc.py` 全跑 → **16 通过 / 0 失败 / 0 跳过，134.6s**。

### Known limitations
- 这里量的是几何（高度、位置、宽度），量不到"24 高下 12 号字读起来挤不挤"——那仍要靠眼睛，实机未看。
- 切片一档（标准 ↔ 紧凑）只在无头 Chrome 里验过，真机 WebView2 未实测。
- 文件行与传输行是自检里临时塞进去的（无头下文件列表只有提示、队列是空的），
  真实数据里行数多了以后的滚动、虚拟滚动（如果有）没量。
- 清单 §4 的 9 项真服务器项、§2 其余人工项仍未跑；安装包仍未签名。

## [1.0.5-RC7] - 2026-11-19


上一轮我把查找的判据补到了中文与颜色，但素材只有 120 行——那是"够产生滚动"，不是"真长"。
这一天里最常遇到的情形是翻一屏前几百行的日志尾巴，而滚动缓冲默认 8000 行。
所以这一轮把账本摊到 **800 行、80 处命中**，并把最难的那几类字符都放进去。

### Added
- `#find-test` 的长 buffer 段从 120 行扩到 **800 行**（命中从 12 处增到 80 处）。素材里现在同时有：
  中文宽字符前缀、**emoji 前缀**（`😀` 是代理对：两个 code unit 占两格）、**组合字符行**
  （`e\u0301` 一个格子两个 code unit）、ANSI 颜色包裹、以及两个 `Portio_lon` 半截词诱饵。
- 新增"扫描规模"判据：每次按键都要把整段 buffer 重扫一遍，探针记下行数与扫过的字符数
  （实测 `rows 807 / chars 16607`），并要求扫描复现的命中条数与面板计数一致——
  这条专门拦"只扫可视区"这种偷工（那样会漏掉滚动缓冲里的命中）。

### Changed
- 判据里的"中间那条"从固定的第 5 条改成 `floor(80/2)` 那条（素材变长后要落在真正的中间）。
- 清单 §1 的 A15 行、§2 的 M9 行、`scripts/rc.py` 的 A15 标签同步改写；
  `chrome_title()` 与 `a_page()` 加了 `budget` 参数，A15 的虚拟时间预算给到 20s（800 行 + 80 次跳转更吃时间）。

### 验证方式
- 无头 `#find-test`（900×620 与默认窗宽）→ `FIND-SELFTEST-OK`：
  `long {wrote 80, flushed 80, hits 80, label 1/80, center {at 40, row 415, viewportY 408, wantY 408, baseY 793}, last {at 79, row 805, viewportY 793 = baseY}, after 80, scan {rows 807, chars 16607, hits 80}}`。
- **反向验证一**（把 `findScan` 的行循环改成只扫可视区）：FAIL 五条同时点名——
  「长 buffer 计数是 2，应为 80」「计数文字是 1/2」「逐格扫得 80 条，查找认为 2 条」
  「列号对不上：`[{row:795,findCol:0,cellCol:0},{row:805,findCol:11,cellCol:7}]`」「扫描复现的命中是 2 条，应为 80」。
- **反向验证二**（把格号修复放回去：`col: cellOf[at]` → `col: at`）：FAIL 点名 emoji 行
  「列号对不上：`[{row:25,findCol:6,cellCol:7}`（emoji 前缀）、`{row:45,findCol:6,cellCol:11}`（中文前缀）…]」
  以及「长 buffer 里跳过去选到的不是查询词：`[{i:1,row:25,got:" Portio_lon"}…]`」。
  两个反例跑完都从备份还原（`restored: True True`）。
- `python scripts/rc.py` 全跑 → **15 通过 / 0 失败 / 0 跳过，68.6s**。

### Known limitations
- **"边打边扫"的毫秒耗时在这个无头环境里量不到**：`--virtual-time-budget` 下 `performance.now()`
  在定时器回调里是冻结的（实测定时器内前后读数完全相同），所以探针只报扫描规模，不报耗时。
  真要量耗时，得在真机 WebView2 里用真实输入打一遍——这条仍未验证。
- 800 行还不是 `scrollback` 的上限（默认 8000）：满缓冲时的扫描规模、以及滚动条拖到中间时的跟手度没量。
- emoji 只在"前缀"位置上验过，命中词本身含 emoji 的情形没覆盖。
- 真机 WebView2 仍未实测（宽字符在真实字体度量下是否与格号一致，理论上一致但没看过）。
- 清单 §4 的 9 项真服务器项、§2 其余人工项仍未跑；安装包仍未签名。

## [1.0.5-RC6] - 2026-11-19

上一轮我把查找的账算清了，但账本里只有 banner 那 5 处、而且全是英文。真连上机器以后，
屏幕上最多的是中文和颜色——那一类行上，查找的高亮其实一直在往右偏，只是没人量过。
这一轮补的就是这个：**修一个真 Bug，同时把能抓它的判据补上。**

### Fixed
- **中文（宽字符）行上，查找高亮整体右偏**。`findScan` 把 `translateToString()` 返回的
  "字符下标"直接当成 `select()` 要的"格号"用，而宽字符占两格却只出一个字符——一行里只要
  前面有中文，后面的命中列号就小了几格，跳过去高亮的是错位的一段字。现在改成：真命中时逐格
  走一遍、把每个字符记到它所在的格号上，命中给的是真格号（只在有命中的行才建这张映射，
  平时不多花时间）。

### Added
- `#find-test` 追加三组素材与五条判据（A15 覆盖范围随之扩大）：
  写 120 行真实感的输出——每 10 行一处命中，交替插中文前缀与 ANSI 颜色包裹，再埋两个
  少个尾字母的 `Portio_lon` 当诱饵；然后判 ① 计数 12 条、面板 `1/12`；② 逐格重扫一遍，
  两套扫法必须给出同一个格号；③ 逐条跳过去，`getSelection()` 取回的必须是查询词本身
  （中文行、带色行都走一遍）；④ 中间那条要落在视野中间（`viewportY` 对齐 `命中行 - 半屏`）；
  ⑤ 最后一条贴底被夹住时也必须真的可见、且确实滚到底；滚过之后旧行还在（条数不掉）。

### Changed
- `#find-test` 的第 ② 条判据从"按列号切片取字"改成"真的跳过去看选区"——切片是按字符切的，
  正是它让上面那个偏移一直没被发现。

### 验证方式
- 无头 `#find-test`（900×620 与默认窗宽）→ `FIND-SELFTEST-OK`：
  `hits 5`、`long {wrote 12, flushed 12, hits 12, label 1/12, center {row 65, viewportY 58, wantY 58}, last {at 11, row 125, viewportY 113 = baseY}, after 12}`。
- **反向验证**（两个反例分别放回去）：
  ① 把 `col: cellOf[at]` 还原成 `col: at` → 立刻三条同时点名：
  「按命中跳过去，选出来的不是查询词：[{i:4,row:4,got:"加 Por"}]」
  「列号对不上（把字符下标当成了格号？）：[{row:25,findCol:6,cellCol:11}…]」
  「长 buffer 里跳过去选到的不是查询词：[{i:1,row:25,got:"字符 Portio"}…]」；
  ② 把 `scrollToLine(hit.row - floor(rows/2))` 改成 `scrollToLine(hit.row)` →
  「中间那条没滚到视野中间：viewportY 65，应 58」。两个反例跑完都从备份还原（`restored: True True`）。
- `python scripts/rc.py` 全跑 → **15 通过 / 0 失败 / 0 跳过**。

### Known limitations
- 中文只在无头 Chrome 里验过，真机 WebView2 的字符宽度量还没核（`col` 现在按格算，理论上与字体无关，
  但没实测）。
- 120 行是"够产生滚动"的量，不是"很长"：`scrollback` 默认 8000，几百行、上千行时扫描耗时与
  滚动跟手度都没量。emoji（宽度 2 且是组合字符）没进素材。
- 命中行居中只判"落点算式对不对"，判不了"看着舒不舒服"。
- 清单 §4 的 9 项真服务器项、§2 其余人工项仍未跑；安装包仍未签名。

## [1.0.5-RC5] - 2026-11-19

RC 阶段第五件：查找这个功能出错最安静——计数多一条少一条、跳过去高亮的不是那一条、
没命中却不变红，用的人只会觉得"这搜索不太准"，说不出哪儿不对。所以给它一套能数的判据。

### Added
- **`#find-test` 查找门禁**（`ui/app.js` 末尾），跑七组判据：
  ① 计数与"自己重扫一遍 buffer"的条数一致、面板文字是 `1/N`；
  ② 每条命中的行列坐标按 buffer 取出来正好是查询词（揪"少扫一个字"这类退化）；
  ③ 首跳落在第 1 条并真的选中它；④ `findStep` 五条环回算式 + 真按一遍"末条往后绕回第 1 条"；
  ⑤ 无命中时 `0/0` 且转红、改回有命中的词要摘红；⑥ 查找条不越出终端面板、不压标题条；
  ⑦ 关掉后 `open` 态撤掉、终端不留高亮、序号复位。
  用例素材自己补一行，把 4 处大小写不同的查询词堆在同一行，外加两个不带尾字母的 "Porti"——
  这样"一行多处命中""多条环回""少扫一个字"三件事才真的被走一遍。
- `scripts/rc.py` 增加 **A15**（共 15 项），在 900×620 下跑，顺带量窄窗里的查找条几何。

### Changed
- `docs/rc-checklist.md`：§1 增 A15 一行；§2 的 M9 改成"计数 / 坐标 / 环回 / 无命中 / 几何已自动化，
  剩下跳过去那条看着对不对"。

### 验证方式
- 无头跑 `#find-test`（1024 / 900 / 默认三档都试过）→ `FIND-SELFTEST-OK`：
  `hits 5`、`label 1/5`、`sel "Portio"`、`step [0,4,0,4,-1]`、`nohit "0/0"`、
  `geom {w:263, gapRight:8, gapHead:4}`。
- **反向验证**：临时把 `findScan` 的 needle 截短一个字符、并去掉"无命中转红"那一行，
  立刻 `FIND-SELFTEST-FAIL`，点名四条：「条数不一致：自扫 5 条，查找认为 7 条」「计数文字是 1/7，应为 1/5」
  「命中坐标取到的不是查询词：[{row:4,col:17,got:"Porti、"}…]」「无命中时计数没转红（缺 .bad）」；
  随后脚本从备份还原（`restored: True True`）。
- `python scripts/rc.py` 全跑 → **15 通过 / 0 失败 / 0 跳过，75.6s**（A2 语法通过、A5 `OK v1.0.5-RC5`）。

### Known limitations
- 判的是"算得对、画得对"，**不判"跳得准不准"**：命中行是否真的滚到视野中间、多行长 buffer 下滚动
  是否跟手，这两件无头量不出来（`scrollToLine` 的落点只按 `hit.row - rows/2` 估）。
- 用例素材是自己写进 buffer 的 5 处，真实远端输出里的宽字符、ANSI 颜色、折行还没覆盖。
- 真机 WebView2 的字体度量与无头 Chrome 可能差一两个字符宽，`col` 判据在真机上还没核过。

## [1.0.5-RC4] - 2026-11-19

RC 阶段第四件：切主题这件事我不想再靠"看着还行"——两套主题各量一遍同一组分区，
几何必须一个像素都不动；顺手把令牌的对比度也算了，防止哪天为了好看把分隔线调到看不见。

### Added
- **`#theme-test` 主题门禁**（`ui/app.js` 末尾）：深 / 浅两套主题各量 11 个分区
  （标题栏 / 会话栏 / 标签条 / 终端与终端标题条 / 文件面板 / 远端块 / 本地块 / 传输队列 / 状态栏 / 主题按钮），
  逐项比左上角与宽高，差超过 1px 就点名；同时判主题按钮的太阳↔月亮有没有按主题互换；
  再按 WCAG 把六组令牌的对比度算出来：分隔线 ≥1.25、强分隔线 ≥1.5、正文 ≥10、次要 ≥4.5、弱化 ≥2.9。
  量完把主题还原成我原来那档。结果写 `<title>`：`THEME-SELFTEST-OK {...}` / `THEME-SELFTEST-FAIL [...]`。
- `scripts/rc.py` 增加 **A14**（共 14 项），把 `#theme-test` 收进一条命令。

### Changed
- `docs/rc-checklist.md`：§1 增 A14 一行；§2 的 M10 改成"深浅几何与对比度已自动化，只剩眼睛和密度"；
  §3 的 S12 行改成"能：A14 两套各量一遍、`worstShift 0`，令牌对比度全达标"。

### 验证方式
- 无头跑 `ui/index.html#theme-test` → `THEME-SELFTEST-OK`：`landmarks 11`、`worstShift 0`，
  深色 `line/surface 1.30`、`line/bg 1.39`、`strong 1.64`、`text 14.04`、`text2 5.94`、`text3 3.15`；
  浅色 `1.37 / 1.27 / 1.69 / 16.04 / 5.86 / 3.00`；太阳/月亮图标按主题互换（浅色 sun 16 / moon 0，深色反之）。
- **反向验证**：临时加两条只在浅色主题生效的规则（`.statusbar{height:30px}` 与把 `--line` 调成近白），
  立刻 FAIL 并点名——`statusbar 切主题后错位 4px`、`浅色主题分隔线对面板底只有 1.08，低于 1.25`；
  验证后 `git checkout -- ui/index.html` 还原（50450 字节）。
- `python scripts/rc.py` 全跑 → **14 通过 / 0 失败 / 0 跳过，93.1s**（A1 82 passed、A5 `OK v1.0.5-RC4`）。

### Known limitations
- 量的是盒子几何，**不管画笔**：边框颜色、阴影深浅、图标线条粗细这类"看着偏"的问题它看不出来。
- 真机 WebView2 里的字体度量与无头 Chrome 可能差一两像素（判据留了 1px 余量）。
- 密度三档（标准 / 紧凑）的切换仍只有人工点检（M10 的后半）。

## [1.0.5-RC3] - 2026-11-19

RC 阶段第三件：把我自己报过的两处窄窗毛病（导入下拉的字跑到菜单外、传输队列收起还留半截空白）
从"我肉眼看过一次"变成"每轮都量一遍"。

### Added
- **`#narrow-test` 窄窗门禁**（`ui/app.js` 末尾）：同一页在 `--window-size` 换宽度后量真实几何，判六条——
  ①导入下拉整条留在最窄（180）的侧栏里；②条目文字被裁住、不许画到菜单边框外；
  ③传输队列收起正好一行高（等于标题条），正文高度为 0；④文件面板折叠后宽度归 0、终端吃满整列、
  把手还是 10px；⑤900 宽下设置卡与「完成」按钮仍在窗内；⑥整页无横向滚动条、右键菜单贴右缘会内收。
  结果写 `<title>`：`NARROW-SELFTEST-OK w=<宽> {...}` 或 `NARROW-SELFTEST-FAIL w=<宽> [<哪条不成立>]`。
- `scripts/rc.py` 增加 **A13**，在两档窗口宽度（1024 / 900）各跑一次（共 13 项）。

### Changed
- `docs/rc-checklist.md`：§1 增 A13 一行；§2 的 M6、M11 改成"尺寸已自动化，只剩手感"。

### 验证方式
- 三档无头几何（1254 / 998 / 874 内容宽）全 OK：菜单与侧栏右侧留 12px、条目在菜单内 5px、
  抽屉 28px = 标题条 28px 且正文 0、折叠后 `files 0 / term 684 / gutter 10`、无横向滚动。
- **反向验证**：临时去掉 `.item` 与 `.lbl` 的 `overflow:hidden`（复原我截图里那个样子），
  900 宽立刻 FAIL 并点名——`导入条目文字越出菜单右侧 32px`、`动作行横向溢出 32px`；
  验证后已还原 `index.html`（51204 字节）。
- `python scripts/rc.py` 全跑 → **13 通过 / 0 失败 / 0 跳过，75.1s**（A1 82 passed、A5 `OK v1.0.5-RC3`、A13 `1024 OK / 900 OK`）。

### Known limitations
- 量的都是几何，**不判"看着挤不挤"**；900 宽下文字省略到只剩几个字这种情况，还得我看一眼。
- 真机窗口（WebView2）与无头 Chrome 的字体度量可能差一两像素，判据都留了 1–5px 余量。

## [1.0.5-RC2] - 2026-11-19

RC 阶段第二件：把"每个面板的右键菜单是不是它自己那份"从人工点检变成一条命令能验的事。

### Added
- **`#ctx-test` 自检**（`ui/app.js` 末尾）：九处面板逐处派发一次真实 `contextmenu`，判两件事——
  ①有没有把浏览器默认菜单拦下来（`defaultPrevented` 为真）；②开出来的是不是"自己那份"菜单，
  条目文字逐条比对（会话栏 / 标签条 / 文件面板标题条 / 文件面板远端 / 文件面板本地 / 终端标题条 /
  传输抽屉 / 状态栏 / 标题栏）。动态文案（折叠↔展开、收起↔展开队列、最大化↔还原）两种写法都算过。
  结果写进 `<title>`：`CTX-SELFTEST-OK 9` 或 `CTX-SELFTEST-FAIL [{哪一处、拦没拦住、实际条目}]`。
- `scripts/rc.py` 增加 **A12**，把 `#ctx-test` 纳入一条命令的回归（现在共 12 项）。

### Changed
- `docs/rc-checklist.md`：§1 增 A12 一行；§2 的 M5 改成"条目是否合用留给实机手感"——
  开的是不是自己那份，已经由 A12 兜住了。

### 验证方式
- 无头打开 `ui/index.html#ctx-test` 读 `<title>` → `CTX-SELFTEST-OK 9`。
- **反向验证**：把"标签条"那组期望条目临时改错一个字，重跑 → `CTX-SELFTEST-FAIL`，
  并点名是哪一处、实际条目是什么；验证完立刻还原（`app.js` 恢复到 101303 字节）。
  这条是为了确认自检不是空转。
- `python scripts/rc.py --fast` → 11 通过 / 0 失败 / 1 跳过（跳过的是 A1 cargo test，`--fast` 时如此）。

### Known limitations
- 只测"是不是自己那份菜单 + 有没有拦住浏览器默认菜单"，**菜单里的动作真按下去对不对不测**
  （那要真环境：连上服务器、有文件、有标签）。`未验证`：实机右键手感，仍列在清单 §2 的 M5。

## [1.0.5-RC1] - 2026-11-19

进 RC 了。从这一版起**功能冻结**，只修 Bug。

### Added
- **`scripts/rc.py`——一条命令跑完整个自动化回归**。以前这些检查散在日志里，每轮都要手打
  `cargo test`、`node --check`、两个守卫脚本、四条 Chrome 无头自检、PE 子系统、安装包体积，
  少跑一项也没人知道。现在 `python scripts/rc.py` 按 A1–A11 顺序跑完，逐项打 `[PASS]` / `[FAIL]` / `[SKIP]`，
  最后一行是汇总，可以直接贴进 `docs/rc-checklist.md` §7 的回归记录。
  - 全跑约 57 秒（`cargo test` 占 50 秒）；只改前端时 `--fast` 跳过 A1。
  - `--list` 只列项不跑；有任何一项 FAIL 退出码为 1，能直接当 CI 门禁。
  - 三个工具自动探测（cargo 走 rustup 默认路径、node 走豆包运行时自带那份、Chrome 走标准安装路径），
    也可用 `PORTIO_CARGO` / `PORTIO_NODE` / `PORTIO_CHROME` 覆盖。
  - 跳过项不会被算成通过——汇总行会提醒"有跳过项时，回归记录里要写清跳过原因"。

### Changed
- **版本规则补上 RC 阶段**（`docs/versioning.md`）：`v1.0.5-RC1` 起每完成一个交付单元 RC 位进一位，
  RC 满 10 进位到下一个 patch 再回 RC1，转正时去掉后缀；阶段只许往前走，`version.py` 会拦住退回。
- `docs/autopilot.md` 的每轮动作与完成判定改成"预发布位进位（Alpha / RC）"，并写明 RC 只修 Bug。
- `docs/rc-checklist.md` §1 顶部说明固定入口；README 开发段把"照清单过一遍"换成两条 `rc.py` 命令。
- `scripts/set_version.py` 的说明补上 RC 写法。

### 验证方式
- `python scripts/rc.py` 实跑：**11 通过 / 0 失败 / 0 跳过，56.8s**
  （A1 82 passed；A2 exit 0；A3/A4 两守卫 OK；A5 `OK v1.0.5-RC1`；
  A6 标题 `Portio`、A7 `SELFTEST-OK`、A8 `CLIP-SELFTEST-OK 10`、A9 `FOLD-SELFTEST-OK`（fold: files=0 / gutter=10）；
  A10 `Subsystem=2`；A11 安装包体积）。
- `python -m unittest scripts.test_version` → 12 tests OK（含 `Alpha3 → RC1`、`RC1 → final`）。
- `python scripts/version.py next 1.0.5-Alpha3 stage RC` → `1.0.5-RC1`，版本四处同步。

### Known limitations
- `rc.py` 只覆盖本机能验的部分。`未验证`：`docs/rc-checklist.md` §2 的 12 项人工点检、
  §4 的 9 项真服务器项，这一版一项都没做；安装包仍未签名。

## [1.0.5-Alpha3] - 2026-11-19

### Added
- **RC 回归清单（`docs/rc-checklist.md`）**：`v1.0.0-RC1` 之前要逐条过的那张表，四块——
  §1 本机一条命令就能跑的 11 项自动化（谁跑、跑什么、判据是什么、最近结果）、
  §2 无头做不到得真人点一遍的 12 项（hover / 拖拽 / 真右键 / 真键盘）、
  §3 逐 Sprint 拿排期原文的出口标准对着现在的结论（哪条过了、哪条差什么）、
  §4 只有真服务器能过的 9 项与只有人能给的 5 项。
- §1 里写清了三条前端自检怎么跑：自检逻辑在 `ui/app.js` 里由 URL hash 触发，
  直接打开 `ui/index.html#split-test` / `#clip-test` / `#fold-test` 读 `<title>` 即可，
  不用另做核验页；顺手记了四个必踩的坑（页面必须在 `ui/` 内、`--allow-file-access-from-files`、
  无头默认浅色、PowerShell 重定向抓不到 dump-dom）。
- §6 给出 gate 判定与最短路径：现在**不能过**（三平台只有 Windows 且未签名、缺一次真人陌生环境试用），
  不靠人给东西也能先发的是 Windows 内测包 + 离线说明页 + 发布说明。

### Changed
- 清单里的状态只用四种记号（✅ 过 / ◻ 待验 / ✗ 缺口 / 🚫 卡外部条件），不再出现"应该没问题"这种话。
- 顺手修正排期文档（仓库外）一处写串的位置：Sprint 排布表里 S14 那行被上一次回填误改成了看板口吻，
  已恢复成「`2027-05-24 → 06-06` / 4.3 文档站点、首发物料、收口 / 发布页面与三平台包齐全」。

### Known limitations
- 清单本身是文档，不会自己跑；`cargo test --workspace` 与四条无头判据仍需手动执行。
  `未验证`：§2 的 12 项人工点检与 §4 的 9 项真服务器项，这一轮一项都没做（机器被占用 / 无服务器）。

## [1.0.5-Alpha2] - 2026-11-19

### Added
- **一页可粘贴的发布说明（`docs/release-notes.md`）**：发版时不用现编文案——「一句话」短版给列表和转发，
  「正文」整段可以原样贴到 Release / 论坛 / 群里，写完就是能发的东西。
- 正文里把这一版**真能做什么**按终端 / 文件 / 会话 / 安全 / 排障 / 界面分类写清，键位都写进去，
  第一次连机器给三种入口和核对指纹的命令。
- 附了**数据与日志目录表**（会话、加密口令、指纹、主题、日志、程序本体各自在哪），卸载时怎么清干净。
- 单开一节**「哪些是代码写完了但没在真服务器上跑过」**，把五项未验证能力逐条列出来，不藏。
- 已知限制也补齐：只有 Windows、无签名无自动更新、远端半截文件没有界面入口、分屏格不能拖动、
  查找只高亮一条、多行粘贴只提示不拦截。

### Changed
- 说明里的版本号、安装包名、体积、目录路径都按本轮实际构建核对过（不再写"大概 4 MiB"）。
- 文件开头写清这份文件怎么用（哪段贴哪里、哪节不能删），避免下次自己看着一堆字不知道先复制哪块。

### Known limitations
- 说明描述的是**只有 Windows、内测、调试构建**这一版的实际能力；macOS / Linux 开工后这几节要重写。
  `未验证`：文案里的能力描述取自 CHANGELOG 与源码，但其中五项能力本身仍未在真服务器上端到端跑过
  （说明里已逐条标注）。

## [1.0.5-Alpha1] - 2026-11-19

### Added
- **一页离线使用说明（`docs/site/index.html`）**：新用户拿到安装包不用去翻仓库，双击这一页就能看完从装到用的全部内容——
  安装、第一次连上、主机指纹、会话与分组、从 Xshell / WinSCP / ssh config 搬过来、文件与传输、终端与快捷键、
  设置项、报错对照表、文件都放在哪、版本号规则，共 11 节。左侧一列目录跟着滚动亮起，窄窗自动改成上方横排。
- 这一页**不请求任何外部资源**（字体走系统栈、界面示意用 CSS 画），断网、把文件拷到别的机器上都能打开；
  深色 / 浅色跟着标题栏那颗钮轮换，选过的记在本机。
- 仓库根 `README.md` 顶部加了一行入口，指向这一页。

### Changed
- **快捷键一览里 Ctrl+Alt+F 那条说错了**：旧文案写「也可点标题条箭头」，指的是长在文件面板自己标题条上的那颗钮；
  Alpha10 把钮搬到终端标题条之后这句话就对不上了。现在改成「折叠钮在终端标题条上，收起后点右缘细条也能回来」，
  与真实行为一致。
- `docs/site/index.html` 里凡是写位置、键位、路径的地方，都以代码和本机实测为准（数据目录、日志目录、导入来源路径、
  报错文案一一对照过源码，不写「大概」）。

### Known limitations
- 只有 Windows 版说明：macOS / Linux 还没开工，安装那一节只写了 Windows 的装法与卸载。
  `未验证`：这一页在无头 Chromium 里按 1440×900、1024×620、760×900 三种宽度和深/浅两个主题分别渲染检查过，
  **没有在 WebView2 实机里打开过**。

## [1.0.4-Alpha10] - 2026-11-18

### Added
- **每个面板都有了跟自己功能对得上的右键菜单**：会话栏空白（新建连接 / 导入会话 / 收起会话栏）、标签条空白
  （新建连接 / 关闭当前标签）、终端标题条（查找 / 清屏 / 折叠文件面板）、文件标题条（折叠文件面板 / 刷新两侧目录）、
  远端块空白（刷新 / 新建目录 / 回到上一级）、本地块空白（刷新 / 回到上一级）、传输抽屉（收起或展开队列）、
  状态栏（复制诊断信息 / 打开运行日志）、标题栏空白（最小化 / 最大化 / 关闭）。会话行、分组标题、标签项、
  终端格、文件行原来那些菜单一条没动。
- 终端标题条右侧多了一颗常驻的「文件面板」开关钮：按下去图标常亮，`title` 跟着写成「折叠 / 展开文件面板」。

### Fixed
- **右键会弹出浏览器那套菜单**：整个窗口在 `contextmenu` 捕获阶段统一兜住，任何位置都不再出现 webview 默认菜单，
  再各面板各给各的菜单。
- **文件面板"没法真的收起来"**：以前那颗折叠钮长在文件面板自己的标题条上，面板一收它自己也跟着没了，
  收起来就再也找不到入口；折叠态右缘还常驻一个 `‹` 和一条竖条带，看起来就像面板还在原地。现在折叠钮搬到终端标题条、
变换成开关；折叠态右缘 10px 命中区静止时什么都不画，只有鼠标移上去才淡入 `‹` 与左缘亮线。
- 远端工具条里一个多余的 `</td>` 闭合标签（无效标记，会让浏览器自造节点）。

### Docs
- 设计规范升到 **v2.6**：§10 新增 #40「面板级右键菜单」（逐面板条目清单 + 全局兜底），验收清单加第 15 条
  右键菜单自检；改写 #37 / #14 / #16 把折叠入口与"完全折叠"的视觉口径写死。
  顺手补记漏改版本号的 v2.5。
- `docs/autopilot.md` 加了一条行文规则：面向使用者的文字（CHANGELOG / 发布说明 / 推进日志）用第一人称写。

### Known limitations
- 右键菜单与折叠在无头 Chromium 里逐个验证过（`#fold-test` 通过、15 个面板全部开出对应菜单、`defaultPrevented` 全为真），
  但 **WebView2 实机点击未复验**：本轮屏幕被占用、PIP 虚拟桌面里 Portio 窗口起不来。`未验证`。

## [1.0.4-Alpha9] - 2026-11-18

### Added
- **运行日志与崩溃采集（只写本机）**：Rust 侧装了 panic 钩子，Rust 崩溃（含后台任务里的 panic）先落一行再照常报错；
  前端 `error` 与 `unhandledrejection` 也会写进去。日志固定一条一行（换行折成 `⏎`），单条 ≤ 4000 字符，
  满 1 MiB 轮转成 `portio.log.1`（只留一份），路径在应用日志目录下的 `portio.log`。
- 设置面板新增「运行日志」区块：一行等宽路径（单行省略、全路径进 `title`）、实时体积、两个动作钮
  「打开日志位置」（文件管理器里定位该文件）与「复制诊断信息」（版本 + 系统 + 窗口尺寸 + 最近 20 行日志）。

### Fixed
- **模态卡在窄窗里会把底部按钮挤出去**：设置面板内容变长后，1024×620 下「完成」按钮掉到视口外。
  现在卡片 `max-height: calc(100vh - 32px)`、头部与底部钉住、只有正文滚动。

### Docs
- 设计规范：§10 新增 #39「设置面板 · 运行日志区块」；改写 #24「模态」补「卡高不超视口、只滚正文」——
  这条以前没人写，才让设置面板能一直长到窗口外。

### Known limitations
- 崩溃日志的**远端上报**没做：没有上报端点（需要用户给定服务地址与是否同意出网），本轮只做本地采集。
- Rust panic 钩子与真实崩溃路径未在实机上触发过（只跑了落盘逻辑的单元测试）；`未验证`。

## [1.0.4-Alpha8] - 2026-11-18

### Added
- **复制粘贴按习惯来**：`Ctrl+Shift+C` 与 `Ctrl+Insert` 复制选中，`Ctrl+V`、`Ctrl+Shift+V`、`Shift+Insert` 都是粘贴
  （Xshell / PuTTY 的老习惯都能用）。`Ctrl+C` 现在**有选中就复制、没选中才发 ^C**，不会再出现"想复制却把命令打断了"。
- 终端右键菜单的「复制选中 / 粘贴」补上键位提示，选中时显示 `Ctrl+Shift+C`，没选中显示「无选中」。
- 多行粘贴（超过 2 行）会提示「已粘贴 N 行：多行会一次性送下去，看清楚再回车」，只提示、不阻断。

### Changed
- 快捷键一览里「选中即复制」是不实的描述（实际从来没自动复制过），已改成「拖选只是高亮，复制要点
  `Ctrl+Shift+C` 或右键『复制选中』」；「Ctrl+C 中断」也改成「有选中时复制、没选中时中断」。

### Docs
- 设计规范 → v2.4：#13 钉住终端右键菜单的项顺序与「hint 只写键位、不写字符数」；#28 键位表补
  「一个动作多种键位写成主键位 + 也可…」与「表里的表述必须与真实行为一致」。

### Known limitations
- `#clip-test` 只覆盖按键映射这个纯函数（10 条断言）；真实键盘事件进 xterm、真实系统剪贴板读写
  在实机上仍未点检（机器持续锁屏），`未验证`。
- 终端里没有"粘贴前确认"选项（多行只提示不拦截），若要拦截得单独加设置项。

## [1.0.4-Alpha7] - 2026-11-18

### Added
- **文件面板可以整块收起**：文件标题条右侧多一个箭头钮，点一下右半边收掉、终端铺满整宽；
  收起后在窗口右缘留一条 10px 把手，鼠标移上去才显箭头（`‹`），单击就把文件面板拉回来，
  回来的是收起前的比例。也可以按 `Ctrl+Alt+F`，和会话栏的 `Ctrl+Alt+B` 是一对。
  收起状态记在本机，下次打开还是收起的。
- 快捷键一览补一行文件面板收放。

### Changed
- **导入下拉在窄窗口里不再溢出**：菜单条目改成「标签 + 来源路径」两段，标签先省略、路径后让位，
  菜单宽度始终跟着会话栏走。会话栏拖到最窄（180）时，菜单右界仍在侧栏内，条目内部不产生横向滚动，
  也不再压到终端上。
- **传输队列收起后只占一行**：原来收起还留半指宽的空白条，现在收起高度就等于标题条那一行（28），
  正文整块隐藏，右侧文案在「收起 / 展开」之间切换；来新传输时自动回到上次的高度，不会只露一行。
- 文件面板的收放和会话栏、抽屉一致，走 240ms 栅格过渡（拖拽期间关掉），收放后终端重新量一次列数。

### Docs
- 设计规范 → v2.3：§10 加 #37「文件面板折叠态」、#38「传输抽屉收起态」，改写 #9 的窄宽行为并给出
  量测口径（菜单不越界、`scrollWidth − clientWidth ≤ 1`），#16 补折叠钮、#20 指向 #38；
  §5 补文件面板折叠的镜像形态；§13 加第 14 条「折叠 / 收起自检」。

### Known limitations
- 三处收放的实机点检本轮仍未做（机器持续锁屏），只有无头渲染的量测与截图证据；
  收起后的文件面板无法在无头里验证"拖回比例"手感，只验证了折回后宽度与折叠前一致。

## [1.0.4-Alpha6] - 2026-11-18

### Added
- **终端分屏**：一个标签里可以并排放好几格终端。`Ctrl+Shift+D` 左右分、`Ctrl+Shift+E` 上下分，
  `Ctrl+Shift+W` 关掉当前格（只剩一格时按这个键会提示改用 `Ctrl+W`）。一格 → 两格 → 四格，
  最多四格；点哪格就把键盘交给哪格，多格时当前格有一圈 1px 强调色描边。
- 已连接的标签里分屏出来的格子会**单独再建一条 SSH 通道**（同主机、同账号），不是两格共用一个 PTY。
  口令只从加密凭据里取：这台主机没勾过「记住口令」时，新格子会明说「本机没存口令，先连一次并勾上记住」，
  不会凭空弹第二个密码框。
- 终端标题条右侧的 `列×行` 读数改成**当前格的实时尺寸**（原来写死 80×24，分屏后每格列数不同）。
- 右键菜单加「竖分一格 / 横分一格 / 关闭这一格」三项，键位提示同快捷键。
- 快捷键一览里补上分屏三项。

### Changed
- 标签模型从「一标签一套终端」改成「一标签 N 格终端」：主题、字号、滚动缓冲、查找条、SFTP
  一律作用到**当前格**，后台标签和分屏里的其它格各收自己的输出。
- 分屏格之间的分隔沿用 1px `--line-strong`（由网格 `gap` 画，格子自己不画 border），
  与终端/文件之间那条线同粗。

### Docs
- 设计规范 → v2.2：§10 加 #36「分屏格」（格数只走 1 / 2 / 4，3 格时第一格占满左列不留空洞；
  格间线由 gap 画；多格才给当前格描边；读数跟随当前格），§5 把「格与格之间」并入区域线，
  §13 加第 13 条「分屏自检」。

### Known limitations
- 分屏出来的格子在真机上还没连过真实服务器（本轮无可用 SSH 测试服务器），通道建立、双向输入、
  每格独立 `ssh_resize` 只有协议层与无头渲染证据，端到端**未验证**。
- 格与格之间还不能拖动改宽窄（等分）；四格关到三格时走「左列占满、右列两格」的布局。

## [1.0.4-Alpha5] - 2026-11-18

### Changed
- **会话栏动作行**：「新建连接」和「导入会话」并到同一行（原来各占一行，中间还夹着快速连接与搜索），
  内容宽够就同排、主按钮按 2:1 取宽；挤不下时自动换行、两块各占满一行，不再把入口压成两个半截按钮。
- 导入菜单改为以**整条动作行**为定位父级，宽度跟着面板走；来源路径放不下时省略，不再撑出菜单边框。
- 主按钮与导入触发器统一 `--ctl-2` 高（原来 30 / 26 混在一屏）。

### Fixed
- **按钮文字不居中**：`新建连接` 的标签垂直偏下 4px。原因是固定高 + 等距 padding + `line-height:normal`
  时行盒比内容区高，字被顶下去一档。改成 `inline-flex` + `align-items/justify-content:center`，
  量文字盒与控件盒中心偏差现在 0.2px 内（水平 0.0 / 垂直 -0.2）。
- 「搜不到会话」的空态提示原来插在主按钮后面，动作行合并后会挤进行内；改插在动作行之后。

### Docs
- 设计规范 → v2.1：§4 补「控件内文字几何居中」条款（含 ≤1px 验收口径）；§10 加 #35「会话栏动作行」，
  改写 #6 / #9；§13 验收清单加「按钮文字自检」。

## [1.0.4-Alpha4] - 2026-11-18

### Added
- **终端查找（Ctrl+F）**：画布右上浮出一条查找栏，输入即扫、`Enter` 下一个、`Shift+Enter` 上一个、`Esc` 收起并把焦点还给终端；右侧 `n/N` 计数，没有命中时转危险色。
  - 扫的是整条 buffer（含滚进滚动缓冲的旧行），不是当前可视区。
  - 命中的那一条用 xterm 的 `select()` 高亮，`scrollToLine()` 把它挪到视野中间。
  - 没引 xterm 的 search addon：`select` / `scrollToLine` / `buffer.active` 三个公共 API 就够，少一个依赖也少一份版本对齐的麻烦。
- 给终端装了 `attachCustomKeyEventHandler`，先把 `Ctrl+F` 拦下来——否则 `^F` 会被当成输入发给远端。

### Changed
- 设计规范 §10 加第 34 行「终端搜索条（Ctrl+F）」，写清位置、高度、计数配色、按钮态与进出行效。

### Known limitations
- 只高亮**当前一条**命中，不像编辑器那样把所有命中都染一遍（要做到得引 search addon，已记 backlog）。
- 按 buffer 行扫描，跨折行边界的命中找不到（终端折行时一个词被劈成两行的情况）。
- 大滚动缓冲（20000 行）下的手感只在 8000 行档估过，未实测卡顿。

## [1.0.4-Alpha3] - 2026-11-18

### Added
- **已知主机（指纹管理）**（S11 第三单元）：设置里新增一块，列出本机 known_hosts 里的每条记录——`host:port` 加 SHA256 指纹（中段省略，完整值在悬停提示里），右边一个「删除」。
  - 删一条只删这份本地记录，这台主机下次连接重新走首次信任；校验标准没变，指纹变了照样拦。
  - 协议层新增 `KnownHosts::records()` / `forget()`：键按最后一个冒号切开，IPv6 地址（`[::1]:22`）不会被切碎；文件里被手改坏的行直接跳过，不让一行坏数据把整张表带崩。
  - 新增 Tauri 命令 `hosts_list` / `hosts_forget` / `hosts_path`。
- 「主机密钥变了」的终端提示改成指向「设置 → 已知主机」——之前让人去手改文件，现在界面里有入口了。

### Changed
- 设计规范 §10 加第 33 行「已知主机行」，说明行高、列宽、指纹的等宽小字与删除按钮的 hover。

### Known limitations
- 真实连接时"删掉记录后重新信任"未端到端验证（无测试服务器）；单测覆盖的是文件层的删改与重载一致性。
- 仍是「变更即拦下 + 手动删记录」的路径，界面里没有"我确认，直接用新指纹"的一键信任——需要讨论后再做。

## [1.0.4-Alpha2] - 2026-11-18

### Added
- **「记住口令」接进连接流程**（S11 第二单元）：连接面板密码框下新增勾选项，勾上后这次输入的口令用 AES-256-GCM 加密存进 `credentials.json`（键是 `user@host:port`，与会话清单同一个，换账号不会串）。
  - 下次打开面板，如果这台主机存过口令，勾选会自动打上、密码框占位改成「已保存口令，留空沿用」；连接时密码框留空就直接用存好的那份。
  - 取消勾选会在连接成功后删掉那份旧口令——不留一条用户以为已经删了的口令。
  - 会话清单 `sessions.json` 仍然只存「怎么连」，不碰口令。
- 新增 Tauri 命令 `cred_get` / `cred_set` / `cred_forget` / `cred_path`；主密钥 `vault.key` 与应用数据同目录，首次真正用到才生成（不用凭据的人不会多出一个密钥文件）。

### Changed
- 勾选框改成自绘（12×12、`--r-4`、选中底 `--accent` 加对勾）。系统原生勾选框在深色主题下是亮白方块，跟界面不搭。

### Known limitations
- 主密钥与密文同机，能读本机文件的人就能解出口令；这一层防的是明文被复制走，不是本地提权。
- 真实连接用上存好的口令未端到端验证（无测试服务器）。
- 指纹管理界面（S11 后半）未做。

## [1.0.4-Alpha1] - 2026-11-18

### Added
- **口令加密存储的地基**（S11「安全与凭据」第一单元）：新增 `crates/core/src/vault.rs`。
  - `Vault`：AES-256-GCM 加密口令，密钥由本地主密钥经 HKDF-SHA256 派生；密文格式是 `nonce(12) || 密文`，每次加密都用新 nonce，同样的口令两次密文不同。
  - `CredentialStore`：以会话 id 为键的口令容器，落盘为 `{ "version": 1, "entries": { "<会话 id>": "<hex 密文>" } }`。写盘先写 `.json.tmp` 再改名，避免写一半断电留下半个 JSON。
  - `load_or_create_master_secret`：首次启动生成 32 字节主密钥写盘，之后复用；POSIX 上把权限收到 0600。
  - 空口令被视为"清除"，不会存一条空密码上去；文件格式坏了要报错，不静默当成空——那等于把用户口令"弄丢"又不告诉他。
  - 依赖只用了工程里已有的 `ring`（russh 的 ring 特性本来就在图上），没有引入新的加密库。

### Known limitations
- 主密钥与密文在同一台机器上：能拿到本机文件系统的人就能解出口令。这一层防的是"明文被复制走"（同步盘、误打包、日志、截图），不是本地提权攻击。要更强得把主密钥交给系统钥匙串。
- 加密层还没接到连接流程：界面里暂时没有「记住口令」开关，口令仍是一次性输入。
- 指纹管理界面（S11 后半）未做。
- S11 的 v0.3 gate（10GB 文件中断后续传）无服务器可验。

## [1.0.3-Alpha10] - 2026-11-18

### Added
- **上传断点续传**（S10「传输队列、断点续传」的第二半，至此两个方向都支持续）。中断后再传，服务器上那份半截文件会接着长，不用从头发一遍：
  - 远端半截文件命名 `/dir/名.portio-part`，走纯字符串拼接（`resume::remote_part_path`），不经 `PathBuf`——Windows 上会把 `/` 折成 `\`。
  - 远端半截长度用 `metadata` 定，判断沿用 `resume_offset`：只有比本地文件小才续；已等于/大于本地文件说明上次传完没改名或本地文件变小，一律删掉重传。
  - 续传时本地 `seek(Start(offset))` 跳过已传部分，远端用 `open_with_flags(WRITE)`（**不用 `create`**，那会截断半截文件，白续）再 `seek(Start(offset))`。
  - 传完 `rename` 半截文件为正式名；有的服务器 `rename` 不覆盖同名文件，失败时先删目标再改名。
  - 进度起始值给断点，界面进度条不会先跳 0。

### Known limitations
- 真实断网/断连后恢复续传仍未端到端验证（无测试服务器）。
- 远端 `.portio-part` 半截文件会出现在目录列表里（未做隐藏或"未完成"标记），清理入口未做。
- 机器锁屏，实机界面点检未做。

## [1.0.3-Alpha9] - 2026-11-18

### Added
- **下载断点续传**（S10「传输队列、断点续传」的第一半）。传输中断后再下一次，会从半截文件末尾接着传，不再从头重来：
  - 半截文件命名改为在原文件名后接 `.portio-part`。旧实现用 `with_extension`，`备份.tar.gz` 会变成 `备份.tar.portio-part`——扩展名丢了，用户认不出是哪个文件的临时件。
  - 新增 `crates/ssh/src/resume.rs`：`part_path()` 与 `resume_offset()` 两个纯函数，判断"能不能续、从哪续"。
  - 能续的唯一条件：半截文件比远端小。半截文件正好等于远端大小（上次其实传完了没改名）或比远端还大（远端文件变小了）一律从头传；远端大小未知（`metadata` 没给 size）时也不敢续。
  - 不能续的半截文件直接删掉，避免留在目录里冒充进度。
  - 续传时远端用 `seek(Start(offset))` 定位，进度条也从断点开始报，不会先跳 0 再涨。

### Changed
- `download` 的注释与实现对齐：中断不再产生"看起来是成品"的半截文件。

### Known limitations
- 上传方向的断点续传**未做**（下一步）。
- 真实网络中断后恢复的端到端验证**未验证**（无测试服务器）；本轮覆盖的是偏移判断、半截文件命名与追加补完的回环测试。
- 机器锁屏，实机界面点检未做。

## [1.0.3-Alpha8] - 2026-11-18

### Added
- **中文名与特殊字符路径的回归测试**（S9「中文文件名」专项第一半）。把本地目录列举从 `local_list` 里抽成可测的 `list_local_dir()`，用真实临时目录跑一遍中文目录、带空格、`#`、`&`、括号这些名字，断言读出来的名字一字不差、目录排在前、目录不显示大小、本地栏权限位固定 `—`。
- 远端路径拼接补中文用例：`join("/home/用户", "文档 汇总")`、`parent_of("/home/用户/文档 汇总")`，确认拼接只认 `/`、中文原样带过。

### Known limitations
- 真实 SFTP 上的中文名上传下载、中文名远端目录进出**未验证**（无测试服务器）；本轮覆盖的是本地侧与路径拼接层。
- 已知阻塞不变：真实登录会话、PTY、tmux 全屏无法端到端验证。

## [1.0.3-Alpha7] - 2026-11-18

### Added
- **远端文件列表加了权限列**（S9 的 3.3「路径与权限」）。权限直接来自 SFTP readdir 返回的 `mode`，排成 `ls -l` 那串 10 位（`drwxr-xr-x` / `-rw-------` 这种），等宽字体、右邻大小列。服务器这次没给权限位时显示 `—`，不会留一列空白。
- 本地栏不加这一列：Windows 没有 POSIX 权限位，硬凑一列没有意义。

### Known limitations
- 权限列来自服务端 readdir，**真实 SSH 主机未验证**（无测试服务器），目前只有单元测试覆盖权限串拼装。
- 中文名目录进出专项（S9 另一半）未做。

## [1.0.3-Alpha6] - 2026-11-18

### Changed
- **导入收进一个下拉**。原来会话栏里三枚虚线按钮（`~/.ssh/config` / Xshell / WinSCP）各占一行，把会话列表往下挤。现在只有一个「导入会话」入口，点开是三项菜单，右侧标出各自的来源（`~/.ssh/config` / `Sessions` / `WinSCP.ini`）。展开时触发器转强调色边框、箭头翻转；点空白、按 Esc、或选完任一项都会收起。

### Fixed
- **标题栏能拖的地方太小，拖窗口很难**。原来只有品牌区带拖动标记，中间那条最宽的标签条没有，等于整条标题栏大部分点下去没反应。现在标签条背景、品牌区连同版本号都挂上拖动区：空白处可拖、双击最大化；标签和按钮本身照常点击。

### Known limitations
- 真实登录会话、PTY 交互、tmux 全屏、真实 SFTP 上传下载仍无测试服务器，未端到端验证。
- 终端画布是否随规范收圆仍待拍板（记 `docs/backlog.md`）。

## [1.0.3-Alpha5] - 2026-11-18

### Changed
- **设计规范升级为 v2「全覆盖」**。v1 是按已出问题逐条补，结果分界线粗细、标题条高度、窗口缩放错位这些都属于规范没覆盖到的空白。v2 改成先列清单再定条款：新增 **31 条元素覆盖矩阵**（窗口本体、标题栏、标签、会话栏、标题条、主按钮、快速连接、搜索、三个导入按钮、空态、分组、会话行、右键菜单、终端画布、文件栏、文件行、抽屉、进度条、状态栏、toast、四类模态、表单、分段、滑块、键位表、滚动条、把手、窗口控制按钮），并补齐**尺度令牌**（间距 4/8/12/16/24、控件高度 26/30/32、胶囊与发丝圆角）、**对齐规则**（同层左缘重合、图标盒居中、数字右对齐、分组靠 caret 不靠缩进）、**状态矩阵**（默认 / hover / active / focus / disabled / 拖拽中 / 加载七态）与文案条款。今后新增界面元素必须先入矩阵再写代码。

### Fixed
- 界面里 **43 处刻度外的裸数字**（6 / 7 / 9 / 10 / 14 / 15 / 20 / 30 / 32px 的间距、控件高度、圆角、字号）全部收进令牌：标题栏与标签左右内边距 10→12、图标 15→16、滚动条拇指改胶囊圆角、会话行 30→`--ctl-2`、搜索 / 快速连接 / 导入按钮 26→`--ctl`、模态输入 32→`--ctl-3`、各面板 gap 与 margin 归到 4/8/12/16/24 刻度。

### Added
- `scripts/check_ui_scale.py`：扫描 `ui/index.html` 与 `ui/app.js`，字号必须走 `--fs-*`、圆角必须走 `--r-*`、间距必须落在刻度、控件高度只认三档令牌，越界直接报行号并置退出码 1。和 `check_design_tokens.py` 一起构成 UI 评审前的两道闸。

### Known limitations
- 真实登录会话、PTY 交互、tmux 全屏、真实 SFTP 上传下载仍无测试服务器，未端到端验证（登记在案的已知阻塞）。
- 终端画布是否随规范收圆仍**待拍板**（记 `docs/backlog.md`）。

## [1.0.3-Alpha4] - 2026-11-18

### Fixed
- **两条分界线粗细不一**：会话栏自身有一条 `border-right`，把手又画一条，叠起来比终端/文件那条粗。现在会话栏不再画自己的边，两条分界都由同一个把手元素画 1px `--line-strong`，深色浅色下粗细与颜色完全一致。
- **面板标题条高度不统一**：终端/文件标题条 28px、传输队列 30px、会话栏 32px。现在四条统一走 `--row`（标准 28、紧凑 24）。
- **窗口缩小时把手、高亮、面板错位**：原来把手靠 JS 读 `--split`/`--sidebar` 算像素贴边，栅格被 `minmax` 夹取（窗口窄、右侧文件栏到 340px 下限）时算出来的位置和真实边界不一，必须调一次窗口等 resize 补偿才对齐。现在纵向把手放进栅格断点的 0 宽轨、横向把手用 `top: calc(100% - var(--drawer))`，位置全部由布局算；JS 里的 `positionGutters()` 与 resize 补偿已删除。

### Changed
- 终端栏也加了最小宽度 360px，窗口窄到极限时不会再被压成一条。
- 远端/本地两段的分隔从 `--line` 提到 `--line-strong`（规范第 4 节：区域分界用 strong）。
- 设计规范补两条硬规定：面板标题条统一高 `--row`；把手位置由栅格/calc 决定，禁止用 JS 量像素。
## [1.0.3-Alpha3] - 2026-11-18

### Docs
- **README 重写为发布物料**（v0.2 gate）：从"骨架说明"换成用户视角——这是什么、Windows 怎么装、三种连接入口（新建 / 快速连接 / 双击）、主机指纹策略、三种迁移导入各自读哪里与跳过什么、会话分组用法、界面设定、快捷键表、四版进度与版本号规则、开发与出包命令。原先"当前进度 v0.0.1-skeleton"的过期描述去掉。

### Changed
- 快捷键浮层里 `Ctrl+W` 的说明从"多标签在后续版本接入"改成"关闭当前标签（最后一个不关）"，与实际行为对齐。
## [1.0.3-Alpha2] - 2026-11-18

### Added
- **会话分组**：会话行右键「分到分组…」,弹层里填分组名（也可以直接选菜单里已有的分组，或「移出分组」）。列表按分组收拢，分组标题可点击折叠，折叠中的组标题右侧会露出条数；分组与折叠状态记在本机（`portio.groups` / `portio.foldGroups`），重启后保持。分组标题右键可展开/收起，或「解散这个分组」把成员退回未分组。
- 没有分组时仍按原来的「最近使用 / 更早」分组，行为不变。
## [1.0.3-Alpha1] - 2026-11-18

### Added
- **快速连接**：会话栏「新建连接」下多了一行输入。写 `user@host:port` 按回车（或点右侧 ↵）就直接打开连接面板并预填。解析支持 `ssh://` 前缀、`[::1]:2222` 这类方括号写法、省略端口时按 22。同一主机已有记录时，端口 / 认证方式 / 私钥路径会当作模板带出来，密码仍然现填、不落盘。

### Fixed
- 认证方式选「私钥文件」时，密码输入框曾经仍留在面板上（`.field` 的 `display:grid` 压过了 `[hidden]`）。补 `.field[hidden]{display:none}` 后按实际认证方式隐藏。
## [1.0.2-Alpha10] - 2026-11-18

### Added
- **WinSCP 站点导入**：会话栏「导入 WinSCP 站点」会依次找 `%APPDATA%\WinSCP.ini`、`%LOCALAPPDATA%\WinSCP.ini`、`文档\WinSCP.ini`，取第一份存在的。只收 SSH 系列站点（`FSProtocol` 0/1/2），FTP / WebDAV / S3 跳过并计数；分组站点 `[Sessions\分组\主机]` 的组名会并进备注名，`PublicKeyFile` / `KeyFilePath` 认作密钥认证。密码同样不导入。

### Notes
- 至此 S6 的三种迁移来源（OpenSSH 配置、Xshell `.xsh`、WinSCP `.ini`）都能导入。
## [1.0.2-Alpha9] - 2026-11-18

### Added
- **Xshell 会话导入**：点会话栏里的「导入 Xshell 会话」，会自动读 `%APPDATA%\NetSarang\Xshell\Sessions`（含按分组建的子目录），一个 `.xsh` 对一台主机，主机名 / 端口 / 账号 / 私钥路径全部取出来，文件名当备注名。RDP、Serial 这类非 SSH 会话，以及缺主机或缺账号的会话会被跳过并在提示里计数。

### Notes
- Xshell 的密码字段是它自己加密的、格式不公开，所以**只导入连接信息，不导入密码**；首连仍走 Portio 自己的密钥/密码流程。
## [1.0.2-Alpha8] - 2026-11-18

### Added
- **界面设计规范 `docs/design-spec.md`**：把"精致"拆成可检查的条款——颜色令牌表、圆角阶梯、三种分隔线的职责、图标规格、间距密度、动效时长曲线、组件级条款，外加每轮 UI 改动的 8 条验收清单和现存偏差清单。之后的 UI 改动以它为唯一裁判。
- `scripts/check_design_tokens.py`：界面文件里出现硬编码色值就报错，把颜色压回 `ui/tokens.css` 单一来源。

### Fixed
- **终端与文件栏之间、终端与传输抽屉之间的分隔线看不见**：给可拖动的把手在静止态补了 1px 结构线（浅色主题下是 `#bcc9d5`），结构分界现在一眼能数清。
- 颜色、遮罩、投影散落在界面文件里：`--overlay`、`--shadow-1/2/3`、`--ctx-sep`、`--on-accent`、`--on-danger` 全部收进令牌；终端 ANSI 调色板也从 `app.js` 搬进 `--ansi-*` 令牌，JS 只读不写死。

### Changed
- 拖拽把手的手感换了做法：静止只有 1px 线，鼠标移上来换成 **2px 渐变高亮**（中段实、两端淡出到透明），拖拽时加粗到 3px 并带一圈 10px 外发光。原来的"一小段胶囊"不再出现。

## [1.0.2-Alpha7] - 2026-11-18

### Fixed
- **启动不再先黑一下**：以前窗口一创建就显示，可 webview 还在初始化，用户会先看到一块深色空窗口（浅色主题下尤其刺眼）。现在窗口先隐藏着建，等前端把首屏画完再调 `window_ready` 显示，你看到的第一帧就是画好的界面。
- 窗口底色改为跟着上一次使用的主题走：前端每次切换主题会把结果写进 `theme.txt`，下次启动按它决定底色（深 `#0D1014` / 浅 `#F4F7F9`），不再固定写死深色。

### Changed
- 窗口改为在 `setup` 里按主题动态创建，`tauri.conf.json` 里的静态窗口定义随之清空——尺寸、最小尺寸、无边框、深色标题栏等属性都原样搬到了代码里。

### Notes
- 从点击图标到界面出现约 1.7–1.8 秒（WebView2 冷启动的地板），这段时间窗口完全不占屏幕，出现即完整。

## [1.0.2-Alpha6] - 2026-11-18

### Added
- **从 `~/.ssh/config` 导入主机**：会话栏搜索框下新增一枚虚线按钮，点一下把 OpenSSH 客户端配置里的主机读进会话清单——别名作为备注名、`HostName` / `User` / `Port` / `IdentityFile` 逐项映射，`IdentityFile` 带的是密钥认证，`~` 自动展开成绝对路径。
- 导入是"合并"而不是"覆盖"：同一 `user@host:port` 只留一条，已存在的记录会被更新；通配符块（`Host *`、`Host web-*`）、`Match` 块、缺用户名的块会跳过并计数，导入结果用一条提示告诉你"N 台主机，跳过 M 项"。
- 配置文件读不到时给出明确错误（哪份文件、为什么），不会把空结果当成"导入成功"写回去。

### Changed
- 导入逻辑拆成可单测的纯函数（解析在 `portio-core`，合并/落盘在 `portio-app`），命令层只剩找路径、读、写。

## [1.0.2-Alpha5] - 2026-11-18

### Changed
- 安装时不再重建 Windows 图标缓存。之前装完会重启资源管理器刷一次图标缓存，代价是安装过程黑屏几秒、桌面闪一下，整体体验比"图标可能晚一步更新"更糟。现在安装包只做纯安装，脚本仍在仓库里（`scripts\refresh-icon-cache.ps1`），需要时手动跑一次即可。

### Known limitations
- 覆盖安装后，桌面 / 开始菜单图标可能仍是上一版的画法，直到资源管理器自己刷新缓存（重启或重新登录后恢复）。后续打算把快捷方式指向按版本命名的新 ico 路径来绕开缓存，已登记到 `docs\backlog.md`。

## [1.0.2-Alpha4] - 2026-11-18

### Fixed
- 浅色主题下标题栏品牌标记是一块深色方块：改用内联 SVG，颜色走主题令牌（浅色为浅底＋深青描线，深色为深底＋亮青描线），不再贴带深色底板的位图。
- 浅色主题下部分分隔线看不见：标题栏、会话栏右边界、面板标题下沿、传输抽屉上沿改用更重一档的分隔色（`--line-strong`），浅色下也能看清结构。

### Changed
- 面板尺寸拖拽把手重做：平时完全透明，鼠标移到附近才浮出 3px 胶囊，拖动时胶囊变长、变实；不再用整条高亮色带（原来那条又宽又刺眼，还挡内容）。
- 会话栏折叠态的把手改用同一档分隔色，收起后仍能看出"这里可以拖出来"。
- 加入克制的动效：面板伸缩走栅格轨道过渡（240ms）、拖拽时自动关掉过渡保证跟手感、右键菜单从触点张开、浮层淡入＋卡片上浮、切标签时终端淡入；尊重系统"减少动态效果"设置。

## [1.0.2-Alpha3] - 2026-11-18

### Fixed
- 主题按钮"要点两次才变亮"：之前按 深色→浅色→跟随系统 三点轮转，系统本身是深色时第三档等于没变化。改成按当前实际显示的主题取反，一次点击就是一次可见变化；"跟随系统"仍在设置面板里可选。
- 跟随系统以前只在启动那一刻读一次，系统切深浅色时界面不跟。现在监听 `prefers-color-scheme` 变化即时同步。

### Changed
- 设置项（主题 / 终端字号 / 滚动缓冲）改为作用到**每个已开标签**的终端，不再只管当前这一个；改完字号后切回旧标签，字号也是新的。

## [1.0.2-Alpha2] - 2026-11-18

### Fixed
- 启动时不再弹出控制台黑窗：`main.rs` 改为无条件 `#![windows_subsystem = "windows"]`。Tauri 模板只在非 debug 构建里关控制台，而我们发的是 `--debug` 包，所以之前每次启动都会多一个黑窗。
- 主题按钮在亮暗主题下改用不同图标（深色月亮 / 浅色太阳），并按 24 格中心重画，与密度、设置、快捷键三枚图标对齐。

### Added
- `#theme-dark` / `#theme-light` 深链：截图核验主题图标时直接锁定主题，不必靠点按钮。

### Changed
- CHANGELOG 改为"每版一节、可直接作为 GitHub Release 文案"；排期文档新增第 10 节进度看板。

## [1.0.2-Alpha1] - 2026-11-18

### Added
- 远端文件重命名 `sftp_rename(id, from, to)`、本地文件重命名 `local_rename(from, to)`，两套右键菜单各加"重命名"（弹窗预填当前名字，没改或取消则不动）。

### Known limitations
- 真实 SFTP 会话下的改名未验证（缺测试主机与凭据）。

## [1.0.1-Alpha5 … Alpha10] - 2026-11-18

> 这十次进位都集中在"把界面和安装包做到能给外人看"上，合并成一节记录。

### Added
- `scripts/refresh-icon-cache.ps1`：停 Explorer → 删 `iconcache_*.db` 分片 → 重启 Explorer → `ie4uinit -show`。
- NSIS `NSIS_HOOK_POSTINSTALL` 安装钩子：装完自动刷一次图标缓存，脚本随包安装到 `%LOCALAPPDATA%\Portio\scripts\`，执行留痕写 `_iconhook.log`。
- 五处右键菜单：终端面板、远端文件行、本地文件行、会话行、标签页。
- 会话栏搜索框（主机 / 用户 / 备注）。

### Changed
- 应用图标改为无底板图形（去底板、描边、投影），并按 Windows 桌面实际显示校准内容占比（宽 97.9% / 高 88.2%），解决"图标比别人小一圈"。
- 会话列表按"最近使用 / 更早"分组。

### Fixed
- 安装钩子用 Windows PowerShell 5.1 跑 UTF-8 无 BOM 脚本导致的中文注释乱码 → ParserError，脚本改存 UTF-8 带 BOM。
- `.tbtn svg{display:block}` 特异性压过 `.i-sun{display:none}` 导致日月同显的问题（选择器提到 `.tbtn svg.i-sun`）。

## [1.0.1-Alpha4] - 2026-11-18

### Added
- 会话列表分组：最近使用 / 更早。

### Changed
- 应用图标重出为无底板版（Apple 图标规范的 80.5% 内容区比例）。

## [1.0.1-Alpha3] - 2026-11-18

### Fixed
- 圆角尺度统一：补齐 `tokens.css` 里缺失的 `--r-4 / --r-6 / --r-8 / --r-12`。变量未定义使整条 `border-radius` 声明失效，表现为"主窗口有圆角、其它元素全是直角"。
- 主题按钮的月牙 path 几何偏右上，与另三个图标不对齐。

### Added
- 会话栏搜索（`Ctrl+F` 聚焦，按主机 / 用户 / 备注过滤）。

## [1.0.1-Alpha2] - 2026-11-18

### Changed
- 标题栏四个文字按钮改成图标：主题、密度、设置、快捷键。
- 滚动条改为 6px 细条＋主题色，替换系统默认宽滚动条。
- 会话栏支持完全折叠，折叠态在左缘留一个动态显示的把手。


## [1.0.0-Alpha7] - 2026-11-18

### Added
- SSH 会话内核（russh 0.60.3，ring 后端）：密码 / 私钥认证、PTY 申请、窗口尺寸同步、断线清理
- known_hosts 首次信任（TOFU 一行一条），指纹变化立即断开并给出旧 / 新指纹对照
- SFTP：远端目录列举、32KB 分块上传下载（下载先写 `*.portio-part` 再改名）、建 / 删目录、重命名、逐块进度事件
- 终端：xterm.js 自托管 + FitAddon；选中即复制、右键粘贴、Ctrl+C 中断、F5 重绘、Ctrl+Alt+H 全屏
- 界面骨架：自绘标题栏（品牌 / 版本 / 标签页 / 主题 / 密度 / 窗口按钮）、会话栏、终端‖远端|本地三段式、传输队列抽屉、状态栏时钟
- 设置面板：主题（深 / 浅 / 跟随系统）、界面密度、终端字号 11–18、滚动缓冲 2000 / 8000 / 20000 行，全部持久化
- 快捷键一览浮层（`Ctrl + /`，三组 12 条，只列已实现的操作）
- 打包配置：NSIS 当前用户安装（简体中文 / English，不弹语言选择器）、macOS 最低 10.15

### Changed
- 错误提示统一为“标题 + 下一步”话术，覆盖认证被拒 / 连接被拒 / 超时 / 磁盘满 / 权限不足 / 路径不存在 / 指纹变化；翻译不了的一律保留原文

### Known limitations
- 未在真实服务器上验证：PTY 交互、resize、tmux / vim 全屏、真实 SFTP 上传下载（缺测试主机与凭据）
- 多标签与会话持久化在 S5 接入；`tauri bundle` 尚未实跑（本机缺 Node，Tauri CLI 未安装）

## [0.0.1-skeleton] - 2026-11-17

### Added
- Tauri v2 工程骨架与三 crate 工作区（`app` / `core` / `ssh`）
- 前端最小外壳：自绘标题栏、三栏栅格、状态栏，全部读 `ui/tokens.css`
- GitHub Actions：`check`（fmt / clippy / test）与 `build`（三平台）
- 品牌图标（深色 / 浅色两套，含 ico / icns）

