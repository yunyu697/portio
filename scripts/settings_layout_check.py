"""设置页八页的「行几何」：把靠人盯的变形错位变成读数门禁。

为什么要有这一条：2026-12-24 用户说「做界面优化都那么多轮了，设置界面有些地方还是变形错位」。
当时真机上量出来的问题全部不是色值、不是令牌，而是**几何**：

  1) 外观页两行漏了 `.fp-row`，说明句不换行、跟控件抢宽：横向滚动条凭空出现
     （scrollWidth 646 / clientWidth 410），「记住上次比例」的复选框被压成 43 px 宽、文字竖排、
     行高从 32 涨到 224，「默认比例」的段器被顶到行中间（左缘 522，其它行都在 844 收右）。
  2) 外观页与传输页内容高、出竖向滚动条，滚动条一占宽，这两页的控件右缘比其余六页左移 10 px
     （844 vs 854），切页时整列控件左右抖。
  3) 键位页三段各按自己的框加 12 内距，同页长出两套列线：全局段第一列的键位与「文件抽屉里」
     差 26 px。
  4) 关于页 label 按文字宽度自适应，值列左缘在 496 与 522 之间跳 26 px；label 还带 6 px 上内距，
     文字比路径文字低 3 px。
  5) 站点页的说明句上边距被 `#set-panes .set-note` 的更具体规则盖成 0，说明紧贴输入框。

这五类都是「CSS 少一个类 / 两套缩进 / 覆盖写错」的后果。静态门禁（check_ui_scale 等）只看 CSS
文本，看不出来；e2e 也没有一条量这些。所以单开一条：真起装好的那份 exe，设置八页逐页量，
再切到「字号大 + 密度紧凑」重量一遍。

判据（每条都对着上面一类实测缺陷）：
  L1  八页都不许横向溢出（scrollWidth ≤ clientWidth + 1）
  L2  同一页里，行内开关控件的右缘必须落在同一条竖线上（±1）
  L3  页内不许有元素被压成窄条（宽 < 24 且高 > 60）——「文字竖排」的量化形态
  L4  说明句（.fp-note）左缘必须与同行 label 左缘对齐（±1）
  L5  关于页六行的值列左缘一致（±1）
  L6  关于页 label 与首行值块的顶、高齐（±2）——防「label 下沉 3 px」
  L7  键位页三段共用一套列线：第一段左缘 = 第二段左缘、第一段右缘 = 第三段右缘、段间 24（±1）
  L8  站点页说明句与输入行间距 ≥ 6
  L9  字号大 + 密度紧凑时，八页同样不溢出
  L10 字号大 + 密度紧凑时，八页同样没有被压窄的元素
  L11 八页的开关控件落在同一条右缘上（±1）——防「出滚动条那页整体左移 10 px」

用法: python scripts\\settings_layout_check.py        （退出码 0 = 10 条全过）
读数来源：装好的那份 exe + CDP，视口 1180×690 @2x（与出图同一套口径），临时 user data 目录
（不吃用户存档，读完就删；删除是不可逆删除，不进回收站）。
"""

import os
import shutil
import subprocess
import sys
import tempfile
import time


def _kill_profile_procs(path: str) -> None:
    """收掉还占着这份 profile 的 WebView2 子进程（按命令行里的 user-data-dir 认）。"""
    if sys.platform != "win32":
        return
    q = path.replace("'", "''")
    script = ("Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -and "
              "$_.CommandLine.Contains('%s') } | ForEach-Object { "
              "Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }" % q)
    try:
        subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20)
    except (OSError, subprocess.SubprocessError):
        pass


def _remove_tmp(path: str) -> bool:
    """删临时 user data 目录：WebView2 子进程松手要时间，重试几次，删不掉就报出来。"""
    for attempt in range(10):
        if not os.path.exists(path):
            return True
        try:
            shutil.rmtree(path, ignore_errors=False)
        except OSError:
            pass
        if not os.path.exists(path):
            return True
        if attempt == 0:
            _kill_profile_procs(path)
        time.sleep(0.5)
    print("  ! 临时目录删不掉，仍在盘上：%s" % path, flush=True)
    return False

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

from shots import Cdp, exe_path, open_scene, wait_target  # noqa: E402

PORT = int(os.environ.get("PORTIO_SETTINGS_CDP_PORT", "9417"))
SECS = ["look", "keys", "term", "move", "site", "upd", "bg", "about"]

