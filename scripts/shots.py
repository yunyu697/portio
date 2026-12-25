#!/usr/bin/env python3
"""发布截图：五场景 × 深浅两套，出图时顺手把版本号与每张的字节数记进清单。

这套图不是"摆设"：`docs/shots/manifest.json` 是 press-kit 与 A31 的唯一真值来源。
上一版脚本随 2026-12-05 的前端重写一起删掉了（`2d53fa2`），但清单还停在 1.2.4-RC4，
A31 每轮只能报未验——图不会说话，谁也没发现。这一版按新界面重写，五场景取的都是
用户真会看到的画面：门厅、新建连接、设置、已知主机、会话面板；深浅两套各一张。

出图走真安装版的 WebView2 调试口（跟 `ux_smoke.py` 同一条路），不截图壁纸、不模拟 DOM。
跑前把 `theme.txt` / `sessions.json` / `known_hosts` 按字节存下，跑完收进程再原样收回：
切主题会写用户偏好，不能让「出图」顺手改掉我的界面。

写清单是「并入」不是「重写」：这个脚本只认识自己那 12 张基础场景，队列 / 转发 / 权限 /
历史 / 书签 / 配色这些证据图是 `alpha3_e2e.py` 拍完、由 `scripts/shots_round.py` 照
`docs/shots/rounds.json` 的标签台账并进来的（1.4.9-Alpha6 收口补：以前是每版手抄一份
`merge_*_shots.py`，三十份堆下来只差一张表）。整份重写会把
它们一起吞掉（2026-12-07 的 Alpha9 就丢过 9 条历史证据，图还在盘上、A31 只核条数，谁也
没发现）。合并口径钉在 `merge_manifest()` 一个函数里，单测见 `test_shots_manifest.py`。

用法：
    python scripts/shots.py              # 出图 + 写清单
    python scripts/shots.py --dry        # 只列场景，不动盘
"""

import base64
import json
import os
import struct
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timezone, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "docs", "shots")
MANIFEST = os.path.join(OUT, "manifest.json")
PORT = 9413
W, H, SCALE = 1180, 690, 2
KEEP = ("theme.txt", "sessions.json", "known_hosts")

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import shots_manifest  # noqa: E402  （界面指纹只在它一处算）
import vdesktop  # noqa: E402  （被测应用放进私有桌面：不占前台、不抢焦点）


def exe_path():
    """待测 exe：`PORTIO_EXE` 优先，否则取安装目录那份。

    不写成模块级常量：单测要能 import 这个文件，不能因为没装 Windows 的
    `LOCALAPPDATA` / `APPDATA` 就在 import 阶段炸掉。
    """
    return os.environ.get("PORTIO_EXE") or os.path.join(
        os.environ["LOCALAPPDATA"], "Portio", "portio-app.exe"
    )


def appdata_dir():
    return os.path.join(os.environ["APPDATA"], "io.portio.desktop")

SCENES = [
    ("main", "门厅：地址栏 + 最近连接", "recent"),
    ("form", "新建连接：名称 / 地址 / 端口 / 用户 / 口令或私钥 / 跳板机", "form"),
    ("menu", "更多菜单：只剩设置、已知主机、关于（导入已移进会话面板）", "menu"),
    ("hosts", "已知主机：known_hosts 路径与空态", "hosts"),
    ("settings", "设置 · 外观：主题带（主题 / 强调色）、界面带（字号 / 密度）、文件面板带（布局），三组分区带（默认页）", "settings"),
    # 主题跟随系统（1.4.9-Alpha3）：系统是浅色时，档位选「跟随系统」就该画浅色。
    # 这一张不论 --theme 传亮还是暗都把档位拨回 auto，出图跟着机器上的系统走。
    ("themesys", "设置 · 外观（主题＝跟随系统）：档位 auto、界面跟着系统走——系统此刻浅色，出的就是浅色；传 --theme dark 抢拍得到的是同一张，这正是「听系统的」", "themesys"),
    ("shortcuts", "设置 · 键位：全局 13 / 抽屉里 7 / 面板里 7，表头带 + 双列键值对，无第二层容器", "shortcuts"),
    ("palette", "会话面板：已打开 / 已保存 + 脚部「导入」", "palette"),
    ("site", "设置 · 站点：页签（别名 / 同机）+ 两段分区带（已记下的别名 / 添加一组写法），行全宽、输入与按钮同高 32", "site"),
    ("term", "设置 · 终端：一段「字号与配色」带（字号 / 配色 / 方案文件），三项各占一行、控件与行同高 32", "term"),
    ("move", "设置 · 传输：一段「断点续传」带（策略 / 小于此值重传 + 说明），阈值只在「自动」档可填", "move"),
    ("upd", "设置 · 更新：一段「更新检查」带（检查更新挂带右）+ 当前版本 / 渠道 / 检查周期三行，动作与进度排在全宽行下（此刻无可点动作，是空态）", "upd"),
    ("vfy", "设置 · 传输（底部）：传完核对带——开关 / 核对记录（导出 CSV）+ 最近 8 条只读列表，行 24 高、四列（时间 / 方向 / 结论 / 文件名）", "vfy"),
    ("qresume", "传输队列：关掉再开没传完的还在——「待续」行写上次停在这里并给续传；取消后停在中途的行给「清半截」", "qresume"),
    ("recon", "掉线自动重连：提示条写明第几次、几秒后在试，动作是「停止重连」（不是先甩一个「重连」让人点）", "recon"),
    # 更新条（1.4.9-Alpha2）：三种状态各一张。原来这条借的是红色错误条，且点完只在设置页里跑进度。
    ("updbar", "更新条：有新版可用——面板底色 + 主色淡层图标，主/次按钮与全站同高同圆角", "updbar"),
    ("updbar_dl", "更新条（下载中）：百分比 / 已下载 / 总量 / 速率 / 剩余时间 + 条内进度", "updbardl"),
    ("updbar_ready", "更新条（已就绪）：写明「点右边才装，装的时候 Portio 会关一下」，装之前不再自己退出", "updbarready"),
    ("reconset", "设置 · 传输（顶部）：一段「掉线重连」带（自动连回 + 只在口令还在内存时才自动连的说明）", "reconset"),
    ("qlimit", "设置 · 传输（中段）：一段「队列与限速」带——32 KB 分片边界、并发位分配、两道限速串联三句，只做说明不带控件", "qlimit"),
    ("bg", "设置 · 后台：两段带（关窗口 / 事件通知）——关窗留托盘的分段、三条事件的通知开关，各带一句说明", "bg"),
    ("tabgroup", "标签栏：改过名的「生产 DB」、一个展开组「生产」里的两台、一个收起组「测试」的芯片、一台没归组的", "tabgroup"),
    ("strip", "标签栏（重开窗口后）：组「生产」的两台还连着，另两台以虚线斜体的「上次开着」摆回原位——点一下才连", "strip"),
    ("tabidname", "同一台开两个标签、各自起名：「生产 DB」与「生产 DB 备用」同在一组里，另一台仍是机器默认名，待连那格也带着自己的名字", "tabidname"),
("cmp", "比较目录：八种状态只落在「状态」列的文字色，行里没有侧色条；有方向的行尾才给一键按钮", "cmp"),
("cmds", "命令库：左栏分组、选中那组是淡主色底 + 主色字，右栏是该组的命令", "cmds"),
("drawertabs", "抽屉「会话 / 转发」：分段控件（轨道 32 / 钮 28），选中项容器色 + 1px 阴影", "drawertabs"),
    ("modalask", "补全连接信息：口令 / 私钥两个字段 + 记住这台机器，头 57 / 脚 53", "modalask"),
    ("modalname", "改名：单字段弹窗，头里是「标题 + 目标路径 + 关闭钮」，脚里只剩确定", "modalname"),
    ("modalnew", "新建文件夹：与改名同一骨架，只换标题与目标路径", "modalnew"),
    ("modalsync", "同步：方向分段 + 两个路径 + 计划列表（新增 / 覆盖 / 冲突）+ 守护上传", "modalsync"),
    ("modalperm", "权限：3×3 勾选格 + 三位八进制与 rwx 反解 + 三个常用档位", "modalperm"),
    ("modaledit", "编辑器：路径 + 等宽正文 + 脚部键位提示", "modaledit"),
    # 掩码 / 挑谁退场这两处早就有 light 图（12-19 那批），所以名字沿用 mask / twinpick / aliaspick：
    # 这一轮起连同暗色一起成对，不再出现「同一屏两个文件名」。
    ("mask", "掩码：一句语法说明（*/?/集合/包含排除）+ 本机与远端两栏 + 生效摘要与「按哪台记」，脚里先给清空再是应用", "modalmask"),
    ("twinpick", "同机提示记满 40 对：按加入先后列出、第一条标「最早」，点谁谁退场，新的一对随即记上；「先不记」原样不动", "modaltwinpick"),
    ("aliaspick", "站点别名记满 40 条：同一套候选行与同一句「先不记」，候选换成「写法 → 站点」", "modalaliaspick"),
    ("modalaskfocus", "补全连接（焦点态）：Tab 落到口令字段——边框换主色、外圈 2px 淡主色，是键盘可达的证据", "modalaskfocus"),
    ("modalsyncscan", "同步（扫描中）：点「开始扫描」后路径与方向全锁、主按钮置灰、摘要只剩「扫描中…」，没有假进度条", "modalsyncscan"),
    # 删除确认：只有这一屏是「不可逆动作」，标题带删什么、正文说清范围、脚下写明不进回收站，主钮实底危险色。
    ("confirm", "删除确认：标题带项名、正文说清「整个目录连内容」、脚下一句「不进回收站」，主钮实底危险色", "modalconfirm"),
]


