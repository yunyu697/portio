"""Portio 界面自查 · 快捷键与菜单键盘路径（F2）。

probe 覆盖：折叠态、文件面板宽、弹层、菜单、toast、标签数、活动元素。
逐个发真实按键，按前后差异判定是否真的生效。
"""
from __future__ import annotations

import json
import os
import subprocess
import time
import urllib.request

from websocket import create_connection

EXE = os.environ.get("PORTIO_EXE") or r"C:\Users\Tyler Zhang\AppData\Local\Portio\portio-app.exe"
PORT = 9725
OUT = r"C:\Users\Tyler Zhang\Doubao\chats\2026-11-17\new-chat\portio\ui\_design\audit-keys2.json"

SEED8 = """(()=>{const now=Date.now();const R=(u,h,p,nm,a)=>({user:u,host:h,port:p,name:nm,auth:'key',last_used:now-a});
sessionStore.records=[R('root','10.0.0.222',22,'测试机 7B18',6e4),R('ubuntu','192.168.1.44',2222,'',36e5),
R('deploy','web-prod-01',22,'线上 Web',72e5),R('admin','db-primary',22,'数据库',12e7),
R('git','gitlab.lan',22,'GitLab',15e8),R('ops','10.0.0.10',22,'PVE',18e9),
R('root','nas.lan',22,'NAS',21e10),R('dev','build-01.lan',22,'构建机',22e10)];renderSessions();return 8})()"""