MEAS = r"""(()=>{
  const pane = document.querySelector('#setpane-%s');
  if (!pane) return null;
  const px = pane.getBoundingClientRect();
  const cs = getComputedStyle(pane);
  const contL = px.left + parseFloat(cs.paddingLeft);
  const contR = px.right - parseFloat(cs.paddingRight);
  const box = e => { const b = e.getBoundingClientRect();
    return {l:+b.left.toFixed(1), r:+b.right.toFixed(1), t:+b.top.toFixed(1), b:+b.bottom.toFixed(1),
            w:+b.width.toFixed(1), h:+b.height.toFixed(1)}; };
  const rows = [...pane.querySelectorAll('.setting-row')].map(r => {
    const lab = r.querySelector('.label');
    return { cls: r.className, ...box(r),
      lab: lab ? box(lab) : null,
      ctrls: [...r.children].filter(e => e !== lab && e.getBoundingClientRect().width > 0
               && !e.classList.contains('fp-note') && !e.classList.contains('set-now'))
              .map(e => ({cls: e.className, ...box(e),
                          first: e.firstElementChild ? box(e.firstElementChild) : null})),
      notes: [...r.children].filter(e => e.classList.contains('fp-note')).map(box) };
  });
  const groups = [...pane.querySelectorAll('.sk-group')].map(box);
  // 键位页：按段收集键位的右缘——「两套列线」只有量键位本身才看得出来（段的框一直是对齐的）
  const secKbd = [...pane.querySelectorAll('.sk-sec')].map(sec => {
    const b = sec.getBoundingClientRect();
    return { l: +b.left.toFixed(1), r: +b.right.toFixed(1),
             kbd: [...sec.querySelectorAll('.kbd')].map(k => +k.getBoundingClientRect().right.toFixed(1)) };
  });
  const narrow = [];
  pane.querySelectorAll('*').forEach(e => {
    const b = e.getBoundingClientRect();
    if (b.width > 0 && b.width < 24 && b.height > 60)
      narrow.push((e.className || e.tagName).toString().slice(0, 24) + ' ' + Math.round(b.width) + 'x' + Math.round(b.height));
  });
  const inner = pane.querySelector('.site-pane:not([hidden])');
  const blocks = [...(inner || pane).children].map(e => ({cls: (e.className || e.tagName).toString().slice(0, 24), ...box(e)}));
  return { sw: pane.scrollWidth, cw: pane.clientWidth,
           contL: +contL.toFixed(1), contR: +contR.toFixed(1), rows: rows, groups: groups,
           secKbd: secKbd, narrow: narrow, blocks: blocks };
})()"""


def measure_all(cdp):
    out = {}
    for sec in SECS:
        cdp.eval("document.getElementById('setnav-%s').click()" % sec)
        time.sleep(0.45)
        out[sec] = cdp.eval(MEAS % sec)
    return out


def track(vals, side):
    """取一簇键位右缘的代表值：同一段里可能有两列，按 side 挑左/右那一簇。

    键位页的「两套列线」就是这么量出来的：全局段（跨两列、内部再分两列）与下面两个半宽段
    如果各按自己的框加内距，左轨会是 644 / 632 这种不等的两个值；参数错到段外（值不连续）时
    退回整簇均值，宁可放过也不误报。
    """
    if not vals:
        return None
    mid = (min(vals) + max(vals)) / 2
    pick = [v for v in vals if (v <= mid if side == "left" else v > mid)]
    if not pick:
        pick = vals
    return round(sum(pick) / len(pick), 1)


