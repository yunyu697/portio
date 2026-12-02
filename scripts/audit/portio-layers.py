"""Portio 界面自查 · 覆盖层穷举（A 阶段）。

对 14 个覆盖层逐个实测，不抽样：
role / aria-modal / aria-labelledby / 首焦点 / 真实按键 Tab 正反向序列 /
Esc（CDP 真按键）/ 遮罩点击（CDP 真鼠标）/ 关闭钮 / 关闭后焦点归还 / 背景滚动锁定。
可达性分级：reachable（真实入口）/ injected（真实入口不可达，仅结构+行为探测）。
"""
from __future__ import annotations

import json
import os
import subprocess
import time
import urllib.request

from websocket import create_connection

EXE = os.environ.get("PORTIO_EXE") or r"C:\Users\Tyler Zhang\AppData\Local\Portio\portio-app.exe"
PORT = 9711
OUT = r"C:\Users\Tyler Zhang\Doubao\chats\2026-11-17\new-chat\portio\ui\_design\audit-layers.json"

RESET = """(()=>{
document.querySelectorAll('.modal').forEach(m=>m.classList.remove('open'));
document.querySelectorAll('.dd-menu,.menu').forEach(m=>m.hidden=true);
document.querySelectorAll('[aria-expanded]').forEach(e=>e.setAttribute('aria-expanded','false'));
const c=document.getElementById('compose'); if(c) c.hidden=true;
const k=document.getElementById('keys-modal'); if(k) k.classList.remove('open');
return 1})()"""

STATE = """(id=>{
const L=document.getElementById(id);
if(!L) return {err:'missing'};
const cs=getComputedStyle(L),r=L.getBoundingClientRect();
const open=L.classList.contains('open')||L.hidden===false&&cs.display!=='none';
const ae=document.activeElement;
const inL=e=>!!e&&e!==document.body&&L.contains(e);
const d=e=>e?({id:e.id||null,tag:e.tagName.toLowerCase(),txt:((e.innerText||e.value||'').trim().replace(/\\s+/g,' ').slice(0,20))||null,val:e.getAttribute&&e.getAttribute('data-value'),in:inL(e)}):null;
const sheet=L.querySelector('.sheet')||L;
const sr=sheet.getBoundingClientRect();
const labelled=L.getAttribute('aria-labelledby');
return {
 id:id, open:!!open, vis:r.width>0&&r.height>0&&cs.display!=='none'&&cs.visibility!=='hidden',
 role:L.getAttribute('role'), ariaModal:L.getAttribute('aria-modal'), ariaLabel:L.getAttribute('aria-label'),
 labelledBy:labelled, labelledByExists:labelled?!!document.getElementById(labelled):null,
 labelText:labelled&&document.getElementById(labelled)?(document.getElementById(labelled).textContent||'').trim().slice(0,30):null,
 hasHeading:!!(L.querySelector('h1,h2,h3,[role="heading"]')),
 focusables:[...L.querySelectorAll('a[href],button,input,select,textarea,[tabindex]:not([tabindex="-1"])')]
   .filter(e=>{const q=e.getBoundingClientRect();return q.width>0&&q.height>0&&!e.disabled&&getComputedStyle(e).display!=='none'})
   .map(e=>e.id||e.tagName.toLowerCase()),
 nFocusable:[...L.querySelectorAll('a[href],button,input,select,textarea,[tabindex]:not([tabindex="-1"])')]
   .filter(e=>{const q=e.getBoundingClientRect();return q.width>0&&q.height>0&&!e.disabled&&getComputedStyle(e).display!=='none'}).length,
 firstFocus:d(ae),
 bodyOverflow:getComputedStyle(document.body).overflow,
 htmlOverflow:getComputedStyle(document.documentElement).overflow,
 bgInert:!!(document.querySelector('.main')&&document.querySelector('.main').inert),
 bgAriaHidden:document.querySelector('.main')?document.querySelector('.main').getAttribute('aria-hidden'):null,
 sheetBox:[Math.round(sr.left),Math.round(sr.top),Math.round(sr.width),Math.round(sr.height)],
 layerBox:[Math.round(r.left),Math.round(r.top),Math.round(r.width),Math.round(r.height)],
 zIndex:cs.zIndex
};})"""

ACTIVE = "(()=>{const a=document.activeElement;if(!a)return null;return {id:a.id||null,tag:a.tagName.toLowerCase(),cls:String(a.className||'').slice(0,24),txt:((a.innerText||a.value||'').trim().replace(/\\s+/g,' ').slice(0,16))||null,val:a.getAttribute&&a.getAttribute('data-value')}})()"

IN_LAYER = "(()=>{const L=document.getElementById('%s');const a=document.activeElement;return !!(a&&L&&L.contains(a)&&a!==document.body)})()"

