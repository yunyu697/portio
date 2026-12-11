"""静默安装 + 装完不留窗口（前台不被打扰）。

为什么单独写一支脚本：NSIS 静默安装结束后会按安装器里的「运行 Portio」把它拉起来，
那是一个真窗口，直接出现在你的桌面上。跑门禁的脚本自己都会走 `vdesktop` 私有桌面，
唯独「装完自动启动」这一段不受控。所以安装一律走这里：装 → 等注册表版本对上新包 →
把安装器拉起的那个进程收掉 → 复核默认桌面上没有 Portio 窗口。

用法：
    python scripts/install_quiet.py                 # 默认取 target/release/bundle/nsis 里最新的一份
    python scripts/install_quiet.py <setup.exe>     # 指定某个包
"""

from __future__ import annotations

import glob
import json
import os
import re
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NSIS_DIR = os.path.join(ROOT, "target", "release", "bundle", "nsis")
UNINSTALL_KEY = r"HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*"


def newest_setup() -> str:
    cands = sorted(glob.glob(os.path.join(NSIS_DIR, "Portio_*_x64-setup.exe")), key=os.path.getmtime)
    if not cands:
        sys.exit("没找到 setup.exe，先跑 npm run tauri build -- --bundles nsis")
    return cands[-1]


def version_of(setup: str) -> str:
    m = re.search(r"Portio_(.+)_x64-setup\.exe$", os.path.basename(setup))
    return m.group(1) if m else ""


def registry_version() -> str:
    ps = (f"Get-ItemProperty '{UNINSTALL_KEY}' | Where-Object {{ $_.DisplayName -like 'Portio*' }} | "
          "Select-Object -First 1 -ExpandProperty DisplayVersion")
    out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
                         capture_output=True, text=True, encoding="utf-8", errors="replace")
    return (out.stdout or "").strip()


def app_pids() -> list[int]:
    ps = ("Get-Process -Name 'portio-app' -ErrorAction SilentlyContinue | "
          "ForEach-Object { $_.Id }")
    out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
                         capture_output=True, text=True, encoding="utf-8", errors="replace")
    return [int(x) for x in (out.stdout or "").split() if x.strip().isdigit()]


def kill_app(grace_s: int = 20) -> list[int]:
    """收掉安装器拉起的实例。

    NSIS 的「运行 Portio」不是装完立刻拉，实测会晚几秒——所以这里不能「查一次没有就收工」，
    必须盯足一个窗口期，期间出现一个收一个（2026-12-11 实测：只查一次时窗口照样弹出来）。
    """
    killed: list[int] = []
    for _ in range(grace_s):
        for pid in app_pids():
            subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command",
                            f"Stop-Process -Id {pid} -Force -ErrorAction SilentlyContinue"],
                           capture_output=True, text=True)
            killed.append(pid)
        time.sleep(1)
    for pid in app_pids():
        subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command",
                        f"Stop-Process -Id {pid} -Force -ErrorAction SilentlyContinue"],
                       capture_output=True, text=True)
        killed.append(pid)
    return killed


def main() -> int:
    setup = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else newest_setup()
    want = version_of(setup)
    print(f"setup   {setup}\n大小    {os.path.getsize(setup)} B\n版本    {want}")

    subprocess.run([setup, "/S"], check=True)

    got = ""
    for _ in range(60):
        got = registry_version()
        if got == want:
            break
        time.sleep(1)
    killed = kill_app()
    alive = app_pids()

    exe = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Portio", "portio-app.exe")
    info = {
        "setup": setup,
        "setup_bytes": os.path.getsize(setup),
        "want": want,
        "hklm_or_hkcu": got,
        "killed_pids": killed,
        "exe": exe,
        "exe_bytes": os.path.getsize(exe) if os.path.isfile(exe) else 0,
    }
    print(json.dumps(info, ensure_ascii=False, indent=2))
    if got != want:
        print("FAIL 注册表版本没对上", file=sys.stderr)
        return 2
    if alive:
        print("FAIL 还有 portio-app 活着（会在你桌面上留窗口）", file=sys.stderr)
        return 3
    print("OK 装好、窗口已收、桌面上没有 Portio")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
