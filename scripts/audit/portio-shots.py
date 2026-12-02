"""Portio 界面自查 · 截图（G）。CDP 直接抓帧，不抢前台。"""
from __future__ import annotations

import base64
import json
import os
import subprocess
import time
import urllib.request

from websocket import create_connection

EXE = os.environ.get("PORTIO_EXE") or r"C:\Users\Tyler Zhang\AppData\Local\Portio\portio-app.exe"
PORT = 9727
OUTDIR = r"C:\Users\Tyler Zhang\Doubao\chats\2026-11-17\new-chat\portio\ui\_design\shots"

SEED8 = """(()=>{const now=Date.now();const R=(u,h,p,nm,a)=>({user:u,host:h,port:p,name:nm,auth:'key',last_used:now-a});
sessionStore.records=[R('root','10.0.0.222',22,'测试机 7B18',6e4),R('ubuntu','192.168.1.44',2222,'',36e5),
R('deploy','web-prod-01',22,'线上 Web',72e5),R('admin','db-primary',22,'数据库',12e7),
R('git','gitlab.lan',22,'GitLab',15e8),R('ops','10.0.0.10',22,'PVE',18e9),
R('root','nas.lan',22,'NAS',21e10),R('dev','build-01.lan',22,'构建机',22e10)];renderSessions();return 8})()"""

SEED30 = """(()=>{const now=Date.now();const out=[];
for(let i=1;i<=30;i++){out.push({user:'u'+i,host:'host-'+i+'.lan',port:22,name:'节点 '+String(i).padStart(2,'0'),auth:'key',last_used:now-i*36e5});}
sessionStore.records=out;renderSessions();return out.length})()"""


def main():
    env = dict(os.environ)
    env["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = f"--remote-debugging-port={PORT}"
    proc = subprocess.Popen([EXE], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    page = None
    for _ in range(80):
        try:
            tabs = json.load(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json"))
            c = [t for t in tabs if t["type"] == "page"]
            if c:
                page = c[0]
                break
        except Exception:
            pass
        time.sleep(0.5)
    if not page:
        proc.terminate()
        print("FAIL no page")
        return 2
    ws = create_connection(page["webSocketDebuggerUrl"], timeout=90)
    n = [0]

    def cmd(m, pa=None):
        n[0] += 1
        ws.send(json.dumps({"id": n[0], "method": m, "params": pa or {}}))
        while True:
            r = json.loads(ws.recv())
            if r.get("id") == n[0]:
                return r.get("result", {})

    def ev(e):
        r = cmd("Runtime.evaluate", {"expression": e, "returnByValue": True, "awaitPromise": True})
        return r.get("result", {}).get("value")

    def shot(name):
        r = cmd("Page.captureScreenshot", {"format": "png", "captureBeyondViewport": False})
        data = r.get("data")
        if not data:
            print("SHOT FAIL", name)
            return
        p = os.path.join(OUTDIR, name + ".png")
        with open(p, "wb") as f:
            f.write(base64.b64decode(data))
        print("SHOT", p, os.path.getsize(p))

    os.makedirs(OUTDIR, exist_ok=True)
    try:
        cmd("Runtime.enable")
        cmd("Page.enable")
        time.sleep(3.4)
        ev(SEED8)
        time.sleep(0.4)

        for skin, theme in [("hig", "dark"), ("hig", "light"), ("fluent", "dark"),
                            ("m3", "light"), ("ant", "dark")]:
            ev(f"applySkin('{skin}');applyTheme('{theme}')")
            time.sleep(0.35)
            ev("applyFold(true)")
            time.sleep(0.5)
            shot(f"rc4-{skin}-{theme}-folded")
            ev("applyFold(false)")
            time.sleep(0.5)
            shot(f"rc4-{skin}-{theme}-open")

        # 连接弹层（Esc / 焦点问题现场）
        ev("applySkin('hig');applyTheme('dark');applyFold(false)")
        time.sleep(0.3)
        ev("openConnect()")
        time.sleep(0.5)
        shot("rc4-connect-modal")

        # 30 条密集
        ev("document.querySelectorAll('.modal').forEach(m=>m.classList.remove('open'))")
        ev(SEED30)
        time.sleep(0.5)
        ev("applyFold(false)")
        time.sleep(0.5)
        shot("rc4-hig-dark-30rows-open")
        ev("applyFold(true)")
        time.sleep(0.5)
        shot("rc4-hig-dark-30rows-folded")

        ev("sessionStore.records=[];renderSessions();applyFold(false);")
    finally:
        try:
            ws.close()
        except Exception:
            pass
        proc.terminate()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
