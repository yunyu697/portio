# Portio 进度页

一页看进度：**做到哪、怎么验的、下一步是什么**。每版收口时更新这一页；细到每一行改动的证据在
`CHANGELOG.md`、`docs/release-notes.md`、`docs/feature-gaps.md`，这里只留结论与口径。

- 当前版本：**1.3.0-Alpha6**
- 远端：<https://github.com/yunyu697/portio>　分支 `main`
- 真链路门禁：`scripts/alpha3_e2e.py` 整份 **281 条**（起 SSH/SFTP 服务端、开真窗口、走 CDP 断言）
- 安装包：NSIS x64（`Portio_<version>_x64-setup.exe`）+ AppImage / deb / dmg，tag 触发 CI 出四资产

## 本轮（1.3.0-Alpha6）

**做了什么**

1. **SCP 回退通道也吃两道闸**：Alpha3–Alpha5 的限速只覆盖 SFTP。目标机没装 `sftp-server`（OpenWrt / dropbear
   常见）时客户端落到 SCP，那条路是裸 `channel.data()` + 32 KB 缓冲，单条与会话限速全失效。`crates/ssh/src/scp.rs`
   的四个入口 `upload_from` / `download_from` / `scp_download` / `scp_upload` 各加 `limit: Option<&Limits<'_>>`，
   上传在 `channel.data()` 前、下载在 `write_all()` 前逐片 `consume`；`crates/app/src/sessions.rs` 11 处调用
   照同一函数里 SFTP 分支的既有实参逐处镜像（拖出准备 / 同步 / 守护只受会话合计；编辑器临时文件本来 `None`）。
2. **下载不再一口吞**：`scp_download` 原先 `take_bytes(remaining)` 要把剩余量一次凑齐，现在按
   `remaining.min(CHUNK_SIZE)` 一片片取、每片过闸再落盘；`sftp::CHUNK_SIZE` 改 `pub(crate)`，SCP 收发缓冲共用
   这一档（128 KB），两条通道停顿时机一致。
3. **单测两条**（61 → **63**）：`scp_chunk_uses_the_shared_chunk_size`（两条通道分片同值且 ≥ 64 KB，
   `const { assert!(…) }` 写法绕开 clippy 的 `assertions_on_constants`）、
   `scp_shape_paces_four_megabytes_at_one_megabyte_per_second`（1 MB/s 下 4 MB 分 32 片过闸，断言 2.8–6.0 s）。
4. **e2e 新增 SCP 组**：第二台假服务器只听 2227、不装 sftp 子系统，逼客户端走 `scp -f` / `scp -t`；6 条断言
   覆盖「家目录来自远端 `pwd`」「文件面板自报回退通道」「会话合计闸压住 4 MB 上传」「字节原样落盘」
   「单条闸压住 4 MB 下载且字节一致」「全放开明显更快」。

**怎么验的**

| 口径 | 结果 |
|---|---|
| `cargo test -p portio-ssh --lib` | **63 通过 / 0 失败**（61 + 2） |
| `alpha3_e2e.py` 整份（含 SCP 组） | **281/281，exit 0**；SCP 组：1 MB/s 上传 4 MB = **4.27 s**、下载 4 MB = **4.02 s**，全放开 **0.65 s**，服务端 / 本机字节逐份对上 |
| 门禁 | `cargo fmt --check` 绿、`clippy --workspace --all-targets -D warnings` 绿（首跑红在单测里的常量 `assert!`，改 `const {}` 后转绿）；`scripts/test_*.py` **626 条通过（跳 1 条）**；版本 7 处一致 |
| 发布截图（A31） | `shots.py` 重出 12 张基础场景，`manifest.json` 写成 `1.3.0-Alpha6`；**87 张逐张对上字节** |
| NSIS + 静默安装 | `Portio_1.3.0-Alpha6_x64-setup.exe` 4,600,892 B；装完 HKCU `DisplayVersion=1.3.0-Alpha6`，`%LOCALAPPDATA%\Portio\portio-app.exe` 18,512,896 B |
| 起得来（A33/A50） | 2/2 通过（窗口标题 `Portio`，撑过 14s 没退） |
| 发版前完整 RC | **26 通过 / 0 失败 / 1 未验，416.7 s，exit 3**——唯一未验是 A48（要 Release 资产） |
| CI / Release | CI `48266949974` 全作业 success；Release `48266963724` success，四资产齐 |
| 发版后完整 RC | **28 通过 / 0 失败 / 0 未验，360.1 s，exit 0**（`docs/rc-last-run.json`）——A48 转绿：盘上四份与 Release 逐份只读核对，329 条记录全对上 |
| 交付资产 | setup 4,598,885 / dmg 13,342,782 / deb 8,511,364 / AppImage 86,276,600 字节，sha256 与 Release digest 逐份一致；`docs/artifacts.json` 325 → **329** |