class CdpDead(RuntimeError):
    """调试通道废了：重连一次也没救回来。调用方据此重启应用接着拍，别把整轮图带崩。"""


class Cdp:
    def __init__(self, ws_url):
        import websocket  # 只有真要连调试口时才需要它，别拖累 import

        self._ws_mod = websocket
        self.ws_url = ws_url
        self.ws = websocket.create_connection(ws_url, timeout=20)
        self.n = 0

    def _reconnect(self):
        try:
            self.ws.close()
        except Exception:  # noqa: BLE001
            pass
        deadline = time.time() + 10
        while True:
            try:
                self.ws = self._ws_mod.create_connection(self.ws_url, timeout=20)
                return True
            except Exception:  # noqa: BLE001
                if time.time() > deadline:
                    return False
                time.sleep(0.5)

    def call(self, method, params=None):
        for attempt in (0, 1):
            self.n += 1
            mid = self.n
            payload = json.dumps({"id": mid, "method": method, "params": params or {}})
            try:
                self.ws.send(payload)
                while True:
                    msg = json.loads(self.ws.recv())
                    if msg.get("id") == mid:
                        if "error" in msg:
                            raise RuntimeError(msg["error"])
                        return msg.get("result", {})
            except (self._ws_mod.WebSocketTimeoutException, self._ws_mod.WebSocketConnectionClosedException,
                    ConnectionResetError, OSError) as exc:
                # 打到二十几张图时渲染进程会整个停住，调试通道随之不回声（DT-1489 记的就是这个）。
                # 先重连一次问一句；还不行就交给上层重启应用，从这一场接着往下拍。
                if attempt or not self._reconnect():
                    raise CdpDead(f"{method} 没回声：{type(exc).__name__}")
                print(f"  (CDP 卡住 → 重连后重试一次：{method})", flush=True)


    def eval(self, expr):
        r = self.call("Runtime.evaluate", {"expression": expr, "returnByValue": True, "awaitPromise": True})
        if r.get("exceptionDetails"):
            raise RuntimeError(str(r["exceptionDetails"]))
        return r["result"].get("value")

    def rect(self, selector):
        return self.eval(
            "(()=>{const el=document.querySelector(%r);if(!el||!el.offsetParent)return null;"
            "const r=el.getBoundingClientRect();return [r.x+r.width/2,r.y+r.height/2];})()" % selector
        )

    def click(self, selector):
        box = self.rect(selector)
        if not box:
            raise RuntimeError(f"点不到 {selector}")
        for kind in ("mousePressed", "mouseReleased"):
            self.call("Input.dispatchMouseEvent", {"type": kind, "x": box[0], "y": box[1],
                                                   "button": "left", "clickCount": 1})

    def esc(self, times=4):
        for _ in range(times):
            for kind in ("keyDown", "keyUp"):
                self.call("Input.dispatchKeyEvent", {"type": kind, "key": "Escape",
                                                     "code": "Escape", "windowsVirtualKeyCode": 27})
            time.sleep(0.12)

    def shot(self, keep_focus=False):
        # 点完就截会把焦点框、hover 底色一起拍进去：那是鼠标留下的痕迹，不是界面该有的样子。
        # 只有「焦点态」那一场例外（keep_focus）：那里的框是主角，blur 掉就什么都看不见了。
        if not keep_focus:
            self.eval("document.activeElement && document.activeElement.blur()")
        self.call("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": 8, "y": H - 8, "button": "none"})
        time.sleep(0.2)
        r = self.call("Page.captureScreenshot", {"format": "png", "fromSurface": True})
        return base64.b64decode(r["data"])


def wait_target(port, title="Portio", timeout=30):
    end = time.time() + timeout
    while time.time() < end:
        try:
            raw = urllib.request.urlopen(f"http://127.0.0.1:{port}/json", timeout=2).read()
            for item in json.loads(raw):
                if item.get("title") == title:
                    return item["webSocketDebuggerUrl"]
        except Exception:
            pass
        time.sleep(0.4)
    raise SystemExit(f"{timeout}s 内没等到 {title} 的调试口")


def version():
    html = open(os.path.join(ROOT, "ui", "index.html"), encoding="utf-8").read()
    i = html.find('<span class="ver"')
    j = html.find(">", i)
    k = html.find("</span>", j)
    return html[j + 1:k].strip()


def snapshot():
    """偏好三件套按字节存下（切主题会写盘，出图不能改掉用户的界面）。"""
    saved = {}
    base = appdata_dir()
    for name in KEEP:
        path = os.path.join(base, name)
        if os.path.isfile(path):
            saved[name] = open(path, "rb").read()
    return saved


