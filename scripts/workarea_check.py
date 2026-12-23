"""工作区减重与内衬同色：在装好的那一份上真开一台会话，量几何、比颜色。

为什么不只靠 `skin_spec_check.py`：那个只读 CSS 注册表与样式文件，说明「规则写对了」，
说明不了「真窗口里量出来是这样」。e2e 里那 8 条同名断言这两周一直被「开完会话后调试通道
不回声」挡在半路（DT-1489 / DT-1505），于是把这 8 条单独拎成一条能独立跑的门禁（窗口三钮那 3 条一并搬进来）：
自己起一台假 SSH、自己拉装机的那份 exe、量完就收。

用法: python scripts\\workarea_check.py        （退出码 0 = 12 条全过）
读数: 顶栏高 / 终端内衬 / 首行字位置 / 内衬底色 vs 终端底色 / 命令栏浮条 / 抽屉两态 / Windows 窗口三钮。
"""

import base64
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

import paramiko  # noqa: E402
import ssh_e2e as _s  # noqa: E402
from ssh_e2e import SshServer, wait_target  # noqa: E402
from ux_smoke import Cdp  # noqa: E402

EXE = os.environ.get("PORTIO_EXE") or os.path.join(os.environ["LOCALAPPDATA"], "Portio", "portio-app.exe")
CDP_PORT = int(os.environ.get("PORTIO_CDP_PORT", "9416"))
SSH_PORT = int(os.environ.get("PORTIO_SSH_PORT", "2235"))
KEY = os.path.join(ROOT, ".tmp", "e2e-host-rsa")

GEO = """(()=>{
  const q=s=>document.querySelector(s), r=e=>e?e.getBoundingClientRect():null;
  const bar=q('.bar'), th=q('.term-holder'), scr=q('.xterm-screen'), cb=q('.cmdbar'), v=q('#views');
  const cs=th?getComputedStyle(th):null;
  const rows=[...document.querySelectorAll('.xterm-rows > div')].filter(d=>d.textContent.trim()).slice(0,1);
  const firstRow=rows[0]?rows[0].getBoundingClientRect():null;
  const vp=q('.xterm-viewport');
  return {
    bar: bar?Math.round(r(bar).height):null,
    barBottom: bar?getComputedStyle(bar).borderBottomWidth:null,
    holder: th?{x:Math.round(r(th).x),y:Math.round(r(th).y),w:Math.round(r(th).width),h:Math.round(r(th).height)}:null,
    holderPad: cs?cs.paddingTop+' '+cs.paddingLeft:null,
    holderBorder: cs?cs.borderTopWidth:null,
    holderMargin: cs?cs.marginTop:null,
    holderBg: cs?cs.backgroundColor:null,
    termBg: vp?getComputedStyle(vp).backgroundColor:null,
    screen: scr?{x:Math.round(r(scr).x),y:Math.round(r(scr).y),w:Math.round(r(scr).width),h:Math.round(r(scr).height)}:null,
    firstRowY: firstRow?Math.round(firstRow.y):null,
    cmdbar: cb?{pos:getComputedStyle(cb).position,h:Math.round(r(cb).height),hidden:cb.hasAttribute('hidden')}:null,
    viewsRight: v?Math.round(r(v).right):null,
    winRight: Math.round(document.documentElement.clientWidth)
  }})()"""

DRAWER = """(()=>{const d=document.getElementById('drawer'),r=d.getBoundingClientRect(),cs=getComputedStyle(d);
  return {open:!d.hasAttribute('hidden'),w:Math.round(r.width),borderLeft:cs.borderLeftWidth,
          shadow:cs.boxShadow!=='none',push:document.body.classList.contains('drawer-push'),
          viewsRight:Math.round(document.getElementById('views').getBoundingClientRect().right),
          winRight:Math.round(document.documentElement.clientWidth)}})()"""

