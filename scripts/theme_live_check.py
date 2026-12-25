"""跟随系统：系统在运行中真的换一次亮/暗，界面要跟着换（门禁 A57）。

为什么单独一条：`prefers-color-scheme` 只在系统偏好**变化**时才动，静态截图与样式表检查
都看不见这条路径。用户报过「选跟随系统时和系统的主题并不一致」，根因之一就是窗口被钉住
了配色偏好（`themeSync` 里那句注释），只看代码看不出来，得真把系统切一遍。

判据（全过才绿）：
  1. 档位是 auto、`data-theme` 为空（界面真的交给媒体查询）；
  2. 系统切过去之后 `prefers-color-scheme` 翻转；
  3. 解析结果（`__portioTheme.resolved`）跟着翻；
  4. 真正画出来的底色变了（body 背景），不是只有状态位变了；
  5. JS 侧算出来的那套终端配色也翻了（holder 底色吃的是它，不补就「界面翻了、终端还是旧底」）；
  6. 设置行那格状态位写的是「现在：亮 / 暗」，与解析结果一致。

注册表在 finally 里按原值写回，并复查写回成功——门禁不许把用户机器的主题改坏。
非 Windows：打印未验（exit 3），不假装通过。
"""

import ctypes
import json
import os
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

def wait_target(*args, **kwargs):
    """按需取 ssh_e2e.wait_target。

    ssh_e2e 一进门就 `import paramiko`；CI 的「进位规则单测」只装 Pillow（Pillow 是给
    render_design 的帧扫描用的），在模块顶层拉它会让 import 直接炸。等真要起窗口时再取。
    """
    from ssh_e2e import wait_target as _wait

    return _wait(*args, **kwargs)
def Cdp(*args, **kwargs):
    """按需取 ux_smoke.Cdp。

    `ux_smoke` 在模块顶层读 `os.environ["LOCALAPPDATA"]`（Windows-only 的路径），
    Linux 上一导入就 KeyError。这两条门禁本来只在 Windows 真机上跑，但它们的纯函数
    要能在 CI 的单测里被导入，所以真机依赖一律等到用的时候再取。
    """
    from ux_smoke import Cdp as _Cdp

    return _Cdp(*args, **kwargs)

EXE = os.environ.get("PORTIO_EXE") or os.path.join(os.environ.get("LOCALAPPDATA", ""), "Portio", "portio-app.exe")
CDP_PORT = int(os.environ.get("PORTIO_CDP_PORT", "9418"))

PERSONALIZE = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
APPS_LIGHT = "AppsUseLightTheme"

PROBE = """(()=>{
  const root=document.documentElement;
  const t=window.__portioTheme||{};
  const a=window.__portioAlpha9||{};
  const now=document.getElementById('s-theme-now');
  const pal=a.termPalette?a.termPalette():null;
  const holder=document.querySelector('.term-holder');
  return {
    mode: t.mode?t.mode():null,
    resolved: t.resolved?t.resolved():null,
    sysDark: t.sysDark?t.sysDark():null,
    dataTheme: root.dataset.theme||'',
    bodyBg: getComputedStyle(document.body).backgroundColor,
    stageBg: (()=>{const st=document.querySelector('.stage');
                   return st?getComputedStyle(st).backgroundColor:null})(),
    termBg: pal?pal.background:null,
    holderBg: holder?getComputedStyle(holder).backgroundColor:null,
    nowText: now?now.textContent.trim():null
  }})()"""


def read_pref():
    import winreg

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, PERSONALIZE) as k:
        v, _ = winreg.QueryValueEx(k, APPS_LIGHT)
    return int(v)


def write_pref(value, broadcast=True):
    import winreg

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, PERSONALIZE, 0, winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, APPS_LIGHT, 0, winreg.REG_DWORD, 0 if not value else 1)
    if broadcast:
        _broadcast()


def _broadcast():
    """告诉所有窗口「系统配色变了」——不广播，WebView2 要等下一次自己轮询才醒。"""
    hwnd_broadcast = 0xFFFF
    wm_settingchange = 0x001A
    smto_abortifhung = 0x0002
    result = ctypes.c_size_t()
    ctypes.windll.user32.SendMessageTimeoutW(
        hwnd_broadcast, wm_settingchange, 0, "ImmersiveColorSet",
        smto_abortifhung, 5000, ctypes.byref(result))


