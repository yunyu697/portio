# Portio 进度页

一页看进度：**做到哪、怎么验的、下一步是什么**。每版收口时更新这一页；细到每一行改动的证据在
`CHANGELOG.md`、`docs/release-notes.md`、`docs/feature-gaps.md`，这里只留结论与口径。

- 当前版本：**1.3.0-Alpha4**
- 远端：<https://github.com/yunyu697/portio>　分支 `main`
- 真链路门禁：`scripts/alpha3_e2e.py` 整份 **275 条**（起 SSH/SFTP 服务端、开真窗口、走 CDP 断言）
- 安装包：NSIS x64（`Portio_<version>_x64-setup.exe`）+ AppImage / deb / dmg，tag 触发 CI 出四资产

## 本轮（1.3.0-Alpha4）

**做了什么**

1. **两道闸不再相加**：`crates/ssh/src/sftp.rs` 的 `RateGate` 新增 `pub async fn delay_for(bytes)`——只算不扣，
   返回「这次过这道闸还得等多久」。`Limits::consume` 改成先 `session.delay_for` 与 `job.delay_for` 各算一次、
   `sleep(max)` 睡一次，睡完两道各 `consume` 一次：更松的那道已经攒够，不会再睡第二遍，实际速度就是更紧那条。
   （Alpha3 是逐片串行各睡一次，两个等待相加：会话 1 MB/s + 单条 1 MB/s 传 4 MB 要 12.5 s。）
2. **sleep 粒度不再吃速度**：`RateGate::consume` 改成记欠账——不够时 `tokens -= need`、按欠账时间睡，
   **睡完不再清零令牌也不再重置计时起点**，多睡的那截下次按经过时间补回。原来 sleep 前清零，Windows 的
   ~15.6 ms 粒度让 1 MB/s 每片都白等一个粒度，实测只跑出 0.33 MB/s。
3. **单测三条**：`two_gates_do_not_add_up`（两道各 64 KB/s 过 16 KB，≥200 ms 且 <400 ms，即不相加）、
   `one_mb_per_second_over_32kb_chunks_takes_about_four_seconds`（128×32 KB 过单道 1 MB/s，实测 **4.01 s**）、
   `two_mbps_gates_do_not_add_up_over_4mb`（两道都 1 MB/s 传 4 MB，实测 **4.006 s**）。`cargo test -p portio-ssh`
   57 → **59 条**。
4. **e2e 补一段双闸对照**：G4-4 在「两条都按原字节落盘」之后，删掉本地那份 → 会话 1 MB/s + 单条 1 MB/s 同开、
   同样 4 MB，断言不比只开单道慢（`双闸=4.02 s 参照=4.05 s`）；跑完把会话合计复位，免得后面「在跑改档」
   被会话闸拖住。整份 274 → **275 条**。
5. **测试口子本身也修了**：`alpha3_e2e.py` 拉起应用时把 stdout/stderr 落到 `_app-e2e.log`，不再继承调用方的
   管道——`rc.py` 用 `capture_output` 收输出，管道没人读，WebView2 一写就堵在 64 KB 上；同一份 exe、
   同一段代码，直跑 4.05 s、套 rc.py 口径 11.24 s，改完两边都 4.0–4.1 s。

**怎么验的**

| 口径 | 结果 |
|---|---|
| `alpha3_e2e.py` 整份（发版前，末跑） | **275/275，exit 0**（274 + 双闸对照 1 条；c1=4.07 s、双闸=4.04 s） |
| 发版前完整 RC | **28 项：27 通过 / 0 失败 / 1 未验，336.1 s，exit 3**——唯一未验是 A48（要 Release 资产，发版后重跑转绿） |
| 发版后完整 RC | **28 通过 / 0 失败 / 0 未验，410.2 s，exit 0**（`docs/rc-last-run.json`）——A48 转绿：盘上四份与 Release 逐份只读核对，321 条记录全对上 |
| CI / Release | CI `48226748224` 六个作业 success；Release `48226757988` gate + 三平台 build 全 success，四资产在 Release 上 |
| 交付资产 | setup 4,598,247 / dmg 13,346,290 / deb 8,511,318 / AppImage 86,276,600 字节，sha256 与 Release digest 逐份一致；`docs/artifacts.json` 317 → **321** |
| 首次整跑 | 274/275，红在 G4-4「单条 1 MB/s 把 4 MB 拖到 ~4s」c1=11.22 s；同轮双闸对照只有 4.02 s，定位到测试管道继承 + 主机计时器合并，改完转绿 |
| 后端单测 | `cargo test -p portio-ssh` **59 条**全过；单道 4 MB@1 MB/s = 4.01 s、双道 = 4.006 s |
| 门禁 | `cargo fmt --check` / `clippy --workspace --all-targets -D warnings` 绿；版本 7 处一致；说明页 9 节、CHANGELOG 191 节、A45/A46 事实对账全过 |
| 证据图 | `docs/shots` 全套 87 张随 e2e 重拍，`manifest.json` 逐张字节回填并写成 `1.3.0-Alpha4`（A31 通过：87 张全对上） |
| 设计口径 | 本版未动前端，行高 40、按钮 44×24、弹窗 640 宽等既有口径不变 |

