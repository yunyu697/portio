"""Portio 界面自查 · 键盘与菜单实测（F 阶段）。

会话行 Enter/↑↓/右键、主界面 Tab 首站、快捷键逐个触发、30 条可见性。
"""
from __future__ import annotations

import json
import os
import subprocess
import time
import urllib.request

from websocket import create_connection

EXE = os.environ.get("PORTIO_EXE") or r"C:\Users\Tyler Zhang\AppData\Local\Portio\portio-app.exe"
PORT = 9723
OUT = r"C:\Users\Tyler Zhang\Doubao\chats\2026-11-17\new-chat\portio\ui\_design\audit-keys.json"

SEED8 = """(()=>{const now=Date.now();const R=(u,h,p,nm,a)=>({user:u,host:h,port:p,name:nm,auth:'key',last_used:now-a});
sessionStore.records=[R('root','10.0.0.222',22,'测试机 7B18',6e4),R('ubuntu','192.168.1.44',2222,'',36e5),
R('deploy','web-prod-01',22,'线上 Web',72e5),R('admin','db-primary',22,'数据库',12e7),
R('git','gitlab.lan',22,'GitLab',15e8),R('ops','10.0.0.10',22,'PVE',18e9),
R('root','nas.lan',22,'NAS',21e10),R('dev','build-01.lan',22,'构建机',22e10)];renderSessions();return 8})()"""

SEED30 = """(()=>{const now=Date.now();const out=[];
for(let i=1;i<=30;i++){out.push({user:'u'+i,host:'host-'+i+'.lan',port:22,name:'节点 '+String(i).padStart(2,'0'),auth:'key',last_used:now-i*36e5});}
sessionStore.records=out;renderSessions();return out.length})()"""

