"""Portio 界面自查 · 矩阵 / 视口 / 规模穷举（B+C+D）。

B：4 皮肤 × 2 主题 × 折叠/展开 = 16 态。
C：视口全断点 × 4 皮肤 × 折叠/展开（窄窗会被断点强制折叠，单独标注 forced）。
D：会话 0/1/8/30 × 4 皮肤 × 折叠/展开。
判据：对比度与溢出按真实 UI 元素全量算（排除终端渲染域 .xterm，排除被祖先裁剪的装饰层），
同一 (元素,前景,背景) 组合聚合计数，不再逐元素刷屏。
"""
from __future__ import annotations

import json
import os
import subprocess
import time
import urllib.request

from websocket import create_connection

EXE = os.environ.get("PORTIO_EXE") or r"C:\Users\Tyler Zhang\AppData\Local\Portio\portio-app.exe"
PORT = 9719
OUT = r"C:\Users\Tyler Zhang\Doubao\chats\2026-11-17\new-chat\portio\ui\_design\audit-matrix.json"

SKINS = ["hig", "fluent", "m3", "ant"]
THEMES = ["dark", "light"]
VIEWPORTS = [(1180, 690), (1120, 690), (1100, 690), (1099, 690), (1040, 690), (980, 690),
             (900, 690), (899, 690), (820, 690), (1180, 560), (1180, 559)]
SIZES = [0, 1, 8, 30]

SEED = """(n=>{const now=Date.now();const R=(u,h,p,nm,a)=>({user:u,host:h,port:p,name:nm,auth:'key',last_used:now-a});
const base=[['root','10.0.0.222',22,'测试机 7B18'],['ubuntu','192.168.1.44',2222,''],
['deploy','web-prod-01.corp.internal',22,'线上 Web 生产'],['deploy','web-prod-02',22,''],
['admin','db-primary.internal.corp.example.com',22,'数据库主库-华东'],
['git','gitlab.lan',22,'GitLab'],['ops','10.0.0.10',22,'PVE 宿主机'],['root','nas.lan',22,'NAS']];
const out=[];for(let i=0;i<n;i++){const b=base[i%8];
 out.push(R(b[0]+(i>7?i:''),b[1]+(i>7?('.'+i):''),b[2],b[3]+(i>7?(' '+(i+1)):''),i*36e5));}
sessionStore.records=out;renderSessions();return out.length})"""

GEO = r"""(()=>{const b=s=>{const e=document.querySelector(s);if(!e)return null;const r=e.getBoundingClientRect();
return [Math.round(r.left),Math.round(r.top),Math.round(r.width),Math.round(r.height)]};
const m=document.querySelector('.main');const pin=document.getElementById('btn-sess-pin');
const sc=document.getElementById('session-count');
const setGear=document.getElementById('btn-settings'), topGear=document.getElementById('btn-settings-top');
const rb=e=>{if(!e)return null;const r=e.getBoundingClientRect();return [Math.round(r.width),Math.round(r.height)]};
return {vw:innerWidth,vh:innerHeight,cls:m.className,pinned:m.dataset.sessPinned,open:m.dataset.sessOpen,
 sidebar:b('.sidebar'),rail:b('.rail'),sessMain:b('.sess-main'),stage:b('.stage'),status:b('.statusbar'),
 railCss:getComputedStyle(document.querySelector('.rail')).width,
 pins:{vis:!pin.hidden&&pin.getBoundingClientRect().width>0,w:Math.round(pin.getBoundingClientRect().width),
   hidden:pin.hidden,tabIndex:pin.tabIndex,ariaHidden:pin.getAttribute('aria-hidden'),display:getComputedStyle(pin).display},
 count:{txt:sc?sc.textContent:null,disp:sc?getComputedStyle(sc).display:null,w:sc?Math.round(sc.getBoundingClientRect().width):null,
   ariaHidden:sc?sc.getAttribute('aria-hidden'):null},
 geats:{top:rb(topGear),bottom:rb(setGear)},
 tiles:document.querySelectorAll('.rail-tile').length,
 tile0:b('.rail-tile'), tileKids:(()=>{const t=document.querySelector('.rail-tile');return t?[...t.children].map(c=>c.className):[]})(),
 more:(()=>{const x=document.querySelector('.rail-more');return x?{txt:x.innerText.trim(),w:Math.round(x.getBoundingClientRect().width)}:null})()}})()"""