**测试台踩的三个坑（已修，见台账）**：① paramiko 服务端 `check_channel_exec_request` 收到的 `command` 是
**bytes**，直接进 `shlex.split` 就静默死在回调线程里（WT-122）；② 通道要 accept 之后才算 active，而 accept 往往
比 exec 请求先到，且 SUCCESS 回执没发出去就 `close` 只会换来客户端 `Channel closed`（WT-122）；③ 调试脚本被停掉
后 python 子进程继续监听 2227，之后所有「裸客户端验证」其实连到旧服务器（DT-585）。

**证据图**：`docs/shots` 全套 87 张随 `shots.py` 重出并回填清单（本轮未动前端，12 张基础场景换新、75 条
队列 / 转发 / 权限等证据沿用，字节未变）。

**下一步（按优先级）**

1. **真远端量 128 KB vs 256 KB**：本机回环测不出差别，得找一个 RTT 30–100 ms 的目标再决定分片是否再加一档。
2. 单条上限持久化（现在关应用就没，记进队列偏好只多一个字段）。
3. 候选面板记住同一个站点上次选了哪条，重复记时默认选中它。
4. 别名候选面板按站点分组展示（现在 40 行平铺，靠 `from → to` 自己认）。
5. 日志按天滚动（现在单文件覆盖写，排查跨天问题只能靠时间戳自己找）。

**待你拍板（附我的建议）**：设置要不要第七组——建议不加，六组已覆盖全部设置项（限速就在队列面板里）；
进度文档形态——建议继续仓库单页（细证据在 CHANGELOG），不另开每轮飞书文档。

## 版本流水（近五版）

| 版本 | 主题 | 真链路 |
|---|---|---|
| 1.3.0-Alpha6 | SCP 回退通道也吃限速闸（两条通道分片统一 128 KB） | 281 |
| 1.3.0-Alpha5 | SFTP 分片 32 KB → 128 KB（往返降到 1/4） | 275 |
| 1.3.0-Alpha4 | 两道限速闸取更紧 + 令牌桶记欠账（0.33 → 0.98 MB/s） | 275 |
| 1.3.0-Alpha3 | 传输队列的单条限速（排队记档 / 在跑改档即生效） | 274 |
| 1.3.0-Alpha2 | 关于组补「运行日志一键打开」与「上次检查更新时间」 | 264 |

更早的版本看 `CHANGELOG.md`；每一版的「已知限制」写在 `docs/release-notes.md` 对应段落里，不删。

## 口径备忘

- 「能用」的判据是代码事实：后端命令有没有前端入口、真链路 e2e 有没有断言，见 `docs/feature-gaps.md`。
- 界面改动一律按 DPP-1.0 执行：数值只取官方 kit 或设计稿实测，不手写期望值；共用层只放结构。
- 绝对耗时的断言在这台机器上不可靠：系统计时器会合并，同一天同一份 exe 量到过 4.05 s 与 11.22 s 两个窗口。
  算式由单测钉死，e2e 只拦「没限住」与「卡死」，量到的时间与速率一并写进 detail。
- 界面验证不再占前台：被测应用统一由 `scripts/vdesktop.py` 放进私有桌面（`CreateDesktopW` + 直接
  `CreateProcessW`，因为 `subprocess.Popen` 的 `lpDesktop` 会被丢掉），窗口不进你的屏幕、不抢焦点，
  CDP 与截图照旧——2026-12-09 实测 e2e **281/281**、`ux_smoke` 全过、前台窗口全程不变。
- 私有桌面里的窗口要靠 `EnumDesktopWindows` 才数得到（`EnumWindows` 只看调用线程所在桌面）；
  `rc.py` 的 `top_windows` 已经两遍并起来，A33/A50 不再误报「窗没画出来」。
- 删除不可逆（`[IO.File]::Delete` / `[IO.Directory]::Delete`），不进回收站。
- 交付的图先上传取 URL、回核字节与 sha256 再发，不用本地路径。
