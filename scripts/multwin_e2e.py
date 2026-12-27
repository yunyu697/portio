"""多窗口真链路（批 4b / T7 + T17）：一进程两扇窗，关一扇只收它自己那批。

验的四件事（每件都能单独红）：
  A 主窗连上真 SSH 服务端，起一条会话
  B 从主窗把这一台「在新窗口打开」→ 新窗真起来、真报 w1、真连上第二条会话，
    且两扇窗的标签栏落盘各一套命名空间（`portio.strip.v1` vs `portio.strip.v1::w1`）
  C 关掉新窗：后端按窗口 label 回收它那条会话（日志留读数），主窗那条照旧活着、照旧能发输入
  D 收尾：主窗标签栏没被关窗连带删掉，产品数据按跑前字节收回

口径：窗口身份不认 title（两扇都叫 Portio），认界面自报的 `window.__portioWin`；
两扇窗的 DOM / localStorage 分别读（multwin.attach）。退出码 0 = 全过。
"""

import os
import shutil
import sys
import tempfile
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

import paramiko  # noqa: E402

import multwin  # noqa: E402
import ssh_e2e as S  # noqa: E402
from shots_manifest import sync_manifest_bytes  # noqa: E402
from ux_smoke import EXE  # noqa: E402

PORT = 2233
CDP_PORT = 9421
UID = "demo"
PW = "demo123"
SHOTS = os.path.join(ROOT, "docs", "shots")
LOG = os.path.join(os.environ["LOCALAPPDATA"], "io.portio.desktop", "logs", "portio.log")


def free_port(port):
    import socket

    s = socket.socket()
    try:
        s.bind(("127.0.0.1", port))
        return True
    except OSError:
        return False
    finally:
        s.close()


def log_tail(n=400):
    try:
        with open(LOG, "r", encoding="utf-8", errors="replace") as f:
            return "".join(f.readlines()[-n:])
    except Exception:
        return ""


