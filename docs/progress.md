# Portio 进度页

一页看进度：**做到哪、怎么验的、下一步是什么**。每版收口时更新这一页；细到每一行改动的证据在
`CHANGELOG.md`、`docs/release-notes.md`、`docs/feature-gaps.md`，这里只留结论与口径。

- 当前版本：**1.3.0-Alpha5**
- 远端：<https://github.com/yunyu697/portio>　分支 `main`
- 真链路门禁：`scripts/alpha3_e2e.py` 整份 **275 条**（起 SSH/SFTP 服务端、开真窗口、走 CDP 断言）
- 安装包：NSIS x64（`Portio_<version>_x64-setup.exe`）+ AppImage / deb / dmg，tag 触发 CI 出四资产

## 本轮（1.3.0-Alpha5）

**做了什么**

1. **SFTP 分片 32 KB → 128 KB**：Alpha4 把两道闸的算式修对了，天花板却露出来了——一片只带 32 KB，
   每片就是一次往返。本机回环 RTT 极低，1 MB/s 能跑到 0.98 MB/s（那是闸在限）；远端点 RTT 30–100 ms 时，
   32 KB 一片的天然上限只有 0.32–1 MB/s，闸设到 10 MB/s 也打不满。`crates/ssh/src/sftp.rs` 新增
   `CHUNK_SIZE = 128 * 1024`，`download` / `upload` 两处 buffer 都改用它，往返次数降到 1/4。
   服务器公告的 `max_read_len` 更小时 `russh-sftp` 会自己再切，不需要我探。
2. **单测两条**：`chunk_size_is_bigger_than_alpha4`（钉住分片不许回到 32 KB、须是 32 KB 整数倍）、
   `a_chunk_bigger_than_one_second_of_tokens_still_paces`（256 KB/s 下过 4 片 128 KB，头两片吃初始满桶、
   后两片各睡 0.5 s，实测约 1 s）——分片比一分钟的令牌还大也照令牌桶走。`cargo test -p portio-ssh`
   59 → **61 条**。
3. **自家测试台修了一个盲点**：被测应用上一版搬进了私有桌面（`scripts/vdesktop.py`），`rc.py` 的
   `top_windows` 却只走 `EnumWindows`——它只看调用线程所在的桌面。于是 A33/A50 首跑就红：「14s 内一个窗口
   标题都没拿到」，而进程其实好好的。补 `vdesktop.desktop_windows(pid)`（`EnumDesktopWindows` + pid→桌面
   登记表），两遍并起来数；另加单测 `test_windows_on_the_private_desktop_are_counted` 钉住这条。

**怎么验的**

| 口径 | 结果 |
|---|---|
| `cargo test -p portio-ssh --lib` | **61 通过 / 0 失败**（59 + 2） |
| `alpha3_e2e.py` 整份（128 KB 分片真链路） | **275/275，exit 0**；G4-4 单条 1 MB/s 传 4 MB = **4.106 s（0.97 MB/s，最长停顿 0.11 s）**，双闸 4.04 s 不比单道慢——paramiko 的 SFTP 服务端照收 128 KB 片，字节逐份对上 |
| `cargo test --workspace`（A1） | 168 通过 / 0 失败 |
| 门禁 | `cargo fmt --check` 绿、`clippy --workspace --all-targets -D warnings` 绿；版本 7 处一致（`check_versions.py`）；A45/A46 事实对账全过 |
| 发布截图（A31） | `python scripts/shots.py` 重出 12 张基础场景，`manifest.json` 写成 `1.3.0-Alpha5`；**87 张逐张对上字节**（9.90 MiB） |
| NSIS + 静默安装 | `Portio_1.3.0-Alpha5_x64-setup.exe` 4,592,467 B；装完 HKCU `DisplayVersion=1.3.0-Alpha5`，`%LOCALAPPDATA%\Portio\portio-app.exe` 18,514,944 B |
| 起得来（A33/A50 复跑） | 2/2 通过（窗口标题 `Portio`，撑过 14s 没退） |
| 发版前完整 RC | **27 通过 / 0 失败 / 1 未验，350.3 s，exit 3**——唯一未验是 A48（要 Release 资产） |
| CI / Release | CI `48241793554` 五作业 success（version rule、fmt/clippy/test、三平台 build）；Release `48241015541` gate + 三平台 build 全 success |
| 发版后完整 RC | **28 通过 / 0 失败 / 0 未验，343.7 s，exit 0**（`docs/rc-last-run.json`）——A48 转绿：盘上四份与 Release 逐份只读核对，325 条记录全对上 |
| 交付资产 | setup 4,599,321 / dmg 13,346,571 / deb 8,509,718 / AppImage 86,284,792 字节，sha256 与 Release digest 逐份一致；`docs/artifacts.json` 321 → **325** |

