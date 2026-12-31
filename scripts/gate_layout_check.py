"""门厅布局判据（A76）：宽窗不许把「连接 + 最近连接」挤成一条 520 的单列。

为什么要有这一条：2026-12-28 的界面诊断第④条是「平台层混搭 + 门厅式单列首屏」——
`gate-inner` 一直写死 520，真机量到 1920 宽只占 27%（左右各空 700）、2560 宽只占 20%，
首屏像一张没铺开的纸。改法是把门厅本来就有的两块东西（连哪台 / 连过的机器）在放得下时并成两栏，
但「并成两栏」不能靠嘴说，得有读数：于是单开这一条。

判据（每条都对着一种会犯的错）：
  R1 宽窗（1180 / 1920 / 2560）应并两栏：右栏左缘在左栏右缘之外，缝 ≥ 40
  R2 宽窗内容宽度占视口 ≥ 48% 且 ≤ 1040（不拉成一条长带）
  R3 1920 与 2560 上左右留白对称（±2）——居中还是靠左，只看这一次
  R4 窄窗（760×520）仍单列：右栏整块落在左栏下方，门厅无横向溢出、无重叠
  R5 空态（没有最近连接）宽窗仍单列窄栏（≤560）：右栏只剩一行说明，撑两栏就是空洞
  R6 双栏时门厅竖向不出框（记录多也只滚右栏那块列表）

用法: python scripts\\gate_layout_check.py        （退出码 0 = 6 条全过）
      python scripts\\gate_layout_check.py --shots <目录>
      —— 顺手把两档视口的机侧原图存下来（1180×690 满 8 条记录、760×520 满 3 条），
      给「稿侧渲染 + 机侧截图」两张原图的对稿用（DPP §7.7）；图只落你给的目录，不写仓库。
读数来源：仓库 target 里那份 exe + CDP，四档视口轮着量；临时 user data 目录
（不吃用户存档，读完就删；删除是不可逆删除，不进回收站）。
最近连接的行是就地注入的同一套 DOM（`.list li` 的结构与 main.js `loadRecent` 一致），
不读用户真实清单——判据要能在一个干净机器上复现。
"""

import argparse
import json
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

from shots import Cdp, exe_path, wait_target  # noqa: E402

PORT = int(os.environ.get("PORTIO_GATE_CDP_PORT", "9425"))
WIDE = [(1180, 690), (1920, 1080), (2560, 1440)]

SEED = r"""(()=>{
  const rows = %d;
  const ul = document.getElementById('recent');
  if (!rows) {
    ul.innerHTML = '<li class="empty">尚未连接过任何主机。点击左上角「+」新建连接。</li>';
    document.getElementById('gate').classList.remove('has-recent');
    document.getElementById('recent-count').textContent = '';
    return 'empty';
  }
  const mk = i => `<li><span class="avatar">S${i}</span>
    <span class="r-main"><span class="r-name">示例主机 ${i}</span>
    <span class="r-addr">root@10.0.8.${i}:2222</span></span>
    <span class="r-when">${i} 小时前</span>
    <span class="r-ops">
      <button class="icon-btn" data-op="edit" title="编辑这台"></button>
      <button class="icon-btn" data-op="del" title="删除这台"></button>
    </span></li>`;
  ul.innerHTML = Array.from({length: rows}, (_, k) => mk(k + 1)).join('');
  document.getElementById('recent-count').textContent = rows + ' 台';
  document.getElementById('gate').classList.add('has-recent');
  return 'rows';
})()"""

MEA = r"""(()=>{
  const box = s => { const e = document.querySelector(s); if (!e) return null;
    const b = e.getBoundingClientRect();
    return {l:+b.left.toFixed(1), r:+b.right.toFixed(1), t:+b.top.toFixed(1), b:+b.bottom.toFixed(1),
            w:+b.width.toFixed(1), h:+b.height.toFixed(1)}; };
  const gate = document.getElementById('gate');
  const list = document.getElementById('recent');
  return JSON.stringify({
    vw: innerWidth, vh: innerHeight,
    inner: box('.gate-inner'), conn: box('.gate-conn'), side: box('.gate-side'),
    ver: box('.verline'),
    sw: gate.scrollWidth, cw: gate.clientWidth, sh: gate.scrollHeight, ch: gate.clientHeight,
    listH: list ? +list.scrollHeight.toFixed(1) : 0,
    lstSW: list ? list.scrollWidth : 0, lstCW: list ? list.clientWidth : 0,
    lstOX: list ? getComputedStyle(list).overflowX : '',
    wide: document.getElementById('gate').classList.contains('has-recent')
  });
})()"""