def main():
    if not os.path.isfile(EXE):
        raise SystemExit(f"没有待测 exe：{EXE}")
    for port in (PORT, CDP_PORT):
        if not free_port(port):
            raise SystemExit(f"{port} 被占用了，先放掉再跑")

    # 端口写死在两个模块里：先在 import 出来的模块上改掉，SshServer / App 才连到本轮这两个口
    S.PORT = PORT
    S.CDP_PORT = CDP_PORT
    S.register_test_ports(PORT)

    tmp = tempfile.mkdtemp(prefix="portio-multwin-")
    key = os.path.join(ROOT, ".tmp", "e2e-host-rsa")
    if not os.path.isfile(key):
        os.makedirs(os.path.dirname(key), exist_ok=True)
        paramiko.RSAKey.generate(2048).write_private_key_file(key)

    keep = S.saved_bytes()
    checks = []
    events = []
    server = None
    app = None
    w2 = None

    def check(name, ok, detail=""):
        checks.append((name, bool(ok), detail))
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}  {detail}")

    def type_line(win, text):
        """在这扇窗的终端里真敲一行并回车——先点终端把焦点落到那栏，再走 xterm 自己的输入框。"""
        box = win.eval(
            "(()=>{const el=document.querySelector('#term')||document.querySelector('.xterm');"
            "if(!el)return null;const r=el.getBoundingClientRect();"
            "return [r.x+r.width/2, r.y+Math.min(r.height/2, 120)];})()"
        )
        if not box:
            raise RuntimeError(f"{win.label()} 找不到终端区域")
        win.cdp.call("Input.dispatchMouseEvent",
                     {"type": "mousePressed", "x": box[0], "y": box[1], "button": "left", "clickCount": 1})
        win.cdp.call("Input.dispatchMouseEvent",
                     {"type": "mouseReleased", "x": box[0], "y": box[1], "button": "left", "clickCount": 1})
        win.cdp.call("Input.insertText", {"text": text})
        win.cdp.call("Input.dispatchKeyEvent", {
            "type": "keyDown", "key": "Enter", "code": "Enter",
            "windowsVirtualKeyCode": 13, "nativeVirtualKeyCode": 13, "text": "\r",
        })
        win.cdp.call("Input.dispatchKeyEvent", {
            "type": "keyUp", "key": "Enter", "code": "Enter",
            "windowsVirtualKeyCode": 13, "nativeVirtualKeyCode": 13,
        })

    def term_text(win):
        return win.eval("(document.querySelector('.xterm-rows')||{}).innerText || ''")

    def shot(win, name):
        try:
            os.makedirs(SHOTS, exist_ok=True)
            data = win.shot()
            with open(os.path.join(SHOTS, name), "wb") as f:
                f.write(data)
            # 图换过就当场把当前 ui/ 指纹烙进清单——不然 A31 只能判「没真重拍」
            sync_manifest_bytes(name, len(data))
        except Exception as e:
            print(f"  （截图 {name} 失败：{type(e).__name__}: {e}）")

    try:
        print("A 主窗连上真服务端")
        server = S.SshServer(key, events, sftp_root=tmp)
        app = S.App()
        main_win = multwin.attach(CDP_PORT, "main")
        mark = len(events)
        app.cdp.eval(
            "(async()=>{await connect({name:'mw',user:'demo',host:'127.0.0.1',port:%d},'demo123');})()"
            % PORT
        )
        S.wait_for(lambda: S.sessions_open(app.cdp) >= 1, 25, "A 主窗会话建立")
        ev = [e for e in events[mark:] if len(e) > 1]
        check("A 服务端收到认证 + shell", any(e[1] == "shell" for e in ev), str(ev[:4]))
        check("A 主窗一条会话", S.sessions_open(app.cdp) == 1, f"{S.sessions_open(app.cdp)} 条")

        # 上一轮跑完会把 ::w1 那套键留在同一份 localStorage 里（同 profile 同源），
        # 新窗起来会照着它复原出格子，格数断言就不是 1 了。开窗前先把这个命名空间清干净。
        main_win.eval(
            "(()=>{const ks=[];for(let i=0;i<localStorage.length;i++){const k=localStorage.key(i);"
            "if(k&&k.indexOf('::w1')>=0)ks.push(k);}ks.forEach(k=>localStorage.removeItem(k));return ks;})()"
        )
        print("B 从标签右键菜单开新窗")
        # 「在新窗口打开」靠后端凭据静默重连；这里先把口令记进凭据库（等价于连接时勾了记住口令）
        app.cdp.eval(
            "window.__TAURI__.core.invoke('cred_set',{key:'demo@127.0.0.1:%d',password:'demo123'})" % PORT
        )
        # 一定要挑「正连着的」那格：本机真实数据里栏上还有一堆「上次开着」的格子，
        # 它们走的是另一套菜单（连回这台 / 从标签栏拿掉），右键它们测不到这里的入口。
        app.cdp.eval(
            "(()=>{const el=document.querySelector('#tabs .tab[data-sid]');if(!el)return false;"
            "const r=el.getBoundingClientRect();"
            "el.dispatchEvent(new MouseEvent('contextmenu',{bubbles:true,clientX:r.x+6,clientY:r.y+6,button:2}));"
            "return true;})()"
        )
        S.wait_for(lambda: app.cdp.eval("!document.querySelector('#tabmenu').hidden"), 6, "标签右键菜单")
        check("B 菜单里有「在新窗口打开」",
              app.cdp.eval("!!document.querySelector('#tabmenu button[data-k=\"newwin\"]')") is True, "")
        mark = len(events)
        app.cdp.click("#tabmenu button[data-k=\"newwin\"]")
        w2 = multwin.attach(CDP_PORT, "w1", timeout=40)
        check("B 新窗自报 w1", w2.label() == "w1", f"{w2.label()!r}")
        S.wait_for(lambda: S.sessions_open(w2.cdp) >= 1, 40, "B 新窗会话建立")
        check("B 新窗自己连上第二条会话", S.sessions_open(w2.cdp) == 1, f"{S.sessions_open(w2.cdp)} 条")
        ev = [e for e in events[mark:] if len(e) > 1]
        check("B 服务端收到第二条 shell", any(e[1] == "shell" for e in ev), str(ev[:4]))
        check("B 两扇窗是两条调试 target", not multwin.same_window(main_win, w2), f"{main_win.id[:8]} / {w2.id[:8]}")

        mk = main_win.keys()
        wk = w2.keys()
        # localStorage 本身是一份（同 profile 同源），「不共享」靠的是键的命名空间：
        # 主窗那份必须还在，新窗那份必须是 ::w1 后缀，两把键互不覆盖。
        check("B 主窗标签栏键还在", "portio.strip.v1" in mk, "")
        check("B 新窗写的是自己的命名空间", "portio.strip.v1::w1" in wk, str([k for k in wk if "strip" in k]))
        main_before = main_win.eval("localStorage.getItem('portio.strip.v1') || ''")
        main_n0 = main_win.eval("(stripAll().list||[]).length")
        check("B 两窗各自一格标签",
              w2.eval("(stripAll().list||[]).length") == 1
              and main_win.eval("(stripAll().list||[]).length") == main_n0,
              f"主窗 {main_n0} 格（本机真实那份）/ 新窗 {w2.eval('(stripAll().list||[]).length')} 格")
        # 取证前在主窗真敲一行：截图里能看见这扇窗有自己的会话在跑。
        # 新窗那边只靠它自己连出来的 shell（横幅 + 提示符），把它列为断言：
        # 两窗的终端都有内容，且内容不是同一份。
        type_line(main_win, "echo MW-MAIN")
        S.wait_for(lambda: "MW-MAIN" in term_text(main_win), 15, "主窗回显")
        S.wait_for(lambda: "$" in term_text(w2), 15, "新窗提示符")
        check("B 两窗终端各是各的会话",
              "MW-MAIN" not in term_text(w2) and "E2E-SHELL-OK" in term_text(w2),
              f"主窗 {term_text(main_win).strip()[-20:]!r} / 新窗 {term_text(w2).strip()[-20:]!r}")
        shot(main_win, "portio-light-multwin-main.png")
        shot(w2, "portio-light-multwin-second.png")
        # 真隔离的证据：在新窗里把格子删掉，主窗那份落盘字节一个不许变
        w2.eval("stripDrop((stripAll().list[0]||{}).id || '')")
        check("B 新窗删格不动主窗",
              w2.eval("(stripAll().list||[]).length") == 0
              and main_win.eval("localStorage.getItem('portio.strip.v1') || ''") == main_before,
              f"新窗剩 {w2.eval('(stripAll().list||[]).length')} 格")

        print("C 关掉新窗")
        # 走产品自己的关窗路径（自绘标题栏那个叉调的就是 window_control），不是掐调试口
        # 关窗那条 eval 的回执会跟着窗口一起没掉，这里只求「指令发出去」，不追回执
        try:
            w2.eval("call('window_control',{action:'close'})")
        except Exception:
            pass
        w2.drop()
        w2 = None
        S.wait_for(lambda: "收掉 1 条会话" in log_tail(80), 30, "C 后端回收新窗会话")
        check("C 后端日志记下按窗回收", "收掉 1 条会话" in log_tail(80), "")
        check("C 主窗仍可读", main_win.eval("1+1") == 2, "")
        check("C 主窗那条会话还在", S.sessions_open(main_win.cdp) == 1, f"{S.sessions_open(main_win.cdp)} 条")
        ok_in = main_win.eval(
            "(async()=>{const s=[...S.values()][0];try{await call('ssh_input',{id:s.id,data:'echo mw\\r'});"
            "return s.state!=='closed';}catch(e){return String(e);}})()"
        )
        check("C 主窗还能往会话发输入", ok_in is True, f"{ok_in!r}")
        check("D 主窗标签栏没被关窗连带删掉",
              main_win.eval("(stripAll().list||[]).length") == main_n0, "")

        app.close()
        app = None
    except Exception as exc:
        check("整条链路跑完", False, f"{type(exc).__name__}: {exc}")
        traceback.print_exc()
    finally:
        if w2 is not None:
            w2.drop()
        if app:
            app.close()
        if server:
            server.close()
        S.restore_bytes(keep)
        # 本轮临时目录：远端家目录、本机临时件都在里面，跑完即删（不进回收站）
        shutil.rmtree(tmp, ignore_errors=True)

    ok = sum(1 for _n, o, _d in checks if o)
    print("-" * 72)
    print(f"{ok}/{len(checks)} 通过")
    if ok != len(checks):
        for name, o, detail in checks:
            if not o:
                print(f"  FAIL {name}  {detail}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