SCAN = r"""(()=>{
const VIS=e=>{const r=e.getBoundingClientRect(),cs=getComputedStyle(e);
 return r.width>0&&r.height>0&&cs.display!=='none'&&cs.visibility!=='hidden'&&+cs.opacity>0.05;};
const inTerm=e=>!!e.closest('.xterm,.xterm-helper-textarea,.xterm-screen,.xterm-viewport');
const NM=e=>(e.getAttribute('aria-label')||e.getAttribute('title')||(e.innerText||'').trim()||e.value||'').replace(/\s+/g,' ').slice(0,40);
const box=e=>{const r=e.getBoundingClientRect();return [Math.round(r.left),Math.round(r.top),Math.round(r.width),Math.round(r.height)]};
const clipAnc=e=>{let n=e.parentElement;while(n&&n!==document.documentElement){const c=getComputedStyle(n);
 if(/hidden|clip|auto|scroll/.test(c.overflow+c.overflowX+c.overflowY))return true;n=n.parentElement;}return false;};
const cs=getComputedStyle(document.documentElement);
const alphaOf=c=>{const m=String(c).match(/[\d.]+/g);if(!m)return 0;return m.length>3?+m[3]:1};
const rgbOf=c=>{const s=String(c);const m=s.match(/[\d.]+/g);if(!m)return null;
 const v=[+m[0],+m[1],+m[2]];const isColor=s.startsWith('color(');
 return isColor?v.map(x=>x<=1?x*255:x):v};
const L=c=>{const v=rgbOf(c);if(!v)return null;const f=x=>{x/=255;return x<=.03928?x/12.92:Math.pow((x+.055)/1.055,2.4)};
 return .2126*f(v[0])+.7152*f(v[1])+.0722*f(v[2])};
const ratio=(a,b)=>{const x=L(a),y=L(b);if(x===null||y===null)return null;const hi=Math.max(x,y),lo=Math.min(x,y);return +((hi+.05)/(lo+.05)).toFixed(2)};
const bgOf=e=>{let n=e,stack=[];while(n){const c=getComputedStyle(n).backgroundColor;const a=alphaOf(c);
 if(a>0.02){if(a>=0.95)return c;stack.push(c)}n=n.parentElement}
 return stack.length?stack[stack.length-1]:getComputedStyle(document.body).backgroundColor};

const map=new Map();
for(const e of document.querySelectorAll('body *')){
  if(!VIS(e)||inTerm(e))continue;
  const own=[...e.childNodes].some(n=>n.nodeType===3&&n.textContent.trim());
  if(!own)continue;
  const c=getComputedStyle(e);const fg=c.color,bg=bgOf(e);
  const size=parseFloat(c.fontSize),bold=+c.fontWeight>=600;
  const need=(size>=18.66||(bold&&size>=14))?3:4.5;
  const r=ratio(fg,bg);
  if(r===null||r>=need)continue;
  const k=(e.className||e.tagName)+'|'+fg+'|'+bg;
  const cur=map.get(k)||{cls:String(e.className||e.tagName).slice(0,30),fg,bg,ratio:r,need,count:0,sample:''};
  cur.count++; if(!cur.sample)cur.sample=(e.innerText||'').trim().replace(/\s+/g,' ').slice(0,16);
  map.set(k,cur);
}
const lowContrast=[...map.values()].sort((a,b)=>a.ratio-b.ratio);

const om=new Map();
for(const e of document.querySelectorAll('body *')){
  if(!VIS(e)||inTerm(e))continue;
  const r=e.getBoundingClientRect();
  const dR=r.right-innerWidth,dL=-r.left,dB=r.bottom-innerHeight;
  if(dR<=0.5&&dL<=0.5&&dB<=0.5)continue;
  if(clipAnc(e))continue;
  const k=(e.className||e.tagName)+'|'+(dR>0.5?'R':'')+(dL>0.5?'L':'')+(dB>0.5?'B':'');
  const cur=om.get(k)||{el:(e.id||String(e.className).split(' ')[0]||e.tagName).slice(0,26),
    overR:Math.round(dR),overL:Math.round(dL),overB:Math.round(dB),count:0,w:Math.round(r.width)};
  cur.count++;om.set(k,cur);
}
const overflow=[...om.values()];

const selfOver=[...document.querySelectorAll('.titlebar,.sidebar,.rail,.sess-main,.stage,.pane,.statusbar,.hz,.toolbar,.files,.sheet,.modal')]
 .filter(VIS).map(e=>{const d=e.scrollWidth-e.clientWidth;return d>2?{el:(e.id||String(e.className).split(' ')[0]),d}:null}).filter(Boolean);

const cm=new Map();
for(const e of document.querySelectorAll('.sidebar *,.statusbar *,.titlebar *,.pane.files *,.files *')){
  if(!VIS(e)||inTerm(e))continue;
  const c=getComputedStyle(e);
  const own=[...e.childNodes].some(n=>n.nodeType===3&&n.textContent.trim());
  if(!own)continue;
  if(e.scrollWidth-e.clientWidth>1&&(c.overflow==='hidden'||c.textOverflow==='ellipsis'||c.overflow==='clip')){
    const k=(e.className||e.tagName)+'|'+(e.innerText||'').trim().slice(0,12);
    cm.set(k,(cm.get(k)||0)+1);
  }
}
const clipped=[...cm.entries()].map(([k,c])=>{const [el,txt]=k.split('|');return {el,txt,count:c}});

const SEL='button,a[href],input,select,textarea,[role="button"],[role="tab"],[role="menuitem"],[role="option"],[tabindex]:not([tabindex="-1"])';
const inter=[...document.querySelectorAll(SEL)].filter(e=>VIS(e)&&!inTerm(e));
const noName=inter.filter(e=>!NM(e)).map(e=>(e.tagName.toLowerCase()+'.'+String(e.className).split(' ')[0]+(e.id?('#'+e.id):'')).slice(0,40));
const small=inter.map(e=>{const b=box(e);return {n:(e.id||NM(e)||e.tagName).slice(0,26),w:b[2],h:b[3]}}).filter(o=>o.w>0&&o.h>0&&(o.w<24||o.h<24));

const toks={};
['--panel-pad','--pad-x','--panel-rail','--panel-tile-bg','--panel-tile-hover','--panel-hover','--panel-pill-w','--panel-pill-h','--inset-row','--panel-gap','--text','--text-2','--text-3','--accent','--surface','--surface-2','--surface-3'].forEach(k=>toks[k]=cs.getPropertyValue(k).trim());

let tileTok=null;
const t0=document.querySelector('.rail-tile');
if(t0&&VIS(t0)){const bf=getComputedStyle(t0,'::before');
 tileTok={bg:bf.backgroundColor,a:alphaOf(bf.backgroundColor),w:bf.width,h:bf.height,r:bf.borderRadius};}

const rows=[...document.querySelectorAll('.sess-row')];
const rowA11y=rows.slice(0,3).map(r=>({ti:r.tabIndex,role:r.getAttribute('role'),label:r.getAttribute('aria-label'),
 sel:r.getAttribute('aria-selected'),tab:r.getAttribute('tabindex')}));

const noRing=[];
for(const e of inter.slice(0,140)){e.focus();const c=getComputedStyle(e);
 const has=(c.outlineStyle!=='none'&&parseFloat(c.outlineWidth)>=1)||(c.boxShadow&&c.boxShadow!=='none');
 if(!has)noRing.push((e.id||NM(e)||e.tagName).slice(0,26));}
document.activeElement&&document.activeElement.blur&&document.activeElement.blur();

return {toks,tileTok,rowA11y,
 lowContrast:lowContrast.slice(0,50),lowContrastN:lowContrast.length,
 lowContrastElsN:lowContrast.reduce((a,b)=>a+b.count,0),
 overflow:overflow.slice(0,40),overflowN:overflow.length,
 selfOver,clipped:clipped.slice(0,40),clippedN:clipped.length,
 interN:inter.length,noName,noNameN:noName.length,small:small.slice(0,30),smallN:small.length,noRing,noRingN:noRing.length};})()"""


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
            d = r["exceptionDetails"]
            return {"ERR": str((d.get("exception") or {}).get("description") or d.get("text"))[:400]}
        return r.get("result", {}).get("value")

    def set_state(skin, theme, fold):
        ev(f"applySkin('{skin}');applyTheme('{theme}')")
        time.sleep(0.28)
        ev(f"applyFold({str(fold).lower()})")
        time.sleep(0.42)
        return ev("document.querySelector('.main').classList.contains('collapsed')")

    res = {"B": {}, "C": {}, "D": {}, "bad": [], "errs": []}
    try:
        cmd("Runtime.enable")
        cmd("Page.enable")
        time.sleep(3.5)
        ev(SEED + "(8)")
        time.sleep(0.4)

        for skin in SKINS:
            for theme in THEMES:
                for fold in (False, True):
                    actual = set_state(skin, theme, fold)
                    key = f"{skin}-{theme}-{'fold' if fold else 'open'}"
                    if actual != fold:
                        res["bad"].append({"key": key, "want": fold, "got": actual})
                    s = ev(SCAN)
                    g = ev(GEO)
                    if isinstance(g, dict):
                        s["geo"] = g
                    if fold:
                        hb = ev("(()=>{const t=document.querySelector('.rail-tile');if(!t)return null;const r=t.getBoundingClientRect();return [Math.round(r.left+r.width/2),Math.round(r.top+r.height/2)]})()")
                        if isinstance(hb, list):
                            cmd("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": hb[0], "y": hb[1]})
                            time.sleep(0.28)
                            s["hoverBefore"] = ev("(()=>{const t=document.querySelector('.rail-tile');if(!t)return null;const c=getComputedStyle(t,'::before');return {bg:c.backgroundColor,w:c.width}})()")
                            cmd("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": 4, "y": 4})
                    res["B"][key] = s
                    gg = (g or {})
                    print("B", key, "fold=", actual, "rail=", (gg.get("rail") or [0, 0, 0])[2],
                          "side=", (gg.get("sidebar") or [0, 0, 0])[2], "lowC=", (s or {}).get("lowContrastN"),
                          "of=", (s or {}).get("overflowN"), "clip=", (s or {}).get("clippedN"))
                    time.sleep(0.1)

        for (w, h) in VIEWPORTS:
            # 先在旧视口回到「用户手动展开」，再切视口，看断点是否强制折叠
            ev("applyFold(false)")
            time.sleep(0.3)
            cmd("Emulation.setDeviceMetricsOverride", {"width": w, "height": h, "deviceScaleFactor": 1, "mobile": False})
            time.sleep(0.6)
            ev("applySkin('hig')")
            time.sleep(0.3)
            bp = ev(GEO)
            res["C"][f"{w}x{h}-breakpoint"] = {"geo": bp}
            print("C", f"{w}x{h}", "bp cls=", (bp or {}).get("cls"),
                  "pin=", ((bp or {}).get("pins") or {}).get("vis"),
                  "rail=", ((bp or {}).get("rail") or [0, 0, 0])[2],
                  "side=", ((bp or {}).get("sidebar") or [0, 0, 0])[2])
            for skin in SKINS:
                for fold in (False, True):
                    actual = set_state(skin, "dark", fold)
                    g = ev(GEO)
                    key = f"{w}x{h}-{skin}-{'fold' if fold else 'open'}"
                    res["C"][key] = {"geo": g, "wantFold": fold, "actualFold": actual}
            print("C", f"{w}x{h}", "ok")

        cmd("Emulation.clearDeviceMetricsOverride")
        time.sleep(0.4)
        for size in SIZES:
            ev(SEED + f"({size})")
            time.sleep(0.4)
            for skin in SKINS:
                for fold in (False, True):
                    actual = set_state(skin, "dark", fold)
                    d = ev("""(()=>{const t=[...document.querySelectorAll('.rail-tile')];
const rows=[...document.querySelectorAll('.sess-row')];
const more=document.querySelector('.rail-more');
const sm=document.querySelector('.sess-main');
return {tiles:t.length,rows:rows.length,rowH:rows.length?Math.round(rows[0].getBoundingClientRect().height):null,
 more:more?more.innerText.trim():null,moreVis:!!more&&more.getBoundingClientRect().width>0,
 sessH:Math.round(sm.getBoundingClientRect().height),scrollY:sm.scrollHeight-sm.clientHeight,
 tileKids:t.length?[...t[0].children].map(c=>c.className):[],
 tileUniq:t.length?new Set(t.map(x=>x.textContent.trim())).size:0,
 moreCount:t.length>0?Math.max(0,rows.length-t.length):0,
 over:[...document.querySelectorAll('.sidebar,.rail,.sess-main')].map(e=>e.scrollWidth-e.clientWidth)}})()""")
                    res["D"][f"{size}-{skin}-{'fold' if fold else 'open'}"] = {"d": d, "actualFold": actual}
            print("D", size, "ok")
    except Exception as e:
        res["errs"].append(repr(e))
        print("ERR", repr(e))
    finally:
        try:
            ws.close()
        except Exception:
            pass
        proc.terminate()
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    print("WROTE", OUT, "bad=", res["bad"], "errs=", res["errs"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
