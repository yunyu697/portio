"""可用性走查：真窗口点一遍「能不能干活」，不只看"能起来"。

为什么单独有这个脚本：A50/A51 只证明 exe 能起、能装；RC9 那次就是门禁全绿、
用户打开却"根本没法操作"——后来查到 `.views` 这层空容器 absolute 盖住整个门厅，
鼠标点输入框、连接钮、最近连接全部被它吃掉，只有自动聚焦的输入框还能敲字。

所以这里第一条就是命中测试：elementFromPoint 必须落在控件自身或它的子节点上，
"看得见但点不着"要当场红，而不是等用户来骂。其余按操作顺序断言：新建表单能开能填、
设置能切主题与配色、已知主机能看、导入有反馈、快捷键在位。

退出码 0 = 全过。用 PORTIO_EXE 指向待测 exe（默认取安装目录那份）。
"""

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.request

import websocket

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vdesktop  # noqa: E402

EXE = os.environ.get("PORTIO_EXE") or os.path.join(os.environ["LOCALAPPDATA"], "Portio", "portio-app.exe")
PORT = 9411


class Cdp:
    def __init__(self, ws_url):
        # 超时给 env 覆盖：慢机上一条 awaitPromise 的 eval（例如连接整套握手 +
        # sftp_home + 日志落点）超过 20s 就会把整条 CDP 连接带崩，看起来像"应用卡死"，
        # 实际只是这一条没回。要判真卡死请看 PORTIO_CDP_TIMEOUT 之外的证据。
        self.ws_url = ws_url
        self.ws = websocket.create_connection(
            ws_url, timeout=float(os.environ.get("PORTIO_CDP_TIMEOUT", "20")))
        self.n = 0

    def _reconnect(self):
        """CDP 那条 websocket 卡死/断了就重连一次。

        渲染进程偶发停顿会把 eval 的 awaitPromise 拖过 timeout，websocket 随后报
        Connection timed out；页面本身没死（同一条会话还在跑 shell），只是这条调试通道
        废了。以前这种情况整轮门禁直接判红收工，看着像应用挂了。现在重连再问一遍。
        """
        try:
            self.ws.close()
        except Exception:
            pass
        deadline = time.time() + 10
        while True:
            try:
                self.ws = websocket.create_connection(
                    self.ws_url, timeout=float(os.environ.get("PORTIO_CDP_TIMEOUT", "20")))
                return True
            except Exception:
                if time.time() > deadline:
                    return False
                time.sleep(0.5)

    def call(self, method, params=None):
        for attempt in (0, 1):
            self.n += 1
            payload = json.dumps({"id": self.n, "method": method, "params": params or {}})
            try:
                self.ws.send(payload)
                while True:
                    msg = json.loads(self.ws.recv())
                    if msg.get("id") == self.n:
                        if "error" in msg:
                            raise RuntimeError(msg["error"])
                        return msg.get("result", {})
            except websocket.WebSocketTimeoutException:
                if attempt or not self._reconnect():
                    raise
                print("  (CDP 卡住 → 重连后重试一次)", flush=True)
            except (websocket.WebSocketConnectionClosedException, ConnectionResetError, OSError):
                if attempt or not self._reconnect():
                    raise
                print("  (CDP 断开 → 重连后重试一次)", flush=True)

    def eval(self, expr):
        r = self.call("Runtime.evaluate", {"expression": expr, "returnByValue": True, "awaitPromise": True})
        if r.get("exceptionDetails"):
            return {"__error": str(r["exceptionDetails"])}
        return r["result"].get("value")

    def rect(self, selector):
        return self.eval(
            "(()=>{const el=document.querySelector(%r);if(!el||!el.offsetParent)return null;"
            "const r=el.getBoundingClientRect();return [r.x+r.width/2,r.y+r.height/2];})()" % selector
        )

    def click(self, selector, wait=2.5):
        """点之前先等控件真的落位：面板有过渡，冷启动时 0.6s 的固定等待会点空。

        等的是 offsetParent 非空（置灰、隐藏、过渡中的那一刻都算没落位），
        超过 wait 秒还没落位才判「点不到」——原来一测就抛，冷启动下会误红。
        """
        box = None
        deadline = time.time() + wait
        while True:
            box = self.rect(selector)
            if box or time.time() >= deadline:
                break
            time.sleep(0.05)
        if not box:
            raise RuntimeError(f"点不到 {selector}")
        for kind in ("mousePressed", "mouseReleased"):
            self.call("Input.dispatchMouseEvent", {"type": kind, "x": box[0], "y": box[1], "button": "left", "clickCount": 1})

    def type_into(self, selector, text):
        self.click(selector)
        self.call("Input.insertText", {"text": text})

    def hit_ok(self, selector):
        """这个控件在它自己的中心点上，能不能真的接到鼠标。"""
        return self.eval(
            "(()=>{const el=document.querySelector(%r);if(!el||!el.offsetParent)return false;"
            "const r=el.getBoundingClientRect();"
            "const hit=document.elementFromPoint(r.x+r.width/2,r.y+r.height/2);"
            "return !!hit && (hit===el || el.contains(hit));})()" % selector
        )