def restore(saved):
    base = appdata_dir()
    for name, data in saved.items():
        with open(os.path.join(base, name), "wb") as f:
            f.write(data)


def set_theme(cdp, theme):
    cdp.esc(4)
    cdp.click("#btn-more")
    time.sleep(0.15)
    cdp.eval("document.querySelector('#menu [data-act=settings]').click()")
    time.sleep(0.25)
    cdp.eval("document.querySelector('#s-theme [data-v=%s]').click()" % theme)
    time.sleep(0.45)


def open_scene(cdp, kind):
    cdp.esc(4)
    if kind == "form":
        cdp.click("#btn-new")
    elif kind == "menu":
        cdp.click("#btn-more")
    elif kind == "settings":
        cdp.click("#btn-more")
        time.sleep(0.15)
        cdp.eval("document.querySelector('#menu [data-act=settings]').click()")
        # 设置页记着上次停在哪一页：不显式点「外观」，这张就会被上一轮的「键位」顶掉，
        # 出图跟 shortcuts 一模一样（两张图字节数完全相等，就是这么发现的）。
        time.sleep(0.25)
        cdp.eval("document.getElementById('setnav-look').click()")
        cdp.eval("document.getElementById('set-panes').scrollTop = 0")
    elif kind == "themesys":
        cdp.click("#btn-more")
        time.sleep(0.15)
        cdp.eval("document.querySelector('#menu [data-act=settings]').click()")
        time.sleep(0.25)
        cdp.eval("document.getElementById('setnav-look').click()")
        # 拨回「跟随系统」：这张要证的是「档位 auto 时界面听系统的」，
        # 所以不吃 --theme 那一档——抢拍时传亮还是暗，只要机器系统是浅色，出图就该是浅色。
        cdp.eval("document.querySelector('#s-theme [data-v=auto]').click()")
        time.sleep(0.5)
        cdp.eval("document.getElementById('set-panes').scrollTop = 0")
    elif kind == "fmpane":
        # 独立场景已撤：外观页在 690 高里本来就整页放得下，滚不动，
        # 拍出来与 settings 逐字节相同（100077 B），一条图配两个 label 就是假证据。
        # 「文件面板」行仍出现在 settings 那张里。留着这段只为老调用方不炸。
        cdp.click("#btn-more")
        time.sleep(0.15)
        cdp.eval("document.querySelector('#menu [data-act=settings]').click()")
        time.sleep(0.25)
        cdp.eval("document.getElementById('setnav-look').click()")
    elif kind == "shortcuts":
        cdp.click("#btn-more")
        time.sleep(0.15)
        cdp.eval("document.querySelector('#menu [data-act=settings]').click()")
        time.sleep(0.25)
        cdp.eval("document.getElementById('setnav-keys').click()")
    elif kind == "site":
        # 站点页：页签（别名 / 同机）+ 两段带，行全宽、输入与按钮同高 32（2026-12-19 重排）
        cdp.click("#btn-more")
        time.sleep(0.15)
        cdp.eval("document.querySelector('#menu [data-act=settings]').click()")
        time.sleep(0.25)
        cdp.eval("document.getElementById('setnav-site').click()")
        cdp.eval("document.getElementById('site-tab-alias').click()")
    elif kind in ("term", "move", "upd"):
        # 终端 / 传输 / 更新三页（2026-12-19 第六刀）：同一套「分区带 + 全宽行」，各一段带
        cdp.click("#btn-more")
        time.sleep(0.15)
        cdp.eval("document.querySelector('#menu [data-act=settings]').click()")
        time.sleep(0.25)
        cdp.eval("document.getElementById('setnav-%s').click()" % kind)
    elif kind == "bg":
        # 后台页（1.4.3-Alpha1）：关窗留托盘 + 三条事件的通知开关。
        # 图要能看出默认态是「退出程序 / 通知开」，所以这里不动任何开关，只摆默认。
        cdp.click("#btn-more")
        time.sleep(0.15)
        cdp.eval("document.querySelector('#menu [data-act=settings]').click()")
        time.sleep(0.25)
        cdp.eval("document.getElementById('setnav-bg').click()")
        time.sleep(0.2)
        cdp.eval("$('set-panes').scrollTop=0")
    elif kind == "vfy":
        # 传输页底部（1.4.1-Alpha4）：传完核对带里的最近记录列表，滚到底给它单独一张
        cdp.click("#btn-more")
        time.sleep(0.15)
        cdp.eval("document.querySelector('#menu [data-act=settings]').click()")
        time.sleep(0.25)
        cdp.eval("document.getElementById('setnav-move').click()")
        time.sleep(0.2)
        cdp.eval("$('set-panes').scrollTop=1e6")
    elif kind == "qresume":
        # 队列可续（1.4.1-Alpha5）：两张行形态摆在一起——待续（续传）与取消后停在中途（清半截）。
        # 只造内存里的行，不写落盘：这张图是界面形态，不是"本机真有一条没传完"。
        cdp.eval("""(()=>{
          const t={name:'demo-run',host:'10.0.8.12',port:22,user:'deploy'};
          const site='10.0.8.12:22:deploy';
          const mk=(o)=>Object.assign({uid:q.seq++,sid:0,sname:'10.0.8.12',dir:'down',isDir:false,
            base:'',to:'C:\\Users\\you\\Downloads\\Portio\\10.0.8.12',then:null,err:'',group:0,
            started:0,pausedRun:false,queuedAt:Date.now(),rate:0,avg:0,samples:[],cap:0,
            site,t,restored:true,state:'wait'},o);
          q.jobs=[
            mk({name:'releases-2026-12.tar.gz',from:'/srv/app/releases/releases-2026-12.tar.gz',
                size:734003200,total:734003200,done:298844160}),
            mk({name:'backup-full.sql',dir:'up',base:'/home/deploy',from:'C:\\Users\\you\\backup-full.sql',
                size:268435456,total:268435456,done:92274688}),
            mk({name:'app.log',state:'cancel',from:'/var/log/app.log',
                size:104857600,total:104857600,done:31457280}),
          ];
          qPaint();openQueue();return 1;
        })()""")
        time.sleep(0.4)
    elif kind == "recon":
        # 掉线自动重连（1.4.2-Alpha1）：只摆提示条的形态，不真的建连接——
        # 这张图要说清的是「断了自己在连，第几次、还要等几秒，随时能停」。
        cdp.eval("""(()=>{
          showAlert('demo-run 断了，正在自动重连（第 2/5 次，4 秒后）',
            {label:'停止重连',title:'站点 10.0.8.12:22',run:()=>{}});
          return 1;
        })()""")
        time.sleep(0.3)
    elif kind == "updbar":
        # 只摆状态、不联网：demo 是 main.js 里给测试用的那条口子（和 e2e 用的是同一个）。
        cdp.eval("(()=>{window.__portioUpdate.demo('newer');return 1})()")
        time.sleep(0.3)
    elif kind == "updbardl":
        cdp.eval("(()=>{window.__portioUpdate.demo('downloading',"
                 "{got:2901963,total:5003385,pct:58,rate:1468006});return 1})()")
        time.sleep(0.35)
    elif kind == "updbarready":
        cdp.eval("(()=>{window.__portioUpdate.demo('ready');return 1})()")
        time.sleep(0.3)
    elif kind == "reconset":
        cdp.click("#btn-more")
        time.sleep(0.15)
        cdp.eval("document.querySelector('#menu [data-act=settings]').click()")
        time.sleep(0.25)
        cdp.eval("document.getElementById('setnav-move').click()")
        time.sleep(0.2)
        cdp.eval("$('set-panes').scrollTop=0")
        time.sleep(0.2)
    elif kind == "qlimit":
        # 传输页中段（1.4.7-Alpha1）：「队列与限速」带——队列脚注里挪出来的三句细则。
        # 滚到这一带居中，不整页滚到底（底部那张是传完核对）。
        cdp.click("#btn-more")
        time.sleep(0.15)
        cdp.eval("document.querySelector('#menu [data-act=settings]').click()")
        time.sleep(0.25)
        cdp.eval("document.getElementById('setnav-move').click()")
        time.sleep(0.25)
        cdp.eval(
            "(()=>{const b=[...document.querySelectorAll('#set-panes .set-band')]"
            ".find(x=>x.textContent.trim()==='队列与限速');"
            "if(b)b.scrollIntoView({block:'center'});return !!b})()"
        )
        time.sleep(0.3)
    elif kind == "hosts":
        cdp.click("#btn-more")
        time.sleep(0.15)
        cdp.eval("document.querySelector('#menu [data-act=hosts]').click()")
    elif kind == "palette":
        cdp.click("#btn-sessions")
    elif kind == "tabgroup":
        # 标签改名 + 工作区标签组（1.4.4-Alpha1）。只造演示会话，不连真机：
        # 这张图要说清的是「组是一颗芯片 + 组内标签」，以及收起时组内标签不画。
        cdp.eval("""(()=>{
          for (const id of [9001,9002,9003,9004]) {
            const s = S.get(id);
            if (!s) continue;
            try { s.view && s.view.remove(); } catch(_) {}
            try { s.term && s.term.dispose(); } catch(_) {}
            S.delete(id);
          }
          const mk = (id, t, line) => {
            const s = newSession(id, t, true);
            setTimeout(() => s.term.write(line), 90);
            return s;
          };
          const a = mk(9001, {host:'10.0.8.12',port:22,user:'deploy'},
            'deploy@10-0-8-12:~$ uptime\\r\\n 18:20:11 up 12 days,  3:40\\r\\n');
          mk(9002, {host:'10.0.8.13',port:22,user:'deploy'},
            'deploy@10-0-8-13:~$ df -h /srv\\r\\n/dev/sdb1  200G  131G   59G  70% /srv\\r\\n');
          mk(9003, {host:'10.0.2.7',port:22,user:'qa'},
            'qa@10-0-2-7:~$ ./run-smoke.sh\\r\\n24 passed\\r\\n');
          mk(9004, {host:'172.16.5.9',port:2222,user:'root'},
            'root@172-16-5-9:~# tail -f /var/log/app.log\\r\\n');
          __portioAlpha3.tabs.rename(9001, '生产 DB');
          __portioAlpha3.tabs.rename(9002, '缓存');
          __portioAlpha3.tabs.assign(9001, '生产');
          __portioAlpha3.tabs.assign(9002, '生产');
          __portioAlpha3.tabs.assign(9003, '测试');
          __portioAlpha3.tabs.collapse('测试', true);
          setActive(a);
          // 命令栏是这台机器上留着的命令库，与这张图要说的无关：递进来只会抢视线
          for (const s of S.values()) if (s.cmdbarEl) s.cmdbarEl.hidden = true;
          return 1;
        })()""")
        time.sleep(0.6)
    elif kind == "strip":
        # 标签栏落盘（1.4.5-Alpha1）：这张图要说清的是「重开窗口后栏上摆着什么」——
        # 连着的那几台照旧，上次开着没连的是虚线斜体的待连格，顺序与分组都回来了。
        cdp.eval("""(()=>{
          for (const id of [9001,9002,9003,9004,9005,9006]) {
            const s = S.get(id);
            if (!s) continue;
            try { s.view && s.view.remove(); } catch(_) {}
            try { s.term && s.term.dispose(); } catch(_) {}
            S.delete(id);
          }
          // 盘上那一条：站点、顺序、当前那台，口令一个字都没有
          localStorage.setItem('portio.strip.v1', JSON.stringify({seq:4, active:'t1', list:[
            {id:'t1', key:'deploy@10.0.8.12:22', cfg:{name:'', user:'deploy', host:'10.0.8.12', port:22}},
            {id:'t2', key:'deploy@10.0.8.13:22', cfg:{name:'', user:'deploy', host:'10.0.8.13', port:22}},
            {id:'t3', key:'ops@10.0.8.30:22', cfg:{name:'', user:'ops', host:'10.0.8.30', port:22}},
            {id:'t4', key:'root@172.16.5.9:2222', cfg:{name:'', user:'root', host:'172.16.5.9', port:2222}}
          ]}));
          localStorage.setItem('portio.tabnames.v1', JSON.stringify({
            'deploy@10.0.8.12:22':'生产 DB','deploy@10.0.8.13:22':'缓存','ops@10.0.8.30:22':'发布机'}));
          localStorage.setItem('portio.tabgroups.v1', JSON.stringify({order:['生产'],
            members:{'deploy@10.0.8.12:22':'生产','deploy@10.0.8.13:22':'生产'}, collapsed:{}}));
          stripCache = null; tabNameCache = null; tabGroupCache = null;
          // 后面两台重新连上了，占回 t1 / t2 那两格；t3 / t4 还没连，就摆成「上次开着」
          const a = newSession(9001, {host:'10.0.8.12',port:22,user:'deploy'}, true); a.stripId = 't1';
          const b = newSession(9002, {host:'10.0.8.13',port:22,user:'deploy'}, true); b.stripId = 't2';
          setTimeout(() => a.term.write('deploy@10-0-8-12:~$ uptime\\r\\n 18:20:11 up 12 days,  3:40\\r\\n'), 90);
          setTimeout(() => b.term.write('deploy@10-0-8-13:~$ df -h /srv\\r\\n/dev/sdb1  200G  131G   59G  70% /srv\\r\\n'), 120);
          setActive(a);
          barSig = ''; renderBar();
          for (const s of S.values()) if (s.cmdbarEl) s.cmdbarEl.hidden = true;
          return 1;
        })()""")
        time.sleep(0.6)
    elif kind == "tabidname":
        # 同机两标签各自起名（1.4.6-Alpha1）：这张图要说清的是「名字分两层」——
        # 同一台 10.0.8.12 开两格、各叫各的；另一个站点的格子仍是机器默认名；待连那一格也带着自己的名字。
        cdp.eval("""(()=>{
          for (const id of [9001,9002,9003,9004,9005,9006]) {
            const s = S.get(id);
            if (!s) continue;
            try { s.view && s.view.remove(); } catch(_) {}
            try { s.term && s.term.dispose(); } catch(_) {}
            S.delete(id);
          }
          localStorage.setItem('portio.strip.v1', JSON.stringify({seq:5, active:'t1', list:[
            {id:'t1', key:'deploy@10.0.8.12:22', cfg:{name:'', user:'deploy', host:'10.0.8.12', port:22}},
            {id:'t2', key:'deploy@10.0.8.12:22', cfg:{name:'', user:'deploy', host:'10.0.8.12', port:22}},
            {id:'t3', key:'qa@10.0.2.7:22', cfg:{name:'', user:'qa', host:'10.0.2.7', port:22}},
            {id:'t4', key:'ops@10.0.8.30:22', cfg:{name:'', user:'ops', host:'10.0.8.30', port:22}}
          ]}));
          // 两层名字：t1 / t2 同机各自的名字；t3 只有机器默认名；t4 还没连，名字只挂在这一格上
          localStorage.setItem('portio.tabidnames.v1', JSON.stringify({'t1':'生产 DB','t2':'生产 DB 备用','t4':'发布机'}));
          localStorage.setItem('portio.tabnames.v1', JSON.stringify({'qa@10.0.2.7:22':'冒烟机'}));
          localStorage.setItem('portio.tabgroups.v1', JSON.stringify({order:['生产'],
            members:{'deploy@10.0.8.12:22':'生产','qa@10.0.2.7:22':'生产'}, collapsed:{}}));
          stripCache = null; tabNameCache = null; tabIdNameCache = null; tabGroupCache = null;
          const a = newSession(9001, {host:'10.0.8.12',port:22,user:'deploy'}, true); a.stripId = 't1'; a.label = tabIdNameOf('t1') || a.label;
          const b = newSession(9002, {host:'10.0.8.12',port:22,user:'deploy'}, true); b.stripId = 't2'; b.label = tabIdNameOf('t2') || b.label;
          const c = newSession(9003, {host:'10.0.2.7',port:22,user:'qa'}, true); c.stripId = 't3';
          setTimeout(() => a.term.write('deploy@10-0-8-12:~$ uptime\\r\\n 18:20:11 up 12 days,  3:40\\r\\n'), 90);
          setTimeout(() => b.term.write('deploy@10-0-8-12:~$ psql -c "select count(*) from orders"\\r\\n count \\r\\n 128431\\r\\n'), 120);
          setTimeout(() => c.term.write('qa@10-0-2-7:~$ ./run-smoke.sh\\r\\n24 passed\\r\\n'), 150);
          setActive(a);
          barSig = ''; renderBar();
          for (const s of S.values()) if (s.cmdbarEl) s.cmdbarEl.hidden = true;
          return 1;
        })()""")
        time.sleep(0.6)
    elif kind == "cmp":
        # 比较目录（1.4.6-Alpha2）：八种状态只落在「状态」列的文字色，行里不再画侧色条。
        # 行是造出来的（跟 qresume 造队列行同一口径）：这张图说的是形态，不是「我真比过一棵树」。
        cdp.eval("""(()=>{
          $('cmp').hidden = false;
          $('cmp-who').textContent = '10.0.8.12';
          $('cmp-local').value = 'C:\\\\Users\\\\you\\\\Downloads\\\\Portio\\\\10.0.8.12';
          $('cmp-remote').value = '/srv/app/releases';
          cmpPaintBy();
          $('cmp-diff').checked = false;
          const mk=(name,status,a,b,isDir)=>Object.assign({name,status,isDir:!!isDir,
            localSize:a?a[0]:null,localModified:a?a[1]:'—',
            remoteSize:b?b[0]:null,remoteModified:b?b[1]:'—'});
          renderCompare({total:9,same:1,dirs:1,localOnly:1,remoteOnly:1,localNewer:1,remoteNewer:1,
            sizeDiffer:1,typeMismatch:0,by:'size-time',onlyDiff:false,rows:[
              mk('releases','dir',null,null,true),
              mk('build.tar.gz','same',[1048576,'10:20'],[1048576,'10:20']),
              mk('app.log','size-differ',[31457280,'09:41'],[33554432,'10:02']),
              mk('deploy.sh','local-newer',[4096,'10:31'],[4096,'09:12']),
              mk('nginx.conf','remote-newer',[2048,'08:55'],[2048,'10:18']),
              mk('seed.sql','local-only',[8388608,'07:10'],null),
              mk('cache.idx','remote-only',null,[65536,'06:44']),
              mk('README.md','type-mismatch',[1024,'09:12'],[1024,'09:12'])
            ]});
          return 1;
        })()""")
        time.sleep(0.35)
    elif kind == "cmds":
        # 命令库（1.4.6-Alpha2）：左栏分组选中态 = 淡主色底 + 主色字（原来是灰底，压在白面板上看不见）。
        # 库是喂进去的一份演示库，只在内存里替掉 readLib，一个字节都不落盘；close_scene 里换回原函数。
        cdp.eval("""(()=>{
          const demo = {groups:[{id:'g-default',name:'默认',site:''},
                                {id:'g-web',name:'Web 机',site:'10.0.8.12'},
                                {id:'g-db',name:'数据库',site:''}],
            cmds:[{id:'c1',group:'g-default',name:'看磁盘',cmd:'df -h',star:true},
                  {id:'c2',group:'g-default',name:'看负载',cmd:'uptime',star:true},
                  {id:'c3',group:'g-default',name:'重启服务',cmd:'systemctl restart {{svc=nginx}}',star:false},
                  {id:'c4',group:'g-web',name:'看错误日志',cmd:'tail -n 200 /var/log/nginx/error.log',star:false},
                  {id:'c5',group:'g-db',name:'进库',cmd:'psql -U postgres',star:false}]};
          if (!window.__libOrigRead) window.__libOrigRead = readLib;
          readLib = () => demo;
          libGroupSel = 'g-default';
          try { openQuick(); } catch (_) { const q = $('quick'); if (q) q.hidden = false; }
          renderLib();
          return 1;
        })()""")
        time.sleep(0.4)
    elif kind == "drawertabs":
        # 抽屉「会话 / 转发」（1.4.6-Alpha2）：从下划线页签改成分段控件，跟站点子页、设置里二选一同一个形态。
        # 摆到「转发」那一页：两页都在，选中的那个是容器色 + 1px 阴影。
        cdp.click("#btn-sessions")
        time.sleep(0.3)
        cdp.eval("(()=>{try{palTab('fwd')}catch(_){ const b=[...$('p-tabs').children].find(x=>x.dataset.t==='fwd'); if(b) b.click(); } return 1})()")
        time.sleep(0.35)
    elif kind == "modalask":
        # 弹窗层六屏（2026-12-22）：这几张图说的是「弹窗长什么样」，字段值是摆出来的，
        # 不连真机、不写盘；六屏骨架一致（头 57 / 脚 53 / 体滚），差异只在各屏内容与定宽。
        cdp.eval(r"""(()=>{
          $('ask').hidden=false;
          $('ask-who').textContent='deploy@10.0.8.12:22 · 这台机器第一次连';
          $('a-pass').value='demo-pass';
          $('a-key').value='C:\\Users\\you\\.ssh\\id_ed25519';
          $('a-keep').checked=true;
          return 1})()""")
        time.sleep(0.35)
    elif kind == "modalname":
        cdp.eval(r"""(()=>{
          $('namebox').hidden=false;
          $('name-title').textContent='改名';
          $('name-where').textContent='/srv/app/releases-2026-12.tar.gz';
          $('name-label').textContent='名字';
          $('name-input').value='releases-2026-12.tar.gz';
          return 1})()""")
        time.sleep(0.35)
    elif kind == "modalnew":
        cdp.eval(r"""(()=>{
          $('namebox').hidden=false;
          $('name-title').textContent='新建文件夹';
          $('name-where').textContent='/srv/app';
          $('name-label').textContent='名字';
          $('name-input').value='新文件夹';
          return 1})()""")
        time.sleep(0.35)
    elif kind == "modalsync":
        # 计划用 paintSyPlan 摆一份：跟真扫描出来的行同一套渲染，不编 DOM
        cdp.eval(r"""(()=>{
          $('syncbox').hidden=false;
          $('sy-title').textContent='同步';
          $('sy-who').textContent='10.0.8.12:22 · deploy';
          [...$('sy-dir').children].forEach(b=>b.classList.toggle('on', b.dataset.v==='up'));
          $('sy-dir-hint').textContent='本机 → 远端';
          $('sy-local').value='C:\\Users\\you\\项目';
          $('sy-remote').value='/srv/app';
          $('sy-over').checked=false;
          paintSyPlan({copy_files:6,copy_bytes:16777216,mkdirs:1,conflicts:2,same:4,entries:[
            {status:'new',rel:'dist/portio-1.4.7.tar.gz',size:5033164,action:'up'},
            {status:'new',rel:'docs/release-notes.md',size:6349,action:'up'},
            {status:'overwrite',rel:'run.sh',size:1434,action:'up'},
            {status:'conflict',rel:'config/app.toml',size:3174,action:'up'},
            {status:'conflict',rel:'config/cert.pem',size:2048,action:'up'},
            {status:'update',rel:'dist/portio-1.4.7.deb',size:9920672,action:'up'}]});
          $('sy-watch-state').textContent='未开启';
          return 1})()""")
        time.sleep(0.4)
    elif kind == "modalperm":
        cdp.eval(r"""(()=>{
          $('perm').hidden=false;
          $('perm-who').textContent='/srv/app/run.sh';
          const on=[256,128,64,32,8,4,1];
          [...$('perm-grid').querySelectorAll('input[data-bit]')]
            .forEach(i=>{i.checked=on.includes(+i.dataset.bit)});
          $('perm-mode').value='755';
          $('perm-pre').textContent='rwxr-xr-x';
          return 1})()""")
        time.sleep(0.35)
    elif kind == "modaledit":
        cdp.eval(r"""(()=>{
          $('edit').hidden=false;
          $('edit-path').textContent='/srv/app/run.sh';
          $('edit-text').value='#!/bin/sh\n'
            +'# Portio 1.4.7 起：分片默认 32 KB，单条变速走队列行尾的档位\n'
            +'set -e\n'
            +'cd "$(dirname "$0")"\n'
            +'exec ./portio-app "$@"\n';
          $('edit-meta').textContent='1.4 K · UTF-8 · LF';
          return 1})()""")
        time.sleep(0.35)
    elif kind == "modalmask":
        # 掩码（1.4.7-Alpha2 起按站点分桶）：值先塞进 msk 再走 openMask，摘要与「按哪台记」由 mkSum 自己算，
        # 不手写那两行文案。msk 只改内存、不调 mkSave，所以 close_scene 里换回去就一个字节没动。
        cdp.eval(r"""(()=>{
          window.__shotsMask={local:msk.local,remote:msk.remote};
          msk.local='*.log;*.txt|debug*';
          msk.remote='*.conf|*.bak';
          openMask();
          return 1})()""")
        time.sleep(0.35)
    elif kind == "modaltwinpick":
        # 同机提示满 40 对：候选行必须由 twinOffPickOpen 自己建（行距、22 高芯片抬到 26、首条「最早」都在码里），
        # 所以先往 localStorage 灌 40 对，再拿一个假会话（host + twin.key）把它打开；原值存在 window 上，收尾还回去。
        cdp.eval(r"""(()=>{
          const K='portio.twin.off.v1';
          window.__shotsTwin=localStorage.getItem(K);
          const hosts=['10.0.8.13','10.0.8.14','10.0.2.7','10.0.8.20','172.16.5.9','10.0.8.41',
                       '10.0.8.42','10.0.8.43','10.0.8.44','10.0.8.45'];
          const list=[];
          for(let i=0;i<40;i++){
            const a='10.0.8.'+(100+(i%7)), b=hosts[i%hosts.length];
            const k=twinOffKey(a,b); if(k&&!list.includes(k)) list.push(k);
            else list.push(twinOffKey('10.0.9.'+i,'10.0.7.'+i));
          }
          localStorage.setItem(K, JSON.stringify(list.slice(0,40)));
          twinOffPickOpen({t:{host:'10.0.8.12'}, twin:{key:'10.0.8.13'}});
          return 1})()""")
        time.sleep(0.4)
    elif kind == "modalaliaspick":
        # 别名表满 40 条：同样让 aliasPickOpen 自己建候选行；aliasMap 换进去再换回来（不调 aliasSave，不落盘）。
        cdp.eval(r"""(()=>{
          window.__shotsAlias=aliasMap;
          const m={};
          ['web-01','web-02','web-03','db-01','db-02','cache','jump','qa-smoke',
           'build','proxy','gateway','registry','monitor','backup','staging','prod-edge',
           'ci-runner','log-sink','redis-01','mysql-01','etcd-01','kafka-01','nginx-01',
           'app-01','app-02','app-03','worker-01','worker-02','mail','dns-01','dns-02',
           'vpn','bastion','nas','s3-gw','mq-01','mq-02','scheduler','cron-01','tmp-vm']
            .forEach((n,i)=>{ m[n]='10.0.8.'+(30+i); });
          aliasMap=m;
          aliasPickOpen(['web-01.internal'],'10.0.8.30');
          aliasMap=window.__shotsAlias;
          return 1})()""")
        time.sleep(0.4)
    elif kind == "modalconfirm":
        # 删除确认：走真的 askConfirm（标题 / 正文 / 默认那句「不进回收站」都由它写），
        # 只给一个空回调——拍完 closeConfirm 收掉，不真删任何东西。
        cdp.eval(r"""(()=>{
          askConfirm({title:'删除 build', message:'build（整个目录连内容）'}, ()=>{});
          return 1})()""")
        time.sleep(0.35)
    elif kind == "modalaskfocus":
        # 与 modalask 同一屏，但留一处键盘焦点：值摆好之后 focus 到口令字段（.field input:focus 的
        # 主色边框 + 2px 淡主色外圈就是这个样），拍的时候不 blur——所以这一场走 shot(keep_focus=True)。
        cdp.eval(r"""(()=>{
          $('ask').hidden=false;
          $('ask-who').textContent='deploy@10.0.8.12:22 · 这台机器第一次连';
          $('a-pass').value='demo-pass';
          $('a-key').value='C:\\Users\\you\\.ssh\\id_ed25519';
          $('a-keep').checked=true;
          $('a-pass').focus();
          return 1})()""")
        time.sleep(0.35)
    elif kind == "modalsyncscan":
        # 扫描中：真状态的锁法就是 sySetBusy(true) + 摘要写「扫描中…」，不给假进度条。
        cdp.eval(r"""(()=>{
          $('syncbox').hidden=false;
          $('sy-title').textContent='同步';
          $('sy-who').textContent='10.0.8.12:22 · deploy';
          [...$('sy-dir').children].forEach(b=>b.classList.toggle('on', b.dataset.v==='up'));
          $('sy-dir-hint').textContent='本机 → 远端';
          $('sy-local').value='C:\\Users\\you\\项目';
          $('sy-remote').value='/srv/app';
          $('sy-over').checked=false;
          sySetBusy(true);
          $('sy-sum').textContent='扫描中…';
          $('sy-count').textContent='';
          $('sy-list').textContent='';
          $('sy-watch-state').textContent='未开启';
          return 1})()""")
        time.sleep(0.4)
    time.sleep(0.5)


