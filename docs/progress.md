# Portio 进度页

一页看进度：**做到哪、怎么验的、下一步是什么**。每版收口时更新这一页；细到每一行改动的证据在
`CHANGELOG.md`、`docs/release-notes.md`、`docs/feature-gaps.md`，这里只留结论与口径。

- 当前版本：**1.2.10-Alpha5**（2026-12-09，已发版：tag `v1.2.10-Alpha5` → `96c000e`）
- 远端：<https://github.com/yunyu697/portio>　分支 `main`
- 真链路门禁：`scripts/alpha3_e2e.py` 整份 **230 条**（起 SSH/SFTP 服务端、开真窗口、走 CDP 断言）
- 安装包：NSIS x64（`Portio_<version>_x64-setup.exe`）+ AppImage / deb / dmg，tag 触发 CI 出四资产

## 本轮（1.2.10-Alpha5）

**做了什么**

1. **一个站点键挂多种写法**：设置「站点」组里，写法输入框一次可填多个（逗号 / 顿号 / 分号 / 空白都算分隔），
   全部挂到右边那个站点键。以前一台机器先按主机名连、再按 IP 连、再按跳板别名连，得一条条加 A→B、B→C，
   链一长就读不懂、还受 4 跳封顶。
2. **加完即拍平**：`alpha→beta`、`beta→站点` 加完，盘上只剩 `alpha→站点`、`beta→站点`；老版本存下的多层链
   在重读那一刻就地拍平并写回，不用重新加。之后掩码、「上次填过的值」、命令库「只看本站」照旧按站点认，
   并桶只在加别名那一次发生。
3. **列表按站点分组**：一个站点一行（行首站点键、行内它的几种写法芯片），再多写法也不再一行一条地铺；
   360 宽内换行不横向溢出。

**怎么验的**

| 口径 | 结果 |
|---|---|
| `alpha3_e2e.py` 整份 | **230/230，exit 0** |
| 新增 `sitalias` 5 条 | 一次加三个写法都挂同一站点 / 后加站点把前一层拍平 / 旧链式表重读即拍平 / 面板按站点一组且输入框一次加两个 / 多写法里环的那条跳过其余照加 |
| 探针实测（一次性删） | 一次加 `web-02, web-03、WEB-04` → `added 3`、`groups 1`；`alpha/beta` 均直指站点；旧链 reload 后盘上串已是拍平后的 |
| 门禁 | fmt / clippy / 单测 625 条 / 版本 7 处 / 说明页 / CHANGELOG / 事实对账 / 清单，见 `docs/rc-last-run.json` |
| 设计口径 | 芯片 22 高、删除钮 18；`.alias-group` 一站点一行、虚线分隔；`#alias-list` 360 宽实测 `scrollWidth == clientWidth` |
| 发版前完整 RC | 27 项 / 26 通过 / 0 失败 / 1 未验（A48 无 Release 记录）/ 356.2 s / exit 3 |
| 完整 RC（发版后） | **28 项 / 28 通过 / 0 失败 / 0 未验 / 294.7 s / exit 0**（`docs/rc-last-run.json`） |
| CI 与 Release | 两边 success；Release 三个作业（gate / macOS / windows / linux）全 success，本轮 macOS 没被取消 |
| 四资产（Release 上那份） | setup 4,585,598 / deb 8,505,944 / dmg 13,310,883 / AppImage 86,268,408 B，下载后 sha256 逐份对上一字不差 |
| 安装包 | 本地 NSIS **4,581,570 B**，静默安装后注册表版本、两个快捷方式图标都指向本版；装完真拉起撑过 14 s |
| 交付记录 | 证据图 manifest 74 → **75**；`docs/artifacts.json` 281 → **285**，`check_artifact_manifest` exit 0 |

**证据图**：`docs/shots/portio-light-aliaslist.png`（浅色，一个站点挂三种写法）、
`docs/shots/portio-dark-aliaslist.png`（深色同组）、`docs/shots/portio-dark-aliasgroup.png`（命令库站点分组）。

**下一步（按优先级）**

1. 命令库搜索认 `site:` 语法、超 40 条时明说截断（Alpha9 遗留，一直没动）。
2. 同一镜像的多台机器（同指纹但确实不同站点）加「这是两台，别再提示」的忽略项。
3. 关于组再补两件：日志目录一键打开、上次更新检查时间（现在只有数据目录与版本）。
4. 别名表给个「几条写法挂在哪个站点」的顶层计数，40 条满时能看见该淘汰谁。

## 版本流水（近五版）

| 版本 | 主题 | 真链路 |
|---|---|---|
| 1.2.10-Alpha5 | 站点别名一拖多（一个站点挂多种写法、加完拍平、按站点分组） | 230 |
| 1.2.10-Alpha4 | 设置第六组「关于」+ 设置导出导入 | 225 |
| 1.2.10-Alpha3 | 设置左栏分组 + 同机提示重扫 | 216 |
| 1.2.10-Alpha2 | 指纹认同机：只提示、点一下并桶 | 203 |
| 1.2.10-Alpha1 | 多台下发按各自站点记值 | 196 |

更早的版本看 `CHANGELOG.md`；每一版的「已知限制」写在 `docs/release-notes.md` 对应段落里，不删。

## 口径备忘

- 「能用」的判据是代码事实：后端命令有没有前端入口、真链路 e2e 有没有断言，见 `docs/feature-gaps.md`。
- 界面改动一律按 DPP-1.0 执行：数值只取官方 kit 或设计稿实测，不手写期望值；共用层只放结构。
- 删除不可逆（`[IO.File]::Delete` / `[IO.Directory]::Delete`），不进回收站。
- 交付的图先上传取 URL、回核字节与 sha256 再发，不用本地路径。