VISIBLE_ROWS = """(()=>{const sm=document.querySelector('.sess-main');const box=sm.getBoundingClientRect();
const rows=[...document.querySelectorAll('.sess-row')];
let full=0,partial=0,hiddenN=0;
for(const r of rows){const b=r.getBoundingClientRect();
 if(b.top>=box.top-0.5&&b.bottom<=box.bottom+0.5)full++;
 else if(b.bottom>box.top&&b.top<box.bottom)partial++;
 else hiddenN++;}
const sc=sm.scrollHeight>sm.clientHeight;
return {total:rows.length,full,partial,hiddenOut:hiddenN,canScroll:sc,
 overflowY:getComputedStyle(sm).overflowY,scrollH:sm.scrollHeight,clientH:sm.clientHeight,
 rowH:rows.length?Math.round(rows[0].getBoundingClientRect().height):null}})()"""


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

    def key(k, vk, mods=0):
        base = {"key": k, "code": k, "windowsVirtualKeyCode": vk, "nativeVirtualKeyCode": vk, "modifiers": mods}
        cmd("Input.dispatchKeyEvent", dict(base, type="keyDown"))
        time.sleep(0.06)
        cmd("Input.dispatchKeyEvent", dict(base, type="keyUp"))
        time.sleep(0.28)

    def right_click(x, y):
        cmd("Input.dispatchMouseEvent", {"type": "mousePressed", "x": x, "y": y, "button": "right", "clickCount": 1})
        cmd("Input.dispatchMouseEvent", {"type": "mouseReleased", "x": x, "y": y, "button": "right", "clickCount": 1})
        time.sleep(0.4)

    res = {}
    try:
        cmd("Runtime.enable")
        cmd("Page.enable")
        time.sleep(3.4)
        ev("applySkin('hig');applyTheme('dark');applyFold(false)")
        ev(SEED8)
        time.sleep(0.5)

        # 1) 主界面 Tab 首站
        ev("document.activeElement&&document.activeElement.blur()")
        key("Tab", 9)
        res["firstTab"] = ev("(()=>{const a=document.activeElement;return {id:a.id||null,tag:a.tagName.toLowerCase(),txt:(a.getAttribute('aria-label')||a.innerText||'').trim().slice(0,28)}})()")
        print("firstTab", res["firstTab"])

        # 2) 会话行键盘
        ev("(()=>{const r=document.querySelector('.sess-row');r.focus();return document.activeElement===r})()")
        res["rowFocus"] = ev("(()=>{const r=document.querySelector('.sess-row');return {ok:document.activeElement===r,ti:r.tabIndex,role:r.getAttribute('role')}})()")
        key("ArrowDown", 40)
        res["afterDown"] = ev("(()=>{const a=document.activeElement;const rows=[...document.querySelectorAll('.sess-row')];return {idx:rows.indexOf(a),id:a.id||null,cls:String(a.className||'').slice(0,20)}})()")
        key("ArrowUp", 38)
        res["afterUp"] = ev("(()=>{const a=document.activeElement;const rows=[...document.querySelectorAll('.sess-row')];return {idx:rows.indexOf(a)}})()")
        print("row key", res["rowFocus"], res["afterDown"], res["afterUp"])

        # 3) 右键菜单
        rc = ev("(()=>{const r=document.querySelector('.sess-row');const b=r.getBoundingClientRect();return [Math.round(b.left+40),Math.round(b.top+b.height/2)]})()")
        right_click(rc[0], rc[1])
        res["ctxMenu"] = ev("""(()=>{const ids=['ctx-menu','ctxmenu','context-menu','sess-menu'];
let el=ids.map(i=>document.getElementById(i)).find(Boolean);
if(!el)el=[...document.querySelectorAll('[role="menu"]')].find(e=>e.getBoundingClientRect().height>0);
if(!el)return {found:false};
const items=[...el.querySelectorAll('[role="menuitem"],button')];
return {found:true,id:el.id||null,role:el.getAttribute('role'),
 items:items.map(i=>(i.innerText||'').trim().slice(0,14)),
 focusIn:el.contains(document.activeElement),
 rect:(()=>{const b=el.getBoundingClientRect();return [Math.round(b.width),Math.round(b.height)]})()}})()""")
        print("ctx", res["ctxMenu"])
        key("Escape", 27)

        # 4) 快捷键逐个
        SHORTCUTS = [
            ("Ctrl+T", "t", 84, 2), ("Ctrl+/", "/", 191, 2), ("Ctrl+Shift+S", "S", 83, 2 | 8),
            ("Ctrl+Shift+B", "B", 66, 2 | 8), ("Ctrl+R", "r", 82, 2), ("Ctrl+L", "l", 76, 2),
            ("Ctrl+N", "n", 78, 2),
        ]
        probe = """(()=>{const open=[...document.querySelectorAll('.modal')].filter(m=>m.classList.contains('open')).map(m=>m.id);
const menus=[...document.querySelectorAll('.dd-menu,.menu')].filter(m=>!m.hidden).map(m=>m.id);
return {open,menus,active:(document.activeElement||{}).id||(document.activeElement||{}).tagName}})()"""
        res["shortcuts"] = []
        for name, k, vk, mods in SHORTCUTS:
            before = ev(probe)
            key(k, vk, mods)
            time.sleep(0.45)
            after = ev(probe)
            changed = json.dumps(before, ensure_ascii=False) != json.dumps(after, ensure_ascii=False)
            res["shortcuts"].append({"keys": name, "before": before, "after": after, "changed": changed})
            print("SC", name, "changed=", changed, after)
            ev("document.querySelectorAll('.modal').forEach(m=>m.classList.remove('open'))")
            key("Escape", 27)
            ev("document.activeElement&&document.activeElement.blur&&document.activeElement.blur()")
            time.sleep(0.15)

        # 5) 30 条可见性（展开）
        ev(SEED30)
        time.sleep(0.6)
        ev("applyFold(false)")
        time.sleep(0.45)
        res["rows30_open"] = ev(VISIBLE_ROWS)
        ev("applyFold(true)")
        time.sleep(0.45)
        res["rows30_fold"] = ev(VISIBLE_ROWS)
        print("30 open", res["rows30_open"])
        print("30 fold", res["rows30_fold"])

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