def png_size(data):
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise SystemExit("截图不是 PNG")
    w, h = struct.unpack(">II", data[16:24])
    return w, h


def load_manifest(path=None):
    """读旧清单；没有或者读不动就当空的（第一次出图本来就没有）。"""
    try:
        with open(path or MANIFEST, encoding="utf-8") as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return None
    return doc if isinstance(doc, dict) else None


def merge_manifest(old, shots, ver, stamp, window, scale, out_dir):
    """把这一轮出的图并进旧清单：同名就地换掉，没见过的追加，别的一条不动。

    返回 (新清单, 换了几条, 旧清单原有条数, 清单里有但盘上没有的文件)。
    合并只会变长或持平；真短了说明 upsert 写坏了，宁可不出清单。
    """
    prev = [dict(row) for row in ((old or {}).get("shots") or [])]
    merged = list(prev)
    index = {row.get("file"): i for i, row in enumerate(prev) if row.get("file")}
    replaced = 0
    for row in shots:
        i = index.get(row["file"])
        if i is None:
            index[row["file"]] = len(merged)
            merged.append(row)
        else:
            merged[i] = row
            replaced += 1
    if len(merged) < len(prev):
        raise ValueError(f"合并后比旧清单少了 {len(prev) - len(merged)} 条")
    # 场景从 SCENES 里撤掉（例如「外观」页整页放得下、滚不动，单独拍出来与 settings 逐字节相同），
    # 它那两张图就不再是交付物：连同清单行一起退掉，免得清单指着盘上没有的文件。
    live = {row["scene"] for row in shots}
    retired = [row["file"] for row in merged
               if row.get("scene") and row["scene"] not in live
               and not os.path.isfile(os.path.join(out_dir, row.get("file") or ""))]
    if retired:
        merged = [row for row in merged if row.get("file") not in retired]
        print("  撤掉已退役场景的清单行：" + "、".join(retired))
    missing = [row["file"] for row in merged
               if row.get("file") and not os.path.isfile(os.path.join(out_dir, row["file"]))]
    doc = {"version": ver, "generated": stamp, "window": list(window), "scale": scale,
           "shots": merged}
    return doc, replaced, len(prev), missing