def main():
    if os.name != "nt":
        print("未验：系统主题的实时切换只能在 Windows 上真切（当前不是 Windows）")
        return 3
    if not os.path.isfile(EXE):
        print(f"没有待测 exe：{EXE}")
        return 1

    res = []

    def check(name, ok, detail=""):
        res.append((name, bool(ok)))
        print(("PASS " if ok else "FAIL ") + name + (f" · {detail}" if detail else ""), flush=True)

    tmp = tempfile.mkdtemp(prefix="tl-")
    env = dict(os.environ)
    env["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = f"--remote-debugging-port={CDP_PORT}"
    env["WEBVIEW2_USER_DATA_FOLDER"] = os.path.join(tmp, "webview")
    orig = read_pref()
    proc = None
    try:
        proc = subprocess.Popen([EXE], env=env)
        cdp = Cdp(wait_target(CDP_PORT, timeout=40))
        cdp.call("Page.enable")
        cdp.call("Runtime.enable")
        # 档位固定到 auto：这条门禁只验「跟随系统」这一条路
        cdp.eval("(()=>{const s=readSettings();s.theme='auto';saveSettings(s);applySettings(s);return 'ok'})()")
        time.sleep(2.0)

        p0 = cdp.eval(PROBE) or {}
        check("档位是跟随系统：data-theme 为空、解析结果跟系统走",
              p0.get("mode") == "auto" and p0.get("dataTheme") == "" and p0.get("resolved") in ("light", "dark"),
              json.dumps({k: p0.get(k) for k in ("mode", "dataTheme", "resolved", "sysDark")}, ensure_ascii=False))

        # 真把系统翻过去（原来是暗就翻成亮，反之亦然）
        write_pref(0 if orig else 1)
        p1 = {}
        for _ in range(20):
            time.sleep(0.5)
            p1 = cdp.eval(PROBE) or {}
            if p1.get("sysDark") == (not p0.get("sysDark")):
                break

        check("系统一翻，prefers-color-scheme 跟着翻（窗口没被钉住配色偏好）",
              p1.get("sysDark") == (not p0.get("sysDark")),
              f"sysDark {p0.get('sysDark')} → {p1.get('sysDark')}")
        check("解析结果跟着翻",
              p1.get("resolved") and p1.get("resolved") != p0.get("resolved"),
              f"resolved {p0.get('resolved')} → {p1.get('resolved')}")
        # body 从 1.4.10-Alpha1 起是透明的（窗口吃 DWM 材质，底色由 .stage 那层画），
        # 量 body 恒得 rgba(0, 0, 0, 0) → 翻不翻都一样，是「状态位翻了、屏幕没翻」的假绿。
        check("真画出来的底色变了，不只是状态位变了",
              p1.get("stageBg") and p1.get("stageBg") != p0.get("stageBg"),
              f"stageBg {p0.get('stageBg')} → {p1.get('stageBg')}（body 是透明的，量舞台那层）")
        check("JS 侧那套终端配色也翻了（holder 底色吃它，不补就界面翻了终端还是旧底）",
              p1.get("termBg") and p1.get("termBg") != p0.get("termBg"),
              f"termBg {p0.get('termBg')} → {p1.get('termBg')}")
        want = "现在：暗" if p1.get("resolved") == "dark" else "现在：亮"
        check("设置行那格状态位与解析结果一致",
              p1.get("nowText") == want, f"文案 {p1.get('nowText')}（应为 {want}）")
    finally:
        # 先把系统主题写回原值，再收进程——门禁不许把用户机器的主题改坏
        try:
            write_pref(orig)
            time.sleep(0.5)
            same = read_pref() == orig
            print(("写回注册表：" + ("已还原" if same else "还原失败")) + f"（原值 {orig}）", flush=True)
        except Exception as e:  # noqa: BLE001
            print(f"写回注册表失败：{e}", flush=True)
        if proc is not None:
            try:
                proc.terminate()
                proc.wait(timeout=8)
            except Exception:  # noqa: BLE001
                try:
                    proc.kill()
                except Exception:  # noqa: BLE001
                    pass
        import shutil

        time.sleep(0.5)
        shutil.rmtree(tmp, ignore_errors=True)

    ok = sum(1 for _, v in res if v)
    print(f"跟随系统实时切换 {ok}/{len(res)} 条")
    return 0 if ok == len(res) and len(res) >= 6 else 1


if __name__ == "__main__":
    raise SystemExit(main())
