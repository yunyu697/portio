"""Portio 界面自查 · 静态面扫描（不改代码，只取数）。

覆盖：可交互元素/哑控件/过小目标/横向溢出/文本裁切/外链/存储键/空态文案/连接状态三处对照。
"""
from __future__ import annotations

import json
import os
import subprocess
import time
import urllib.request

from websocket import create_connection

EXE = os.environ.get("PORTIO_EXE") or r"C:\Users\Tyler Zhang\AppData\Local\Portio\portio-app.exe"
PORT = 9698
OUT = r"C:\Users\Tyler Zhang\Doubao\chats\2026-11-17\new-chat\portio\ui\_design\audit-static.json"

SEED8 = """(()=>{const now=Date.now();const R=(u,h,p,n,a)=>({user:u,host:h,port:p,name:n,auth:'key',last_used:now-a});
sessionStore.records=[
R('root','10.0.0.222',22,'测试机 7B18',6e4),R('ubuntu','192.168.1.44',2222,'',36e5),
R('deploy','web-prod-01',22,'线上 Web',72e5),R('deploy','web-prod-02',22,'线上 Web 备',9e6),
R('admin','db-primary.internal.corp',22,'数据库主库-华东',12e7),
R('git','gitlab.lan',22,'GitLab',15e8),R('ops','10.0.0.10',22,'PVE 宿主机',18e9),
R('root','nas.lan',22,'NAS',21e10)];
renderSessions();return sessionStore.records.length})()"""

SEED30 = """(()=>{const now=Date.now();const R=(u,h,p,n,a)=>({user:u,host:h,port:p,name:n,auth:'key',last_used:now-a});
const out=[];for(let i=1;i<=30;i++){out.push(R('u'+i,'host-'+i+'.lan',22,'节点 '+String(i).padStart(2,'0'),i*36e5));}
sessionStore.records=out;renderSessions();return out.length})()"""

HELPERS = """
const VIS=e=>{const r=e.getBoundingClientRect(),cs=getComputedStyle(e);
 return r.width>0&&r.height>0&&cs.display!=='none'&&cs.visibility!=='hidden'&&+cs.opacity>0.05;};
const NM=e=>(e.getAttribute('aria-label')||e.getAttribute('title')||(e.innerText||'').trim()||e.value||'').replace(/\\s+/g,' ').slice(0,32);
const UQ=a=>[...new Set(a)];
const BOX=e=>{const r=e.getBoundingClientRect();return [Math.round(r.left),Math.round(r.top),Math.round(r.width),Math.round(r.height)];};
const SEL='button,a[href],input,select,textarea,[role="button"],[role="tab"],[role="menuitem"],[tabindex]:not([tabindex="-1"])';
"""

