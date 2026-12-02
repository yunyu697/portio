"""Portio 界面自查 · 入口全枚举 + 监听器实测（E 阶段）。

对每个可见可交互元素取真实监听器列表，判定死控件（无监听/无 href/disabled）；
补测 30 条会话下的行高与文本裁切；枚举快捷键表。
"""
from __future__ import annotations

import json
import os
import subprocess
import time
import urllib.request

from websocket import create_connection

EXE = os.environ.get("PORTIO_EXE") or r"C:\Users\Tyler Zhang\AppData\Local\Portio\portio-app.exe"
PORT = 9721
OUT = r"C:\Users\Tyler Zhang\Doubao\chats\2026-11-17\new-chat\portio\ui\_design\audit-entries.json"

SEL = 'button,a[href],input,select,textarea,[role="button"],[role="menuitem"],[role="option"],[role="tab"],[tabindex]:not([tabindex="-1"])'

ENUM = """(()=>{
const VIS=e=>{const r=e.getBoundingClientRect(),cs=getComputedStyle(e);
 return r.width>0&&r.height>0&&cs.display!=='none'&&cs.visibility!=='hidden'&&+cs.opacity>0.05;};
const inTerm=e=>!!e.closest('.xterm,.xterm-screen,.xterm-viewport,.xterm-helper-textarea');
const NM=e=>(e.getAttribute('aria-label')||e.getAttribute('title')||(e.innerText||'').trim()||e.placeholder||e.value||'').replace(/\\s+/g,' ').slice(0,32);
const host=e=>{let n=e;while(n&&n!==document.body){if(n.id)return n.id;n=n.parentElement}return ''};
const all=[...document.querySelectorAll('SELX')].filter(e=>VIS(e)&&!inTerm(e));
window.__AUD=[...all];
return all.map((e,i)=>{const r=e.getBoundingClientRect();
 return {i, id:e.id||null, tag:e.tagName.toLowerCase(), cls:String(e.className||'').slice(0,28),
  name:NM(e)||null, w:Math.round(r.width), h:Math.round(r.height),
  disabled:!!e.disabled, href:e.getAttribute('href'), role:e.getAttribute('role'),
  ti:e.tabIndex, host:host(e), tag2:e.type||null,
  ariaPressed:e.getAttribute('aria-pressed'), ariaExpanded:e.getAttribute('aria-expanded')};})})()""".replace("SELX", SEL)

ROW30 = """(()=>{const rows=[...document.querySelectorAll('.sess-row')];
const sm=document.querySelector('.sess-main');
const r0=rows[0];if(!r0)return {rows:0};
const inner=[...r0.querySelectorAll('*')].filter(e=>{const q=e.getBoundingClientRect();
 return q.height>0&&[...e.childNodes].some(n=>n.nodeType===3&&n.textContent.trim())});
const clipped=inner.filter(e=>{const c=getComputedStyle(e);
 return e.scrollWidth-e.clientWidth>1&&(c.overflow==='hidden'||c.textOverflow==='ellipsis'||c.overflow==='clip')})
 .map(e=>({cls:String(e.className||'').slice(0,20),txt:(e.innerText||'').trim().slice(0,12)}));
return {rows:rows.length, rowH:Math.round(r0.getBoundingClientRect().height),
 rowScroll:r0.scrollHeight, rowClient:r0.clientHeight,
 contentH:Math.round(r0.firstElementChild?r0.firstElementChild.getBoundingClientRect().height:0),
 clippedCount:clipped.length, clipped:clipped.slice(0,6),
 sessScroll:sm.scrollHeight-sm.clientHeight,
 style:getComputedStyle(r0).flexShrink+'/'+getComputedStyle(r0).minHeight}})()"""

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

    res = {}
    try:
        cmd("Runtime.enable")
        cmd("DOM.enable")
        cmd("DOMDebugger.enable")
        cmd("Page.enable")
        time.sleep(3.4)
        ev("applySkin('hig');applyTheme('dark');applyFold(false)")
        ev("(n=>{const now=Date.now();const R=(u,h,p,nm,a)=>({user:u,host:h,port:p,name:nm,auth:'key',last_used:now-a});"
           "sessionStore.records=[R('root','10.0.0.222',22,'测试机 7B18',6e4),R('ubuntu','192.168.1.44',2222,'',36e5),"
           "R('deploy','web-prod-01',22,'线上 Web',72e5),R('admin','db-primary',22,'数据库',12e7),"
           "R('git','gitlab.lan',22,'GitLab',15e8),R('ops','10.0.0.10',22,'PVE',18e9),"
           "R('root','nas.lan',22,'NAS',21e10),R('dev','build-01.lan',22,'构建机',22e10)];renderSessions();return 8})(0)")
        time.sleep(0.5)

        # 1) 入口枚举 + 真实监听器
        entries = ev(ENUM)
        out = []
        for e in entries if isinstance(entries, list) else []:
            obj = cmd("Runtime.evaluate", {"expression": f"window.__AUD[{e['i']}]"})
            oid = (obj.get("result") or {}).get("objectId")
            listeners = []
            if oid:
                r = cmd("DOMDebugger.getEventListeners", {"objectId": oid, "depth": 0, "pierce": False})
                listeners = sorted({l.get("type") for l in r.get("listeners", [])})
            e["listeners"] = listeners
            e["mute"] = (not listeners) and not e.get("href") and not e.get("disabled")
            out.append(e)
        res["entries"] = out
        res["mute"] = [e for e in out if e["mute"]]
        res["disabled"] = [e for e in out if e.get("disabled")]
        print("entries", len(out), "mute", len(res["mute"]), "disabled", len(res["disabled"]))
        for m in res["mute"]:
            print("  MUTE", m["tag"], m["id"], m["name"], m["host"], m["w"], "x", m["h"])
        for d in res["disabled"]:
            print("  DIS", d["tag"], d["id"], d["name"])

        # 2) 30 条会话：行高与裁切
        ev(SEED30)
        time.sleep(0.6)
        ev("applyFold(false)")
        time.sleep(0.4)
        res["rows30_open"] = ev(ROW30)
        print("30/open", json.dumps(res["rows30_open"], ensure_ascii=False))
        ev("applyFold(true)")
        time.sleep(0.4)
        res["rows30_fold"] = ev(ROW30)
        print("30/fold", json.dumps(res["rows30_fold"], ensure_ascii=False))

        # 3) 面板高度与专用滚动
        res["scroll"] = ev("""(()=>{const sm=document.querySelector('.sess-main');
const cs=getComputedStyle(sm);
return {overflowY:cs.overflowY, h:Math.round(sm.getBoundingClientRect().height),
 scrollH:sm.scrollHeight, clientH:sm.clientHeight,
 rowsBox:(()=>{const r=document.querySelector('.sess-rows')||document.querySelector('.sess-list');
  return r?{h:Math.round(r.getBoundingClientRect().height),o:getComputedStyle(r).overflowY,sh:r.scrollHeight,ch:r.clientHeight}:null})()}})()""")
        print("scroll", res["scroll"])

        # 4) 快捷键表
        res["shortcuts"] = ev("""(()=>{const out=[];
for(const el of document.querySelectorAll('[data-keys],[data-kbd],[title]')){
 const t=(el.getAttribute('title')||'')+' '+(el.getAttribute('data-keys')||'');
 const m=t.match(/(Ctrl|⌘|Cmd|Alt|Shift)[+\\s][A-Za-z0-9\\/\\-]/g);
 if(m)out.push({el:(el.id||el.tagName).slice(0,20),k:[...new Set(m)].join(',')});
}
return out.slice(0,40)})()""")

        # 5) 恢复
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