def close_scene(cdp, kind):
    """拍完把这一场借来的东西还回去：比较弹窗、命令库那份演示库、抽屉别留给下一场。"""
    try:
        if kind == "cmp":
            cdp.eval("(()=>{closeCompare();return 1})()")
        elif kind == "cmds":
            # 换回真的 readLib（演示库只活在内存里），顺手把命令库面板收掉
            cdp.eval("(()=>{if(window.__libOrigRead){readLib=window.__libOrigRead;"
                     "delete window.__libOrigRead;}try{closeQuick()}catch(_){ }return 1})()")
        elif kind == "drawertabs":
            cdp.esc(1)
        elif kind in ("updbar", "updbardl", "updbarready"):
            # 更新条是纯展示状态：拍完把 upd 收回 idle，条自己藏起来，别带到下一场
            cdp.eval("(()=>{const u=window.__portioUpdate;u.state.state='idle';"
                     "u.state.latest='';u.state.asset=null;u.state.downloaded=null;"
                     "u.state.error='';u.state.errFrom='';u.state.barHide='';u.paint();return 1})()")
        elif kind == "modalconfirm":
            # 走 closeConfirm 而不是只 hidden=true：confirmRun 那根回调也得摘干净
            cdp.eval("(()=>{closeConfirm();return 1})()")
        elif kind in ("modalask", "modalname", "modalnew", "modalsync", "modalperm", "modaledit",
                      "modalmask", "modaltwinpick", "modalaliaspick",
                      "modalaskfocus", "modalsyncscan"):
            # 弹窗层：拍完把窗收掉；同步那屏还顺手把计划清回「尚未扫描」，
            # 免得后面哪张图里留着一份假计划（真状态 sy.plan 本来就没动过）。
            # 扫描中那屏要先 sySetBusy(false) 解锁，否则后面所有场都点不动同步。
            hid = {"modalask": "ask", "modalname": "namebox", "modalnew": "namebox",
                   "modalsync": "syncbox", "modalperm": "perm", "modaledit": "edit",
                   "modalmask": "mask", "modaltwinpick": "twinpick",
                   "modalaliaspick": "aliaspick", "modalaskfocus": "ask",
                   "modalsyncscan": "syncbox"}[kind]
            cdp.eval("(()=>{const w=document.getElementById('%s');if(w)w.hidden=true;"
                     "if(('%s'==='syncbox')&&typeof sySetBusy==='function'){sySetBusy(false);}"
                     "if('%s'==='syncbox'){const s=document.getElementById('sy-sum');"
                     "if(s)s.textContent='尚未扫描';const l=document.getElementById('sy-list');"
                     "if(l)l.textContent='';const c=document.getElementById('sy-count');"
                     "if(c)c.textContent='';const a=document.getElementById('sy-apply');"
                     "if(a){a.disabled=true;a.textContent='开始同步'}}"
                     "if('%s'==='mask'&&window.__shotsMask){msk.local=window.__shotsMask.local;"
                     "msk.remote=window.__shotsMask.remote;delete window.__shotsMask;}"
                     "if('%s'==='twinpick'){const K='portio.twin.off.v1';"
                     "if(window.__shotsTwin===null)localStorage.removeItem(K);"
                     "else if(window.__shotsTwin!=null)localStorage.setItem(K,window.__shotsTwin);"
                     "delete window.__shotsTwin;}"
                     "return 1})()" % (hid, hid, hid, hid, hid))
    except Exception:  # noqa: BLE001 - 收尾失败不该把整轮出图带崩
        pass


