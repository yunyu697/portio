"""多窗口取证台（T17）：一进程 N 扇窗，每扇窗各连一条 CDP target。

为什么要有这一层：WebView2 的调试口是**按进程**开的，`/json` 里一扇窗一条 page target。
以前所有 e2e 都假设「这进程只有一扇窗」——`wait_target()` 按 title 抓第一条就走了。
多窗口要验的是「两扇窗同时活着、各自读各自的 DOM 与 localStorage、关掉一扇另一扇照常」，
拿一条 target 根本做不到，所以先把「同时抓住两扇窗」这件事做成可复用的取证台。

身份怎么认：不靠 title（两扇窗都叫 Portio），靠界面自己报的 `window.__portioWin`
（主窗是 `main`，新窗是 `w1/w2…`）。这也顺带把「新窗真的拿到了 label」验掉了。

用法：
    import multwin
    w = multwin.attach(9421, "w1")          # 等这扇窗起来并接上
    w.eval("document.querySelectorAll('#tabs .tab').length")
    w.keys()                                 # 这扇窗 localStorage 里的键
    w.close()                                # 当于点右上角那个叉
"""

import base64
import json
import time
import urllib.request

from ux_smoke import Cdp


def targets(port):
    """列这个调试口下的所有 target。拿不到就当空表（进程刚起时会空一阵）。"""
    try:
        raw = urllib.request.urlopen(f"http://127.0.0.1:{port}/json", timeout=2).read()
        return json.loads(raw)
    except Exception:
        return []


def pages(port):
    return [t for t in targets(port) if t.get("type") == "page" and t.get("webSocketDebuggerUrl")]


class Win:
    """一扇窗。`cdp` 是它的 target，`close()` 只关这条调试连接，`shut()` 才是关窗。"""

    def __init__(self, item):
        self.id = item.get("id")
        self.url = item.get("url", "")
        self.cdp = Cdp(item["webSocketDebuggerUrl"])
        self.cdp.call("Page.enable")
        self.cdp.call("Runtime.enable")

    def eval(self, expr):
        return self.cdp.eval(expr)

    def label(self):
        """这扇窗自报的身份。还没执行到脚本时是空串——空串不能当 `main` 用。"""
        v = self.eval("window.__portioWin || ''")
        return v if isinstance(v, str) else ""

    def keys(self):
        """这扇窗 localStorage 里的键（排序后）。窗口间共不共享，就看这个。"""
        v = self.eval("JSON.stringify(Object.keys(localStorage).sort())")
        return json.loads(v) if isinstance(v, str) else []

    def shot(self):
        """截这扇窗，原样截、不改视口。

        改过视口再截会把终端排版顶到标签栏底下（xterm 按旧尺寸排行、refit 又清屏），
        截出来比原样还不可信；这里只截真实窗口，尺寸小是 `PORTIO_AUTOMATION` 的现状。
        """
        r = self.cdp.call("Page.captureScreenshot", {"format": "png", "fromSurface": True})
        return base64.b64decode(r["data"])

    def shut(self):
        """关这扇窗：等于点自绘标题栏那个叉（走 CloseRequested → Destroyed）。"""
        try:
            self.cdp.call("Page.close")
        except Exception:
            pass

    def drop(self):
        """只断开调试连接，窗口留着。"""
        try:
            self.cdp.ws.close()
        except Exception:
            pass


def attach(port, label, timeout=40):
    """等到「自报 label 的那扇窗」并接上它。

    每轮把 `/json` 里的 page 全试一遍：还没跑起脚本的窗自报空串，跳过；
    试错的连接立刻断掉，否则一次 attach 会攒一堆 websocket 把调试口拖慢。
    """
    end = time.time() + timeout
    last = ""
    while time.time() < end:
        for item in pages(port):
            w = None
            try:
                w = Win(item)
                got = w.label()
            except Exception as e:  # 页面正在导航时 eval 会抛，属正常
                last = f"{type(e).__name__}: {e}"
                got = ""
            if got == label:
                return w
            if w is not None:
                w.drop()
        time.sleep(0.4)
    raise RuntimeError(f"{timeout}s 内没等到标注为 {label} 的窗口（最后一次失败：{last or '无'}）")


def labels(port):
    """现在这个调试口下有几扇窗、各自报什么。诊断用，不进断言。"""
    out = []
    for item in pages(port):
        w = None
        try:
            w = Win(item)
            out.append(w.label() or "?")
        except Exception:
            out.append("?")
        finally:
            if w is not None:
                w.drop()
    return out


def same_window(a, b):
    """两条连接是不是同一扇窗（同一个 page target）。"""
    return bool(a and b and a.id == b.id)
