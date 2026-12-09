# Portio 进度页

一页看进度：**做到哪、怎么验的、下一步是什么**。每版收口时更新这一页；细到每一行改动的证据在
`CHANGELOG.md`、`docs/release-notes.md`、`docs/feature-gaps.md`，这里只留结论与口径。

- 当前版本：**1.3.0-Alpha3**
- 远端：<https://github.com/yunyu697/portio>　分支 `main`
- 真链路门禁：`scripts/alpha3_e2e.py` 整份 **274 条**（起 SSH/SFTP 服务端、开真窗口、走 CDP 断言）
- 安装包：NSIS x64（`Portio_<version>_x64-setup.exe`）+ AppImage / deb / dmg，tag 触发 CI 出四资产

## 本轮（1.3.0-Alpha3）

**做了什么**

1. **单条限速后端**：`crates/ssh/src/sftp.rs` 新增 `Limits<'a>{session, job}` 与 `consume()`，两道令牌桶各过
   一次、实际速度取更紧那条；`download`/`upload` 的 `limit` 参数改成 `Option<&Limits>`。`crates/app/src/sessions.rs`
   的 `Registry` 加 `caps` 表、`cap_of()` 按任务键建门、`CapLease` 在 Drop 时删表，新命令
   `sftp_set_job_rate(job, bps)` 只改已存在的门（任务已结束返回 false）。
2. **四个传输命令带 `bps`**：`sftp_download` / `sftp_upload` / `sftp_upload_dir` / `sftp_download_dir` 都加
   `bps: Option<u64>`，体内建 `cap` + `CapLease`，逐文件与整目录共用同一个 `Limits`；拖出准备
   （`stage_remote_drag`）没有队列令牌，`job: None` 只受会话合计约束。
3. **队列行内一颗「跟随 / ≤1M」**：点开四档（跟随 / ≤1M / ≤5M / ≤10M，当前档带「当前」标记），档位沿用队列
   那四档；排队时只记值，开跑时 `bps: j.cap || 0` 随命令带下去；正在跑的改档立即调 `sftp_set_job_rate`，
   没接住就退回原档并弹提示。队列脚注写明「行内管这一条，上面那排是会话合计，两道串联取更紧的」。

**怎么验的**

| 口径 | 结果 |
|---|---|
| `alpha3_e2e.py` 整份 | **274/274，exit 0**（264 + 新增 G4-4 十组断言） |
| 新增 10 条断言 | 四档与「跟随 / ≤N」文案 / 排队时记档 / 行内按钮显示并高亮 / 小菜单四项且标出当前档 / 单条 1 MB/s 真把 4 MB 拖到 5.7 s / 同会话跟随那条 0.2 s 先跑完 / 两条都按原字节落盘 / 在跑改档后剩余 0.5 s 收工 / 改档后仍按原字节落盘 |
| 后端单测 | 新增 `limits_take_the_tighter_of_two_gates`（会话更紧、单条更紧、`job=None` 三段各用一对新闸），`cargo test -p portio-ssh` 56 条全过 |
| 门禁 | `cargo fmt --check` / `clippy --workspace --all-targets -D warnings` / `cargo test --workspace` 全绿；版本 7 处一致；说明页 9 节、CHANGELOG 190 节排版与事实对账全过 |
| 设计口径 | 按钮 `min-width 44`、高 24（与行尾暂停一致），菜单复用 `.menu.ctxmenu`，行高 40、弹窗 640 宽均未变，未新造数值 |
| 证据图 | 队列两张重拍 + 新增 `portio-light-queue-cap.png` / `portio-dark-queue-cap.png`；`scripts/merge_queuecap_shots.py` 按盘上字节 upsert 四张，manifest 85 → **87**；其余 44 张只被重编码的图 `git checkout --` 回退 |

**证据图**：`docs/shots/portio-light-queue-cap.png`、`portio-dark-queue-cap.png` —— 行内「≤1M」高亮，
小菜单四项、当前档带标记；`portio-light-queue.png` / `portio-dark-queue.png` 同时重拍到行内按钮。

**下一步（按优先级）**

1. 候选面板记住同一个站点对上次选了哪条，重复记时默认选中它。
2. 别名候选面板按站点分组展示（现在 40 行平铺，靠 `from → to` 自己认）。
3. 日志按天滚动（现在单文件覆盖写，排查跨天问题只能靠时间戳自己找）。
4. 单条上限持久化（现在关应用就没，记进队列偏好只多一个字段）。

**待你拍板（附我的建议）**：设置要不要第七组——建议不加，六组已覆盖全部设置项；进度文档形态——建议继续
仓库单页（细证据在 CHANGELOG），不另开每轮飞书文档。

## 版本流水（近五版）

| 版本 | 主题 | 真链路 |
|---|---|---|
| 1.3.0-Alpha3 | 传输队列的单条限速（排队记档 / 在跑改档即生效） | 274 |
| 1.3.0-Alpha2 | 关于组补「运行日志一键打开」与「上次检查更新时间」 | 264 |
| 1.3.0-Alpha1 | 站点别名满 40 条也先挑退场 + 「最早」徽标 | 260 |
| 1.2.10-Alpha10 | 同机提示满 40 挑一条退场 + 别名顶层计数 | 255 |
| 1.2.10-Alpha9 | 同机提示单对撤销 + 40 对上限显式化 | 249 |

更早的版本看 `CHANGELOG.md`；每一版的「已知限制」写在 `docs/release-notes.md` 对应段落里，不删。

## 口径备忘

- 「能用」的判据是代码事实：后端命令有没有前端入口、真链路 e2e 有没有断言，见 `docs/feature-gaps.md`。
- 界面改动一律按 DPP-1.0 执行：数值只取官方 kit 或设计稿实测，不手写期望值；共用层只放结构。
- 删除不可逆（`[IO.File]::Delete` / `[IO.Directory]::Delete`），不进回收站。
- 交付的图先上传取 URL、回核字节与 sha256 再发，不用本地路径。