# Windows 标题栏三钮：位置（贴右上角）、顺序（最小化→最大化→关闭）、命中区、字形、
# 以及"关闭钮悬停变红"这条只存在于 :hover 里的规则。:hover 算不出来，就去样式表里查规则本身。
TITLE = """(()=>{
  const q=s=>document.querySelector(s), R=e=>e.getBoundingClientRect(), root=document.documentElement;
  const box=q('.lights'), bar=q('.bar');
  const ids=['#btn-min','#btn-max','#btn-close'], bs=ids.map(q);
  const rects=bs.map(b=>b?R(b):null);
  const svg=q('#btn-max svg.i-win.i-max'), sc=svg?getComputedStyle(svg):null;
  let hot=null, restoreRule=false;
  for(const sh of document.styleSheets){ try{ for(const rr of sh.cssRules){
    const sel=rr.selectorText||'';
    if(sel.indexOf('#btn-close:hover')>=0 && rr.style && rr.style.backgroundColor) hot=rr.style.backgroundColor;
    if(sel.indexOf('.i-restore')>=0 && /display:\\s*block/.test(rr.style.cssText||'')) restoreRule=true;
  } }catch(e){} }
  return {os:root.dataset.os||'', winSt:root.dataset.win||'',
    barH:bar?Math.round(R(bar).height):null,
    winRight:root.clientWidth,
    lights:box?{x:Math.round(R(box).x),w:Math.round(R(box).width),right:Math.round(R(box).right)}:null,
    xs:rects.map(r=>r?Math.round(r.x):null),
    sizes:rects.map(r=>r?Math.round(r.width)+'x'+Math.round(r.height):null),
    mac:bs.map(b=>{const m=b&&b.querySelector('.i-mac');return m?getComputedStyle(m).display:null}),
    win:bs.map(b=>{const m=b&&b.querySelector('.i-win');return m?getComputedStyle(m).display:null}),
    icon:sc?{w:sc.width,h:sc.height,stroke:sc.strokeWidth}:null,
    hot:hot, restoreRule:restoreRule,
    radius:bs[0]?getComputedStyle(bs[0]).borderRadius:null,
    col:bs.map(b=>b?getComputedStyle(b).color:null),
    t2:(getComputedStyle(root).getPropertyValue('--text-2')||'').trim(),
    crisp:svg?getComputedStyle(svg).shapeRendering:null,
    bgs:bs.map(b=>b?getComputedStyle(b).backgroundColor:null)}})()"""


