"""Portio 对比度实测：取真实渲染元素的 color 与有效背景链，算 WCAG 比值。"""
from __future__ import annotations

import json
import os
import subprocess
import time
import urllib.request

from websocket import create_connection

EXE = os.environ.get("PORTIO_EXE") or r"C:\Users\Tyler Zhang\AppData\Local\Portio\portio-app.exe"
PORT = 9701
OUT = r"C:\Users\Tyler Zhang\Doubao\chats\2026-11-17\new-chat\portio\ui\_design\audit-contrast.json"

SEED8 = """(()=>{const now=Date.now();const R=(u,h,p,n,a)=>({user:u,host:h,port:p,name:n,auth:'key',last_used:now-a});
sessionStore.records=[
R('root','10.0.0.222',22,'测试机 7B18',6e4),R('ubuntu','192.168.1.44',2222,'',36e5),
R('deploy','web-prod-01',22,'线上 Web',72e5),R('deploy','web-prod-02',22,'线上 Web 备',9e6),
R('admin','db-primary.internal.corp',22,'数据库主库-华东',12e7),
R('git','gitlab.lan',22,'GitLab',15e8),R('ops','10.0.0.10',22,'PVE 宿主机',18e9),
R('root','nas.lan',22,'NAS',21e10)];
localStorage.setItem('portio.groups', JSON.stringify({'deploy@web-prod-01:22':'A组'}));
renderSessions();return sessionStore.records.length})()"""

JS = r"""(()=>{
const P=s=>{
  let m=s.match(/color\(srgb ([^)]+)\)/);
  if(m){const p=m[1].split(/[\s\/]+/).filter(Boolean).map(Number);return {r:p[0]*255,g:p[1]*255,b:p[2]*255,a:p[3]!==undefined?p[3]:1};}
  m=s.match(/rgba?\(([^)]+)\)/);
  if(!m)return null;
  const p=m[1].split(/[\s,\/]+/).filter(Boolean).map(Number);
  return {r:p[0],g:p[1],b:p[2],a:p[3]!==undefined?p[3]:1};
};
const L=c=>{const f=v=>{v/=255;return v<=0.03928?v/12.92:Math.pow((v+0.055)/1.055,2.4)};
  return 0.2126*f(c.r)+0.7152*f(c.g)+0.0722*f(c.b)};
const R2=(a,b)=>{const l1=L(a),l2=L(b),hi=Math.max(l1,l2),lo=Math.min(l1,l2);return +((hi+0.05)/(lo+0.05)).toFixed(2)};
const effBg=e=>{let n=e;while(n&&n!==document.documentElement){
  const c=P(getComputedStyle(n).backgroundColor);
  if(c&&c.a>0.85)return c;n=n.parentElement;}
  const c=P(getComputedStyle(document.body).backgroundColor);return c||{r:0,g:0,b:0,a:1};};
const probes=[
 ['会话行名','.sess-row',4.5],['组头名','.glabel',3.0],['组计数','.gcount',3.0],
 ['行内徽标','.sess-row .key-badge,.sess-row .tag',3.0],
 ['状态栏','.statusbar',3.0],['品牌名','.brand,.tb-title',4.5],
 ['缩略格字形','.tile-glyph',3.0],['溢出计数','.rail-more',3.0],
 ['主按钮文字','#btn-new',4.5],['面板标题','.rail-head h2',4.5]];
const out={};
for(const [name,sel,need] of probes){
  const e=document.querySelector(sel);
  if(!e){out[name]={miss:true,sel};continue;}
  const fg=P(getComputedStyle(e).color), bg=effBg(e);
  out[name]={fg:fg&&[Math.round(fg.r),Math.round(fg.g),Math.round(fg.b),fg.a],
             bg:[Math.round(bg.r),Math.round(bg.g),Math.round(bg.b)],
             ratio:fg?R2(fg,bg):null,need};
}
return {skin:document.documentElement.dataset.skin,theme:document.documentElement.dataset.theme,out};})()"""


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
    ws = create_connection(page["webSocketDebuggerUrl"], timeout=60)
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
            return {"ERR": str((d.get("exception") or {}).get("description") or d.get("text"))[:300]}
        return r.get("result", {}).get("value")

    res = {}
    try:
        cmd("Runtime.enable")
        time.sleep(3.0)
        ev(SEED8)
        for skin in ("hig", "fluent", "m3", "ant"):
            for theme in ("dark", "light"):
                ev(f"applySkin('{skin}'); applyTheme('{theme}'); setFoldUI(false)")
                time.sleep(0.45)
                open_r = ev(JS)
                ev("setFoldUI(true)")
                time.sleep(0.45)
                fold_r = ev(JS)
                res[f"{skin}-{theme}"] = {"open": open_r, "fold": fold_r}
        ev("applySkin('hig'); applyTheme('dark'); setFoldUI(false); sessionStore.records=[]; renderSessions()")
    finally:
        ws.close()
        time.sleep(0.2)
        p.terminate()

    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    bad = []
    for k, v in res.items():
        for mode in ("open", "fold"):
            o = (v.get(mode) or {}).get("out") or {}
            for name, d in o.items():
                if d.get("miss") or d.get("ratio") is None:
                    continue
                if d["ratio"] < d["need"]:
                    bad.append(f"{k}/{mode} {name} {d['ratio']} < {d['need']}")
    print("LOW CONTRAST:", len(bad))
    for b in bad:
        print(" ", b)
    s = res.get("hig-dark", {})
    print("sample hig-dark open:", json.dumps((s.get("open") or {}).get("out"), ensure_ascii=False)[:600])
    print("->", OUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