def wait_target(port, title="Portio", timeout=30):
    end = time.time() + timeout
    while time.time() < end:
        try:
            raw = urllib.request.urlopen(f"http://127.0.0.1:{port}/json", timeout=2).read()
            for item in json.loads(raw):
                if item.get("title") == title:
                    return item["webSocketDebuggerUrl"]
        except Exception:
            pass
        time.sleep(0.4)
    raise SystemExit(f"{timeout}s 内没等到 {title} 的调试口")


def main():
    ap = argparse.ArgumentParser(description="Portio 现行界面可用性走查")
    ap.add_argument("--json", metavar="PATH", help="把逐条结果落成 JSON（供 rc.py 分组读取）")
    args = ap.parse_args()
    if not os.path.isfile(EXE):
        raise SystemExit(f"没有待测 exe：{EXE}")

    env = dict(os.environ)
    env["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = f"--remote-debugging-port={PORT}"

    # 私有桌面：窗口与 WebView2 都在里面，屏幕上看不到、不抢焦点（CDP 与截图照旧）
    proc = vdesktop.popen([EXE], env=env)
    checks = []
    try:
        cdp = Cdp(wait_target(PORT))
        cdp.call("Page.enable")
        cdp.call("Runtime.enable")
        time.sleep(1.2)
        saved_settings = cdp.eval("JSON.stringify(readSettings())")
        group = "shell"

        def check(name, ok, detail=""):
            checks.append({"name": name, "ok": bool(ok), "detail": detail, "group": group})

        # 0) 命中测试：门厅三件套必须点得着（RC9 就是这儿全被 .views 吃掉）
        for sel, label in (("#go", "门厅输入框"), ("#btn-connect", "连接按钮"), ("#btn-new", "新建连接")):
            check(f"{label}能接到鼠标", cdp.hit_ok(sel))

        # 1) 最近连接：真实清单非空时应列出，且同一地址不重复印两遍
        rows = cdp.eval("document.querySelectorAll('#recent li:not(.empty)').length")
        if rows:
            dup = cdp.eval(
                "(()=>{const li=document.querySelector('#recent li');"
                "const m=(li.innerText.match(/[\\w.-]+@[\\w.-]+(?::\\d+)?/g)||[]);return m.length;})()"
            )
            check("无名字的记录只印一次地址", dup == 1, f"地址出现 {dup} 次")
        else:
            check("最近连接为空时不铺假机器", cdp.eval("!!document.querySelector('#recent li.empty')"), "空态")

        # 2) 新建表单：能开、字段齐、能填、能取消
        cdp.click("#btn-new")
        shown = cdp.eval("!document.getElementById('conn').hidden")
        fields = cdp.eval(
            "['c-name','c-host','c-port','c-user','c-pass','c-key','c-jump-add','c-jumps','c-auth-agent','c-keep-pass']"
            ".every(id=>!!document.getElementById(id))"
        )
        check("新建连接表单能打开且字段齐全", shown and fields, f"shown={shown} fields={fields}")
        if shown:
            cdp.type_into("#c-host", "203.0.113.10")
            cdp.type_into("#c-user", "ops")
            cdp.type_into("#c-name", "走查用主机")
            filled = cdp.eval("['c-host','c-user','c-name'].map(id=>document.getElementById(id).value).join('|')")
            check("表单能输入", filled == "203.0.113.10|ops|走查用主机", filled)
            # 切私钥认证，字段要跟着换
            cdp.eval("document.querySelector('#c-auth [data-v=key]').click()")
            check("切私钥后私钥字段出现", cdp.eval("!document.getElementById('c-key-field').hidden && document.getElementById('c-pass-field').hidden"))
            cdp.eval("document.getElementById('c-cancel').click()")
        check("表单能取消且不回写", cdp.eval("document.getElementById('conn').hidden"))

        # 3) 设置：主题与强调色真的生效
        group = "settings"
        cdp.click("#btn-more")
        check("更多菜单能开", cdp.eval("!document.getElementById('menu').hidden"))
        cdp.eval("document.querySelector('#menu [data-act=settings]').click()")
        check("设置面板能开", cdp.eval("!document.getElementById('settings').hidden"))
        cdp.eval("document.querySelector('#s-accent [data-v=green]').click()")
        accent = cdp.eval("document.documentElement.dataset.accent")
        primary = cdp.eval("getComputedStyle(document.documentElement).getPropertyValue('--primary').trim()")
        # 期望值按皮肤取：换皮肤时改表，不跟着皮肤改断言（ant 绿 #52c41a / HIG 绿 #28c840）
        skin = cdp.eval("document.body.dataset.skin || 'hig'")
        want = {"hig": "#28c840", "ant": "#52c41a"}.get(skin)
        check("强调色切绿后主色跟着变", accent == "green" and primary.lower() == want,
              f"{accent} {primary}（皮肤 {skin}）")
        cdp.eval("document.querySelector('#s-theme [data-v=dark]').click()")
        theme = cdp.eval("document.documentElement.dataset.theme")
        check("主题能切到暗色", theme == "dark", theme)
        cdp.eval(f"applySettings({saved_settings}); 'ok'")
        cdp.eval("document.getElementById('s-close').click()")

        # 4) 已知主机
        group = "hosts"
        cdp.eval("document.getElementById('btn-more').click()")
        cdp.eval("document.querySelector('#menu [data-act=hosts]').click()")
        time.sleep(0.6)
        check("已知主机面板能开且有路径", cdp.eval(
            "!document.getElementById('hosts').hidden && document.getElementById('hosts-path').textContent.trim().length>0"
        ))
        check("已知主机有过滤框", cdp.eval("!!document.getElementById('hosts-q') && !document.getElementById('hosts-q').hidden"))
        cdp.eval("hostRows=[{host:'alpha8.example',port:22,fingerprint:'SHA256:AAA'}]; renderHosts(''); 'ok'")
        check("已知主机行有复制指纹按钮", cdp.eval("!!document.querySelector('#hosts-list [data-copy]')"))
        cdp.type_into("#hosts-q", "zzz-no-such-host")
        time.sleep(0.2)
        check("过滤无匹配时给出空态", "没有匹配" in (cdp.eval("document.getElementById('hosts-list').textContent") or ""),
              cdp.eval("document.getElementById('hosts-list').textContent"))
        cdp.eval("(()=>{const i=document.getElementById('hosts-q');i.value='alpha8';"
                 "i.dispatchEvent(new Event('input'));return 'ok'})()")
        check("过滤能收窄到目标主机", cdp.eval("document.querySelectorAll('#hosts-list li .h-main').length") == 1,
              cdp.eval("document.getElementById('hosts-list').textContent"))
        cdp.click("#hosts-list [data-copy]")
        time.sleep(1.2)
        check("复制完整指纹有反馈", "已复制" in (cdp.eval("document.getElementById('toast').textContent") or ""),
              cdp.eval("document.getElementById('toast').textContent"))
        cdp.eval("document.getElementById('h-close').click()")

        # 5) 导入有反馈（没有 ssh config 时应给出失败原因，而不是沉默）
        # 导入在会话面板脚（1.4.0-Alpha3 起）：走用户路径，打开面板 → 点「导入」→ 选 ssh
        cdp.eval("(()=>{openSessions(); $('p-import').click();"
                 "$('p-import-menu').querySelector('[data-import=ssh]').click(); return 'ok'})()")
        time.sleep(1.2)
        toast = cdp.eval("(()=>{const t=document.getElementById('toast');return t.hidden?'':t.textContent;})()")
        check("导入会给出结果提示", bool(toast), toast)

        # 6) 提示条：长说明不能把动作钮挤成两行或挤出条外；完整指纹能在条内核对、复制
        group = "alert"
        fp_old = "SHA256:" + "a" * 43
        fp_new = "SHA256:" + "b" * 43
        cdp.eval(
            (
                "showAlert('10.0.2.22:22 的主机密钥变了，旧 v9SqupHy…s3jpi · 现 W9zFu7gX…WiB2k。"
                "只有你自己换过系统或重装过，才该信任它。',"
                "{label:'就是这台，信任并重连',title:'旧/新指纹',run:function(){},"
                "facts:[{k:'地址',v:'10.0.2.22:22'},{k:'旧指纹',v:'%s'},{k:'新指纹',v:'%s'}],"
                "copy:{label:'复制新指纹',value:'%s'}})"
            )
            % (fp_old, fp_new, fp_new)
        )
        bar = cdp.eval(
            "(()=>{const a=document.getElementById('alert'),b=document.getElementById('alert-act'),"
            "m=document.getElementById('alert-more-btn'),x=document.getElementById('alert-x');"
            "if(!a||a.hidden)return {hidden:true};"
            "const ra=a.getBoundingClientRect(),rb=b.getBoundingClientRect(),"
            "rm=m.getBoundingClientRect(),rx=x.getBoundingClientRect();"
            "return {one:rb.height<30,"
            "inside:rb.top>=ra.top-0.5&&rb.bottom<=ra.bottom+0.5&&rb.right<=ra.right+0.5,"
            "noOverlap:rm.right<=rb.left+0.5&&rb.right<=rx.left+0.5,"
            "noScroll:a.scrollWidth<=a.clientWidth+1};})()"
        )
        check(
            "长说明时动作钮单行、在条内、不压关闭钮",
            bar and not bar.get("hidden") and bar["one"] and bar["inside"] and bar["noOverlap"] and bar["noScroll"],
            json.dumps(bar, ensure_ascii=False),
        )

        # 6b) 条内展开完整指纹：不用切到「已知主机」面板，展开后条不横向溢出、高度回写准确
        cdp.eval("document.getElementById('alert-more-btn').click()")
        # 高度是 requestAnimationFrame 里回写的：整跑时机器忙，晚一两帧就量到上一版高度。
        # 固定 sleep 会偶发红（1.4.7-Alpha1 整跑撞过一次），改成轮询到收敛，最多 3s。
        more = {}
        limit = time.time() + 3
        while time.time() < limit:
            time.sleep(0.15)
            more = cdp.eval(
                "(()=>{const a=document.getElementById('alert'),d=document.getElementById('alert-more'),"
                "c=document.getElementById('alert-copy');"
                "const h=document.documentElement.style.getPropertyValue('--alert-h');"
                "const ra=a.getBoundingClientRect();"
                "return {open:!d.hidden,copy:!c.hidden,noScroll:a.scrollWidth<=a.clientWidth+1,"
                "inside:d.getBoundingClientRect().bottom<=ra.bottom+0.5,"
                "hpx:parseFloat(h)||0,real:a.offsetHeight};})()"
            )
            if more and abs((more.get("hpx") or 0) - (more.get("real") or 0)) <= 1:
                break
        check(
            "提示条能展开完整指纹、可复制、高度自洽",
            more
            and more["open"]
            and more["copy"]
            and more["noScroll"]
            and more["inside"]
            and abs(more["hpx"] - more["real"]) <= 1,
            json.dumps(more, ensure_ascii=False),
        )
        cdp.eval("hideAlert()")

        # 7) 会话面板：终端里能直接换机器，不用退回门厅
        group = "sessions"
        check("顶栏会话按钮能接到鼠标", cdp.hit_ok("#btn-sessions"))
        cdp.click("#btn-sessions")
        time.sleep(0.9)
        check("会话面板能开", cdp.eval("!document.getElementById('palette').hidden"))
        box = cdp.eval(
            "(()=>{const s=document.querySelector('#palette .p-search'),q=document.getElementById('p-q');"
            "if(!s||!q)return null;const cs=getComputedStyle(s),r=s.getBoundingClientRect();"
            "return {w:Math.round(r.width),b:parseFloat(cs.borderTopWidth)||0,"
            "qw:Math.round(q.getBoundingClientRect().width)};})()"
        )
        check(
            "会话面板搜索框看得见、占满宽",
            box and box["b"] >= 1 and box["qw"] >= 300 and box["qw"] >= box["w"] - 60,
            json.dumps(box, ensure_ascii=False),
        )
        cdp.eval(
            "(()=>{const q=document.getElementById('p-q');q.value='zzz-没这台';"
            "q.dispatchEvent(new Event('input'));})()"
        )
        empty = cdp.eval("(()=>{const e=document.querySelector('#p-list .p-empty');return e?e.textContent:'';})()")
        check("会话面板搜不到时有明确空态", "没有匹配" in empty, empty)
        cdp.eval(
            "(()=>{const q=document.getElementById('p-q');q.value='';q.dispatchEvent(new Event('input'));"
            "const ul=document.getElementById('p-list');const li=document.createElement('li');"
            "li.className='p-item';li.dataset.plain='0';li.id='p-long';"
            "const n=document.createElement('span');n.className='p-name';"
            "n.textContent='生产环境广州机房核心数据库只读副本'.repeat(6);"
            "const a=document.createElement('span');a.className='p-addr';a.textContent='root@10.0.2.22:22';"
            "li.append(n,a);ul.append(li);})()"
        )
        trunc = cdp.eval(
            "(()=>{const li=document.getElementById('p-long');if(!li)return null;"
            "const n=li.querySelector('.p-name');const cs=getComputedStyle(n);"
            "return {fit:li.scrollWidth<=li.clientWidth+1,ellipsis:cs.textOverflow==='ellipsis',"
            "clipped:n.scrollWidth>n.clientWidth};})()"
        )
        check(
            "会话面板长名字省略号收口、不撑宽",
            trunc and trunc["fit"] and trunc["ellipsis"] and trunc["clipped"],
            json.dumps(trunc, ensure_ascii=False),
        )
        for kind in ("keyDown", "keyUp"):
            cdp.call("Input.dispatchKeyEvent", {
                "type": kind, "key": "Escape", "code": "Escape", "windowsVirtualKeyCode": 27,
            })
        check("Esc 能关掉会话面板", cdp.eval("document.getElementById('palette').hidden"))

        # 8) 快捷键：Ctrl+N 打开新建
        group = "shortcuts"
        cdp.eval("document.getElementById('conn').hidden=true")
        for kind, extra in (("keyDown", {"text": "\x0e"}), ("keyUp", {})):
            cdp.call("Input.dispatchKeyEvent", {
                "type": kind, "key": "n", "code": "KeyN",
                "windowsVirtualKeyCode": 78, "modifiers": 2, **extra,
            })
        check("Ctrl+N 打开新建连接", cdp.eval("!document.getElementById('conn').hidden"))
        cdp.eval("document.getElementById('c-cancel').click()")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=8)
        except Exception:
            proc.kill()

    passed = sum(1 for c in checks if c["ok"])
    payload = {"passed": passed, "total": len(checks), "checks": checks}
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
            f.write("\n")
    return 0 if passed == len(checks) else 1


if __name__ == "__main__":
    sys.exit(main())
