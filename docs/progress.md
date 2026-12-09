# Portio 进度页

一页看进度：**做到哪、怎么验的、下一步是什么**。每版收口时更新这一页；细到每一行改动的证据在
`CHANGELOG.md`、`docs/release-notes.md`、`docs/feature-gaps.md`，这里只留结论与口径。

- 当前版本：**1.3.0-Alpha2**
- 远端：<https://github.com/yunyu697/portio>　分支 `main`
- 真链路门禁：`scripts/alpha3_e2e.py` 整份 **264 条**（起 SSH/SFTP 服务端、开真窗口、走 CDP 断言）
- 安装包：NSIS x64（`Portio_<version>_x64-setup.exe`）+ AppImage / deb / dmg，tag 触发 CI 出四资产

## 本轮（1.3.0-Alpha2）

**做了什么**

1. **关于组补「运行日志」**：显示后端 `log_file()` 给的 `<数据目录同级>\logs\portio.log` 真路径（一行高 22、
   超长省略但 title 给全），下面挂「打开日志目录」——真在资源管理器里选中该文件（Windows `explorer.exe`
   `/select`、macOS `open -R`、Linux `xdg-open`），日志还没落盘时后端先补一个空文件再打开。
2. **关于组补「检查更新」**：显示上次检查的本机时间（`YYYY-MM-DD HH:MM（本机时间）`，没记录就说「还没查过」），
   下面「立即检查」当场跑一次并把时间就地刷新；在「更新」组里查完回关于组看到的是同一次结果。
3. **关于组由 4 行变 6 行**（版本 / 安装位置 / 数据目录 / 运行日志 / 检查更新 / 设置迁移），弹窗宽度不变、
   仍不横向溢出；后端一行没改（`diag.rs` 与 `app_info.logPath` 早就齐，这一版只是接上界面）。

**怎么验的**

| 口径 | 结果 |
|---|---|
| `alpha3_e2e.py` 整份 | **264/264，exit 0**（首跑 263/264：唯一红是旧断言把 about-btn 写死为 3，实为 4，改正后整跑全绿） |
| 新增 4 条断言 | 运行日志这行指到 `…\logs\portio.log` / 日志文件此刻真在盘上 / 上次检查无记录说「还没查过」、有记录按 `YYYY-MM-DD HH:MM（本机时间）` 显示 / 截图后真点「打开日志目录」不弹错误提示且日志仍在盘上 |
| 同步改写的断言 | `setnav` 的 `about: 4` → `6`、「六行齐」的路径数 3 与 about-btn 数 3 → 4（三处写死，改一处要同时改三处） |
| 门禁 | `cargo fmt --check` / `clippy --workspace --all-targets -D warnings` / `cargo test --workspace` 全绿；版本 7 处一致；说明页、CHANGELOG 189 节排版与事实对账（对照 Alpha1：19 个文件有改动、新增 1 个）全过 |
| 设计口径 | 新两行复用 `about-row / about-box / about-path / about-btn`，路径 22 高、按钮 ≥24 高、弹窗 600 宽不横向溢出，未新造数值 |
| 发版前完整 RC | 27 项 / **26 通过 / 0 失败 / 1 未验（A48）/ 318.5 s / exit 3**（A48 要 Release 资产，发版前必然未验） |
| 发版后完整 RC | 27 项 / **27 通过 / 0 失败 / 0 未验 / 364.2 s / exit 0**（A48 对上 `docs/artifacts.json` 四条记录与盘上四份：字节、sha256、包体内版本串、tag 指向、Release 大小全对） |
| 安装包 | 本地 NSIS `Portio_1.3.0-Alpha2_x64-setup.exe` **4,588,208 B**；静默安装 exit 0、`HKCU` 卸载项 `1.3.0-Alpha2`、装出 exe 18,527,744 B |
| 交付记录 | 证据图 manifest 仍 **85**（关于两张重拍并重记，新增 `scripts/merge_about2_shots.py`）；`docs/artifacts.json` 309 → **313**，A48 逐份核过 |
| 发版 | CI（push）`48203956165` success；Release `48203968484` 四作业（gate / linux-x64 / windows-x64 / macos-universal）一次 success；setup 4,591,978 / deb 8,511,462 / dmg 13,318,977 / AppImage 86,272,504，本地 curl 下载四份字节与 sha256 与 Release digest 逐份一致 |

**证据图**：`docs/shots/portio-dark-about.png`、`portio-light-about.png` —— 关于组 6 行，
「运行日志」带真路径与「打开日志目录」、「检查更新」带 `2026-12-09 08:59（本机时间）` 与「立即检查」。

**下一步（按优先级）**

1. 传输队列的单条限速（现在只有队列级限速档）。
2. 候选面板记住同一个站点对上次选了哪条，重复记时默认选中它。
3. 别名候选面板按站点分组展示（现在 40 行平铺，靠 `from → to` 自己认）。
4. 日志按天滚动（现在单文件覆盖写，排查跨天问题只能靠时间戳自己找）。

**待你拍板（附我的建议）**：设置要不要第七组——建议不加，六组已覆盖全部设置项，再拆只会多点一次；进度文档形态——建议继续仓库单页（细证据在 CHANGELOG），不另开每轮飞书文档。

## 版本流水（近五版）

| 版本 | 主题 | 真链路 |
|---|---|---|
| 1.3.0-Alpha2 | 关于组补「运行日志一键打开」与「上次检查更新时间」 | 264 |
| 1.3.0-Alpha1 | 站点别名满 40 条也先挑退场 + 「最早」徽标 | 260 |
| 1.2.10-Alpha10 | 同机提示满 40 挑一条退场 + 别名顶层计数 | 255 |
| 1.2.10-Alpha9 | 同机提示单对撤销 + 40 对上限显式化 | 249 |
| 1.2.10-Alpha8 | 命令库多站点 `site:` + `group:` 收窄，标题与空态按范围说 | 244 |

更早的版本看 `CHANGELOG.md`；每一版的「已知限制」写在 `docs/release-notes.md` 对应段落里，不删。

## 口径备忘

- 「能用」的判据是代码事实：后端命令有没有前端入口、真链路 e2e 有没有断言，见 `docs/feature-gaps.md`。
- 界面改动一律按 DPP-1.0 执行：数值只取官方 kit 或设计稿实测，不手写期望值；共用层只放结构。
- 删除不可逆（`[IO.File]::Delete` / `[IO.Directory]::Delete`），不进回收站。
- 交付的图先上传取 URL、回核字节与 sha256 再发，不用本地路径。