SCAN = "(()=>{" + HELPERS + """
const inter=[...document.querySelectorAll(SEL)].filter(VIS);
const mute=UQ(inter.filter(e=>!NM(e)).map(e=>e.tagName.toLowerCase()+'.'+String(e.className||'').split(' ')[0]+'#'+(e.id||'')));
const small=inter.map(e=>{const r=e.getBoundingClientRect();return {n:NM(e)||e.tagName.toLowerCase(),w:Math.round(r.width),h:Math.round(r.height)}})
  .filter(o=>o.w>0&&o.h>0&&(o.w<24||o.h<24));
const over=[...document.querySelectorAll('.titlebar,.sidebar,.stage,.pane,.statusbar,.hz,.sess-main,.rail')]
  .filter(VIS).map(e=>((e.className||'').split(' ').slice(0,2).join('.'))+' d='+(e.scrollWidth-e.clientWidth))
  .filter(s=>!s.endsWith('d=0'));
const clipped=UQ([...document.querySelectorAll('.sess-row *,.glabel,.tab,.hz *,.statusbar *')]
  .filter(e=>{if(!VIS(e))return false;if(e.children.length)return false;const cs=getComputedStyle(e);
    return e.scrollWidth-e.clientWidth>4&&(cs.overflow==='hidden'||cs.textOverflow==='ellipsis'||cs.overflow==='clip');})
  .map(e=>((e.className||'').split(' ')[0]||e.tagName.toLowerCase())+':'+(e.innerText||'').trim().slice(0,14)));
const ext=UQ([...document.querySelectorAll('a[href]')].map(a=>a.getAttribute('href'))
  .filter(h=>h&&/^https?:/i.test(h)&&!h.includes('tauri.localhost')));
const keys=Object.keys(localStorage).sort();
const conn={titlebar:(document.querySelector('.conn-state,.hz-title,#conn-state')||{}).innerText||'',
  statusbar:(document.querySelector('.statusbar')||{}).innerText?document.querySelector('.statusbar').innerText.replace(/\\s+/g,' ').slice(0,90):'',
  dots:[...document.querySelectorAll('.sess-row .dot')].slice(0,4).map(d=>d.dataset.tone||'(none)'),
  tones:[...document.querySelectorAll('[data-tone]')].length};
const empty=(document.querySelector('.sess-main')||{}).innerText?document.querySelector('.sess-main').innerText.replace(/\\s+/g,' ').slice(0,120):'';
const dupes=UQ([...document.querySelectorAll('button')].filter(VIS).map(b=>NM(b)).filter(Boolean))
  .map(n=>({n,c:[...document.querySelectorAll('button')].filter(b=>VIS(b)&&NM(b)===n).length}))
  .filter(o=>o.c>1);
return {vw:innerWidth,vh:innerHeight,skin:document.documentElement.dataset.skin,theme:document.documentElement.dataset.theme,
 collapsed:document.querySelector('.main').classList.contains('collapsed'),
 interCount:inter.length,mute,small:small.slice(0,18),over,clipped:clipped.slice(0,14),ext,keys,conn,empty,
 dupText:dupes,records:(window.sessionStore?sessionStore.records.length:0)};})()"""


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
        r = cmd("Runtime.evaluate", {"expression": e, "returnByValue": True, "awaitPromise": True})
        if "exceptionDetails" in r:
            d = r["exceptionDetails"]
            desc = (d.get("exception") or {}).get("description") or d.get("text", "")
            return {"ERR": str(desc)[:600]}
        return r.get("result", {}).get("value")

    res = {}
    try:
        cmd("Runtime.enable")
        cmd("Page.enable")
        time.sleep(3.0)
        # 空态
        res["empty"] = ev(SCAN)
        # 8 条 + 四皮肤（展开）
        print("seed8", ev(SEED8))
        for skin in ("hig", "fluent", "m3", "ant"):
            ev(f"applySkin('{skin}'); applyTheme('dark'); setFoldUI(false)")
            time.sleep(0.6)
            res[f"{skin}-open"] = ev(SCAN)
            ev("setFoldUI(true)")
            time.sleep(0.6)
            res[f"{skin}-fold"] = ev(SCAN)
        # 30 条溢出
        ev("applySkin('hig'); setFoldUI(false)")
        print("seed30", ev(SEED30))
        ev("setFoldUI(true)")
        time.sleep(0.8)
        res["hig-30-fold"] = ev(SCAN)
        # 窄窗 980（模拟）
        ev("setFoldUI(false)")
        cmd("Emulation.setDeviceMetricsOverride", {"width": 980, "height": 640, "deviceScaleFactor": 1, "mobile": False})
        time.sleep(0.8)
        res["hig-narrow980"] = ev(SCAN)
        res["narrowPin"] = ev("(()=>{const p=document.getElementById('btn-sess-pin');return p?{hidden:p.hidden,vis:getComputedStyle(p).display,w:Math.round(p.getBoundingClientRect().width)}:null})()")
        cmd("Emulation.clearDeviceMetricsOverride")
        time.sleep(0.5)
        # 800 极窄
        cmd("Emulation.setDeviceMetricsOverride", {"width": 800, "height": 640, "deviceScaleFactor": 1, "mobile": False})
        time.sleep(0.8)
        res["hig-narrow800"] = ev(SCAN)
        cmd("Emulation.clearDeviceMetricsOverride")
        time.sleep(0.4)
        # 恢复
        ev("applySkin('hig'); applyTheme('dark'); setFoldUI(false); sessionStore.records=[]; renderSessions()")
    finally:
        ws.close()
        time.sleep(0.2)
        p.terminate()

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    for k, v in res.items():
        if isinstance(v, dict) and "ERR" in v:
            print(k, "ERR", v["ERR"][:120])
            continue
        if isinstance(v, dict) and "mute" in v:
            print(f"{k:14s} vw={v['vw']} inter={v['interCount']} mute={len(v['mute'])} small={len(v['small'])} over={len(v['over'])} clip={len(v['clipped'])} ext={len(v['ext'])}")
        else:
            print(k, json.dumps(v, ensure_ascii=False)[:200])
    print("->", OUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