def attempt():
    """跑一遍「起假 SSH + 拉装机 exe + 量」。返回 (读数列表, 诊断)。

    诊断非 None 表示这一遍**根本没量成**（会话没建起来），由 main() 决定要不要重启再量；
    量成了但读数不对，诊断仍是 None——那是真红，不许重试掩盖。
    """
    if not os.path.isfile(EXE):
        return [], f"没有待测 exe：{EXE}"
    res = []

    def check(name, ok, detail=""):
        res.append((name, bool(ok)))
        print(("PASS " if ok else "FAIL ") + name + (f" · {detail}" if detail else ""), flush=True)

    tmp = tempfile.mkdtemp(prefix="wa-")
    root = os.path.join(tmp, "remote")
    os.makedirs(root, exist_ok=True)
    if not os.path.isfile(KEY):
        os.makedirs(os.path.dirname(KEY), exist_ok=True)
        paramiko.RSAKey.generate(2048).write_private_key_file(KEY)
    ck = os.path.join(tmp, "client_ed25519")
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ed25519
    with open(ck, "wb") as f:
        f.write(ed25519.Ed25519PrivateKey.generate().private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.OpenSSH,
            serialization.NoEncryption()))
    _s.PORT = SSH_PORT
    srv = SshServer(KEY, [], paramiko.Ed25519Key(filename=ck), root)

    env = dict(os.environ)
    env["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = f"--remote-debugging-port={CDP_PORT}"
    env["WEBVIEW2_USER_DATA_FOLDER"] = os.path.join(tmp, "webview")
    # 真存档先挪开：这条门禁不该把用户的会话表写坏，也不该被上一轮的残留档干扰
    prof = os.path.join(os.environ["APPDATA"], "io.portio.desktop", "sessions.json")
    bak = prof + ".wabak"
    if os.path.isfile(prof):
        os.replace(prof, bak)
    proc = subprocess.Popen([EXE], env=env)
    try:
        cdp = Cdp(wait_target(CDP_PORT, timeout=40))
        cdp.call("Page.enable")
        cdp.call("Runtime.enable")
        t0 = time.time()
        while time.time() - t0 < 30 and not cdp.eval("!!document.querySelector('#go')"):
            time.sleep(0.5)
        # 先证明假 SSH 真在听：不然「连不上」会被误读成界面问题
        if not _listening(SSH_PORT, 10):
            return res, f"假 SSH 的 {SSH_PORT} 端口没在听（服务器没起来或有旧进程占着）"
        cdp.eval("(connect({host:'127.0.0.1',port:%d,user:'demo'},'',%s,false)"
                 ".then(v=>{window.__cv=v},e=>{window.__ce=String(e)}), 'fired')" % (SSH_PORT, json.dumps(ck)))
        n = 0
        for _ in range(25):
            time.sleep(1)
            n = cdp.eval("(typeof S!=='undefined')?[...S.values()].filter(s=>s.id&&s.state!=='closed').length:-1")
            if n:
                break
        if not n:
            # 取证：承诺是还挂着还是被拒了、假 SSH 那头到底有没有收到人连
            st = cdp.eval("({v:window.__cv,e:window.__ce})")
            ev = len(srv.events)
            tail = str(srv.events[-1][1:]) if ev else "应用一次都没连上来（握手都没发生）"
            return res, f"会话没建起来：{st}；假 SSH 收到 {ev} 条事件，末条 {tail}"

        # 打一行字：空终端证明不了「内衬与终端同色」这件事（两边都是没内容的黑）
        pt = cdp.rect(".view")
        if pt:
            for kind in ("mousePressed", "mouseReleased"):
                cdp.call("Input.dispatchMouseEvent", {"type": kind, "x": pt[0], "y": pt[1],
                                                      "button": "left", "clickCount": 1})
            time.sleep(2.0)
            for cmd in ("echo hi", "uname -a"):
                cdp.call("Input.insertText", {"text": cmd})
                time.sleep(0.3)
                for kind in ("rawKeyDown", "char", "keyUp"):
                    cdp.call("Input.dispatchKeyEvent", {"type": kind, "key": "Enter", "code": "Enter",
                                                        "text": "\r", "unmodifiedText": "\r",
                                                        "windowsVirtualKeyCode": 13,
                                                        "nativeVirtualKeyCode": 13})
                time.sleep(1.0)
            time.sleep(0.6)

        g0 = cdp.eval(GEO) or {}
        bar = g0.get("bar")
        check("顶栏 44：常驻那一条不再吃掉一行字的高度", bar == 44, f"bar={bar}")
        check("顶栏不画下边线：分区靠底色差，不靠一条横线",
              str(g0.get("barBottom")) in ("0px", "0"), f"borderBottom={g0.get('barBottom')}")
        check("终端不是卡片：无边框、无外边距、内衬 6/10",
              str(g0.get("holderBorder")) in ("0px", "0") and str(g0.get("holderMargin")) in ("0px", "0")
              and g0.get("holderPad") == "6px 10px",
              f"border={g0.get('holderBorder')} margin={g0.get('holderMargin')} pad={g0.get('holderPad')}")
        check("首行字贴着内衬：y = 顶栏 + 6", g0.get("firstRowY") == (bar or 0) + 6,
              f"firstRowY={g0.get('firstRowY')} bar={bar}")
        check("内衬底色 = 终端背景色：终端占满整块，四周没有一圈白边",
              g0.get("holderBg") == g0.get("termBg") and g0.get("holderBg"),
              f"holder={g0.get('holderBg')} term={g0.get('termBg')}")

        # 命令栏：浮条 + 展开不挤终端
        cb0 = g0.get("cmdbar") or {}
        holder0 = (g0.get("holder") or {}).get("h")
        cdp.eval("toggleCmdbar(); 'ok'")
        time.sleep(1.0)
        g1 = cdp.eval(GEO) or {}
        cb1 = g1.get("cmdbar") or {}
        holder1 = (g1.get("holder") or {}).get("h")
        check("命令栏是浮条：absolute、展开 36 且终端高度不变",
              cb0.get("pos") == "absolute" and cb0.get("h") == 0 and cb1.get("h") == 36 and holder0 == holder1,
              f"pos={cb0.get('pos')} 收起 h={cb0.get('h')} 展开 h={cb1.get('h')} holder {holder0}→{holder1}")
        cdp.eval("toggleCmdbar(); 'ok'")
        time.sleep(0.6)

        # 抽屉两态
        cdp.eval("(()=>{const s=readSettings();s.drawerMode='overlay';saveSettings(s);applySettings(s);"
                 "openFiles();return 'ok'})()")
        time.sleep(1.5)
        d0 = cdp.eval(DRAWER) or {}
        check("抽屉浮层：宽 320、无左边线、有阴影、不让终端让位",
              d0.get("open") and d0.get("w") == 320 and str(d0.get("borderLeft")) in ("0px", "0")
              and d0.get("shadow") and d0.get("viewsRight") == d0.get("winRight"),
              str({k: d0.get(k) for k in ("w", "borderLeft", "shadow", "viewsRight", "winRight")}))

        cdp.eval("(()=>{const s=readSettings();s.drawerMode='push';saveSettings(s);applySettings(s);return 'ok'})()")
        time.sleep(1.4)
        d1 = cdp.eval(DRAWER) or {}
        check("挤开态：终端让出 320、抽屉不再描边也不投影",
              d1.get("push") and d1.get("viewsRight") == (d1.get("winRight") or 0) - 320 and not d1.get("shadow"),
              str({k: d1.get(k) for k in ("push", "viewsRight", "winRight", "shadow")}))

        cdp.eval("(()=>{const s=readSettings();s.drawerMode='overlay';saveSettings(s);applySettings(s);"
                 "closeFiles();return 'ok'})()")
        time.sleep(1.2)
        g2 = cdp.eval(GEO) or {}
        check("关抽屉立刻回满宽",
              g2.get("viewsRight") == g2.get("winRight"),
              f"viewsRight={g2.get('viewsRight')} winRight={g2.get('winRight')}")

        # 窗口三钮：Windows 平台口径
        t = cdp.eval(TITLE) or {}
        xs, sizes, win = t.get("xs") or [], t.get("sizes") or [], t.get("win") or []
        lt = t.get("lights") or {}
        ordered = len(xs) == 3 and None not in xs and xs[0] < xs[1] < xs[2]
        check("三钮按 Windows 摆在右上角：平台认成 windows、整组右边缘贴窗口边、左起 最小化→最大化→关闭",
              t.get("os") == "windows" and lt.get("right") == t.get("winRight") and ordered
              and t.get("barH") == 44,
              f"os={t.get('os')} lights.right={lt.get('right')} winRight={t.get('winRight')} xs={xs}")
        check("命中区与字形：46×44 方钮、10×10 / 1px 细线 SVG、macOS 圆点已隐藏、最大化与还原两套字形都在",
              sizes == ["46x44"] * 3 and (t.get("icon") or {}).get("w") == "10px"
              and (t.get("icon") or {}).get("h") == "10px" and (t.get("icon") or {}).get("stroke") == "1px"
              and set(t.get("mac") or []) == {"none"} and set(win) <= {"block"} and t.get("restoreRule")
              and str(t.get("radius")) in ("0px", "0")
              # 底色必须透明：macOS 支那三颗点用的是 id 选择器里的黄绿红，漏盖就露出三块大色块（本轮真踩过）
              and set(t.get("bgs") or []) == {"rgba(0, 0, 0, 0)"},
              f"sizes={sizes} icon={t.get('icon')} bg={t.get('bgs')} mac={t.get('mac')} win={win} "
              f"restoreRule={t.get('restoreRule')} radius={t.get('radius')}")
        check("关闭钮悬停整块变红（#c42b1c），不是自绘圆点那样的浅色块",
              str(t.get("hot") or "").replace(" ", "") == "rgb(196,43,28)", f"hover bg={t.get('hot')}")
        # 常态"不要按钮样子"：底=标题栏色（上面那条已断言透明），字形用顶栏次要色 --text-2，
        # 不再用 --text 抢在其它栏图标前面；细线关抗锯齿，200% 缩放下才不糊成灰带。
        def _rgb(v):
            """把 `rgba(255,255,255,.62)`（CSS 令牌原值）和算后的 `rgba(255, 255, 255, 0.62)` 归一。"""
            import re as _re
            v = str(v or "").replace(" ", "")
            return _re.sub(r",\.(\d)", r",0.\1", v)

        t2 = _rgb(t.get("t2"))
        cols = [_rgb(c) for c in (t.get("col") or [])]
        check("常态不抢眼：三钮字形等于 --text-2（与顶栏其它图标同级）、细线 crispEdges 不开抗锯齿",
              len(cols) == 3 and t2 and set(cols) == {t2}
              and t.get("crisp") == "crispedges",
              f"t2={t2} col={cols} shapeRendering={t.get('crisp')}")
    finally:
        try:
            proc.terminate()
            proc.wait(timeout=8)
        except Exception:  # noqa: BLE001
            try:
                proc.kill()
            except Exception:  # noqa: BLE001
                pass
        try:
            srv.close()
        except Exception:  # noqa: BLE001
            pass
        if os.path.isfile(bak):
            time.sleep(1)
            try:
                os.replace(bak, prof)
            except OSError:
                pass
        # 本轮自建的东西自己收：profile、临时 key、假盘 root 全在 tmp 里，走不可逆删
        time.sleep(0.5)
        shutil.rmtree(tmp, ignore_errors=True)

    ok = sum(1 for _, v in res if v)
    if not res:
        return res, "一条读数都没拿到"
    return res, None


def _listening(port, timeout):
    """等 port 真能连上（假 SSH 起在子线程里，立刻连可能抢在 listen 之前）。"""
    end = time.time() + timeout
    while time.time() < end:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                return True
        except OSError:
            time.sleep(0.3)
    return False


def main(attempts=2):
    """量成一次就算数；「会话根本没建起来」这种启动期的偶发，重启进程再量一遍（最多两遍）。

    重试只针对**没量到**，不针对量错：读数不对照样红，且第二遍会在成绩里写明是第二遍。
    """
    for i in range(1, attempts + 1):
        res, diag = attempt()
        if diag is None:
            ok = sum(1 for _, v in res if v)
            print(f"工作区减重与内衬同色 {ok}/{len(res)} 条" + (f"（第 {i} 遍）" if i > 1 else ""))
            return 0 if ok == len(res) and len(res) >= 13 else 1
        print(f"第 {i} 遍没量成：{diag}"
              + ("；重启一遍再量" if i < attempts else ""), flush=True)
        if i < attempts:
            time.sleep(2)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