def main(argv):
    dry = "--dry" in argv
    if dry:
        for name, label, kind in SCENES:
            print(f"{name:9} {label}  →  {kind}")
        return 0
    # --only a,b：只重拍这几场（补一两屏时不必整跑 144 张；清单里别的行一条不动）
    only = set()
    for i, a in enumerate(argv):
        if a == "--only" and i + 1 < len(argv):
            only = {x.strip() for x in argv[i + 1].split(",") if x.strip()}
        elif a.startswith("--only="):
            only = {x.strip() for x in a.split("=", 1)[1].split(",") if x.strip()}
    scenes = [s for s in SCENES if not only or s[0] in only]
    if only and not scenes:
        raise SystemExit(f"--only 里没有一场叫这个名字：{','.join(sorted(only))}")
    # --theme light：只补浅色那一半（暗色清单本来就对得上时，别顺手把暗色也重拍一遍）
    themes = ("light", "dark")
    for i, a in enumerate(argv):
        if a == "--theme" and i + 1 < len(argv):
            themes = tuple(x.strip() for x in argv[i + 1].split(",") if x.strip())
        elif a.startswith("--theme="):
            themes = tuple(x.strip() for x in a.split("=", 1)[1].split(",") if x.strip())
    bad = [t for t in themes if t not in ("light", "dark")]
    if bad:
        raise SystemExit(f"--theme 只认 light / dark：{','.join(bad)}")
    if "--sync" in argv:
        # 只把清单里的字节数跟上盘上的图，不重拍：e2e 自己重拍的图（队列那两张，进度是活的）
        # 由 e2e 在写完时就记账，这里兜底对齐一次（A31 核的就是「清单与盘上逐张对得上」）。
        doc = load_manifest()
        if not doc:
            raise SystemExit("没有清单可同步")
        ver = version()
        doc["version"] = ver
        changed = 0
        missing = []
        for row in doc.get("shots") or []:
            full = os.path.join(OUT, row.get("file") or "")
            if not row.get("file") or not os.path.isfile(full):
                missing.append(row.get("file") or "?")
                continue
            size = os.path.getsize(full)
            if row.get("bytes") != size:
                row["bytes"] = size
                changed += 1
        with open(MANIFEST, "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False, indent=2)
        print(f"清单同步：v{ver} · {len(doc.get('shots') or [])} 张、{changed} 条字节数更新、缺 {len(missing)} 张")
        # 只对齐字节数：`takenAt` 与每张图本身一概不动。这条注释是给下一个想「顺手把版本号盖上」
        # 的人看的——A31 判的是图本身是不是本版拍的，盖版本号只会让门禁绿得毫无意义（DT-1946）。
        return 0
    exe = exe_path()
    if not os.path.isfile(exe):
        raise SystemExit(f"没有待测 exe：{exe}")
    ver = version()
    # 本轮出图的时刻：每条新拍的图都带上它（`takenAt`）。A31 靠这条 + git 拓扑判
    # 「这张图是不是本版拍的」——`--sync` 不写它，所以给清单盖新版本号是骗不过去的（DT-1946）。
    stamp = datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds")
    # 界面指纹：A31 判「图是不是这套界面拍的」只认内容，不认 mtime（git 规范化行尾会把
    # mtime 刷成提交那一刻，刚拍的图会被判成旧的，DT-2215）。同一轮里只算一次。
    ui_stamp = shots_manifest.ui_fingerprint()
    old = load_manifest()
    saved = snapshot()

    env = dict(os.environ)
    env["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = f"--remote-debugging-port={PORT}"

    def boot():
        proc = vdesktop.popen([exe], env=env)
        cdp = Cdp(wait_target(PORT))
        cdp.call("Page.enable")
        cdp.call("Runtime.enable")
        cdp.call("Emulation.setDeviceMetricsOverride",
                 {"width": W, "height": H, "deviceScaleFactor": SCALE, "mobile": False})
        time.sleep(1.3)
        shown = cdp.eval("(document.querySelector('.ver')||{}).textContent||'(没有 .ver)'")
        if str(shown).strip() != ver:
            raise SystemExit(f"界面里的版本串和 ui/index.html 对不上：界面「{shown}」 / 文件「{ver}」")
        # 标签名（机器默认名 / 这一格自己的名字）、分组与标签栏那一条都写在 localStorage 里
        # （不是 appdata 那几个文件，snapshot/restore 管不到）：
        # tabgroup / strip / tabidname 这几张图会真的写进去，收尾必须按原样放回，出图不许改用户的标签记忆。
        tabmem = cdp.eval("(()=>{try{return JSON.stringify({n:localStorage.getItem('portio.tabnames.v1'),"
                          "g:localStorage.getItem('portio.tabgroups.v1'),"
                          "i:localStorage.getItem('portio.tabidnames.v1'),"
                          "s:localStorage.getItem('portio.strip.v1')})}catch(_){return '{}'}})()")
        return proc, cdp, tabmem

    shots = []
    # 拍到二十几张图渲染进程会整个停住（DT-1489）。停住就重启应用、从这一场接着拍，
    # 不再让整轮出图废掉——重启一次约 3 秒，比丢 26 张重来便宜。
    pending = [(t, n, l, k) for t in themes for n, l, k in scenes]
    restarts = 0
    while pending:
        proc = None
        cdp = None
        tabmem = "{}"
        theme_on = None
        try:
            proc, cdp, tabmem = boot()
            while pending:
                theme, name, label, kind = pending[0]
                if theme != theme_on:
                    set_theme(cdp, theme)
                    theme_on = theme
                open_scene(cdp, kind)
                data = cdp.shot(keep_focus=(kind == "modalaskfocus"))
                close_scene(cdp, kind)
                file = f"portio-{theme}-{name}.png"
                with open(os.path.join(OUT, file), "wb") as f:
                    f.write(data)
                w, h = png_size(data)
                shots.append({"file": file, "scene": name, "theme": theme, "label": label,
                              "width": w, "height": h, "bytes": len(data), "takenAt": stamp,
                              "ui": ui_stamp})
                print(f"  {file}  {w}×{h}  {len(data)} B  {label}", flush=True)
                pending.pop(0)
        except CdpDead as exc:
            restarts += 1
            nxt = f"{pending[0][0]}/{pending[0][1]}" if pending else "收尾"
            print(f"  ！{exc} → 重启应用，从 {nxt} 接着拍（第 {restarts} 次重启）", flush=True)
        finally:
            try:
                cdp.eval("(()=>{const m=%s;const set=(k,v)=>v===null?localStorage.removeItem(k)"
                         ":localStorage.setItem(k,v);set('portio.tabnames.v1',m.n);"
                         "set('portio.tabgroups.v1',m.g);set('portio.tabidnames.v1',m.i);"
                         "set('portio.strip.v1',m.s);return 1})()" % (tabmem or "{}"))
            except Exception:  # noqa: BLE001
                pass
            try:
                if proc:
                    proc.terminate()
                    proc.wait(timeout=10)
            except Exception:  # noqa: BLE001
                if proc:
                    proc.kill()
            time.sleep(0.6)
            restore(saved)
        if restarts > 12:
            raise SystemExit("重启了 12 次还没拍完，别硬撑了：先查 DT-1489 那条环境问题")

    stamp = datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds")
    try:
        manifest, replaced, prev_n, missing = merge_manifest(
            old, shots, ver, stamp, (W, H), SCALE, OUT)
    except ValueError as exc:
        raise SystemExit(f"清单没动（旧清单还没被覆盖）：{exc}")
    tmp = MANIFEST + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, MANIFEST)
    print(f"清单：{os.path.relpath(MANIFEST, ROOT)} · v{ver} · {len(manifest['shots'])} 张"
          f"（本轮 {len(shots)} 张、其中 {replaced} 条换新，沿用 {prev_n - replaced} 条）")
    if missing:
        print("  清单里有图不在盘上：" + "、".join(missing) + "（A31 会红，先补拍或从清单里删）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
