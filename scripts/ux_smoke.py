"""可用性走查：真窗口点一遍「能不能干活」，不只看"能起来"。

为什么单独有这个脚本：A50/A51 只证明 exe 能起、能装；RC9 那次就是门禁全绿、
用户打开却"根本没法操作"——后来查到 `.views` 这层空容器 absolute 盖住整个门厅，
鼠标点输入框、连接钮、最近连接全部被它吃掉，只有自动聚焦的输入框还能敲字。

所以这里第一条就是命中测试：elementFromPoint 必须落在控件自身或它的子节点上，
"看得见但点不着"要当场红，而不是等用户来骂。其余按操作顺序断言：新建表单能开能填、
设置能切主题与配色、已知主机能看、导入有反馈、快捷键在位。

退出码 0 = 全过。用 PORTIO_EXE 指向待测 exe（默认取安装目录那份）。
"""

import json
import os
import subprocess
import sys
import time
import urllib.request

import websocket

EXE = os.environ.get("PORTIO_EXE") or os.path.join(os.environ["LOCALAPPDATA"], "Portio", "portio-app.exe")
PORT = 9411


class Cdp:
    def __init__(self, ws_url):
        self.ws = websocket.create_connection(ws_url, timeout=20)
        self.n = 0

    def call(self, method, params=None):
        self.n += 1
        self.ws.send(json.dumps({"id": self.n, "method": method, "params": params or {}}))
        while True:
            msg = json.loads(self.ws.recv())
            if msg.get("id") == self.n:
                if "error" in msg:
                    raise RuntimeError(msg["error"])
                return msg.get("result", {})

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

    def click(self, selector):
        box = self.rect(selector)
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
    if not os.path.isfile(EXE):
        raise SystemExit(f"没有待测 exe：{EXE}")

    env = dict(os.environ)
    env["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = f"--remote-debugging-port={PORT}"

    proc = subprocess.Popen([EXE], env=env)
    checks = []
    try:
        cdp = Cdp(wait_target(PORT))
        cdp.call("Page.enable")
        cdp.call("Runtime.enable")
        time.sleep(1.2)

        def check(name, ok, detail=""):
            checks.append({"name": name, "ok": bool(ok), "detail": detail})

        # 0) 命中测试：门厅三件套必须点得着（RC9 就是这儿全被 .views 吃掉）
        for sel, label in (("#go", "门厅输入框"), ("#btn-connect", "连接按钮"), ("#btn-new-inline", "新建连接")):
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
        cdp.click("#btn-new-inline")
        shown = cdp.eval("!document.getElementById('conn').hidden")
        fields = cdp.eval(
            "['c-name','c-host','c-port','c-user','c-pass','c-key','c-jump-host','c-keep-pass']"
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
        cdp.click("#btn-more")
        check("更多菜单能开", cdp.eval("!document.getElementById('menu').hidden"))
        cdp.eval("document.querySelector('#menu [data-act=settings]').click()")
        check("设置面板能开", cdp.eval("!document.getElementById('settings').hidden"))
        cdp.eval("document.querySelector('#s-accent [data-v=green]').click()")
        accent = cdp.eval("document.documentElement.dataset.accent")
        primary = cdp.eval("getComputedStyle(document.documentElement).getPropertyValue('--primary').trim()")
        check("强调色切绿后主色跟着变", accent == "green" and primary.lower() == "#52c41a", f"{accent} {primary}")
        cdp.eval("document.querySelector('#s-theme [data-v=dark]').click()")
        theme = cdp.eval("document.documentElement.dataset.theme")
        check("主题能切到暗色", theme == "dark", theme)
        cdp.eval("document.querySelector('#s-theme [data-v=auto]').click()")
        cdp.eval("document.querySelector('#s-accent [data-v=blue]').click()")
        cdp.eval("document.getElementById('s-close').click()")

        # 4) 已知主机
        cdp.eval("document.getElementById('btn-more').click()")
        cdp.eval("document.querySelector('#menu [data-act=hosts]').click()")
        time.sleep(0.6)
        check("已知主机面板能开且有路径", cdp.eval(
            "!document.getElementById('hosts').hidden && document.getElementById('hosts-path').textContent.trim().length>0"
        ))
        cdp.eval("document.getElementById('h-close').click()")

        # 5) 导入有反馈（没有 ssh config 时应给出失败原因，而不是沉默）
        cdp.eval("document.getElementById('btn-more').click()")
        cdp.eval("document.querySelector('#menu [data-act=import-ssh]').click()")
        time.sleep(1.2)
        toast = cdp.eval("(()=>{const t=document.getElementById('toast');return t.hidden?'':t.textContent;})()")
        check("导入会给出结果提示", bool(toast), toast)

        # 6) 提示条：长说明不能把动作钮挤成两行或挤出条外（指纹变更那条就是这么坏的）
        cdp.eval(
            "(()=>{const m=document.getElementById('alert-msg');"
            "m.textContent='10.0.2.22 的主机密钥变了。旧 v9SqupHy…s3jpi · 现 W9zFu7gX…WiB2k。只有你自己换过系统或重装过，才该信任它。';"
            "const b=document.getElementById('alert-act');b.textContent='就是这台，信任并重连';b.hidden=false;"
            "document.getElementById('alert').hidden=false;"
            "document.documentElement.style.setProperty('--alert-h',document.getElementById('alert').offsetHeight+'px');})()"
        )
        bar = cdp.eval(
            "(()=>{const a=document.getElementById('alert'),b=document.getElementById('alert-act'),x=document.getElementById('alert-x');"
            "const ra=a.getBoundingClientRect(),rb=b.getBoundingClientRect(),rx=x.getBoundingClientRect();"
            "return {one:rb.height<30,inside:rb.top>=ra.top-0.5&&rb.bottom<=ra.bottom+0.5&&rb.right<=ra.right+0.5,"
            "noOverlap:rb.right<=rx.left+0.5,noScroll:a.scrollWidth<=a.clientWidth+1};})()"
        )
        check(
            "长说明时动作钮单行且留在条内",
            bar and bar["one"] and bar["inside"] and bar["noOverlap"] and bar["noScroll"],
            json.dumps(bar, ensure_ascii=False),
        )
        cdp.eval("document.getElementById('alert').hidden=true;document.documentElement.style.setProperty('--alert-h','0px')")

        # 7) 快捷键：Ctrl+N 打开新建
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
    print(json.dumps({"passed": passed, "total": len(checks), "checks": checks}, ensure_ascii=False, indent=2))
    return 0 if passed == len(checks) else 1


if __name__ == "__main__":
    sys.exit(main())
