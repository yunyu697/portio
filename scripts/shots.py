#!/usr/bin/env python3
"""发布截图：五场景 × 深浅两套，出图时顺手把版本号与每张的字节数记进清单。

这套图不是"摆设"：`docs/shots/manifest.json` 是 press-kit 与 A31 的唯一真值来源。
上一版脚本随 2026-12-05 的前端重写一起删掉了（`2d53fa2`），但清单还停在 1.2.4-RC4，
A31 每轮只能报未验——图不会说话，谁也没发现。这一版按新界面重写，五场景取的都是
用户真会看到的画面：门厅、新建连接、设置、已知主机、会话面板；深浅两套各一张。

出图走真安装版的 WebView2 调试口（跟 `ux_smoke.py` 同一条路），不截图壁纸、不模拟 DOM。
跑前把 `theme.txt` / `sessions.json` / `known_hosts` 按字节存下，跑完收进程再原样收回：
切主题会写用户偏好，不能让「出图」顺手改掉我的界面。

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

import websocket

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "docs", "shots")
MANIFEST = os.path.join(OUT, "manifest.json")
EXE = os.environ.get("PORTIO_EXE") or os.path.join(os.environ["LOCALAPPDATA"], "Portio", "portio-app.exe")
PORT = 9413
W, H, SCALE = 1180, 690, 2
APPDATA = os.path.join(os.environ["APPDATA"], "io.portio.desktop")
KEEP = ("theme.txt", "sessions.json", "known_hosts")

SCENES = [
    ("main", "门厅：地址栏 + 最近连接", "recent"),
    ("form", "新建连接：名称 / 地址 / 端口 / 用户 / 口令或私钥 / 跳板机", "form"),
    ("menu", "更多菜单：会话、新建、设置、已知主机与三种导入来源", "menu"),
    ("hosts", "已知主机：known_hosts 路径与空态", "hosts"),
    ("settings", "设置：主题、界面字号、密度、强调色、终端", "settings"),
    ("palette", "会话面板：已打开 / 已保存", "palette"),
]


class Cdp:
    def __init__(self, ws_url):
        self.ws = websocket.create_connection(ws_url, timeout=20)
        self.n = 0

    def call(self, method, params=None):
        self.n += 1
        self.ws.send(json.dumps({"id": self.n, "method": method, "params": params or {}}))
        while True:
            msg = json.loads(self.ws.recv())
            if msg.get("id") == self.n:
                if "error" in msg:
                    raise RuntimeError(msg["error"])
                return msg.get("result", {})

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

    def shot(self):
        # 点完就截会把焦点框、hover 底色一起拍进去：那是鼠标留下的痕迹，不是界面该有的样子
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
    for name in KEEP:
        path = os.path.join(APPDATA, name)
        if os.path.isfile(path):
            saved[name] = open(path, "rb").read()
    return saved


def restore(saved):
    for name, data in saved.items():
        with open(os.path.join(APPDATA, name), "wb") as f:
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
        cdp.click("#btn-new-inline")
    elif kind == "menu":
        cdp.click("#btn-more")
    elif kind == "settings":
        cdp.click("#btn-more")
        time.sleep(0.15)
        cdp.eval("document.querySelector('#menu [data-act=settings]').click()")
    elif kind == "hosts":
        cdp.click("#btn-more")
        time.sleep(0.15)
        cdp.eval("document.querySelector('#menu [data-act=hosts]').click()")
    elif kind == "palette":
        cdp.click("#btn-sessions")
    time.sleep(0.5)


def png_size(data):
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise SystemExit("截图不是 PNG")
    w, h = struct.unpack(">II", data[16:24])
    return w, h


def main(argv):
    dry = "--dry" in argv
    if dry:
        for name, label, kind in SCENES:
            print(f"{name:9} {label}  →  {kind}")
        return 0
    if not os.path.isfile(EXE):
        raise SystemExit(f"没有待测 exe：{EXE}")
    ver = version()
    saved = snapshot()

    env = dict(os.environ)
    env["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = f"--remote-debugging-port={PORT}"
    proc = subprocess.Popen([EXE], env=env)
    shots = []
    try:
        cdp = Cdp(wait_target(PORT))
        cdp.call("Page.enable")
        cdp.call("Runtime.enable")
        cdp.call("Emulation.setDeviceMetricsOverride",
                 {"width": W, "height": H, "deviceScaleFactor": SCALE, "mobile": False})
        time.sleep(1.3)
        shown = cdp.eval("(document.querySelector('.ver')||{}).textContent||'(没有 .ver)'")
        if str(shown).strip() != ver:
            raise SystemExit(f"界面里的版本串和 ui/index.html 对不上：界面「{shown}」 / 文件「{ver}」")

        for theme in ("light", "dark"):
            set_theme(cdp, theme)
            for name, label, kind in SCENES:
                open_scene(cdp, kind)
                data = cdp.shot()
                file = f"portio-{theme}-{name}.png"
                with open(os.path.join(OUT, file), "wb") as f:
                    f.write(data)
                w, h = png_size(data)
                shots.append({"file": file, "scene": name, "theme": theme, "label": label,
                              "width": w, "height": h, "bytes": len(data)})
                print(f"  {file}  {w}×{h}  {len(data)} B  {label}")
    finally:
        try:
            proc.terminate()
            proc.wait(timeout=10)
        except Exception:
            proc.kill()
        time.sleep(0.6)
        restore(saved)

    stamp = datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds")
    manifest = {"version": ver, "generated": stamp, "window": [W, H], "scale": SCALE, "shots": shots}
    with open(MANIFEST, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print(f"清单：{os.path.relpath(MANIFEST, ROOT)} · v{ver} · {len(shots)} 张")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