PROBE = """(()=>{const m=document.querySelector('.main');
const toastEl=document.querySelector('.toast,#toast,.toast-wrap');
const filesW=parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--files-w'))||0;
return {cls:m.className, pinned:m.dataset.sessPinned,
 filesW:Math.round(filesW),
 filesCls:(document.querySelector('.pane.files')||{}).className||null,
 open:[...document.querySelectorAll('.modal')].filter(x=>x.classList.contains('open')).map(x=>x.id),
 menus:[...document.querySelectorAll('.dd-menu,.menu')].filter(x=>!x.hidden).map(x=>x.id),
 composeHidden:(document.getElementById('compose')||{}).hidden,
 tabs:document.querySelectorAll('.tab').length,
 drawer:(document.getElementById('drawer')||{}).className||null,
 drawerH:document.getElementById('drawer')?Math.round(document.getElementById('drawer').getBoundingClientRect().height):null,
 toast:(toastEl?(toastEl.innerText||'').trim().split(String.fromCharCode(10)).pop().slice(0,40):'')||null,
 active:(document.activeElement||{}).id||(document.activeElement||{}).tagName,
 cells:(window.activeTab&&activeTab()&&activeTab().cells)?activeTab().cells.length:null}})()"""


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
    ws = create_connection(page["webSocketDebuggerUrl"], timeout=120)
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
        if "exceptionDetails" in r:
            return {"ERR": str((r["exceptionDetails"].get("exception") or {}).get("description"))[:300]}
        return r.get("result", {}).get("value")

    def key(k, code, vk, mods=0):
        base = {"key": k, "code": code, "windowsVirtualKeyCode": vk, "nativeVirtualKeyCode": vk, "modifiers": mods}
        cmd("Input.dispatchKeyEvent", dict(base, type="keyDown"))
        time.sleep(0.06)
        cmd("Input.dispatchKeyEvent", dict(base, type="keyUp"))
        time.sleep(0.4)

    res = {"shortcuts": [], "ctxKeyboard": {}, "rowKeys": {}}
    try:
        cmd("Runtime.enable")
        cmd("Page.enable")
        time.sleep(3.4)
        ev("applySkin('hig');applyTheme('dark');applyFold(false)")
        ev(SEED8)
        time.sleep(0.5)

        CASES = [
            ("Ctrl+T 新建(1)", "t", "KeyT", 84, 2),
            ("Ctrl+T 新建(2)", "t", "KeyT", 84, 2),
            ("Ctrl+/ 快捷键表", "/", "Slash", 191, 2),
            ("Ctrl+Shift+S 折叠/固定", "S", "KeyS", 83, 10),
            ("Ctrl+Shift+S 再切回", "S", "KeyS", 83, 10),
            ("Ctrl+Alt+B 折叠", "b", "KeyB", 66, 3),
            ("Ctrl+Alt+B 再切回", "b", "KeyB", 66, 3),
            ("Ctrl+Shift+M 撰写", "M", "KeyM", 77, 10),
            ("Ctrl+Shift+P 固定文件面板", "P", "KeyP", 80, 10),
            ("Ctrl+Shift+D 左右分屏", "D", "KeyD", 68, 10),
            ("Ctrl+Shift+E 上下分屏", "E", "KeyE", 69, 10),
            ("Ctrl+Shift+W 关当前格", "W", "KeyW", 87, 10),
            ("Ctrl+Alt+D 传输队列", "d", "KeyD", 68, 3),
            ("Ctrl+Alt+D 再切回", "d", "KeyD", 68, 3),
        ]
        for label, k, code, vk, mods in CASES:
            before = ev(PROBE)
            key(k, code, vk, mods)
            after = ev(PROBE)
            changed = {kk: (before.get(kk), after.get(kk)) for kk in after
                       if json.dumps(before.get(kk), ensure_ascii=False) != json.dumps(after.get(kk), ensure_ascii=False)}
            res["shortcuts"].append({"case": label, "delta": changed, "toast": after.get("toast"),
                                     "worked": bool(changed)})
            print(f"{label:<26} worked={bool(changed)} delta={json.dumps(changed, ensure_ascii=False)[:150]}")
            ev("document.querySelectorAll('.modal').forEach(m=>m.classList.remove('open'));"
               "document.querySelectorAll('.dd-menu,.menu').forEach(m=>m.hidden=true);")
            time.sleep(0.2)

        # 终端内快捷键：Ctrl+L / Ctrl+R（需聚焦终端）
        ev("(()=>{const t=document.querySelector('.xterm-helper-textarea');if(t)t.focus();return document.activeElement.className})()")
        for label, k, code, vk in [("Ctrl+L 清屏(终端内)", "l", "KeyL", 76), ("Ctrl+R 命令历史(终端内)", "r", "KeyR", 82)]:
            before = ev(PROBE)
            key(k, code, vk, 2)
            after = ev(PROBE)
            res["shortcuts"].append({"case": label, "before": before, "after": after,
                                     "worked": json.dumps(before, ensure_ascii=False) != json.dumps(after, ensure_ascii=False)})
            print(label, "->", json.dumps(after, ensure_ascii=False)[:160])

        # 会话行键盘
        ev("(()=>{const r=document.querySelector('.sess-row');r.focus();return 1})()")
        key("ArrowDown", "ArrowDown", 40)
        res["rowKeys"]["down"] = ev("(()=>{const rows=[...document.querySelectorAll('.sess-row')];return rows.indexOf(document.activeElement)})()")
        key("ArrowUp", "ArrowUp", 38)
        res["rowKeys"]["up"] = ev("(()=>{const rows=[...document.querySelectorAll('.sess-row')];return rows.indexOf(document.activeElement)})()")
        key("Home", "Home", 36)
        res["rowKeys"]["home"] = ev("(()=>{const rows=[...document.querySelectorAll('.sess-row')];return rows.indexOf(document.activeElement)})()")
        key("End", "End", 35)
        res["rowKeys"]["end"] = ev("(()=>{const rows=[...document.querySelectorAll('.sess-row')];return rows.indexOf(document.activeElement)})()")
        print("rowKeys", res["rowKeys"])

        # 右键菜单键盘路径
        rc = ev("(()=>{const r=document.querySelector('.sess-row');const b=r.getBoundingClientRect();return [Math.round(b.left+60),Math.round(b.top+b.height/2)]})()")
        cmd("Input.dispatchMouseEvent", {"type": "mousePressed", "x": rc[0], "y": rc[1], "button": "right", "clickCount": 1})
        cmd("Input.dispatchMouseEvent", {"type": "mouseReleased", "x": rc[0], "y": rc[1], "button": "right", "clickCount": 1})
        time.sleep(0.45)
        st = ev("""(()=>{const el=document.getElementById('ctx-menu');
if(!el)return {found:false};
const items=[...el.querySelectorAll('[role="menuitem"],button,.item')];
return {found:true, open:el.classList.contains('open')||getComputedStyle(el).display!=='none',
 role:el.getAttribute('role'), ariaLabel:el.getAttribute('aria-label'),
 itemRoles:items.map(i=>i.getAttribute('role')||i.tagName.toLowerCase()).slice(0,8),
 itemCount:items.length, focusIn:el.contains(document.activeElement),
 active:(document.activeElement||{}).id||(document.activeElement||{}).tagName,
 activeTxt:((document.activeElement||{}).innerText||'').trim().slice(0,12)}})()""")
        res["ctxKeyboard"]["open"] = st
        print("ctx open", st)
        key("ArrowDown", "ArrowDown", 40)
        res["ctxKeyboard"]["afterDown"] = ev("(()=>{const a=document.activeElement;const el=document.getElementById('ctx-menu');return {inMenu:el?el.contains(a):null,txt:(a.innerText||'').trim().slice(0,14),role:a.getAttribute('role'),ti:a.tabIndex}})()")
        key("Escape", "Escape", 27)
        res["ctxKeyboard"]["afterEsc"] = ev("(()=>{const el=document.getElementById('ctx-menu');return {open:el?(el.classList.contains('open')||getComputedStyle(el).display!=='none'):null,active:(document.activeElement||{}).tagName}})()")
        print("ctx keys", res["ctxKeyboard"]["afterDown"], res["ctxKeyboard"]["afterEsc"])

        ev("sessionStore.records=[];renderSessions();applyFold(false)")
    finally:
        try:
            ws.close()
        except Exception:
            pass
        proc.terminate()
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    print("WROTE", OUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
