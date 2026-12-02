"""Portio 界面自查 · 焦点陷阱与主界面 Tab 顺序（CDP 真实按键）。"""
from __future__ import annotations

import json
import os
import subprocess
import time
import urllib.request

from websocket import create_connection

EXE = os.environ.get("PORTIO_EXE") or r"C:\Users\Tyler Zhang\AppData\Local\Portio\portio-app.exe"
PORT = 9703
OUT = r"C:\Users\Tyler Zhang\Doubao\chats\2026-11-17\new-chat\portio\ui\_design\audit-focus2.json"

SEED8 = """(()=>{const now=Date.now();const R=(u,h,p,n,a)=>({user:u,host:h,port:p,name:n,auth:'key',last_used:now-a});
sessionStore.records=[
R('root','10.0.0.222',22,'测试机 7B18',6e4),R('ubuntu','192.168.1.44',2222,'',36e5),
R('deploy','web-prod-01',22,'线上 Web',72e5),R('deploy','web-prod-02',22,'线上 Web 备',9e6),
R('admin','db-primary.internal.corp',22,'数据库主库-华东',12e7),
R('git','gitlab.lan',22,'GitLab',15e8),R('ops','10.0.0.10',22,'PVE 宿主机',18e9),
R('root','nas.lan',22,'NAS',21e10)];
renderSessions();return sessionStore.records.length})()"""

DESC = """(()=>{const a=document.activeElement;if(!a)return null;
const r=a.getBoundingClientRect();
return {n:(a.id||a.getAttribute('aria-label')||(a.innerText||'').trim().slice(0,20)||a.tagName),
 l:Math.round(r.left),t:Math.round(r.top),w:Math.round(r.width),
 inModal:!!a.closest('.modal')};})()"""


def main():
    env = dict(os.environ)
    env["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = f"--remote-debugging-port={PORT}"
    p = subprocess.Popen([EXE], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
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
        p.terminate()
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
        r = cmd("Runtime.evaluate", {"expression": e, "returnByValue": True})
        if "exceptionDetails" in r:
            d = r["exceptionDetails"]
            return {"ERR": str((d.get("exception") or {}).get("description") or d.get("text"))[:260]}
        return r.get("result", {}).get("value")

    def tab():
        for t in ("rawKeyDown", "keyUp"):
            cmd("Input.dispatchKeyEvent", {"type": t, "key": "Tab", "code": "Tab",
                                           "windowsVirtualKeyCode": 9, "nativeVirtualKeyCode": 9})
        time.sleep(0.06)

    res = {}
    try:
        cmd("Runtime.enable")
        time.sleep(3.0)
        ev(SEED8)
        ev("applySkin('hig'); applyTheme('dark'); setFoldUI(false)")
        time.sleep(0.5)

        def walk(label, cycles):
            seq = []
            for _ in range(cycles):
                tab()
                seq.append(ev(DESC))
            res[label] = seq
            return seq

        # 主界面：从 body 起
        ev("document.activeElement && document.activeElement.blur()")
        time.sleep(0.2)
        walk("main", 12)
        # settings 焦点陷阱
        ev("document.getElementById('btn-settings-top').click()")
        time.sleep(0.7)
        res["settings_first"] = ev(DESC)
        walk("settings_tabs", 10)
        ev("document.getElementById('btn-set-close').click()")
        time.sleep(0.5)
        # connect 焦点陷阱
        ev("openConnect()")
        time.sleep(0.7)
        res["connect_first"] = ev(DESC)
        walk("connect_tabs", 10)
        res["connect_escape_hint"] = ev("(()=>{const m=document.getElementById('connect-modal');return {role:m.getAttribute('role'),ariaModal:m.getAttribute('aria-modal')}})()")
        ev("document.getElementById('btn-cancel').click()")
        time.sleep(0.5)
        # 其他弹层的 aria 完整性
        res["aria"] = ev("""(()=>{const ids=['connect-modal','group-modal','chmod-modal','sync-modal','rule-modal','forward-modal','settings-modal','update-modal','dirpick-modal','keys-modal'];
const out={};for(const id of ids){const m=document.getElementById(id);if(!m){out[id]='missing';continue;}
out[id]={role:m.getAttribute('role'),ariaModal:m.getAttribute('aria-modal'),
 hasEscListener:null};}
return out;})()""")
    finally:
        ws.close()
        time.sleep(0.2)
        p.terminate()

    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    for k in ("main", "settings_tabs", "connect_tabs"):
        seq = res.get(k) or []
        print(f"## {k}")
        for i, s in enumerate(seq):
            if isinstance(s, dict):
                print(f"  {i+1:2d} {s.get('n','')[:26]:26s} ({s.get('l')},{s.get('t')}) {s.get('w')} modal={s.get('inModal')}")
    print("settings_first", json.dumps(res.get("settings_first"), ensure_ascii=False))
    print("connect_first", json.dumps(res.get("connect_first"), ensure_ascii=False))
    print("connect_attr", json.dumps(res.get("connect_escape_hint"), ensure_ascii=False))
    print("aria", json.dumps(res.get("aria"), ensure_ascii=False))
    print("->", OUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