def run(shots_dir=None):
    res = []

    def chk(code, name, ok, detail=""):
        res.append((code, name, bool(ok)))
        print(("PASS " if ok else "FAIL ") + code + " " + name + ((" · " + detail) if detail else ""), flush=True)

    def gap(a, b):
        return b["l"] - a["r"]

    exe = exe_path()
    if not os.path.isfile(exe):
        print("FAIL R0 没有待测 exe · %s" % exe)
        return res

    tmp = tempfile.mkdtemp(prefix="gatelay-")
    env = dict(os.environ)
    env["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = "--remote-debugging-port=%d" % PORT
    env["WEBVIEW2_USER_DATA_FOLDER"] = os.path.join(tmp, "webview")
    proc = subprocess.Popen([exe], env=env)
    try:
        cdp = Cdp(wait_target(PORT, "Portio", timeout=40))
        cdp.call("Page.enable")
        cdp.call("Runtime.enable")

        def measure(vw, vh, rows, shot=None):
            cdp.call("Emulation.setDeviceMetricsOverride",
                     {"width": vw, "height": vh, "deviceScaleFactor": 2, "mobile": False})
            time.sleep(0.4)
            cdp.eval("location.reload()")
            time.sleep(2.4)
            cdp.eval(SEED % rows)
            time.sleep(0.5)
            m = json.loads(cdp.eval(MEA))
            if shot and shots_dir:
                # 机侧原图：走 Cdp.shot（先 blur 焦点、把鼠标挪到角落），不把鼠标痕迹拍进去
                with open(os.path.join(shots_dir, shot), "wb") as f:
                    f.write(cdp.shot())
                print("机侧原图 %s（%dx%d 视口 @2x）" % (shot, vw, vh), flush=True)
                # 对稿读数：§21 的差值表要的就是这几个数，按同一口径打一遍
                print("对稿读数 %s %s" % (shot, json.dumps({
                    "inner": m["inner"]["w"], "conn": m["conn"]["w"],
                    "side": (m["side"] or {}).get("w"), "ver": (m["ver"] or {}).get("w"),
                    "gap": (m["side"]["l"] - m["conn"]["r"]) if m["side"] else None,
                    "listH": m["listH"], "scrollW": m["sw"], "clientW": m["cw"]},
                    ensure_ascii=False)), flush=True)
            return m

        wide = {wh: measure(wh[0], wh[1], 8,
                            shot="gate-wide-machine.png" if wh == (1180, 690) else None)
                for wh in WIDE}

        # ---- R1 宽窗并两栏
        off = []
        for wh, m in wide.items():
            if not (m["conn"] and m["side"]):
                off.append("%dx%d 没量到两栏" % wh)
                continue
            g = gap(m["conn"], m["side"])
            if g < 40:
                off.append("%dx%d 缝 %.1f" % (wh[0], wh[1], g))
        chk("R1", "宽窗并两栏且缝 ≥ 40", not off, "；".join(off))

        # ---- R2 内容宽度占比：要么盖住视口一半，要么已经到 1004 上限（2K 以上就只保上限）
        bad = []
        for wh, m in wide.items():
            w = m["inner"]["w"] if m["inner"] else 0
            share = w / m["vw"]
            if w > 1040 or (share < 0.48 and w < 1000):
                bad.append("%dx%d 宽 %.0f 占 %.0f%%" % (wh[0], wh[1], w, share * 100))
        chk("R2", "宽窗内容宽盖住半屏或到 1004 上限、且不超 1040", not bad, "；".join(bad))

        # ---- R3 左右留白对称
        asym = []
        for wh, m in wide.items():
            if not m["inner"]:
                asym.append("%dx%d 没量到" % wh)
                continue
            left, right = m["inner"]["l"], m["vw"] - m["inner"]["r"]
            if abs(left - right) > 2:
                asym.append("%dx%d 左 %.1f 右 %.1f" % (wh[0], wh[1], left, right))
        chk("R3", "宽窗左右留白对称（±2）", not asym, "；".join(asym))

        # ---- R4 窄窗仍单列
        narrow = measure(760, 520, 3, shot="gate-narrow-machine.png")
        ok4 = bool(narrow["conn"] and narrow["side"]) and (
            narrow["side"]["t"] >= narrow["conn"]["b"] - 1
            and narrow["sw"] <= narrow["cw"] + 1)
        chk("R4", "760×520 单列、无横向溢出",
            ok4, "右栏顶 %.1f / 左栏底 %.1f · 宽 %s/%s" % (
                narrow["side"]["t"] if narrow["side"] else -1,
                narrow["conn"]["b"] if narrow["conn"] else -1,
                narrow["sw"], narrow["cw"]))

        # ---- R5 空态仍单列窄栏
        empty = measure(1920, 1080, 0)
        ok5 = bool(empty["inner"]) and empty["inner"]["w"] <= 560 and not empty["wide"]
        chk("R5", "空态宽窗仍单列窄栏（≤560）",
            ok5, "宽 %.1f · 类 %s" % (empty["inner"]["w"] if empty["inner"] else -1, empty["wide"]))

        # ---- R6 双栏竖向不出框（满屏 20 条记录）
        many = measure(1180, 690, 20)
        ok6 = many["sh"] <= many["ch"] + 1
        chk("R6", "1180×690 满 20 条记录不出竖向滚动",
            ok6, "scrollH %s / clientH %s · 列表 %s" % (many["sh"], many["ch"], many["listH"]))
        # ---- R7 侧栏列表不出横向滚动条
        # 只看 scrollWidth 会误判：`overflow-x: hidden` 把 16px 负外边距裁掉了，scrollWidth 照样报 448，
        # 但屏幕上没有条。所以判据是「要么没溢出，要么 overflow-x 是 hidden/clip」。
        bad7 = ["%dx%d 列表 %s/%s ox=%s" % (wh[0], wh[1], m["lstSW"], m["lstCW"], m["lstOX"])
                for wh, m in wide.items()
                if m["lstSW"] > m["lstCW"] + 1 and m["lstOX"] not in ("hidden", "clip")]
        chk("R7", "宽窗侧栏列表不出横向滚动条（满 8 条）", not bad7, "；".join(bad7) or
            "列表 %s/%s · overflow-x %s" % (wide[(1180, 690)]["lstSW"], wide[(1180, 690)]["lstCW"],
                                            wide[(1180, 690)]["lstOX"]))

        # ---- R8 版行横跨两栏
        bad8 = []
        for wh, m in wide.items():
            if not (m["inner"] and m["ver"]):
                bad8.append("%dx%d 没量到版行" % wh)
                continue
            dw = abs(m["ver"]["w"] - m["inner"]["w"])
            dr = abs(m["ver"]["r"] - m["inner"]["r"])
            if dw > 1 or dr > 1:
                bad8.append("%dx%d 版行宽 %.0f / 内容宽 %.0f、右缘差 %.1f" % (
                    wh[0], wh[1], m["ver"]["w"], m["inner"]["w"], m["ver"]["r"] - m["inner"]["r"]))
        chk("R8", "宽窗版行横跨两栏（宽与内容同宽、右缘对齐）", not bad8, "；".join(bad8) or
            "版行 %.0f / 内容 %.0f" % (wide[(1180, 690)]["ver"]["w"], wide[(1180, 690)]["inner"]["w"]))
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
    ap = argparse.ArgumentParser(description="门厅宽窗布局判据（A76）")
    ap.add_argument("--shots", default=None,
                    help="把两档视口的机侧原图存到这个目录（1180×690 / 760×520）")
    args = ap.parse_args()
    shots_dir = None
    if args.shots:
        shots_dir = os.path.abspath(args.shots)
        os.makedirs(shots_dir, exist_ok=True)
    res = run(shots_dir)
    fails = [c for c, _, ok in res if not ok]
    if not res:
        print("门厅布局没量成（没起得来）")
        return 1
    if fails:
        print("门厅布局 %d/%d 条红：%s" % (len(fails), len(res), "、".join(fails)))
        return 1
    print("门厅布局 %d 条全过（1180/1920/2560 三档宽窗 + 760 窄窗 + 空态 + 满记录 + 侧栏无横滚）" % len(res))
    return 0


if __name__ == "__main__":
    sys.exit(main())
