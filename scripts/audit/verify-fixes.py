"""本轮三项修复的真机验收：①30 条行高 ②--text-3 对比度 ③命名与重命名。

只读产品状态，不改任何源码；每个断言都给实测值。
"""
from __future__ import annotations

import base64
import json
import os
import subprocess
import time
import urllib.request

from websocket import create_connection

EXE = os.environ.get("PORTIO_EXE") or r"C:\Users\Tyler Zhang\AppData\Local\Portio\portio-app.exe"
PORT = 9731
ROOT = r"C:\Users\Tyler Zhang\Doubao\chats\2026-11-17\new-chat\portio"
OUT = os.path.join(ROOT, "ui", "_design", "verify-fixes.json")
SHOTS = os.path.join(ROOT, "ui", "_design", "shots")

SEED30 = """(()=>{const now=Date.now();const out=[];
for(let i=1;i<=30;i++){out.push({user:'u'+i,host:'host-'+i+'.lan',port:22,name:'节点 '+String(i).padStart(2,'0'),auth:'key',last_used:now-i*36e5});}
sessionStore.records=out;renderSessions();return out.length})()"""

ROWH = """(()=>{const rows=[...document.querySelectorAll('.sess-row')];
const box=document.querySelector('.sess-main');
const h=rows.map(r=>Math.round(r.getBoundingClientRect().height*10)/10);
const inner=rows.map(r=>r.scrollHeight);
const first=rows[0];
const nameH=first?Math.round(first.querySelector('.name').getBoundingClientRect().height):0;
const meta=first?first.querySelector('.meta'):null;
return {rows:rows.length,rowH:[...new Set(h)].sort((a,b)=>a-b),
  rowInner:[...new Set(inner)],nameH:nameH,
  metaText:meta?meta.textContent:null,metaH:meta?Math.round(meta.getBoundingClientRect().height):0,
  boxClient:box.clientHeight,boxScroll:box.scrollHeight,
  scrollable:box.scrollHeight>box.clientHeight,
  lastRowBottom:rows.length?Math.round(rows[rows.length-1].getBoundingClientRect().bottom):0,
  boxBottom:Math.round(box.getBoundingClientRect().bottom)}})()"""

# 遍历带直接文本的可见元素，算它相对最近实底祖先的对比度
CONTRAST = """(()=>{
const lin=c=>{c/=255;return c<=.04045?c/12.92:Math.pow((c+.055)/1.055,2.4)};
const L=v=>.2126*lin(v[0])+.7152*lin(v[1])+.0722*lin(v[2]);
const parse=s=>{const m=s.match(/[\\d.]+/g);if(!m)return null;
  let v=m.slice(0,3).map(Number);
  if(s.indexOf('color(')===0)v=v.map(x=>x*255);
  return v};
const alphaOf=s=>{
  if(s.indexOf('rgba')===0){const p=s.slice(5,-1).split(',');return p.length>3?Number(p[3]):1}
  const k=s.lastIndexOf('/');if(k>=0){const t=s.slice(k+1).replace(')','');return Number(t)||1}
  return 1};
const bgOf=el=>{
  const stack=[];let base=[13,16,20];let n=el;
  while(n&&n.nodeType===1){
    const cs=getComputedStyle(n);const c=cs.backgroundColor;
    const v=parse(c);const a=c==='rgba(0, 0, 0, 0)'?0:alphaOf(c);
    if(v&&a>=.999){base=v;break}
    if(v&&a>0)stack.push([v,a]);
    n=n.parentElement}
  let out=base.slice();
  for(let i=stack.length-1;i>=0;i--){const s=stack[i],v=s[0],a=s[1];
    out=[v[0]*a+out[0]*(1-a),v[1]*a+out[1]*(1-a),v[2]*a+out[2]*(1-a)]}
  return out};
const opOf=el=>{let o=1,n=el;while(n&&n.nodeType===1){
  const v=Number(getComputedStyle(n).opacity);if(!isNaN(v))o*=v;n=n.parentElement}
  return o};
const ratio=(a,b)=>{const x=L(a),y=L(b);const hi=Math.max(x,y),lo=Math.min(x,y);return (hi+.05)/(lo+.05)};
const out=[];
for(const el of document.querySelectorAll('body *')){
  if(el.closest('.xterm'))continue;
  if(el.querySelector('*')&&el.childElementCount>0)continue;
  const txt=(el.textContent||'').trim();if(!txt)continue;
  const r=el.getBoundingClientRect();if(r.width<1||r.height<1)continue;
  const cs=getComputedStyle(el);if(cs.visibility==='hidden'||cs.display==='none')continue;
  if(el.closest('[disabled]'))continue;
  let fg=parse(cs.color);if(!fg)continue;
  const bg=bgOf(el);
  const op=opOf(el);
  if(op<.05)continue;
  if(op<1)fg=[fg[0]*op+bg[0]*(1-op),fg[1]*op+bg[1]*(1-op),fg[2]*op+bg[2]*(1-op)];
  const cr=Math.round(ratio(fg,bg)*100)/100;
  if(cr<4.5){
    const id=el.id?'#'+el.id:el.className&&typeof el.className==='string'?'.'+el.className.trim().split(/\\s+/).join('.'):el.tagName;
    out.push({el:id.slice(0,40),txt:txt.slice(0,12),cr:cr,fg:fg.map(Math.round),bg:bg.map(Math.round)});
  }
}
out.sort((a,b)=>a.cr-b.cr);
return {total:out.length,bottom:out.slice(0,12)}})()"""