**证据图**：`docs/shots/portio-light-queue-cap.png`、`portio-dark-queue-cap.png`（行内「≤1M」+ 小菜单）、
`portio-light-queue.png` / `portio-dark-queue.png`（队列整体），均随本轮 e2e 重拍并回填清单。

**下一步（按优先级）**

1. **分片从 32 KB 抬到 64/128 KB**：这次量到的天花板是「每片一次往返」——对端 RTT 一高，1 MB/s 就打不满
   （本机回环能到 0.98 MB/s，真机远端点会明显更慢）。分片加大既不破令牌桶语义，也少一半往返。
2. 单条上限持久化（现在关应用就没，记进队列偏好只多一个字段）。
3. 候选面板记住同一个站点对上次选了哪条，重复记时默认选中它。
4. 别名候选面板按站点分组展示（现在 40 行平铺，靠 `from → to` 自己认）。
5. 日志按天滚动（现在单文件覆盖写，排查跨天问题只能靠时间戳自己找）。

**待你拍板（附我的建议）**：设置要不要第七组——建议不加，六组已覆盖全部设置项（限速就在队列面板里）；
进度文档形态——建议继续仓库单页（细证据在 CHANGELOG），不另开每轮飞书文档。

## 版本流水（近五版）

| 版本 | 主题 | 真链路 |
|---|---|---|
| 1.3.0-Alpha4 | 两道限速闸取更紧 + 令牌桶记欠账（0.33 → 0.98 MB/s） | 275 |
| 1.3.0-Alpha3 | 传输队列的单条限速（排队记档 / 在跑改档即生效） | 274 |
| 1.3.0-Alpha2 | 关于组补「运行日志一键打开」与「上次检查更新时间」 | 264 |
| 1.3.0-Alpha1 | 站点别名满 40 条也先挑退场 + 「最早」徽标 | 260 |
| 1.2.10-Alpha10 | 同机提示满 40 挑一条退场 + 别名顶层计数 | 255 |

更早的版本看 `CHANGELOG.md`；每一版的「已知限制」写在 `docs/release-notes.md` 对应段落里，不删。

## 口径备忘

- 「能用」的判据是代码事实：后端命令有没有前端入口、真链路 e2e 有没有断言，见 `docs/feature-gaps.md`。
- 界面改动一律按 DPP-1.0 执行：数值只取官方 kit 或设计稿实测，不手写期望值；共用层只放结构。
- 绝对耗时的断言在这台机器上不可靠：系统计时器会合并，同一天同一份 exe 量到过 4.05 s 与 11.22 s 两个窗口。
  算式由单测钉死，e2e 只拦「没限住」与「卡死」，量到的时间与速率一并写进 detail。
- 界面验证不再占前台：被测应用统一由 `scripts/vdesktop.py` 放进私有桌面（`CreateDesktopW` + 直接
  `CreateProcessW`，因为 `subprocess.Popen` 的 `lpDesktop` 会被丢掉），窗口不进你的屏幕、不抢焦点，
  CDP 与截图照旧——2026-12-09 实测 e2e **275/275**、`ux_smoke` 全过、前台窗口全程不变。
- 删除不可逆（`[IO.File]::Delete` / `[IO.Directory]::Delete`），不进回收站。
- 交付的图先上传取 URL、回核字节与 sha256 再发，不用本地路径。