# (层 id, 打开表达式, 可达性, 说明)
LAYERS = [
    ("connect-modal", "openConnect()", "reachable", "标题栏「新建连接」/ Ctrl+N"),
    ("auth-menu", "openConnect();document.getElementById('auth-trigger').click()", "reachable", "连接弹层内认证方式下拉"),
    ("group-modal", "openGroupModal({user:'root',host:'h.lan',port:22,name:'样例组'})", "reachable", "会话右键「移到分组」"),
    ("rule-modal", "openRuleModal(true)", "reachable", "设置内转发规则 / 规则入口"),
    ("settings-modal", "toggleSettings(true)", "reachable", "标题栏齿轮 + 状态栏齿轮（两处）"),
    ("keys-modal", "toggleKeys(true)", "reachable", "Ctrl+/ 或状态栏"),
    ("update-modal", "openUpdateModal()", "reachable", "设置内「检查更新」"),
    ("compose", "openCompose(true)", "reachable", "撰写多行命令"),
    ("import-menu", "document.getElementById('btn-import').click()", "reachable", "会话栏顶部「导入」"),
    ("chmod-modal", "document.getElementById('chmod-modal').classList.add('open')", "injected", "需已连接 + 远端文件项"),
    ("sync-modal", "document.getElementById('sync-modal').classList.add('open')", "injected", "需已连接 + 两侧目录"),
    ("forward-modal", "document.getElementById('forward-modal').classList.add('open')", "injected", "需已连接会话"),
    ("dirpick-modal", "document.getElementById('dirpick-modal').classList.add('open')", "injected", "会拉起原生目录框，禁用真实入口"),
]

CLOSE_ALL = """(()=>{document.querySelectorAll('.modal').forEach(m=>m.classList.remove('open'));
document.querySelectorAll('.dd-menu,.menu').forEach(m=>m.hidden=true);
const c=document.getElementById('compose'); if(c) c.hidden=true;return 1})()"""