NAME_FORM = """(()=>{openConnect({host:'10.0.0.9',port:22,user:'root',auth:'password'});
const n=document.getElementById('f-name');
const lab=document.querySelector('label[for="f-name"]');
const r=n?n.getBoundingClientRect():null;
return {exists:!!n,value:n?n.value:null,placeholder:n?n.placeholder:null,
  w:r?Math.round(r.width):0,h:r?Math.round(r.height):0,
  label:lab?lab.textContent.trim():null,
  hint:(document.querySelector('#connect-modal .hint')||{}).textContent||''}})()"""

NAME_LIST = """(()=>{const now=Date.now();
sessionStore.records=[{user:'root',host:'10.0.0.9',port:22,auth:'key',last_used:now-1e6},
                      {user:'ubuntu',host:'192.168.1.44',port:2222,auth:'key',last_used:now-2e6}];
renderSessions();
const rows=[...document.querySelectorAll('.sess-row')];
return {names:rows.map(r=>r.querySelector('.name').textContent),
        keys:rows.map(r=>r.dataset.key),short:rows.map(r=>r.dataset.short),
        tiles:[...document.querySelectorAll('.tile-glyph')].map(t=>t.textContent),
        titles:rows.map(r=>r.title)}})()"""

RENAME = """(()=>{const now=Date.now();
sessionStore.records=[{user:'root',host:'10.0.0.9',port:22,auth:'key',last_used:now-1e6},
                      {user:'ubuntu',host:'192.168.1.44',port:2222,auth:'key',last_used:now-2e6}];
renderSessions();
const key='root@10.0.0.9:22';
const before=sessionStore.records.find(s=>`${s.user}@${s.host}:${s.port}`===key).last_used;
renameSession(key,'生产网关');
const rec=sessionStore.records.find(s=>`${s.user}@${s.host}:${s.port}`===key);
const row=document.querySelector('.sess-row[data-key="'+key+'"]');
renameSession(key,'');
const back=sessionStore.records.find(s=>`${s.user}@${s.host}:${s.port}`===key);
const row2=document.querySelector('.sess-row[data-key="'+key+'"]');
return {name:rec.name,lastUsedKept:rec.last_used===before,
        rowText:row?row.querySelector('.name').textContent:null,
        cleared:'name' in back,rowTextAfterClear:row2?row2.querySelector('.name').textContent:null,
        order:sessionStore.records.map(s=>s.user+'@'+s.host)}})()"""

INLINE_EDIT = """(()=>{const now=Date.now();
sessionStore.records=[{user:'root',host:'10.0.0.9',port:22,auth:'key',last_used:now-1e6}];
renderSessions();
const row=document.querySelector('.sess-row');
startRename(row,sessionStore.records[0]);
const inp=row.querySelector('.name-edit');
const has=!!inp;
if(inp){inp.value='网关 A';inp.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true}))}
return {inputShown:has,inputW:inp?Math.round(inp.getBoundingClientRect().width):0,
        nameAfter:sessionStore.records[0].name,
        rowText:document.querySelector('.sess-row .name')?document.querySelector('.sess-row .name').textContent:null,
        stillEditing:!!document.querySelector('.name-edit')}})()"""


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
        res = r.get("result", {})
        if r.get("exceptionDetails"):
            return {"ERR": str(r["exceptionDetails"].get("text"))[:200]}
        return res.get("value")

    def shot(name):
        r = cmd("Page.captureScreenshot", {"format": "png"})
        d = r.get("data")
        if d:
            p = os.path.join(SHOTS, name + ".png")
            open(p, "wb").write(base64.b64decode(d))
            print("SHOT", p)

    data = {}
    try:
        cmd("Runtime.enable")
        cmd("Page.enable")
        time.sleep(3.2)

        # ① 30 条行高
        ev(SEED30)
        time.sleep(0.6)
        data["rows30"] = ev(ROWH)
        shot("fix-hig-30rows")
        print("① 30 条:", json.dumps(data["rows30"], ensure_ascii=False))

        # ② 对比度：四皮肤 × 两主题
        data["contrast"] = {}
        for skin in ("hig", "fluent", "m3", "ant"):
            for theme in ("dark", "light"):
                ev(f"applySkin('{skin}');applyTheme('{theme}');")
                time.sleep(0.45)
                data["contrast"][f"{skin}-{theme}"] = ev(CONTRAST)
                print(f"② {skin}-{theme}:", json.dumps(data["contrast"][f"{skin}-{theme}"], ensure_ascii=False))

        # ③ 命名
        ev("applySkin('hig');applyTheme('dark');")
        time.sleep(0.3)
        data["nameForm"] = ev(NAME_FORM)
        print("③ 表单:", json.dumps(data["nameForm"], ensure_ascii=False))
        shot("fix-connect-name")

        ev("document.getElementById('connect-modal').classList.remove('open')")
        time.sleep(0.2)
        data["nameList"] = ev(NAME_LIST)
        print("③ 列表:", json.dumps(data["nameList"], ensure_ascii=False))
        shot("fix-names-list")

        data["rename"] = ev(RENAME)
        print("③ 重命名:", json.dumps(data["rename"], ensure_ascii=False))

        data["inlineEdit"] = ev(INLINE_EDIT)
        print("③ 行内编辑:", json.dumps(data["inlineEdit"], ensure_ascii=False))
        shot("fix-renamed")

    finally:
        try:
            ws.close()
        except Exception:
            pass
        proc.terminate()
        os.makedirs(os.path.dirname(OUT), exist_ok=True)
        with open(OUT, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        print("WROTE", OUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