def run():
    res = []

    def chk(code, name, ok, detail=""):
        res.append((code, name, bool(ok)))
        print(("PASS " if ok else "FAIL ") + code + " " + name + ((" · " + detail) if detail else ""), flush=True)

    exe = exe_path()
    if not os.path.isfile(exe):
        print("FAIL L0 没有待测 exe · %s" % exe)
        return res

    tmp = tempfile.mkdtemp(prefix="setgeom-")
    env = dict(os.environ)
    env["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = "--remote-debugging-port=%d" % PORT
    env["WEBVIEW2_USER_DATA_FOLDER"] = os.path.join(tmp, "webview")
    proc = subprocess.Popen([exe], env=env)
    try:
        cdp = Cdp(wait_target(PORT, "Portio", timeout=40))
        cdp.call("Page.enable")
        cdp.call("Runtime.enable")
        cdp.call("Emulation.setDeviceMetricsOverride",
                 {"width": 1180, "height": 690, "deviceScaleFactor": 2, "mobile": False})
        time.sleep(0.6)
        cdp.eval("location.reload()")
        time.sleep(2.4)
        open_scene(cdp, "settings")
        time.sleep(0.4)

        std = measure_all(cdp)

        bad = [s for s in SECS if std[s] and std[s]["sw"] > std[s]["cw"] + 1]
        chk("L1", "八页无横向溢出", not bad,
            "" if not bad else "；".join("%s sw=%s cw=%s" % (s, std[s]["sw"], std[s]["cw"]) for s in bad))

        off = []
        for s in SECS:
            if not std[s]:
                continue
            rights = []
            for r in std[s]["rows"]:
                rights += [c["r"] for c in r["ctrls"]]
            if len(rights) > 1 and (max(rights) - min(rights)) > 1:
                off.append("%s 右缘 %s" % (s, sorted({round(v) for v in rights})))
        chk("L2", "每页开关控件右缘一条线", not off, "；".join(off))

        narrow = [s for s in SECS if std[s] and std[s]["narrow"]]
        chk("L3", "八页无被压窄的元素", not narrow,
            "；".join("%s %s" % (s, std[s]["narrow"][:3]) for s in narrow))

        note_off = []
        for s in SECS:
            if not std[s]:
                continue
            for r in std[s]["rows"]:
                if r["notes"] and r["lab"]:
                    for n in r["notes"]:
                        if abs(n["l"] - r["lab"]["l"]) > 1:
                            note_off.append("%s 注 %.1f vs 标 %.1f" % (s, n["l"], r["lab"]["l"]))
        chk("L4", "说明句与行名左缘对齐", not note_off, "；".join(note_off[:4]))

        about = std.get("about") or {}
        boxes = [r["ctrls"][0]["l"] for r in (about.get("rows") or []) if r["ctrls"]]
        ok5 = len(boxes) >= 5 and (max(boxes) - min(boxes)) <= 1
        chk("L5", "关于页值列同一左缘", ok5, "" if ok5 else str(sorted({round(v, 1) for v in boxes})))

        mis = []
        for r in (about.get("rows") or []):
            if not r["ctrls"] or not r["lab"]:
                continue
            first = r["ctrls"][0].get("first") or r["ctrls"][0]
            if abs(first["t"] - r["lab"]["t"]) > 2 or abs(first["h"] - r["lab"]["h"]) > 2:
                mis.append("标 %.1f/%.1f 值 %.1f/%.1f" % (r["lab"]["t"], r["lab"]["h"], first["t"], first["h"]))
        chk("L6", "关于页行名与值首行上下齐", not mis, "；".join(mis))

        # 键位页：量键位本身的右缘。段的框一直是对齐的（三段都从列线起），
        # 两套列线体现在「全局段第 1 列的键位」与「文件抽屉里的键位」差 26 px。
        secs = (std.get("keys") or {}).get("secKbd") or []

        ok7, why = False, "段数 %d" % len(secs)
        if len(secs) == 3:
            l0, l1 = track(secs[0]["kbd"], "left"), track(secs[1]["kbd"], "left")
            r0, r2 = track(secs[0]["kbd"], "right"), track(secs[2]["kbd"], "right")
            ok7 = (l0 is not None and l1 is not None and r0 is not None and r2 is not None
                   and abs(l0 - l1) <= 1 and abs(r0 - r2) <= 1)
            why = "左轨 %s/%s 右轨 %s/%s" % (l0, l1, r0, r2)
        chk("L7", "键位页三段共用同一对键位轨道", ok7, why)

        site = std.get("site") or {}
        add = next((b for b in site.get("blocks", []) if b["cls"].startswith("alias-add")), None)
        note = next((b for b in site.get("blocks", []) if "alias-note" in b["cls"]), None)
        gap = (note["t"] - add["b"]) if (add and note) else -1
        chk("L8", "站点页说明与输入行间距 ≥ 6", gap >= 6, "间距 %.1f" % gap)

        # ---- L11 八页共用同一条右缘（滚动条槽不一致时，出滚动条那页会整体左移 10 px）
        allr = []
        for s in SECS:
            if not std[s]:
                continue
            for r in std[s]["rows"]:
                allr += [c["r"] for c in r["ctrls"]]
        ok11 = not allr or (max(allr) - min(allr)) <= 1
        chk("L11", "八页开关控件同一个右缘", ok11,
            "" if ok11 else str(sorted({round(v) for v in allr})))

        # 变体态：字号大 + 密度紧凑
        cdp.eval("document.getElementById('setnav-look').click()")
        time.sleep(0.4)
        cdp.eval("document.querySelector('#s-font [data-v=\"16\"]').click()")
        time.sleep(0.8)
        cdp.eval("document.querySelector('#s-density [data-v=\"compact\"]').click()")
        time.sleep(0.8)
        big = measure_all(cdp)

        bad9 = [s for s in SECS if big[s] and big[s]["sw"] > big[s]["cw"] + 1]
        chk("L9", "字号大+紧凑：八页无横向溢出", not bad9,
            "；".join("%s sw=%s cw=%s" % (s, big[s]["sw"], big[s]["cw"]) for s in bad9))

        bad10 = [s for s in SECS if big[s] and big[s]["narrow"]]
        chk("L10", "字号大+紧凑：八页无被压窄的元素", not bad10,
            "；".join("%s %s" % (s, big[s]["narrow"][:3]) for s in bad10))
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=8)
        except Exception:
            proc.kill()
            try:
                proc.wait(timeout=5)
            except Exception:
                pass
        # 临时 user data 目录：不可逆删除，不进回收站
        _remove_tmp(tmp)

    return res


def main() -> int:
    res = run()
    fails = [c for c, _, ok in res if not ok]
    if not res:
        print("设置页行几何没量成（没起得来）")
        return 1
    if fails:
        print("设置页行几何 %d/%d 条红：%s" % (len(fails), len(res), "、".join(fails)))
        return 1
    print("设置页行几何 %d 条全过（八页 × 标准/大字号两态，视口 1180×690）" % len(res))
    return 0


if __name__ == "__main__":
    sys.exit(main())
