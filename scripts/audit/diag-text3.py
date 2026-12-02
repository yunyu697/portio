"""诊断：--text-3 相关元素的实际前景/背景/透明度，以及 cr 异常项的真相。"""
from __future__ import annotations

import json
import os
import subprocess
import time
import urllib.request

from websocket import create_connection

EXE = os.environ.get("PORTIO_EXE") or r"C:\Users\Tyler Zhang\AppData\Local\Portio\portio-app.exe"
PORT = 9733

PROBE = """(()=>{
const out=[];
const one=(sel,label)=>{
  const e=document.querySelector(sel);if(!e)return out.push({sel,label,missing:true});
  const cs=getComputedStyle(e);
  const chain=[];let n=e;
  while(n&&n.nodeType===1&&chain.length<6){
    const c=getComputedStyle(n);
    chain.push({tag:n.tagName.toLowerCase()+(n.className&&typeof n.className==='string'?'.'+n.className.trim().split(/\\s+/).join('.'):''),
      bg:c.backgroundColor,color:c.color,op:cs.opacity,selfOp:c.opacity});
    n=n.parentElement;
  }
  out.push({sel,label,text:(e.textContent||'').trim().slice(0,10),
    color:cs.color,selfOpacity:cs.opacity,fontSize:cs.fontSize,fontWeight:cs.fontWeight,
    chain:chain.slice(0,4)});
};
one('.fp-crumb','文件面板路径');
one('.fp-count','文件面板计数');
one('.sz','文件大小');
one('.tm','文件时间');
one('.rail-more','折叠+19');
one('.sess-main .sess-row .meta','会话行meta');
one('.sess-main .sess-row .name','会话行名称');
one('.tile-glyph','缩略格字形');
one('.glabel','组名');
one('.lbl','新建连接lbl');
one('.tab .name','终端页签名');
return {skin:document.documentElement.dataset.skin,theme:document.documentElement.dataset.theme,items:out}})()"""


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
        r = cmd("Runtime.evaluate", {"expression": e, "returnByValue": True, "awaitPromise": True})
        if r.get("exceptionDetails"):
            return {"ERR": str(r["exceptionDetails"])[:300]}
        return r.get("result", {}).get("value")

    try:
        cmd("Runtime.enable")
        time.sleep(3.0)
        ev("""(()=>{const now=Date.now();sessionStore.records=[
          {user:'root',host:'10.0.0.9',port:22,name:'生产网关',auth:'key',last_used:now-1e5},
          {user:'ops',host:'10.0.0.10',port:22,auth:'key',last_used:now-2e5}];renderSessions();return 2})()""")
        time.sleep(0.4)
        for skin in ("hig", "m3", "ant", "fluent"):
            ev(f"applySkin('{skin}');applyTheme('dark');")
            time.sleep(0.35)
            print(json.dumps(ev(PROBE), ensure_ascii=False))
    finally:
        try:
            ws.close()
        except Exception:
            pass
        proc.terminate()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