CLOSE_BTN_PROBE = """(id=>{const L=document.getElementById(id);
return [...L.querySelectorAll('button')].map(b=>({id:b.id||null,txt:(b.innerText||'').trim().slice(0,14),cls:String(b.className||'').slice(0,20)}))
.filter(o=>/关闭|取消|close|cancel|知道了|完成|确定/i.test((o.txt||'')+(o.id||'')));})"""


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
        if "exceptionDetails" in r:
            d = r["exceptionDetails"]
            return {"ERR": str((d.get("exception") or {}).get("description") or d.get("text"))[:300]}
        return r.get("result", {}).get("value")

    def key(k, vk, shift=False):
        base = {"key": k, "code": k, "windowsVirtualKeyCode": vk, "nativeVirtualKeyCode": vk,
                "modifiers": 8 if shift else 0}
        cmd("Input.dispatchKeyEvent", dict(base, type="rawKeyDown"))
        cmd("Input.dispatchKeyEvent", dict(base, type="keyUp"))

    def click(x, y):
        cmd("Input.dispatchMouseEvent", {"type": "mousePressed", "x": x, "y": y, "button": "left", "clickCount": 1})
        time.sleep(0.05)
        cmd("Input.dispatchMouseEvent", {"type": "mouseReleased", "x": x, "y": y, "button": "left", "clickCount": 1})

    res = {"layers": [], "meta": {}}
    try:
        cmd("Runtime.enable")
        cmd("Page.enable")
        time.sleep(3.5)
        res["meta"]["viewport"] = ev("({w:innerWidth,h:innerHeight,skin:document.documentElement.dataset.skin,theme:document.documentElement.dataset.theme})")
        # 统一基线：HIG 深色，展开
        ev("applySkin('hig');applyTheme('dark');setFoldUI(false)")
        time.sleep(0.5)

        for lid, opener, reach, note in LAYERS:
            ev(CLOSE_ALL)
            ev("document.activeElement&&document.activeElement.blur&&document.activeElement.blur()")
            time.sleep(0.25)
            ev(opener)
            time.sleep(0.5)
            st = ev(f"({STATE})('{lid}')") or {}
            rec = {"id": lid, "reachable": reach, "note": note, "state": st,
                   "closeBtns": ev(f"({CLOSE_BTN_PROBE})('{lid}')")}
            if isinstance(st, dict) and st.get("open"):
                # 正向 Tab：真实按键 24 次，找第一次跑出层
                seq = []
                escaped_at = None
                inside_hist = []
                for i in range(24):
                    key("Tab", 9)
                    a = ev(ACTIVE) or {}
                    inl = ev(IN_LAYER % lid)
                    inside_hist.append(bool(inl))
                    if len(seq) < 8:
                        seq.append(a.get("id") or a.get("val") or a.get("tag"))
                    if escaped_at is None and inl is False:
                        escaped_at = i + 1
                        if len(seq) < 8:
                            seq.append("→OUT:" + str(a.get("id") or a.get("tag")))
                rec["tab"] = {"firstEscapeAt": escaped_at, "seq": seq,
                              "nInside": sum(1 for x in inside_hist if x), "nSteps": 24}
                # 反向 Shift+Tab 8 次
                back_esc = None
                for i in range(8):
                    key("Tab", 9, shift=True)
                    if ev(IN_LAYER % lid) is False and back_esc is None:
                        back_esc = i + 1
                rec["shiftTab"] = {"firstEscapeAt": back_esc, "nSteps": 8}
                # Esc：先重新聚焦层内首个可聚焦元素
                ev(f"""(()=>{{const L=document.getElementById('{lid}');
const f=L.querySelector('a[href],button,input,select,textarea,[tabindex]:not([tabindex="-1"])');
if(f)f.focus();return document.activeElement.id||1}})()""")
                time.sleep(0.15)
                key("Escape", 27)
                time.sleep(0.35)
                es = ev(f"(()=>{{const L=document.getElementById('{lid}');return {{hasOpen:L.classList.contains('open'),hidden:L.hidden===true}}}})()") or {}
                rec["escState"] = es
                # 模态按 open class 判；menu / compose 按 hidden 判
                rec["escClosed"] = (not es.get("hasOpen")) if lid not in ("import-menu", "auth-menu", "compose") else bool(es.get("hidden"))
                # 若 Esc 已关，重开再测遮罩；否则直接测遮罩
                if not rec["escClosed"]:
                    pass
                else:
                    ev(opener)
                    time.sleep(0.4)
                # 遮罩点击
                box = rec.get("state", {}).get("layerBox") or [0, 0, 100, 100]
                sbox = rec.get("state", {}).get("sheetBox") or box
                px = max(box[0] + 4, sbox[0] - 14)
                py = int(box[1] + box[3] / 2)
                if px < box[0] + 2 or px > box[0] + box[2] - 2:
                    px, py = box[0] + 4, box[1] + 4
                click(px, py)
                time.sleep(0.35)
                rec["backdropClick"] = {"pt": [px, py],
                                        "closed": ev(f"!document.getElementById('{lid}').classList.contains('open')") is True}
                # 关闭钮
                if rec["closeBtns"]:
                    bid = (rec["closeBtns"][0].get("id") or "")
                    if bid:
                        ev(f"document.getElementById('{bid}').click()")
                        time.sleep(0.3)
                        still = ev(f"document.getElementById('{lid}').classList.contains('open')") is True
                        rec["closeBtnWorks"] = (not still) if not rec["backdropClick"]["closed"] else None
                rec["afterCloseFocus"] = ev(ACTIVE)
                # 焦点环：层内每个可聚焦元素 focus 后读 outline / box-shadow
                rec["focusRing"] = ev(f"""(()=>{{const L=document.getElementById('{lid}');
const out=[];for(const e of [...L.querySelectorAll('a[href],button,input,select,textarea,[tabindex]:not([tabindex="-1"])')].slice(0,16)){{
 const q=e.getBoundingClientRect();if(!(q.width>0&&q.height>0)||e.disabled)continue;
 e.focus();const c=getComputedStyle(e);
 out.push({{el:e.id||e.tagName.toLowerCase(),outline:c.outlineStyle+' '+c.outlineWidth+' '+c.outlineColor,shadow:(c.boxShadow||'').slice(0,40),visible:c.outlineStyle!=='none'&&parseFloat(c.outlineWidth)>=1||(c.boxShadow||'')!=='none'}});}}
return out.filter(o=>!o.visible).map(o=>o.el)}})()""")
                # 欠账统计
                rec["gaps"] = {
                    "noRoleDialog": st.get("role") != "dialog" and st.get("role") != "alertdialog",
                    "noAriaModal": st.get("ariaModal") != "true",
                    "noName": not (st.get("ariaLabel") or st.get("labelledByExists") or st.get("hasHeading")),
                    "noFocusTrap": rec["tab"]["firstEscapeAt"] is not None,
                    "escBroken": not rec["escClosed"],
                    "backdropBroken": not rec["backdropClick"]["closed"],
                    "firstFocusOutside": st.get("firstFocus") and st["firstFocus"].get("in") is False,
                    "bgNotLocked": st.get("bodyOverflow") == "visible" and st.get("htmlOverflow") == "visible",
                    "noFocusRing": bool(rec["focusRing"]),
                }
            res["layers"].append(rec)
            print(f"[{lid}] open={st.get('open')} esc={rec.get('escClosed')} tabEsc={rec.get('tab',{}).get('firstEscapeAt')} "
                  f"backdrop={rec.get('backdropClick',{}).get('closed')} gaps={sum(v for v in (rec.get('gaps') or {}).values() if v)}")
            ev(CLOSE_ALL)
            time.sleep(0.25)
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