**首跑 RC 的两条红（已修）**：A33/A50 数不到私有桌面里的窗口（见上第 3 条）；A31 报「这套图是
1.3.0-Alpha4 的」——重出截图后转绿。两项都是测试台问题，不是应用本身。另有一处只在 CI 上炸的：
`scripts/vdesktop.py` 模块级硬 import `ctypes.wintypes` / `msvcrt`，ubuntu 上的 `unittest discover` 一
`import rc` 就连带炸掉（tag 那次 CI 就红在「进位规则单测」）。这两样 Windows 专属的 import 已收进
`if _WIN:` 分支，打 tag 后的 `af33118` 上 CI 五作业全绿；应用本体与 Release 资产不因此改变。

**证据图**：`docs/shots` 全套 87 张随 `shots.py` 重出并回填清单（本轮未动前端，12 张基础场景换新、
75 条队列 / 转发 / 权限等证据沿用，字节未变）。

**下一步（按优先级）**

1. **分片再加一档探边界**：现在 128 KB 是本机回环测不出差别、只能靠推理的一档；下一版在真远端
   （高 RTT）上量 128 KB 与 256 KB 的差距，再决定是停在 128 KB 还是走自适应（按实测 RTT 挑片大小）。
2. 单条上限持久化（现在关应用就没，记进队列偏好只多一个字段）。
3. 候选面板记住同一个站点对上次选了哪条，重复记时默认选中它。
4. 别名候选面板按站点分组展示（现在 40 行平铺，靠 `from → to` 自己认）。
5. 日志按天滚动（现在单文件覆盖写，排查跨天问题只能靠时间戳自己找）。

**待你拍板（附我的建议）**：设置要不要第七组——建议不加，六组已覆盖全部设置项（限速就在队列面板里）；
进度文档形态——建议继续仓库单页（细证据在 CHANGELOG），不另开每轮飞书文档。

## 版本流水（近五版）

| 版本 | 主题 | 真链路 |
|---|---|---|
| 1.3.0-Alpha5 | SFTP 分片 32 KB → 128 KB（往返降到 1/4） | 275 |
| 1.3.0-Alpha4 | 两道限速闸取更紧 + 令牌桶记欠账（0.33 → 0.98 MB/s） | 275 |
| 1.3.0-Alpha3 | 传输队列的单条限速（排队记档 / 在跑改档即生效） | 274 |
| 1.3.0-Alpha2 | 关于组补「运行日志一键打开」与「上次检查更新时间」 | 264 |
| 1.3.0-Alpha1 | 站点别名满 40 条也先挑退场 + 「最早」徽标 | 260 |

更早的版本看 `CHANGELOG.md`；每一版的「已知限制」写在 `docs/release-notes.md` 对应段落里，不删。

## 口径备忘

- 「能用」的判据是代码事实：后端命令有没有前端入口、真链路 e2e 有没有断言，见 `docs/feature-gaps.md`。
- 界面改动一律按 DPP-1.0 执行：数值只取官方 kit 或设计稿实测，不手写期望值；共用层只放结构。
- 绝对耗时的断言在这台机器上不可靠：系统计时器会合并，同一天同一份 exe 量到过 4.05 s 与 11.22 s 两个窗口。
  算式由单测钉死，e2e 只拦「没限住」与「卡死」，量到的时间与速率一并写进 detail。
- 界面验证不再占前台：被测应用统一由 `scripts/vdesktop.py` 放进私有桌面（`CreateDesktopW` + 直接
  `CreateProcessW`，因为 `subprocess.Popen` 的 `lpDesktop` 会被丢掉），窗口不进你的屏幕、不抢焦点，
  CDP 与截图照旧——2026-12-09 实测 e2e **275/275**、`ux_smoke` 全过、前台窗口全程不变。
- 私有桌面里的窗口要靠 `EnumDesktopWindows` 才数得到（`EnumWindows` 只看调用线程所在桌面）；
  `rc.py` 的 `top_windows` 已经两遍并起来，A33/A50 不再误报「窗没画出来」。
- 删除不可逆（`[IO.File]::Delete` / `[IO.Directory]::Delete`），不进回收站。
- 交付的图先上传取 URL、回核字节与 sha256 再发，不用本地路径。
